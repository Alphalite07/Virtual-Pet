"""Pass 2 tests: springs, jump phases, particles, micro-states,
adaptive throttle, all 4 sprite packs, render bounds."""
import os, random, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID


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


# ------------------------------------------------------------------- springs
def test_spring_convergence_and_overshoot():
    from vpet.motion import Spring1D
    s = Spring1D(stiffness=120, damping_ratio=0.25)   # underdamped: overshoots
    crossed = False
    for _ in range(600):
        s.step(1 / 60, target=10.0)
        if s.x > 10.0:
            crossed = True
    assert crossed
    assert abs(s.x - 10.0) < 0.05
    crit = Spring1D(stiffness=120, damping_ratio=1.0)
    for _ in range(600):
        crit.step(1 / 60, target=-5.0)
    assert abs(crit.x + 5) < 0.05


def test_spring_stability_large_dt_and_2d():
    from vpet.motion import Spring1D, Spring2D, clamp_dt
    s = Spring1D(stiffness=400, damping_ratio=0.3)
    for _ in range(120):
        s.step(0.5, target=3.0)               # huge dt must not explode (substepped)
    assert abs(s.x - 3.0) < 0.2
    s2 = Spring2D(stiffness=100, damping_ratio=0.8)
    x, y = s2.step(1 / 60, 4.0, -2.0)
    assert x != 4.0 or y != -2.0
    for _ in range(300):
        x, y = s2.step(1 / 60, 4.0, -2.0)
    assert abs(x - 4) < 0.05 and abs(y + 2) < 0.05
    assert clamp_dt(10) == 0.05 and clamp_dt(-1) == 0.0 and clamp_dt(float("nan")) == 0.0


def test_drag_tilt_and_jump_phases():
    from vpet.motion import jump_pose, tilt_from_velocity
    assert tilt_from_velocity(0) == 0
    assert tilt_from_velocity(1000) == 18.0          # clamped
    assert tilt_from_velocity(-1000) == -18.0
    assert tilt_from_velocity(200) > tilt_from_velocity(50) > 0
    h0, sy0 = jump_pose(0.0)
    h_anti, sy_anti = jump_pose(0.09)                # anticipation crouch
    h_mid, sy_mid = jump_pose(0.32)                  # stretch/apex
    h_land, sy_land = jump_pose(0.66)                # landing squash
    assert h0 == 0.0 and sy_anti < 1.0               # crouches first
    assert h_mid > 20 and sy_mid > 1.0               # stretches up
    assert sy_land < 1.0                             # squashes on landing
    h_settled, sy_settled = jump_pose(2.0)
    assert h_settled == 0.0 and abs(sy_settled - 1.0) < 0.02


# ------------------------------------------------------------------ particles
def test_particle_cap_expiry_and_motion():
    from vpet.particles import ParticleSystem
    ps = ParticleSystem(random.Random(1))
    for _ in range(500):
        ps.spawn("sparkle", 0.5, 0.5, life=5.0)
    assert len(ps.particles) == 120                  # hard cap, no unbounded growth
    ps2 = ParticleSystem(random.Random(2))
    ps2.hearts(3); ps2.dust(2); ps2.confetti(4); ps2.pop("!"); ps2.zzz()
    assert len(ps2.particles) == 11
    y0 = ps2.particles[0].y
    ps2.update(0.3)
    assert ps2.particles[0].y < y0                    # hearts float up
    for _ in range(30):
        ps2.update(0.2)
    assert len(ps2.particles) == 0                    # all expired


# --------------------------------------------------------------- micro-states
def test_new_micro_states_render_unclipped(app):
    from vpet.renderer import render_pixmap
    for bid in ("corgi", "persian", "budgie", "fox", "rabbit"):
        breed = BREED_BY_ID[bid]
        for st in ("yawn_stretch", "sneeze", "scratch", "chase_tail", "ruffle", "zoomies", "focus_buddy"):
            for t in (0.2, 0.9):
                pm = render_pixmap(breed, {"_state_t": t}, state=st, t=t, w=140, h=110)
                assert _border_ok(pm) > 10, (bid, st, t)


def test_adaptive_throttle_idle_vs_active(app):
    from vpet import storage
    from vpet.pet_window import PetWindow

    class M:
        settings = {"sound": False, "global_speed": 1.0, "perch": False}
        def others_of(self, p): return []
        def save_all(self): pass
        def play_sound(self, *a): pass
        def mark_dirty(self): pass
        def focus_active(self): return False
    pet = PetWindow(M(), storage.new_pet_record("corgi", "Throttly", "calm"))
    pet.show(); app.processEvents()
    pet.brain.state = "sleep"; pet.brain.state_left = 999
    for _ in range(5):
        pet._tick()
    assert pet._timer.interval() >= 40                # relaxed ~24 FPS when asleep/idle
    pet.brain.set_state("run")
    for _ in range(5):
        pet._tick()
    assert pet._timer.interval() <= 17                # 60 FPS class while active
    pet.close(); pet.deleteLater(); app.processEvents()


# ---------------------------------------------------------------- sprite packs
def test_all_four_sprite_packs_render(app):
    from vpet.sprites import discover_default_packs, draw_sprite_frame
    from PyQt6.QtGui import QPixmap, QPainter
    packs = discover_default_packs()
    assert set(packs) >= {"pixel_slime", "chibi_corgi", "chibi_calico", "chibi_fox"}
    for pid, pack in packs.items():
        for st in ("idle", "walk", "sleep", "happy", "eat", "picked", "focus_buddy"):
            fr = pack.frame(st, 0.4, 1)
            assert fr is not None and not fr.isNull(), (pid, st)
            assert fr.width() == pack.frame_w and fr.height() == pack.frame_h
        # walk animates frames; flip mirrors
        f1 = pack.frame("walk", 0.0, 1).toImage()
        f2 = pack.frame("walk", 0.2, 1).toImage()
        diffs = sum(1 for yy in range(0, f1.height(), 2) for xx in range(0, f1.width(), 2)
                    if f1.pixelColor(xx, yy).rgba() != f2.pixelColor(xx, yy).rgba())
        assert diffs > 15 or pid == "pixel_slime", pid
        # draw into a pixmap without clipping at borders beyond canvas
        pm = QPixmap(200, 160); pm.fill(pack_frame_bg())
        pp = QPainter(pm)
        assert draw_sprite_frame(pp, pack, "idle", 0.0, 1, 200, 160) is True
        pp.end()


def pack_frame_bg():
    from PyQt6.QtGui import QColor
    return QColor(0, 0, 0, 0)


# ---------------------------------------------------------------- integration
def test_particle_system_pet_integration(app):
    from vpet import storage
    from vpet.pet_window import PetWindow

    class M:
        settings = {"sound": False, "global_speed": 1.0, "perch": False}
        def others_of(self, p): return []
        def save_all(self): pass
        def play_sound(self, *a): pass
        def mark_dirty(self): pass
        def focus_active(self): return False
    pet = PetWindow(M(), storage.new_pet_record("corgi", "Dusty", "playful"))
    pet.show(); app.processEvents()
    pet.hearts(4); pet.sparkles(3); pet.particles.confetti(10); pet.particles.pop("!")
    assert len(pet.particles.particles) >= 18
    pet.brain.set_state("sneeze")
    pet._tick(); app.processEvents()
    # sneeze puff fires once the wind-up crosses ~0.45s of state time
    pet._state_since = time.monotonic() - 1.0
    pet._tick(); app.processEvents()
    assert pet._sneeze_puffed
    for _ in range(80):
        pet._tick(); app.processEvents()
    pet.close(); pet.deleteLater(); app.processEvents()
