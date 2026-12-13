"""Phase 2 tests: render bounds across the full matrix, squash/shadow
behaviour, pixel-grid snapping, theme + creator structure."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREEDS, FAMILIES, ART_STYLES, ACCESSORIES
from vpet.renderer import render_pixmap

STATES = ["idle", "walk", "run", "sleep", "eat", "play", "petted", "picked"]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _alpha(img, x, y):
    return img.pixelColor(x, y).alpha()


def _nonblank_and_unclipped(pm):
    img = pm.toImage()
    w, h = img.width(), img.height()
    count = 0
    for y in range(0, h, 5):
        for x in range(0, w, 5):
            if _alpha(img, x, y) > 10:
                count += 1
    # nothing may touch the extreme border (clipping smoke alarm)
    for x in range(w):
        assert _alpha(img, x, 0) <= 10 and _alpha(img, x, h - 1) <= 10
    for y in range(h):
        assert _alpha(img, 0, y) <= 10 and _alpha(img, w - 1, y) <= 10
    return count


def _bbox_height(pm):
    img = pm.toImage()
    rows = [y for y in range(img.height())
            if any(_alpha(img, x, y) > 10 for x in range(0, img.width(), 3))]
    return (max(rows) - min(rows)) if rows else 0


def test_representative_matrix_bounds(app):
    reps = {}
    for b in BREEDS:
        reps.setdefault(b["family"], b)
    assert len(reps) == len(FAMILIES)
    n = 0
    for breed in reps.values():
        for si, style in enumerate(ART_STYLES):
            for ti, st in enumerate(STATES):
                acc = ACCESSORIES[(si + ti) % len(ACCESSORIES)]
                pm = render_pixmap(breed, {"style": style, "accessory": acc},
                                   state=st, t=1.37 + ti * 0.23, w=140, h=110)
                assert _nonblank_and_unclipped(pm) > 15, (breed["id"], style, st, acc)
                n += 1
    assert n == len(FAMILIES) * 4 * 8


def test_every_breed_key_states_unclipped(app):
    for breed in BREEDS:
        for st in ("idle", "walk", "sleep", "eat", "picked"):
            pm = render_pixmap(breed, {}, state=st, t=0.9, w=140, h=110)
            assert _nonblank_and_unclipped(pm) > 15, (breed["id"], st)


def test_small_pixmap_is_whole_pet_not_crop(app):
    # regression: render_pixmap used to draw the 280px canvas unscaled
    # into small pixmaps, leaving e.g. a 64x52 tray icon completely empty
    pm = render_pixmap(BREEDS[4], {}, state="idle", w=64, h=52)
    assert _nonblank_and_unclipped(pm) > 20


def test_squash_stretch_jump_vs_landing(app):
    from vpet.data import BREED_BY_ID
    corgi = BREED_BY_ID["corgi"]
    idle_h = _bbox_height(render_pixmap(corgi, {}, state="idle", t=0.0))
    land_h = _bbox_height(render_pixmap(corgi, {}, state="jump", t=0.0))        # air=0 -> squash
    air_h = _bbox_height(render_pixmap(corgi, {}, state="jump", t=0.285))       # air~1 -> stretch
    assert air_h > idle_h > land_h


def test_contact_shadow_shrinks_when_airborne(app):
    from vpet.data import BREED_BY_ID
    corgi = BREED_BY_ID["corgi"]

    def shadow_alpha(cfg):
        # sleeping pose: legs tucked, so the ground band holds only shadow
        img = render_pixmap(corgi, cfg, state="sleep", t=0.5).toImage()
        return sum(_alpha(img, x, y) for y in range(190, 206) for x in range(0, 280, 2))
    grounded = shadow_alpha({})
    airborne = shadow_alpha({"_airborne": 1.5})
    assert grounded > 8000
    assert airborne < grounded * 0.7  # smaller AND fainter when airborne


def test_pixel_dest_integer_grid():
    from vpet.pet_window import pixel_dest
    for w, h in [(168, 132), (200, 157), (330, 259), (96, 75)]:
        sw, sh, dw, dh = pixel_dest(w, h)
        assert dw % sw == 0 and dh % sh == 0      # exact integer scale
        assert dw // sw >= 2
        assert abs(dw - w) <= sw and abs(dh - h) <= sh


def test_theme_and_creator_cards(app):
    from vpet import theme
    from vpet.creator import PetCreatorDialog
    light = theme.app_qss(False)
    dark = theme.app_qss(True)
    assert "QGroupBox" in light and "#FAF9F7" in light and "#4F7D45" in light
    assert "#0D0E10" in dark and light != dark
    theme.apply_theme(app, True)
    assert "QGroupBox" in app.styleSheet()
    theme.apply_theme(app, False)
    dlg = PetCreatorDialog()
    groups = dlg.findChildren(type(dlg.preview).__mro__[1])  # QWidget children sanity
    from PyQt6.QtWidgets import QGroupBox
    assert len(dlg.findChildren(QGroupBox)) >= 5
    assert dlg.fluffy_check is not None
    assert dlg.ok_btn.objectName() == "primaryBtn"
    dlg.close(); dlg.deleteLater()
