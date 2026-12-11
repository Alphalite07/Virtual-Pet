"""Phase 3A tests: ledge filtering/occlusion/perch-drop, toy physics,
laser attraction + cleanup, synthesized audio validity."""
import io, json, math, os, struct, sys, wave
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID
from vpet.behavior import PetBrain


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# --------------------------------------------------------------------- audio
def test_wav_profiles_valid_and_unclipped():
    from vpet.audio import _PROFILES, synthesize_samples, wav_bytes
    for name in _PROFILES:
        data = wav_bytes(name)
        assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
        with wave.open(io.BytesIO(data)) as wf:
            assert wf.getnchannels() == 1 and wf.getsampwidth() == 2
            frames = wf.getnframes()
            assert frames > 400, name
            raw = wf.readframes(frames)
        samples = struct.unpack(f"<{len(raw)//2}h", raw)
        assert max(abs(s) for s in samples) < 32767, name       # never clips
        assert max(abs(s) for s in samples) > 3000, name        # actually audible
        s2, rate = synthesize_samples(name)
        assert rate == 22050 and len(s2) == frames


def test_sound_player_headless_and_clamps(app, tmp_path):
    from vpet.audio import SoundPlayer, clamp01
    assert clamp01(-3) == 0.0 and clamp01(7) == 1.0 and clamp01("x") == 0.8
    p = SoundPlayer(str(tmp_path / "snd"), volume=5, muted=True)
    assert p.volume == 1.0                                  # clamped
    assert p.play("meow") is False                          # muted
    p.set_muted(False)
    result = p.play_family("cat", "happy")                  # bool, never raises
    assert isinstance(result, bool)
    p.set_volume(-2); assert p.volume == 0.0
    p.play_family("dog", "eat"); p.play_family("owl", "annoyed"); p.play_family("nope", "happy")
    p.close(); p.close()                                    # idempotent cleanup
    assert p.enabled is False


# --------------------------------------------------------------------- ledges
def _cand(**kw):
    base = dict(hwnd=100, pid=999, rect=(100, 100, 900, 600), visible=True,
                cloaked=False, minimized=False, tool=False, cls="Chrome_WidgetWin_1")
    base.update(kw)
    return base


def test_ledge_filtering():
    from vpet.ledges import filter_candidates
    bounds = [(0, 0, 1919, 1079), (-1280, 0, -1, 719)]
    cands = [
        _cand(hwnd=1),                                            # good
        _cand(hwnd=2, cloaked=True),                              # UWP suspended
        _cand(hwnd=3, minimized=True),
        _cand(hwnd=4, visible=False),
        _cand(hwnd=5, tool=True),
        _cand(hwnd=6, pid=4242),                                  # our own pid below
        _cand(hwnd=7, cls="Shell_TrayWnd"),
        _cand(hwnd=8, rect=(0, 0, 120, 90)),                      # tiny popup
        _cand(hwnd=9, rect=(5000, 5000, 900, 600)),               # off every screen
        _cand(hwnd=10, rect=(-1000, 50, 800, 500)),               # on negative monitor
    ]
    ledges = filter_candidates(cands, own_pid=4242, bounds_list=bounds)
    assert [l.hwnd for l in ledges] == [1, 10]
    assert ledges[0].y == 100 and ledges[0].right == 999


def test_ledge_occlusion_and_rapid_move():
    from vpet.ledges import Ledge, is_occluded, rapid_move
    top = Ledge(1, 0, 0, 800, 600, z=0)
    under = Ledge(2, 100, 100, 800, 600, z=1)
    assert is_occluded(under, [top, under], 400, 200) is True    # covered by top window
    assert is_occluded(under, [top, under], 850, 650) is False   # exposed part
    assert is_occluded(top, [top, under], 400, 200) is False     # topmost never occluded
    a = Ledge(1, 0, 0, 800, 600)
    near = Ledge(1, 30, 5, 800, 600)
    far = Ledge(1, 900, 400, 800, 600)
    assert rapid_move(a, near, 0.2) is False                     # slow drag: ride along
    assert rapid_move(a, far, 0.2) is True                       # teleport: drop


# ------------------------------------------------------------------ toy physics
def test_toy_gravity_bounce_and_settle_on_floor():
    from vpet.toys import ToyBody
    b = ToyBody.at(100, 100, 200, 0, "toy")
    bounced = False
    for _ in range(240):
        b.step(1 / 60, floor_y=400, left=0, right=800)
        if b.vy < 0 and b.asleep is False and b.y > 300:
            bounced = True
    assert bounced, "toy should bounce off the floor at least once"
    assert b.asleep and abs(b.y - (400 - b.radius)) < 1.0
    assert b.vx == 0.0


def test_toy_rests_on_ledge_rect_and_walls():
    from vpet.toys import ToyBody
    ledge = (200, 300, 400, 500)  # window rect; top surface at y=300
    b = ToyBody.at(400, 120, 60, 0, "toy")
    for _ in range(300):
        b.step(1 / 60, floor_y=1000, left=0, right=800, solids=[ledge])
    assert b.asleep and abs(b.y - (300 - b.radius)) < 1.0
    # wall bounce reverses vx
    w = ToyBody.at(790, 100, 300, 0, "toy")
    w.step(1 / 60, floor_y=1000, left=0, right=800)
    assert w.vx < 0


def test_toy_rolling_spin_and_pounce_kick():
    from vpet.toys import ToyBody
    b = ToyBody.at(100, 384, 240, 0, "toy")   # on floor 400
    b.asleep = False
    for _ in range(30):
        b.step(1 / 60, floor_y=400, left=0, right=800)
    assert b.angle != 0.0                     # rolling spin accumulated
    v = b.vx
    b.kick(150, -200)
    assert b.vx > v and b.vy < 0 and not b.asleep


