"""Stage 2 tests: Adopt gallery filtering/search, Studio Customizer
(eye styles, clipped patterns, presets, species preview buttons),
signature actions via HUD/chat/palette, persistence round-trip."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID, BREEDS


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_filter_keys_and_fuzzy_search():
    from vpet.hub import GALLERY_FILTERS, breed_matches, filter_key_for_breed
    assert GALLERY_FILTERS == ["All", "Big Cats", "Mythical & Reptiles", "Cozy & Wild"]
    assert filter_key_for_breed(BREED_BY_ID["white_tiger"]) == "Big Cats"
    assert filter_key_for_breed(BREED_BY_ID["alligator"]) == "Mythical & Reptiles"
    assert filter_key_for_breed(BREED_BY_ID["baby_dragon"]) == "Mythical & Reptiles"
    assert filter_key_for_breed(BREED_BY_ID["corgi"]) == "Cozy & Wild"
    assert filter_key_for_breed(BREED_BY_ID["persian"]) == "Cozy & Wild"
    # fuzzy searches from the spec
    assert breed_matches(BREED_BY_ID["white_tiger"], "white tiger")
    assert breed_matches(BREED_BY_ID["alligator"], "gator")
    assert breed_matches(BREED_BY_ID["baby_dragon"], "dragon")
    assert breed_matches(BREED_BY_ID["mini_shark"], "shark")
    assert breed_matches(BREED_BY_ID["kitsune"], "kitsune")
    assert not breed_matches(BREED_BY_ID["corgi"], "white tiger")


def test_gallery_is_hd_only_and_filters(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    from vpet.hub import FEATURED_PACK_ORDER, _GalleryCard
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful"))
    hub = mgr.open_hub(pet)
    app.processEvents()
    # All: exactly the 14 bundled HD Cel pets, no procedural breed cards
    ids = [c.property("breed_id") for c in hub._hd_pack_cards]
    assert len(ids) == 14 and set(ids) == set(FEATURED_PACK_ORDER)
    assert "pixel_slime" not in ids
    # filter narrows to big cats only (pack ids)
    hub._set_filter("Big Cats"); hub._refresh_catalog(); app.processEvents()
    ids = [c.property("breed_id") for c in hub._hd_pack_cards]
    assert set(ids) == {"bengal_tiger", "white_tiger", "snow_leopard",
                        "black_panther", "lion_cub"}
    # fuzzy search narrows further
    hub.pet_search.setText("gator")
    hub._set_filter("All"); hub._refresh_catalog(); app.processEvents()
    ids = [c.property("breed_id") for c in hub._hd_pack_cards]
    assert ids == ["alligator"]
    # no developer jargon on the cards (name + one Adopt/Active pill only)
    from PyQt6.QtWidgets import QLabel
    for card in hub._hd_pack_cards:
        text = " ".join(l.text() for l in card.findChildren(QLabel))
        assert "frames" not in text and "fps" not in text and "breed_id" not in text
    hub.close(); hub.deleteLater()
    mgr.quit_all(); app.processEvents()


def test_creator_eye_pattern_presets_and_preview_buttons(app):
    from vpet.creator import PetCreatorDialog
    dlg = PetCreatorDialog(None, None, initial_breed_id="white_tiger")
    # species-aware preview buttons: big cat gets Prowl + Roar
    assert "mini_roar" in dlg._preview_buttons and "stalk" in dlg._preview_buttons
    assert dlg.breed_combo.currentData() == "white_tiger"
    # eye style picker round-trip
    idx = dlg.eye_style_combo.findData("feline_slit")
    dlg.eye_style_combo.setCurrentIndex(idx)
    assert dlg.collect_cfg()["eyes"] == "feline_slit"
    # clipped pattern picker
    pidx = dlg.pattern_combo.findData("stripes_curved")
    dlg.pattern_combo.setCurrentIndex(pidx)
    assert dlg.collect_cfg()["pattern"] == "stripes_curved"
    # one-click preset
    dlg._apply_preset("Obsidian Panther")
    cfg = dlg.collect_cfg()
    assert cfg["fur"].lower() == "#2a2e38" and cfg["pattern"] == "sheen"
    dlg.close(); dlg.deleteLater()

    dlg2 = PetCreatorDialog(None, None, initial_breed_id="alligator")
    assert "jaw_chomp" in dlg2._preview_buttons and "bask" in dlg2._preview_buttons
    dlg2.close(); dlg2.deleteLater()

    dlg3 = PetCreatorDialog(None, None, initial_breed_id="baby_dragon")
    assert "hover" in dlg3._preview_buttons and "breath_puff" in dlg3._preview_buttons
    dlg3.close(); dlg3.deleteLater()


def test_customization_persistence_roundtrip(tmp_path):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    rec = storage.new_pet_record("white_tiger", "Frost", "calm",
                                 cfg={"eyes": "feline_slit", "pattern": "stripes_curved",
                                      "fur": "#F2EFE6", "belly": "#FFFFFF", "eye": "#7FC4E8"})
    storage.save({"schema_version": storage.SCHEMA_VERSION, "pets": [rec], "settings": {}}, path)
    loaded = storage.load(path)
    cfg = loaded["pets"][0]["cfg"]
    assert cfg["eyes"] == "feline_slit" and cfg["pattern"] == "stripes_curved"
    assert cfg["fur"] == "#F2EFE6"


def test_signature_actions_via_hud_chat_palette(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    from vpet.hub import parse_command
    mgr = PetManager(app)
    tiger = mgr.spawn_pet(storage.new_pet_record("white_tiger", "Rajah", "playful"))
    gator = mgr.spawn_pet(storage.new_pet_record("alligator", "Chompy", "lazy"))
    app.processEvents()

    # HUD signature button exists and triggers the roar
    tiger._show_hud(); app.processEvents()
    assert tiger._hud._signature_btn is not None
    assert tiger._hud._signature_btn.toolTip() in ("Prowl", "Roar")
    assert not tiger._hud._signature_btn.icon().isNull()
    tiger._hud_action("signature")
    assert tiger.brain.state == "stalk"          # first signature action for big cats

    # chat commands
    assert parse_command("roar", [tiger], tiger)["arg"] == "mini_roar"
    assert parse_command("prowl", [tiger], tiger)["arg"] == "stalk"
    assert parse_command("chomp", [gator], gator)["arg"] == "jaw_chomp"
    assert parse_command("breath fire", [tiger], tiger)["kind"] == "species_action"
    assert parse_command("summon white tiger", [tiger], tiger)["arg"] == "white_tiger"
    assert parse_command("summon alligator", [tiger], tiger)["arg"] == "alligator"
    assert "dragon" in parse_command("summon dragon", [tiger], tiger)["arg"]

    # palette exposes signature commands and executes them
    pal = mgr.palette
    hits = pal.matches("roar")
    assert hits and "roar" in hits[0][1].lower()
    gator.perform_species_action("jaw_chomp")
    assert gator.brain.state == "jaw_chomp"

    mgr.quit_all(); app.processEvents()


def test_creator_preview_states_render_clean(app):
    from vpet.creator import PREVIEW_STATES
    from vpet.data import signature_actions
    from vpet.renderer import render_pixmap
    for bid in ("white_tiger", "alligator", "baby_dragon", "mini_shark", "corgi"):
        breed = BREED_BY_ID[bid]
        states = list(PREVIEW_STATES) + [s for s, _l, _i in signature_actions(breed)]
        for st in states:
            pm = render_pixmap(breed, {}, state=st, t=0.8, w=140, h=110)
            img = pm.toImage()
            opaque = sum(1 for y in range(0, img.height(), 6) for x in range(0, img.width(), 6)
                         if img.pixelColor(x, y).alpha() > 200)
            assert opaque > 5, (bid, st)
