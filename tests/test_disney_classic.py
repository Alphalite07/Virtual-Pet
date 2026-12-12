"""Pass A tests: classic hand-drawn cel engine (ink.py + classic_anim.py).

Covers tapered ink ribbons, on-twos cel timing, unified-silhouette
rendering across flagship archetypes/states (opaque, unclipped, feet
planted), walk-cycle frame variation (pose-to-pose), and the legacy
fallback when the classic engine is disabled.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _border_clean(pm):
    img = pm.toImage()
    w, h = img.width(), img.height()
    for x in range(w):
        assert img.pixelColor(x, 0).alpha() <= 10
        assert img.pixelColor(x, h - 1).alpha() <= 10
    for y in range(h):
        assert img.pixelColor(0, y).alpha() <= 10
        assert img.pixelColor(w - 1, y).alpha() <= 10


def _opaque(pm, step=4):
    img = pm.toImage()
    return sum(1 for y in range(0, img.height(), step)
               for x in range(0, img.width(), step)
               if img.pixelColor(x, y).alpha() > 200)


FLAGSHIP = ("white_tiger", "bengal_tiger", "lion", "black_panther", "snow_leopard",
            "alligator", "crocodile", "mini_trex", "corgi", "husky", "arctic_wolf",
            "persian", "calico", "fox", "baby_dragon", "ice_dragon", "kitsune")
STATES = ("idle", "walk", "run", "sleep", "eat", "play", "petted", "sit",
          "stalk", "mini_roar", "jaw_chomp", "bask", "hover", "breath_puff",
          "jump", "yawn_stretch", "stretch", "laser_crouch", "focus_buddy",
          "picked", "groom", "scratch")


def test_flagship_archetypes_render_classic_clean(app):
    from vpet.renderer import render_pixmap
    for bid in FLAGSHIP:
        for st in STATES:
            pm = render_pixmap(BREED_BY_ID[bid], {"_state_t": 0.35},
                               state=st, t=0.9, w=140, h=110)
            assert _opaque(pm) > 8, (bid, st)
            _border_clean(pm)


def test_feet_reach_ground_in_idle(app):
    from vpet.renderer import render_pixmap
    for bid in ("corgi", "white_tiger", "calico", "baby_dragon"):
        pm = render_pixmap(BREED_BY_ID[bid], {}, state="idle", t=0.6, w=280, h=220)
        img = pm.toImage()
        rows = [y for y in range(img.height())
                if any(img.pixelColor(x, y).alpha() > 200 for x in range(0, img.width(), 3))]
        assert max(rows) >= 184, (bid, max(rows))   # paws plant near GROUND_Y=188


def test_walk_cycle_frames_differ_pose_to_pose(app):
    from vpet.renderer import render_pixmap
    breed = BREED_BY_ID["white_tiger"]
    frames = []
    for i in range(4):
        pm = render_pixmap(breed, {}, state="stalk", t=i * 0.09, w=200, h=157)
        frames.append(pm.toImage())
    def diff(a, b):
        n = 0
        for y in range(0, a.height(), 3):
            for x in range(0, a.width(), 3):
                if a.pixelColor(x, y).rgba() != b.pixelColor(x, y).rgba():
                    n += 1
        return n
    assert diff(frames[0], frames[2]) > 30          # quarter-cycle apart: pose changed
    assert diff(frames[0], frames[1]) > 0           # cel holds would be 0 within a hold


def test_cel_timing_on_twos_and_toggle(app):
    from vpet import classic_anim
    # default: on twos — nearby times collapse onto the same 1/12s step
    assert classic_anim.cel_quantize(0.10, {}) == classic_anim.cel_quantize(0.12, {})
    assert classic_anim.cel_quantize(0.10, {}) != classic_anim.cel_quantize(0.20, {})
    # smooth mode passes time through untouched
    assert classic_anim.cel_quantize(0.123, {"cel_timing": False}) == 0.123
    # global default toggle (Settings) drives empty-cfg behaviour
    old = classic_anim.CLASSIC_CEL_DEFAULT
    try:
        classic_anim.CLASSIC_CEL_DEFAULT = False
        assert classic_anim.cel_quantize(0.123, {}) == 0.123
    finally:
        classic_anim.CLASSIC_CEL_DEFAULT = old


def test_classic_can_be_disabled_for_legacy(app):
    from vpet.renderer import render_pixmap
    breed = BREED_BY_ID["corgi"]
    classic = render_pixmap(breed, {}, state="idle", t=0.7, w=200, h=157)
    legacy = render_pixmap(breed, {"classic": False}, state="idle", t=0.7, w=200, h=157)
    assert _opaque(classic) > 10 and _opaque(legacy) > 10
    assert classic.toImage().pixelColor(100, 80).rgba() != \
        legacy.toImage().pixelColor(100, 80).rgba() or \
        _opaque(classic) != _opaque(legacy)


def test_ink_ribbon_and_tapered_stroke(app):
    from PyQt6.QtGui import QPixmap, QPainter, QColor
    from vpet import ink
    # Catmull-Rom passes through its control points
    pts = ink.catmull([(0, 0), (10, 5), (20, 0)], closed=False, samples=4)
    assert any(abs(x - 10) < 0.01 and abs(y - 5) < 0.01 for x, y in pts)
    # ribbon narrows where widths are driven to zero at the ends
    path = ink.ribbon_path([(0, 0), (10, 0), (20, 0)], [0.0, 5.0, 0.0])
    bb = path.boundingRect()
    assert bb.width() > 15 and bb.height() > 5
    # tapered stroke actually lays warm charcoal ink on the canvas
    pm = QPixmap(120, 60); pm.fill(QColor(255, 255, 255))
    p = QPainter(pm)
    ink.tapered_stroke(p, [(5, 30), (60, 10), (115, 30)], 7.0, 3.0, samples=5)
    ink.contour_stroke(p, [(20, 45), (60, 38), (100, 45), (60, 52)], w_base=3.0)
    p.end()
    img = pm.toImage()
    dark = sum(1 for y in range(img.height()) for x in range(img.width())
               if img.pixelColor(x, y).red() < 80 and img.pixelColor(x, y).green() < 65)
    assert dark > 60


def test_settings_default_cel_timing_on():
    from vpet import storage
    d = storage.load.__wrapped__ if hasattr(storage.load, "__wrapped__") else None
    # default settings carry the cel-timing toggle, defaulting ON
    assert storage._DEFAULT_SETTINGS["cel_timing"] is True
    norm = storage._normalize_settings({})
    assert norm["cel_timing"] is True
    norm2 = storage._normalize_settings({"cel_timing": False})
    assert norm2["cel_timing"] is False
