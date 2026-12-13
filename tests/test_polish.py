"""Regression tests for the 5-item polish pass (slicing, HUD chat, ball+laser)."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

FEATURED = ["white_tiger", "baby_dragon", "alligator", "black_panther",
            "snow_leopard", "corgi", "calico_cat", "axolotl", "bengal_tiger",
            "lion_cub", "red_fox", "kitsune_fox", "baby_trex", "golden_retriever"]


def _pump(app, n=5, delay=0.03):
    for _ in range(n):
        app.processEvents()
        time.sleep(delay)


@pytest.fixture(scope="module")
def app():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _manager(app, tmp_path, monkeypatch):
    from vpet import storage, crashlog
    crashlog.install(str(tmp_path / "crash.log"))
    monkeypatch.setattr(storage, "data_path", lambda: str(tmp_path / "pets.json"))
    from vpet.app import PetManager
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful", cfg={}))
    _pump(app)
    return mgr, pet


def test_all_14_packs_have_no_edge_fragments(app):
    """No detached claw/ear fragment bleeds in from a cell's top or bottom edge."""
    from PyQt6.QtGui import QImage
    from vpet.cel_importer import _buffer, _label_components
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "asset", "packs")
    checked = 0
    for pid in FEATURED:
        path = os.path.join(root, pid, "sheet.png")
        assert os.path.exists(path), pid
        sheet = QImage(path)
        import json
        meta = json.load(open(os.path.join(root, pid, "pack.json"), encoding="utf-8"))
        fw, fh = meta["frame_w"], meta["frame_h"]
        rows = 1 + max(s["row"] for s in meta["states"].values())
        for r in range(rows):
            for c in range(4):
                cell = sheet.copy(c * fw, r * fh, fw, fh)
                buf, w, h = _buffer(cell)
                _labels, comps = _label_components(buf, w, h)
                if not comps:
                    continue
                main = max(comps, key=lambda cc: cc[1])
                mb = main[2]
                for _lab, area, b in comps:
                    if area >= 0.10 * main[1] or area < 12:
                        continue  # body, merged accessory or 1px AA speck
                    near_edge = b[1] <= h * 0.06 or b[3] >= h * 0.94
                    if not near_edge:
                        continue
                    # the bleed signature: a chunk of a neighbouring pose
                    # sits in the outer band with a visible gap to the body
                    gap = max(0, max(b[1], mb[1]) - min(b[3], mb[3]))
                    assert gap <= 8, (
                        f"{pid} r{r}c{c}: detached fragment {b} "
                        f"({gap:.0f}px from the body) bleeding in from the edge")
                checked += 1
    assert checked >= 14 * 3 * 4


def test_baby_trex_slicer_is_clean_and_12_poses(app):
    from PyQt6.QtGui import QGuiApplication, QImage
    from vpet import cel_importer as ci
    QGuiApplication.instance() or QGuiApplication([])
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    img = ci.remove_background(QImage(os.path.join(root, "asset", "raw_sheets", "baby_trex.png")))
    grid = ci.slice_islands_43(img)
    assert grid is not None and len(grid) == 3 and all(len(r) == 4 for r in grid)
    # each pose keeps its own pixels only: no cell is wider+shorter than a
    # full 1/3 row slice of the source (the signature of a clipped frame)
    for row in grid:
        for cell in row:
            assert cell.width() > 40 and cell.height() > 40
            assert cell.height() <= img.height() / 3 + 6


def test_touch_pet_shows_quick_chat_and_runs_commands(app, tmp_path, monkeypatch):
    mgr, pet = _manager(app, tmp_path, monkeypatch)
    from vpet.pet_hud import PetHUD
    assert PetHUD is not None
    pet._show_hud(reveal_chat=True)
    hud = pet._hud
    assert hud is not None and hud.chat_open
    assert "Talk to" in hud.chat_input.placeholderText()
    assert pet.facing is not None

    # species signature command answers in the bubble
    hud.chat_input.setText("roar")
    hud._send_chat()
    assert pet.brain.state in ("mini_roar", "roar", "jaw_chomp", "breath_puff", "swim")
    assert pet._bubble is not None and pet._bubble.active

    # "feed" spawns real food and the pet answers in its floating bubble
    hud.chat_input.setText("feed")
    hud._send_chat()
    _pump(app, 4)
    assert any(i.kind == "food" for i in mgr.items)
    assert pet._bubble.active
    assert pet.target_item is not None

    # free-form personality reply
    hud.chat_input.setText("how are you?")
    hud._send_chat()
    _pump(app, 4)
    assert pet._bubble.active

    # Esc hides the pill and the capsule
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import QEvent, Qt
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    hud.keyPressEvent(ev)
    _pump(app, 4)
    assert not hud.chat_open
    pet._hud.hide_now()
    mgr.quit_all()
    _pump(app, 3)


def test_ball_and_laser_confused_then_laser_wins(app, tmp_path, monkeypatch):
    mgr, pet = _manager(app, tmp_path, monkeypatch)
    ball = mgr.spawn_item_for(pet, "toy", "Ball", "ball", thrown=True)
    monkeypatch.setattr(mgr, "laser_position", lambda: (pet.center().x() + 40, pet.center().y()))
    monkeypatch.setattr(mgr, "laser_active", lambda: True)
    assert mgr.active_ball() is ball
    for _ in range(12):
        pet._tick()
        if pet.brain.state == "confused":
            break
    assert pet.brain.state == "confused"
    assert pet._bubble is not None and pet._bubble.active
    # after the beat the laser wins (ball target dropped)
    pet._confused_until = time.monotonic() - 0.01
    pet._tick()
    assert pet.brain.state in ("laser_chase", "laser_crouch")
    assert pet.target_item is None
    ball.consume()
    _pump(app, 3)
    mgr.quit_all()
    _pump(app, 3)


def test_ball_fades_and_despawns(app, tmp_path, monkeypatch):
    mgr, pet = _manager(app, tmp_path, monkeypatch)
    ball = mgr.spawn_item_for(pet, "toy", "Ball", "ball", thrown=True)
    assert ball in mgr.items
    ball._settled_t = time.monotonic() - 4.0
    ball._fade_tick()
    assert ball.fading
    ball._fade_t0 -= 0.3
    ball._fade_tick()
    assert ball.windowOpacity() < 1.0
    ball._fade_t0 = time.monotonic() - 1.0
    ball._fade_tick()
    _pump(app, 4)
    assert ball.consumed
    assert ball not in mgr.items
    assert mgr.active_ball() is None
    mgr.quit_all()
    _pump(app, 3)
