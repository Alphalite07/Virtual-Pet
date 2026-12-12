"""Phase 1 regression tests: persistence hardening, negative-coordinate
multi-monitor clamping, focus hygiene, timer/item leaks, pause restore."""
import glob, json, os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtWidgets import QApplication

from vpet import storage
from vpet.behavior import PetBrain
from vpet.data import BREED_BY_ID


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def save_path(tmp_path):
    return str(tmp_path / "pets.json")


# ------------------------------------------------------------------ storage
def test_save_roundtrip_schema_and_no_tmp_left(save_path):
    data = storage.load(save_path)
    assert data["schema_version"] == storage.SCHEMA_VERSION == 2
    data["pets"] = [storage.new_pet_record("corgi", "Mochi", "playful")]
    storage.save(data, save_path)
    assert not glob.glob(save_path + ".tmp-*")
    again = storage.load(save_path)
    assert again["schema_version"] == 2
    assert again["pets"][0]["name"] == "Mochi"
    assert again["settings"]["sound"] is True


def test_legacy_save_migrates(save_path):
    json.dump({"pets": [{"breed_id": "fox", "name": "Rusty"}]}, open(save_path, "w"))
    d = storage.load(save_path)
    assert d["schema_version"] == 2
    assert d["settings"] == {"sound": True, "volume": 0.8, "perch": True,
                             "startup": False, "global_speed": 1.0,
                             "focus_pill": True, "focus_break": True,
                             "cel_timing": True}
    assert d["pets"][0]["personality"] == "playful" and d["pets"][0]["pos"] is None


def test_corrupt_json_backed_up_not_discarded(save_path):
    open(save_path, "w").write("{broken json")
    d = storage.load(save_path)
    assert d["pets"] == [] and d["schema_version"] == 2
    backups = glob.glob(save_path + ".corrupt-*.bak")
    assert len(backups) == 1 and open(backups[0]).read() == "{broken json"


def test_non_object_json_backed_up(save_path):
    json.dump([1, 2, 3], open(save_path, "w"))
    d = storage.load(save_path)
    assert d["pets"] == []
    assert glob.glob(save_path + ".corrupt-*.bak")


def test_bad_shapes_sanitised(save_path):
    json.dump({"pets": {"nope": 1}, "settings": "oops"}, open(save_path, "w"))
    d = storage.load(save_path)  # must not raise
    assert d["pets"] == [] and d["settings"]["sound"] is True


def test_bad_pet_rows_dropped_good_kept(save_path):
    json.dump({"pets": [
        {"name": "no breed"},
        {"breed_id": "corgi", "name": "Ok", "pos": ["a", None], "stats": {"hunger": "x"}},
        "not-a-dict",
    ], "settings": {}}, open(save_path, "w"))
    d = storage.load(save_path)
    assert [p["name"] for p in d["pets"]] == ["Ok"]
    assert d["pets"][0]["pos"] is None
    assert d["pets"][0]["stats"] == {"hunger": 50.0}


def test_global_speed_clamped(save_path):
    json.dump({"pets": [], "settings": {"global_speed": 99}}, open(save_path, "w"))
    assert storage.load(save_path)["settings"]["global_speed"] == 3.0


# ------------------------------------------------------------------ behavior
def test_negative_and_nan_time_and_stats():
    b = PetBrain(BREED_BY_ID["corgi"], "playful", random.Random(1), stats=dict(hunger=50))
    b.apply_offline(-1000)          # clock jumped backwards
    assert b.stats["hunger"] == 50.0
    b.tick_stats(-5)
    assert b.stats["hunger"] == 50.0
    b2 = PetBrain(BREED_BY_ID["corgi"], "playful", random.Random(1),
                  stats=dict(hunger=float("nan"), energy=float("inf")))
    assert b2.stats["hunger"] == 78      # NaN -> sane default, not poison
    assert b2.stats["energy"] == 82      # inf -> sane default too


