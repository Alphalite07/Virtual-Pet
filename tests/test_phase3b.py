"""Phase 3B tests: laser rising-edge, focus lifecycle/slowed decay,
bond XP/cooldowns/unlocks, schema v1->v2, social, sprites, bounds."""
import json, os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID
from vpet.behavior import PetBrain


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _border_ok(pm):
    img = pm.toImage()
    w, h = img.width(), img.height()
    n = 0
    for y in range(0, h, 5):
        for x in range(0, w, 5):
            if img.pixelColor(x, y).alpha() > 10:
                n += 1
    for x in range(w):
        assert img.pixelColor(x, 0).alpha() <= 10 and img.pixelColor(x, h - 1).alpha() <= 10
    for y in range(h):
        assert img.pixelColor(0, y).alpha() <= 10 and img.pixelColor(w - 1, y).alpha() <= 10
    return n


# ------------------------------------------------------------------ laser edge
def test_laser_rising_edge_not_level(app, monkeypatch):
    from vpet import toys
    assert toys._rising_exit({2}, {2}) is False        # still held: no trigger
    assert toys._rising_exit(set(), {2}) is True       # fresh press: trigger
    assert toys._rising_exit({2, 0x1B}, {2}) is False  # release: no trigger
    held = {2}
    monkeypatch.setattr(toys, "_read_exit_keys", lambda: set(held))
    lp = toys.LaserPointer()
    exits = []
    lp.on_exit = lambda: exits.append(True)
    lp.start()                       # baseline taken with right button held (menu click)
    lp._follow(); lp._follow()
    assert lp.active and not exits   # held button must NOT cancel on frame 1
    held.add(0x1B)                   # Esc freshly pressed
    lp._follow()
    assert not lp.active and exits == [True]
    lp.close(); lp.deleteLater()


# ----------------------------------------------------------------------- focus
def test_focus_timer_lifecycle():
    from vpet.focus import FocusTimer
    t = FocusTimer()
    t.start(1, break_enabled=True)
    assert t.state == "focus" and t.remaining_s == 60
    assert t.tick(50) is None and t.remaining_s == 10
    t.pause(); assert t.tick(30) is None and t.remaining_s == 10   # paused: frozen
    t.resume(); assert t.tick(10) == "focus_complete"
    assert t.state == "break" and t.remaining_s == 300 and t.sessions_done == 1
    assert t.tick(300) == "break_complete" and t.state == "idle"
    t.start(25, break_enabled=False)
    assert t.tick(1500) == "focus_complete" and t.state == "idle"  # no break configured


class _FocusStub:
    settings = {"sound": False, "global_speed": 1.0, "perch": False}
    def __init__(self, focus): self._focus = focus
    def others_of(self, pet): return []
    def save_all(self): pass
    def play_sound(self, *a): pass
    def mark_dirty(self): pass
    def focus_active(self): return self._focus


def test_focus_slows_stat_decay(app):
    from vpet import storage
    from vpet.pet_window import PetWindow
    def make(focus):
        rec = storage.new_pet_record("corgi", "Calm", "calm")
        rec["stats"] = dict(hunger=100, thirst=100, energy=100, sleepiness=0, cleanliness=100)
        p = PetWindow(_FocusStub(focus), rec)
        p.brain.state_left = 999
        return p
    normal, focused = make(False), make(True)
    for _ in range(30):
        normal._tick(); focused._tick()
    assert focused.brain.stats["hunger"] > normal.brain.stats["hunger"]
    assert focused.brain.state == "focus_buddy"
    normal.close(); focused.close(); normal.deleteLater(); focused.deleteLater()


def test_focus_completion_rewards_via_manager(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "StudyBuddy", "calm"))
    mgr.start_focus(25)
    assert mgr.focus_active()
    assert mgr.play_sound("cat", "happy") is False       # hushed during focus
    mgr.focus_timer.remaining_s = 0.1
    mgr._focus_tick()                                     # completes -> celebrate + break
    assert pet.bond.counters.get("focus", 0) >= 1
    assert mgr.focus_timer.state == "break"
    mgr.focus_timer.remaining_s = 0.1
    mgr._focus_tick()
    assert mgr.focus_timer.state == "idle"
    mgr.quit_all()


# ------------------------------------------------------------------------ bond
def test_bond_xp_cooldowns_levels_unlocks():
    from vpet.progression import BondProgress, level_for_xp
    b = BondProgress()
    gained, up, _ = b.gain("pet", now=1000.0)
    assert gained == 2 and not up
    gained2, _, _ = b.gain("pet", now=1001.0)             # inside 4s cooldown
    assert gained2 == 0 and b.xp == 2
    gained3, _, _ = b.gain("pet", now=1005.0)
    assert gained3 == 2 and b.xp == 4
    assert level_for_xp(0) == 1 and level_for_xp(710) == 5
    b.xp = 97
    gained, up, unlocks = b.gain("feed", now=2000.0)
    assert up and b.level == 2
    assert b.trick_unlocked("roll_over") and not b.trick_unlocked("backflip")
    assert "Roll over" in unlocks
    b.xp = 690
    gained, up, unlocks = b.gain("focus", now=3000.0)
    assert up and b.level == 5
    assert {"crown", "wizard_hat", "scarf", "headphones"} <= b.unlocked_accessories()
    assert b.trick_unlocked("gift_bring")


