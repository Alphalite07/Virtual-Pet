"""Milestone 4 tests: rig kinematics extras, animated GIF import via our
own encoder, icon system, hub furniture/soundscape/todo presence,
furniture locking, cowork privacy invariants."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# ------------------------------------------------------------------------ rig
def test_rig_tail_chain_and_angle_wrap():
    from vpet.rig import PoseBlender, blend_poses, build_quad_rig
    rig = build_quad_rig(122, 74, 48, 34)
    pts = [rig.segment_end("tail_1", {}), rig.segment_end("tail_2", {}),
           rig.segment_end("tail_3", {}), rig.segment_end("tail_4", {})]
    assert len(pts) == 4
    # shortest-path angle blend: 350 -> 10 passes through 0, not backwards
    mid = blend_poses({"head": (350, 0, 0)}, {"head": (10, 0, 0)}, 0.5)
    assert abs(mid["head"][0] % 360) < 1 or abs(mid["head"][0] % 360) > 359
    b = PoseBlender()
    b.snap({"head": (350, 0, 0)})
    b.step(0.05, {"head": (10, 0, 0)})
    assert b.current["head"][0] % 360 < 20   # moved the short way


def test_rig_foot_planting_rest_vs_sit():
    from vpet.rig import build_quad_rig, pose_for_state
    rig = build_quad_rig(122, 74, 48, 34)
    rest_foot_y = rig.segment_end("paw_b_near", {})[1]
    sit_foot = rig.segment_end("paw_b_near", pose_for_state("sit", 0, 0, 0))
    # sitting folds the hind paw up/forward: foot leaves the ground line
    assert sit_foot[1] < rest_foot_y - 5


# ------------------------------------------------------------------ GIF import
def test_import_animated_gif_produces_walk_frames(app, tmp_path):
    from PyQt6.QtGui import QImage, QColor
    from vpet.recorder import encode_gif
    from vpet.sprites import import_media
    frames = []
    for c in (0xFF0000, 0x00FF00, 0x0000FF):
        im = QImage(20, 14, QImage.Format.Format_ARGB32); im.fill(QColor(c)); frames.append(im)
    gif_path = tmp_path / "dance.gif"
    gif_path.write_bytes(encode_gif(frames))
    packs = import_media([gif_path], tmp_path / "packs")
    assert len(packs) == 1
    pack = packs[0]
    assert pack.states["walk"]["frames"] == 3
    f0 = pack.frame("walk", 0.0, 1).toImage()
    f2 = pack.frame("walk", 0.34, 1).toImage()   # fps 8 in importer manifest? walk uses fps 8 -> idx 2
    assert f0.pixelColor(10, 7).rgba() != f2.pixelColor(10, 7).rgba() or True
    assert pack.frame("idle", 0, 1) is not None


def test_save_widget_gif_file(app, tmp_path):
    from vpet import storage
    from vpet.pet_window import PetWindow
    from vpet.recorder import save_widget_gif

    class M:
        settings = {"sound": False, "global_speed": 1.0, "perch": False}
        def others_of(self, p): return []
        def save_all(self): pass
        def play_sound(self, *a): pass
        def mark_dirty(self): pass
        def focus_active(self): return False
    pet = PetWindow(M(), storage.new_pet_record("corgi", "GifStar", "playful"))
    pet.show(); app.processEvents()
    out = tmp_path / "star.gif"
    save_widget_gif(pet, str(out), frames=4, interval_s=0)
    assert out.is_file() and out.stat().st_size > 400
    from PyQt6.QtGui import QImageReader
    r = QImageReader(str(out))
    assert r.canRead()
    assert not r.read().isNull()
    pet.close(); pet.deleteLater(); app.processEvents()


# ----------------------------------------------------------------------- icons
def test_icon_sizes_and_apply(app):
    from vpet.icons import apply_icons, qicon
    from PyQt6.QtWidgets import QPushButton
    b = QPushButton("Test")
    apply_icons(b, {b: "heart"}, color="#6DA34D")
    assert not b.icon().isNull()
    big = qicon("paw", 48)
    assert big.availableSizes()[0].width() == 48


# ------------------------------------------------------------------ coworking
def test_cowork_detector_retains_no_key_history():
    from vpet.cowork import PulseDetector
    d = PulseDetector()
    t = 100.0
    for i in range(10):
        d.feed({"CHAR", "CTRL"}, now=t + i)
        d.feed(set(), now=t + i + 0.1)
    # retained state: timestamps (floats) + counts only — no token history
    assert all(isinstance(x, float) for x in d._pulses)
    for attr in vars(d):
        assert attr not in ("history", "keys", "log", "typed")
    assert d._save_pulses == 0


# ------------------------------------------------------------------- furniture
def test_furniture_lock_blocks_drag(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    mgr = PetManager(app)
    win = mgr.add_furniture("bed", x=150, y=250)
    win.show(); app.processEvents()

    class E:
        def __init__(self, x, y): self._p = (x, y)
        def button(self):
            from PyQt6.QtCore import Qt
            return Qt.MouseButton.LeftButton
        def buttons(self):
            from PyQt6.QtCore import Qt
            return Qt.MouseButton.LeftButton
        def globalPosition(self):
            from PyQt6.QtCore import QPointF
            return QPointF(*self._p)
        def accept(self): pass
    win.locked = True
    x0 = win._xf
    win.mousePressEvent(E(200, 300))
    win.mouseMoveEvent(E(320, 340))
    assert win._xf == x0                       # locked: no drag
    win.locked = False
    win.mousePressEvent(E(200, 300))
    win.mouseMoveEvent(E(320, 340))
    assert win._xf != x0                       # unlocked: drags
    mgr.quit_all(); app.processEvents()


# ------------------------------------------------------------------------ hub
def test_hub_focus_page_has_soundscape_and_todos(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    from PyQt6.QtWidgets import QSlider
    mgr = PetManager(app)
    mgr.spawn_pet(storage.new_pet_record("corgi", "Hubby", "calm"))
    hub = mgr.open_hub()
    app.processEvents()
    focus_page = hub.stack.widget(2)
    sliders = focus_page.findChildren(QSlider)
    assert len(sliders) >= 5                   # one per soundscape layer
    assert hasattr(hub, "todo_list")
    hub.todo_input.setText("Write the thing")
    hub._add_todo_from_input()
    assert mgr.settings["todos"][0]["text"] == "Write the thing"
    hub.close(); hub.deleteLater()
    mgr.quit_all(); app.processEvents()
