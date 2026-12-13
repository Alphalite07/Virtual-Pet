"""HD Cel defaults: saved-pet migration, spawn auto-attach, Adopt/Creator/
chat/palette wiring, and procedural opt-out."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def mgr(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    m = PetManager(app)
    yield m
    m.quit_all()
    app.processEvents()


def test_saved_pet_migration_upgrades_mochi(app, tmp_path):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    old = {"schema_version": 2, "settings": {}, "pets": [
        {"id": "1", "breed_id": "corgi", "name": "Mochi", "personality": "playful",
         "cfg": {"sprite_pack": ""}, "stats": {}, "pos": {}, "bond": {}, "updated_at": 1},
        {"id": "2", "breed_id": "corgi", "name": "Biscuit", "personality": "calm",
         "cfg": {"sprite_pack": "chibi_corgi"}, "stats": {}, "pos": {}, "bond": {}, "updated_at": 1},
        {"id": "3", "breed_id": "white_tiger", "name": "Rajah", "personality": "calm",
         "cfg": {"sprite_pack": "none"}, "stats": {}, "pos": {}, "bond": {}, "updated_at": 1},
        {"id": "4", "breed_id": "elephant", "name": "Dumbo", "personality": "calm",
         "cfg": {"sprite_pack": ""}, "stats": {}, "pos": {}, "bond": {}, "updated_at": 1},
    ]}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(old, f)
    data = storage.load(path)
    by_name = {p["name"]: p for p in data["pets"]}
    assert by_name["Mochi"]["cfg"]["sprite_pack"] == "corgi"          # "" -> HD default
    assert by_name["Biscuit"]["cfg"]["sprite_pack"] == "corgi"        # legacy chibi remapped
    assert by_name["Rajah"]["cfg"]["sprite_pack"] == "none"           # explicit opt-out kept
    assert by_name["Dumbo"]["cfg"].get("sprite_pack", "") == ""       # no HD pack for breed


def test_spawn_auto_attaches_hd_and_renders_real_pixels(app, mgr):
    from vpet import storage
    win = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful", cfg={}))
    app.processEvents()
    assert win.cfg["sprite_pack"] == "corgi"
    # desktop display size: sprite pets get the big stage (~150px+ tall art)
    assert win.height() >= 160
    grab = win.grab().toImage()
    # compare against the procedural corgi at the same size: HD frame differs
    from vpet.renderer import render_pixmap
    proc = render_pixmap(BREED_BY_ID["corgi"], {"sprite_pack": "none"},
                         state="idle", t=0.6, w=grab.width(), h=grab.height()).toImage()
    diff = 0
    total = 0
    for y in range(0, grab.height(), 3):
        for x in range(0, grab.width(), 3):
            total += 1
            if grab.pixelColor(x, y).rgba() != proc.pixelColor(x, y).rgba():
                diff += 1
    assert diff / max(1, total) > 0.25     # genuinely the HD cel artwork


def test_explicit_none_stays_procedural(app, mgr):
    from vpet import storage
    win = mgr.spawn_pet(storage.new_pet_record("white_tiger", "Rajah", "calm",
                                               cfg={"sprite_pack": "none"}))
    app.processEvents()
    assert win.cfg["sprite_pack"] == "none"
    assert mgr.get_sprite_pack("none") is None


def test_adopt_quick_adopt_attaches_hd(app, mgr):
    win = mgr.quick_adopt("white_tiger")
    app.processEvents()
    assert win is not None
    assert win.cfg["sprite_pack"] == "white_tiger"
    win2 = mgr.quick_adopt("elephant")     # no HD pack for elephant
    app.processEvents()
    assert win2.cfg.get("sprite_pack", "") in ("", None)


def test_chat_summon_opens_hd_creator(app, mgr):
    from vpet.hub import parse_command
    from vpet.creator import PetCreatorDialog
    cmd = parse_command("summon white tiger", mgr.pets, mgr.pets[0] if mgr.pets else None)
    assert cmd["kind"] == "summon" and cmd["arg"] == "white_tiger"
    dlg = PetCreatorDialog(None, None, sprite_packs=mgr.sprite_packs,
                           initial_breed_id=cmd["arg"])
    assert dlg.sprite_combo.currentData() == "white_tiger"
    assert dlg.collect_cfg()["sprite_pack"] == "white_tiger"
    dlg.close(); dlg.deleteLater()


def test_palette_summon_targets_hd_breed(app, mgr, monkeypatch):
    seen = {}
    monkeypatch.setattr(mgr, "open_creator",
                        lambda pet=None, initial_breed_id=None: seen.update(breed=initial_breed_id))
    hits = mgr.palette.matches("summon white tiger")
    assert hits, "palette should offer a White Tiger summon"
    _score, label, _hint, fn = hits[0]
    fn()
    assert seen.get("breed") == "white_tiger"
    from vpet.creator import PetCreatorDialog
    dlg = PetCreatorDialog(None, None, sprite_packs=mgr.sprite_packs,
                           initial_breed_id=seen["breed"])
    assert dlg.sprite_combo.currentData() == "white_tiger"
    dlg.close(); dlg.deleteLater()


def test_creator_procedural_opt_out(app, mgr):
    from vpet.creator import PetCreatorDialog
    dlg = PetCreatorDialog(None, None, sprite_packs=mgr.sprite_packs,
                           initial_breed_id="corgi")
    assert dlg.sprite_combo.currentData() == "corgi"      # HD auto-selected
    idx = dlg.sprite_combo.findData("none")
    assert idx >= 0
    dlg.sprite_combo.setCurrentIndex(idx)
    assert dlg.collect_cfg()["sprite_pack"] == "none"     # explicit procedural choice
    labels = [dlg.sprite_combo.itemText(i) for i in range(dlg.sprite_combo.count())]
    assert any("Procedural" in t for t in labels)
    dlg.close(); dlg.deleteLater()


def test_hub_adopt_shows_hd_strip_and_hd_portraits(app, mgr):
    from vpet import storage
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful", cfg={}))
    hub = mgr.open_hub(pet)
    app.processEvents()
    assert hub._hd_pack_cards
    ids = [c.property("breed_id") for c in hub._hd_pack_cards]
    assert ids[:3] == ["white_tiger", "baby_dragon", "alligator"]
    assert "corgi" in ids and "pixel_slime" not in ids
    # breed card portrait for white tiger is the HD pack frame, not procedural
    pm_idle, _pm_hover = hub._portrait(BREED_BY_ID["white_tiger"], {})
    pack_pm = mgr.sprite_packs["white_tiger"].frame("idle", 0, 1)
    assert pm_idle.width() == pack_pm.width()
    hub.close(); hub.deleteLater()