def test_bond_milestones_keepsakes_friends():
    from vpet.progression import BondProgress
    b = BondProgress()
    assert b.add_milestone("Adopted Testy!", "🏠", now=100.0)
    assert b.record_friend("id-2", "Miso", now=200.0) is True
    assert b.record_friend("id-2", "Miso", now=300.0) is False   # deduped
    b.add_keepsake("keepsake", "🌸 Flower", now=400.0)
    texts = [m["text"] for m in b.milestones]
    assert any("Adopted" in t for t in texts)
    assert any("friends with Miso" in t for t in texts)
    assert any("first gift" in t for t in texts)
    d = b.to_dict()
    b2 = BondProgress(d)
    assert b2.xp == b.xp and b2.friends == b.friends and len(b2.milestones) == len(b.milestones)


def test_schema_v1_to_v2_migration(tmp_path):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    json.dump({"pets": [{"breed_id": "fox", "name": "Rusty", "personality": "curious",
                         "pos": [10, 20], "stats": {"hunger": 55}}],
               "settings": {"sound": False}}, open(path, "w"))  # legacy v1, no schema_version
    d = storage.load(path)
    assert d["schema_version"] == 2
    pet = d["pets"][0]
    assert pet["name"] == "Rusty" and pet["pos"] == [10, 20] and pet["stats"]["hunger"] == 55.0
    assert pet["bond"]["xp"] == 0 and pet["bond"]["milestones"] == []
    assert d["settings"]["sound"] is False and d["settings"]["focus_break"] is True
    storage.save(d, path)
    assert storage.load(path)["schema_version"] == 2


# ---------------------------------------------------------------------- social
class _SocialMgr:
    settings = {"sound": False, "global_speed": 1.0, "perch": False}
    def __init__(self): self.pets = []
    def others_of(self, pet): return [p for p in self.pets if p is not pet]
    def save_all(self): pass
    def play_sound(self, *a): pass
    def mark_dirty(self): pass
    def focus_active(self): return False


def test_social_actions_and_friendship(app):
    from vpet import storage
    from vpet.pet_window import PetWindow
    mgr = _SocialMgr()
    a = PetWindow(mgr, storage.new_pet_record("orange_tabby", "A", "affectionate"))
    b = PetWindow(mgr, storage.new_pet_record("corgi", "B", "playful"))
    mgr.pets = [a, b]
    a._xf, a._yf = 200, a.ground_y()
    b._xf, b._yf = 320, b.ground_y()
    assert a._try_social(b, action="groom") == "groom"
    assert a.brain.state == "groom"
    assert b.record["id"] in a.bond.friends and a.record["id"] in b.bond.friends
    assert a._try_social(b, action="tag") == "tag"
    assert a.brain.state == "chase_pet" and b.brain.state == "run"
    assert a._try_social(b, action="cuddle") == "cuddle"
    assert a.target_pet is b and a.brain.state == "chase_pet"
    a.close(); b.close(); a.deleteLater(); b.deleteLater()


# --------------------------------------------------------------------- sprites
def test_sprite_pack_discovery_and_frames(app):
    from vpet.sprites import discover_packs, default_pack_dirs
    packs = discover_packs(default_pack_dirs())
    assert "pixel_slime" in packs
    pack = packs["pixel_slime"]
    idle = pack.frame("idle", 0.0, 1)
    assert idle is not None and idle.width() == pack.frame_w and idle.height() == pack.frame_h
    w1 = pack.frame("walk", 0.0, 1)
    w2 = pack.frame("walk", 0.2, 1)    # fps 6 -> second frame (0.34 would wrap to frame 0)
    i1, i2 = w1.toImage(), w2.toImage()
    diffs = sum(1 for y in range(32) for x in range(32)
                if i1.pixelColor(x, y).rgba() != i2.pixelColor(x, y).rgba())
    assert diffs > 40   # squash frames genuinely differ
    assert pack.frame("sleep", 0.0, 1) is not None       # dedicated sleep frame
    assert pack.frame("run", 0.0, 1) is not None         # falls back to walk
    assert pack.frame("nonexistent_state", 0.0, 1) is not None  # falls back to idle


