"""Phase 4 tests: frozen-path resolution, startup command, icon/spec,
and a cross-feature integration scenario (perch + focus + trick +
laser + drag + pause + theme + journal + save/reload)."""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --------------------------------------------------------------- frozen paths
def test_resource_root_frozen_and_dev(tmp_path, monkeypatch):
    from vpet.sprites import resource_root, default_pack_dirs
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert resource_root() == tmp_path
    assert tmp_path / "asset" / "packs" in default_pack_dirs()
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    root = resource_root()
    assert (root / "main.py").is_file()          # dev: repo root


def test_startup_command_frozen_and_source(monkeypatch):
    from vpet.app import PetManager
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\VPet.exe")
    assert PetManager._startup_command() == r'"C:\Apps\VPet.exe"'
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Python314\python.exe")
    cmd = PetManager._startup_command()
    assert "main.py" in cmd
    assert cmd.startswith('"C:\\Python314\\python')   # pythonw preferred when present


# --------------------------------------------------------------- build assets
def test_icon_is_valid_multisize_ico(tmp_path):
    data = open(os.path.join(ROOT, "asset", "vpet.ico"), "rb").read()
    reserved, typ, count = struct.unpack("<HHH", data[:6])
    assert (reserved, typ) == (0, 1) and count == 7
    sizes = []
    for i in range(count):
        w, h, _c, _r, _planes, bpp, nbytes, off = struct.unpack(
            "<BBBBHHII", data[6 + i * 16: 6 + (i + 1) * 16])
        assert bpp == 32
        assert data[off:off + 4] == b"\x89PNG"          # PNG-compressed entry
        sizes.append(w or 256)
    assert sizes == [16, 24, 32, 48, 64, 128, 256]


def test_build_script_generates_icon(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "build_exe", os.path.join(ROOT, "scripts", "build_exe.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = mod.make_icon(tmp_path / "vpet.ico")
    assert out.is_file() and out.stat().st_size > 5000


def test_spec_bundles_packs_and_is_windowed():
    text = open(os.path.join(ROOT, "vpet.spec")).read()
    assert "asset" in text and "packs" in text
    assert "console=False" in text
    assert "VPet" in text


def test_showcase_image_exists():
    path = os.path.join(ROOT, "docs", "showcase.png")
    assert os.path.isfile(path)
    with open(path, "rb") as f:
        assert f.read(8) == b"\x89PNG\r\n\x1a\n"
    assert os.path.getsize(path) > 20000


# --------------------------------------------------------------- integration
class _StubLedgeMgrBase:
    pass


def test_cross_feature_integration(app, tmp_path, monkeypatch):
    from PyQt6.QtTest import QTest
    from PyQt6.QtCore import QPoint
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    from vpet.ledges import Ledge

    mgr = PetManager(app)
    rec = storage.new_pet_record("corgi", "Integrator", "playful")
    rec["bond"] = {"xp": 700, "milestones": [], "keepsakes": [], "friends": [], "counters": {}}
    pet = mgr.spawn_pet(rec)
    app.processEvents()
    assert pet.bond.level == 5 and pet.bond.trick_unlocked("roll_over")

    # mount a (fake) ledge through the real perch path
    ledge = Ledge(hwnd=4242, x=50, y=340, w=900, h=500, z=0)
    mgr.ledges = [ledge]
    pet._xf, pet._yf = 300, pet.ground_y()
    pet.brain.set_state("perch_walk")
    pet._on_enter_state("perch_walk")
    assert pet._perch_hwnd == 4242
    for _ in range(400):
        pet._tick()
        if pet._perched:
            break
    assert pet._perched, "pet should climb and perch"

    # focus starts: pet stays perched as a calm buddy (status + state)
    mgr.start_focus(25)
    for _ in range(3):
        pet._tick()
    assert mgr.focus_active()
    assert pet._perched and pet._perch_hwnd == 4242
    assert pet.brain.state == "focus_buddy"

    # trick while perched: rolls off gracefully to the floor
    assert pet.perform_trick("roll_over") is True
    pet._tick()
    assert pet._perch_hwnd is None

    # theme toggling applies app-wide QSS
    mgr._toggle_theme(True)
    assert "#111315" in app.styleSheet()
    mgr._toggle_theme(False)
    assert "#F9FAF9" in app.styleSheet()

    # pause roaming stops the pet timer; resume restarts it
    mgr._toggle_pause(True)
    assert not pet._timer.isActive()
    mgr._toggle_pause(False)
    assert pet._timer.isActive()

    # laser on/off with clean pet state recovery
    assert mgr.toggle_laser(True) is True
    pet._tick()
    assert pet.brain.state in ("laser_chase", "laser_crouch", "jump")
    mgr.toggle_laser(False)
    assert not mgr.laser_active()
    assert pet.brain.state == "look_cursor"

    # drag still works and never takes keyboard focus
    assert pet.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    x0 = pet._xf
    QTest.mousePress(pet, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     pet.rect().center())
    QTest.mouseMove(pet, QPoint(pet.rect().center().x() + 50, pet.rect().center().y()))
    QTest.mouseRelease(pet, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                       QPoint(pet.rect().center().x() + 50, pet.rect().center().y()))
    app.processEvents()
    assert pet._xf != x0
    assert pet.focusPolicy() == Qt.FocusPolicy.NoFocus

    # creator + journal construct with this pet (sprite packs + bonus accessories)
    from vpet.creator import PetCreatorDialog
    dlg = PetCreatorDialog(None, pet.to_record(), sprite_packs=mgr.sprite_packs)
    assert dlg.sprite_combo.findData("pixel_slime") >= 0
    assert dlg.acc_combo.findData("crown") >= 0        # Lv5 unlock visible in creator
    dlg.close(); dlg.deleteLater()
    snap = pet.journal_snapshot()
    assert snap["bond"]["xp"] >= 700

    # save + reload preserves bond/milestones
    mgr.save_all()
    reloaded = storage.load(path)
    assert reloaded["schema_version"] == 2
    assert reloaded["pets"][0]["bond"]["xp"] >= 700
    assert any("Adopted" in m["text"] for m in reloaded["pets"][0]["bond"]["milestones"])

    mgr.stop_focus()
    mgr.quit_all()
    app.processEvents()