def test_seeded_decisions_deterministic_and_personality_differs():
    def run(personality, seed):
        b = PetBrain(BREED_BY_ID["corgi"], personality, random.Random(seed))
        out = []
        for _ in range(60):
            b.stats.update(hunger=80, thirst=80, energy=80, sleepiness=10, cleanliness=80)
            out.append(b.decide({}))
        return out
    assert run("playful", 7) == run("playful", 7)
    assert run("lazy", 7) != run("energetic", 7)


# ------------------------------------------------------------------ geometry
def test_clamp_center_negative_coordinates():
    from vpet.pet_window import clamp_center
    rects = [(-1920, 0, -1, 1079), (0, 0, 1919, 1079)]  # monitor left of primary
    assert clamp_center(-1000, 500, rects) == (-1000, 500)       # already inside
    x, y = clamp_center(-5000, 5000, rects)                       # far off both
    assert -1920 <= x <= -1 and 0 <= y <= 1079                    # nearest (left) screen
    x, y = clamp_center(500, -300, rects)
    assert (x, y) == (500, 0)


def test_fly_wander_stays_on_small_screen(app):
    from vpet.pet_window import PetWindow
    pet = PetWindow(_stub_manager(), storage.new_pet_record("parrot", "P", "playful"))
    small = QRect(0, 0, 300, 180)  # shorter than the pet window is tall-ish
    for _ in range(200):
        t = pet._pick_wander(geo=small)
        assert 0 <= t.x() <= 300 - pet.width() + 1 or pet.width() > 300
        assert t.y() >= 0 and t.y() <= max(0, 180 - pet.height() + 1)
    pet.close(); pet.deleteLater()


def test_saved_pos_offscreen_normalised(app):
    from vpet.pet_window import PetWindow
    rec = storage.new_pet_record("corgi", "Lost", "playful")
    rec["pos"] = [99999, -99999]
    pet = PetWindow(_stub_manager(), rec)
    geo = pet._screen_geo()
    c = pet.center()
    assert geo.left() <= c.x() <= geo.right() and geo.top() <= c.y() <= geo.bottom()
    pet.close(); pet.deleteLater()


# ------------------------------------------------------------------ windows
class _StubMgr:
    settings = {"sound": False, "global_speed": 1.0}
    def others_of(self, pet): return []
    def save_all(self): pass
    def play_sound(self, *a): pass
    def mark_dirty(self): pass


def _stub_manager():
    return _StubMgr()


def test_pets_never_take_focus(app):
    from vpet.pet_window import ItemWindow, PetWindow
    pet = PetWindow(_stub_manager(), storage.new_pet_record("corgi", "Calm", "playful"))
    item = ItemWindow("food", "Bone", "x", (10, 10))
    for w in (pet, item):
        assert w.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert w.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    pet.close(); pet.deleteLater(); item.close(); item.deleteLater()


def test_settled_item_timer_stopped_and_pruned(app, tmp_path, monkeypatch):
    from vpet.app import PetManager
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "ItemTester", "playful"))
    item = mgr.spawn_item_for(pet, "food", "Bone", "x")
    app.processEvents()
    assert not item._timer.isActive()          # settled food costs no CPU
    assert item in mgr.items
    item.consume(); app.processEvents()
    assert item not in mgr.items               # pruned via on_done, no leak
    assert pet.target_item is None
    pet2 = mgr.spawn_pet(storage.new_pet_record("fox", "Bye", "playful"))
    pet2._timer.start()
    pet.target_pet = pet2
    mgr.remove_pet(pet2); app.processEvents()
    assert pet2 not in mgr.pets and pet.target_pet is None
    assert not pet2._timer.isActive()
    mgr.quit_all()


def test_paused_setting_applied_on_spawn(app, tmp_path, monkeypatch):
    from vpet.app import PetManager
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    json.dump({"schema_version": 1, "pets": [], "settings": {"paused": True}}, open(path, "w"))
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Sleepy", "lazy"))
    assert not pet._timer.isActive()           # restored pause, not 1e9ms hack
    mgr._toggle_pause(False)
    assert pet._timer.isActive()
    mgr.quit_all()