def test_toy_thrown_item_settles_and_timer_stops(app):
    from vpet.pet_window import ItemWindow
    item = ItemWindow("toy", "Ball", "⚽", (100, 40), (160, -80))
    item.show(); app.processEvents()
    for _ in range(400):
        app.processEvents()
        item._step()
        if item.body.asleep:
            break
    assert item.body.asleep
    assert not item._timer.isActive()         # settled items cost no CPU
    item.close(); item.deleteLater()


# ----------------------------------------------------------------------- laser
def test_brain_laser_interest_by_personality():
    import random
    from vpet.data import BREED_BY_ID
    eager = PetBrain(BREED_BY_ID["bengal"], "energetic", random.Random(3))
    lazy = PetBrain(BREED_BY_ID["persian"], "lazy", random.Random(3))
    assert eager.wants_laser() is True
    assert lazy.wants_laser() is False
    s = eager.decide({"laser_active": True, "laser_dist": 500})
    assert s == "laser_chase"
    s = eager.decide({"laser_active": True, "laser_dist": 40})
    assert s == "laser_crouch"


class _LaserStubMgr:
    settings = {"sound": False, "global_speed": 1.0, "volume": 0.8, "perch": True}
    def __init__(self): self._laser = None
    def others_of(self, pet): return []
    def save_all(self): pass
    def play_sound(self, *a): pass
    def mark_dirty(self): pass
    def get_ledges(self): return []
    def ledge_by_hwnd(self, hwnd): return None
    def laser_position(self): return self._laser


def test_pet_window_laser_chase_and_gone(app):
    from vpet import storage
    from vpet.pet_window import PetWindow
    mgr = _LaserStubMgr()
    pet = PetWindow(mgr, storage.new_pet_record("bengal", "Ziggy", "energetic"))
    pet.show(); app.processEvents()
    mgr._laser = (pet.center().x() + 300, pet.center().y())
    pet._tick(); app.processEvents()
    assert pet.brain.state == "laser_chase"
    mgr._laser = (pet.center().x() + 30, pet.center().y())
    pet._tick(); app.processEvents()
    assert pet.brain.state == "laser_crouch"
    mgr._laser = None
    pet.on_laser_gone()
    assert pet.brain.state == "look_cursor"
    pet.close(); pet.deleteLater()


def test_laser_pointer_lifecycle(app):
    from vpet.toys import LaserPointer
    lp = LaserPointer()
    lp.start(); app.processEvents()
    assert lp.active and lp.isVisible()
    assert lp.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    lp.stop(); app.processEvents()
    assert not lp.active and not lp._timer.isActive()
    lp.close(); lp.deleteLater()


# --------------------------------------------------------------------- perching
class _PerchMgr(_LaserStubMgr):
    def __init__(self, ledges):
        super().__init__()
        self._ledges = ledges
    def get_ledges(self): return list(self._ledges)
    def ledge_by_hwnd(self, hwnd):
        from vpet.ledges import ledge_by_hwnd
        return ledge_by_hwnd(self._ledges, hwnd)


def test_perched_pet_rides_then_falls_when_window_vanishes(app):
    from vpet import storage
    from vpet.ledges import Ledge
    from vpet.pet_window import PetWindow
    import time as _t
    ledge = Ledge(hwnd=77, x=100, y=300, w=700, h=500, z=0)
    mgr = _PerchMgr([ledge])
    pet = PetWindow(mgr, storage.new_pet_record("orange_tabby", "WindowCat", "curious"))
    pet.show(); app.processEvents()
    # mount the perch manually as _on_enter_state would
    pet._perch_hwnd = 77; pet._perch_rect = ledge; pet._perch_rect_t = _t.monotonic()
    pet._perched = True
    pet._xf, pet._yf = ledge.x + 200, ledge.y - pet.height() + 1
    pet.brain.set_state("perch_walk")
    pet._perch_target_x = pet._xf + 120
    # window drags slowly right: pet rides along, stays on the top edge
    ledge2 = Ledge(hwnd=77, x=140, y=305, w=700, h=500, z=0)
    mgr._ledges = [ledge2]
    pet._perch_update(); pet._tick(); app.processEvents()
    assert pet._perched and pet._perch_hwnd == 77
    assert abs((pet._yf + pet.height() - 1) - ledge2.y) <= 2
    # window vanishes: surprised drop, then gravity grounds the pet
    mgr._ledges = []
    pet._perch_update(); app.processEvents()
    assert pet._perch_hwnd is None and pet._falling
    assert pet.brain.state == "picked"
    floor = pet.ground_y()
    for _ in range(240):
        pet._tick(); app.processEvents()
        if pet._yf >= floor - 1:
            break
    assert pet._yf >= floor - 1               # landed safely on the floor
    pet.close(); pet.deleteLater()


def test_occluded_perch_drops_pet(app):
    from vpet import storage
    from vpet.ledges import Ledge
    from vpet.pet_window import PetWindow
    base = Ledge(hwnd=55, x=100, y=300, w=700, h=500, z=1)
    cover = Ledge(hwnd=56, x=80, y=250, w=760, h=520, z=0)   # higher z, covers perch spot
    mgr = _PerchMgr([cover, base])
    pet = PetWindow(mgr, storage.new_pet_record("corgi", "Occluded", "playful"))
    pet.show(); app.processEvents()
    pet._perch_hwnd = 55; pet._perch_rect = base; pet._perched = True
    pet._xf, pet._yf = 300, base.y - pet.height() + 1
    pet.brain.set_state("perch_walk")
    pet._perch_update(); app.processEvents()
    assert pet._perch_hwnd is None and pet._falling
    pet.close(); pet.deleteLater()