def test_sprite_missing_state_and_flip_and_malformed(tmp_path, app):
    from PyQt6.QtGui import QPixmap, QColor, QPainter
    from vpet.sprites import discover_packs
    root = tmp_path / "packs"; (root / "asym").mkdir(parents=True)
    pm = QPixmap(16, 8); pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm); p.fillRect(0, 0, 8, 8, QColor(0, 0, 0)); p.end()
    pm.save(str(root / "asym" / "a.png"))
    (root / "asym" / "pack.json").write_text(json.dumps(
        {"id": "asym", "name": "Asym", "frame_w": 16, "frame_h": 8, "fps": 4,
         "states": {"idle": {"file": "a.png", "frames": 1}}}))
    (root / "broken").mkdir()
    (root / "broken" / "pack.json").write_text("{not json")
    (root / "missing").mkdir()
    (root / "missing" / "pack.json").write_text(json.dumps(
        {"id": "missing", "frame_w": 8, "frame_h": 8, "states": {"idle": {"file": "no.png"}}}))
    (root / "badsize").mkdir()
    (root / "badsize" / "pack.json").write_text(json.dumps(
        {"id": "badsize", "frame_w": 0, "frame_h": 8, "states": {"idle": {"file": "a.png"}}}))
    packs = discover_packs([root])
    assert set(packs) == {"asym"}                        # malformed skipped, logged
    pack = packs["asym"]
    normal = pack.frame("idle", 0, 1).toImage()
    flipped = pack.frame("idle", 0, -1).toImage()
    assert normal.pixelColor(2, 4).alpha() == 255 and normal.pixelColor(13, 4).alpha() == 0
    assert flipped.pixelColor(13, 4).alpha() == 255 and flipped.pixelColor(2, 4).alpha() == 0
    assert pack.frame("sleep", 0, 1) is not None         # missing state -> idle fallback


def test_pet_paints_sprite_pack(app):
    from vpet import storage
    from vpet.pet_window import PetWindow
    from vpet.sprites import discover_default_packs
    packs = discover_default_packs()

    class M:
        settings = {"sound": False, "global_speed": 1.0, "perch": False}
        def others_of(self, p): return []
        def save_all(self): pass
        def play_sound(self, *a): pass
        def mark_dirty(self): pass
        def get_sprite_pack(self, pid): return packs.get(pid)
        def focus_active(self): return False
    rec = storage.new_pet_record("corgi", "Slimed", "playful", cfg={"sprite_pack": "pixel_slime"})
    pet = PetWindow(M(), rec)
    pet.show(); app.processEvents()
    grab = pet.grab().toImage()
    opaque = sum(1 for y in range(0, grab.height(), 4) for x in range(0, grab.width(), 4)
                 if grab.pixelColor(x, y).alpha() > 10)
    assert opaque > 30
    pet.close(); pet.deleteLater()


# ------------------------------------------------------------------- bounds/new
def test_new_accessories_and_focus_prop_bounds(app):
    from vpet.progression import BONUS_ACCESSORIES
    from vpet.renderer import render_pixmap
    for bid in ("corgi", "horse", "deer", "panda", "parrot", "penguin", "hamster"):
        breed = BREED_BY_ID[bid]
        for acc in BONUS_ACCESSORIES:
            for st in ("idle", "sleep"):
                pm = render_pixmap(breed, {"accessory": acc, "acc_color": "#f2c14e"},
                                   state=st, t=1.2, w=140, h=110)
                assert _border_ok(pm) > 10, (bid, acc, st)
        for prop in ("mug", "book"):
            pm = render_pixmap(breed, {"_focus_prop": prop}, state="focus_buddy",
                               t=1.2, w=140, h=110)
            assert _border_ok(pm) > 10, (bid, prop)


def test_trick_states_render_unclipped(app):
    from vpet.renderer import render_pixmap
    for st in ("trick_roll", "trick_backflip", "zoomies", "gift_bring"):
        for t in (0.0, 0.45, 0.9, 1.7):
            pm = render_pixmap(BREED_BY_ID["corgi"], {}, state=st, t=t, w=140, h=110)
            assert _border_ok(pm) > 10, (st, t)


def test_journal_dialog_builds(app):
    from vpet import storage
    from vpet.pet_window import PetWindow
    class M:
        settings = {"sound": False, "global_speed": 1.0, "perch": False}
        def others_of(self, p): return []
        def save_all(self): pass
        def play_sound(self, *a): pass
        def mark_dirty(self): pass
        def focus_active(self): return False
    pet = PetWindow(M(), storage.new_pet_record("corgi", "JournalPet", "calm"))
    snap = pet.journal_snapshot()
    assert snap["bond"]["milestones"]                      # adopted milestone present
    from vpet.progression import build_journal_dialog
    from PyQt6.QtWidgets import QListWidget
    dlg = build_journal_dialog(snap)
    assert dlg.findChildren(QListWidget)
    dlg.close(); dlg.deleteLater()
    pet.close(); pet.deleteLater()