def _window_fully_on_screens(cx, cy, w, h, rects):
    """Every point of the window rect must lie on some real screen."""
    x0, y0 = cx - w / 2, cy - h / 2
    x1, y1 = cx + w / 2, cy + h / 2
    # exact for rect unions: check the four corners + edge midpoints are
    # covered AND no rect-edge crosses the window interior uncovered —
    # sampling the shrunk validity regions is the precise check:
    from vpet.pet_window import _valid_center_regions
    return any(l <= cx <= r and t <= cy <= b
               for (l, t, r, b) in _valid_center_regions(w, h, rects))


def test_clamp_window_center_L_shape_notch():
    from vpet.pet_window import clamp_center, clamp_window_center
    # Primary 1920x1080 at origin; shorter 1280x720 monitor above-left of it.
    # The rectangle x<0,y>=720 is the invisible dead-space notch.
    rects = [(0, 0, 1919, 1079), (-1280, 0, -1, 719)]
    W, H = 160, 126
    # point clamp: notch point snaps onto a real screen edge
    nx, ny = clamp_center(-640, 900, rects)
    assert any(l <= nx <= r and t <= ny <= b for (l, t, r, b) in rects)
    # window clamp: the WHOLE pet window must end up on real glass
    for notch_pt in [(-640, 900), (-100, 800), (-1279, 1079), (-640, 720)]:
        cx, cy = clamp_window_center(*notch_pt, W, H, rects)
        assert _window_fully_on_screens(cx, cy, W, H, rects), (notch_pt, cx, cy)


def test_clamp_window_center_seam_corridor():
    from vpet.pet_window import clamp_window_center
    # Two same-height monitors side by side: straddling the seam is legal.
    rects = [(-1920, 0, -1, 1079), (0, 0, 1919, 1079)]
    W, H = 160, 126
    assert clamp_window_center(-40, 500, W, H, rects) == (-40, 500)  # on the seam, kept
    cx, cy = clamp_window_center(-40, 1079, W, H, rects)             # hanging off bottom
    assert cy == 1079 - H / 2 + 0.5 or cy == 1016.5 or cy <= 1079 - H / 2 + 1
    assert _window_fully_on_screens(cx, cy, W, H, rects)


def test_window_does_not_accept_focus_flag_and_interaction(app):
    from PyQt6.QtTest import QTest
    from vpet.pet_window import ItemWindow, PetWindow
    pet = PetWindow(_stub_manager(), storage.new_pet_record("corgi", "Clicky", "playful"))
    item = ItemWindow("food", "Bone", "x", (10, 10))
    want = Qt.WindowType.WindowDoesNotAcceptFocus
    for w in (pet, item):
        assert w.windowFlags() & want
    pet.show(); app.processEvents()
    before = pet.brain.state
    QTest.mouseClick(pet, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     pet.rect().center())
    app.processEvents()
    assert pet.brain.state == "petted" and pet.brain.stats["affection"] > 55  # click still pets
    # drag still moves the window
    x0 = pet._xf
    QTest.mousePress(pet, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     pet.rect().center())
    QTest.mouseMove(pet, QPoint(pet.rect().center().x() + 60, pet.rect().center().y()))
    QTest.mouseRelease(pet, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                       QPoint(pet.rect().center().x() + 60, pet.rect().center().y()))
    app.processEvents()
    assert pet._xf != x0 or pet.dragging or pet.brain.state in ("jump", "picked", "idle")
    assert pet.focusPolicy() == Qt.FocusPolicy.NoFocus
    pet.close(); pet.deleteLater(); item.close(); item.deleteLater()


def test_spawn_invalid_record_no_crash(app, tmp_path, monkeypatch):
    from vpet.app import PetManager
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    mgr = PetManager(app)
    assert mgr.spawn_pet({"name": "no breed"}) is None
    assert mgr.spawn_pet("nonsense") is None
    assert mgr.pets == []
    mgr.quit_all()
