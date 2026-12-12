"""Stage 1 exotic tests: 20+ new species, clipped markings, bounds,
new audio profiles, eye styles."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID, BREEDS, FAMILIES


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


NEW_BREEDS = ["bengal_tiger", "white_tiger", "snow_leopard", "black_panther", "lion",
              "cheetah", "alligator", "crocodile", "chameleon", "bearded_dragon",
              "mini_trex", "baby_dragon", "ice_dragon", "kitsune", "pink_axolotl",
              "mini_shark", "sea_otter", "koi", "arctic_wolf", "giant_panda",
              "polar_bear", "phoenix"]


def _border_ok(pm):
    img = pm.toImage()
    w, h = img.width(), img.height()
    n = sum(1 for y in range(0, h, 5) for x in range(0, w, 5)
            if img.pixelColor(x, y).alpha() > 10)
    for x in range(w):
        assert img.pixelColor(x, 0).alpha() <= 10 and img.pixelColor(x, h - 1).alpha() <= 10
    for y in range(h):
        assert img.pixelColor(0, y).alpha() <= 10 and img.pixelColor(w - 1, y).alpha() <= 10
    return n


def test_new_species_roster():
    assert len(NEW_BREEDS) >= 20
    for bid in NEW_BREEDS:
        assert bid in BREED_BY_ID, bid
        fam = FAMILIES[BREED_BY_ID[bid]["family"]]
        assert fam["foods"] and fam["toys"] and fam["sound"], bid
    assert len(BREEDS) >= 95
    assert len(FAMILIES) >= 40


def test_new_species_bounds_all_states(app):
    from vpet.renderer import render_pixmap
    states = ["idle", "walk", "sleep", "stalk", "mini_roar", "jaw_chomp", "bask",
              "hover", "breath_puff", "swim", "wall_climb", "picked"]
    for bid in NEW_BREEDS:
        breed = BREED_BY_ID[bid]
        for st in states:
            pm = render_pixmap(breed, {"_state_t": 0.4}, state=st, t=1.1, w=140, h=110)
            assert _border_ok(pm) > 8, (bid, st)


def test_clipped_markings_present(app):
    from vpet.renderer import render_pixmap
    def count_near(pm, rgb, tol=26):
        img = pm.toImage()
        n = 0
        for y in range(img.height()):
            for x in range(img.width()):
                c = img.pixelColor(x, y)
                if c.alpha() > 200 and abs(c.red() - rgb[0]) < tol and \
                        abs(c.green() - rgb[1]) < tol and abs(c.blue() - rgb[2]) < tol:
                    n += 1
        return n
    # white tiger slate stripes exist inside the silhouette
    pm = render_pixmap(BREED_BY_ID["white_tiger"], {}, state="idle", t=1.0)
    assert count_near(pm, (0x5A, 0x64, 0x70)) > 120
    # bengal tiger charcoal stripes
    pm = render_pixmap(BREED_BY_ID["bengal_tiger"], {}, state="idle", t=1.0)
    assert count_near(pm, (0x46, 0x33, 0x22)) > 120
    # alligator teeth are warm-white pixels in the snout-front region
    pm = render_pixmap(BREED_BY_ID["alligator"], {}, state="jaw_chomp", t=0.7)
    img = pm.toImage()
    teeth = sum(1 for y in range(img.height()) for x in range(215, 280)
                if img.pixelColor(x, y).alpha() > 200 and
                img.pixelColor(x, y).red() > 205 and img.pixelColor(x, y).green() > 195 and
                img.pixelColor(x, y).blue() > 165)
    assert teeth > 8
    # baby dragon gold wing membrane pixels exist
    pm = render_pixmap(BREED_BY_ID["baby_dragon"], {}, state="hover", t=0.8)
    assert count_near(pm, (0xF2, 0xC1, 0x4E), tol=40) > 200


def test_new_audio_profiles_valid():
    from vpet.audio import _PROFILES, MOOD_SOUNDS, wav_bytes
    for name in ("chuff", "roar", "rumble", "snap", "bloop"):
        assert name in _PROFILES, name
        data = wav_bytes(name)
        assert data[:4] == b"RIFF" and len(data) > 2000
    assert MOOD_SOUNDS["roar"] == "roar" and MOOD_SOUNDS["snap"] == "snap"


def test_eye_styles_distinct():
    from vpet.audio import FAMILY_SOUNDS
    assert FAMILY_SOUNDS["bigcat"] == "chuff"
    assert FAMILY_SOUNDS["reptile"] == "rumble"
    assert FAMILY_SOUNDS["aquatic"] == "bloop"
    assert BREED_BY_ID["white_tiger"]["eyes"] == "feline_slit"
    assert BREED_BY_ID["alligator"]["eyes"] == "reptile_ridge"
    assert BREED_BY_ID["mini_shark"]["eyes"] == "chibi_sparkle"
