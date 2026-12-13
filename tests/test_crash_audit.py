"""Crash-hunter torture test: one brutal end-to-end GUI session touching
every interactive path (hub tabs, theme, search, filters, adopt, chat,
palette, HUD, furniture, cowork, soundscape, todos, GIF capture, cel
wizard incl. malformed input, journal, creator, pet removal with live
bubble/HUD, hub reopen, quit) — asserting zero unhandled exceptions and
zero Qt critical/fatal messages in the persistent crash log.
"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication


def _pump(app, n=6, delay=0.03):
    for _ in range(n):
        app.processEvents()
        time.sleep(delay)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_crashlog_hooks_and_rotation(app, tmp_path):
    from vpet import crashlog
    log = str(tmp_path / "sub" / "crash.log")
    crashlog.install(log)
    # excepthook path
    try:
        raise RuntimeError("torture-boom")
    except RuntimeError:
        exc_type, exc, tb = sys.exc_info()
    crashlog._sys_excepthook(exc_type, exc, tb)
    text = open(log, encoding="utf-8").read()
    assert "UNHANDLED EXCEPTION" in text and "torture-boom" in text
    # Qt warning path
    from PyQt6.QtCore import qWarning
    qWarning("torture-qt-warning")
    app.processEvents()
    text = open(log, encoding="utf-8").read()
    assert "torture-qt-warning" in text
    # rotation caps the file (~512KB, previous kept as .1)
    for _ in range(600):
        crashlog.log_event("FILL", "y" * 1024)
    assert os.path.getsize(log) <= 600 * 1024
    assert os.path.exists(log + ".1")


def test_full_gui_torture_session(app, tmp_path, monkeypatch):
    from vpet import storage, crashlog
    log_path = str(tmp_path / "crash.log")
    crashlog.install(log_path)
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager

    mgr = PetManager(app)
    _pump(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful", cfg={}))
    pet2 = mgr.spawn_pet(storage.new_pet_record("white_tiger", "Rajah", "playful", cfg={}))
    _pump(app)
    assert pet.cfg.get("sprite_pack") == "corgi"

    # bubble + HUD live
    pet.say("torture bubble", 3.0)
    pet._show_hud()
    _pump(app)

    # Hub: every tab, theme x4, search, every filter pill
    hub = mgr.open_hub(pet)
    _pump(app)
    for idx in range(hub.stack.count()):
        hub._switch_page(idx)
        _pump(app, 4)
    hub._switch_page(1)
    _pump(app)
    for q in ("tiger", "zzz-no-match", ""):
        hub.pet_search.setText(q)
        _pump(app, 4)
    from vpet.hub import GALLERY_FILTERS
    for f in GALLERY_FILTERS:
        hub._set_filter(f)
        _pump(app, 3)
    hub._set_filter("All")
    for i in range(4):
        dark = i % 2 == 0
        mgr._toggle_theme(dark)
        _pump(app, 4)
        assert hub._dark is dark
        assert hub.diorama._dark is dark
        assert ("#0D0E10" in app.styleSheet()) if dark else ("#FAF9F7" in app.styleSheet())
    mgr._toggle_theme(False)
    # Pets gallery is 100% HD Cel (14 bundled packs, no procedural breeds)
    gallery_ids = [c.property("breed_id") for c in hub._hd_pack_cards]
    assert len(gallery_ids) == 14 and "pixel_slime" not in gallery_ids
    # Home hero renders the real HD Cel pack (never the procedural animal)
    assert hub.diorama._pack is not None and hub.diorama._pack.id == "corgi"

    # adopt 3 HD pets + switch active pet in hub
    for bid in ("baby_dragon", "alligator", "axolotl"):
        mgr.quick_adopt(bid)
        _pump(app, 4)
    hub.show_for(mgr.pets[1])
    _pump(app, 6)

    # chat commands through the real chat path (summon opens Creator:
    # capture instead of modal-exec)
    opened = {}
    real_open = mgr.open_creator
    monkeypatch.setattr(mgr, "open_creator",
                        lambda pet=None, initial_breed_id=None: opened.update(breed=initial_breed_id))
    for cmd in ("feed", "laser on", "laser off", "focus 1m", "roar", "chomp",
                "prowl", "breath fire", "summon alligator", "how are you?"):
        hub.chat_input.setText(cmd)
        hub._send_chat()
        _pump(app, 5)
    monkeypatch.setattr(mgr, "open_creator", real_open)
    assert opened.get("breed") == "alligator"
    if getattr(mgr.focus_timer, "active", False):
        mgr.stop_focus()
    _pump(app, 4)

    # palette twice
    mgr.palette.toggle(); _pump(app, 4)
    assert mgr.palette.matches("summon")
    mgr.palette.toggle(); _pump(app, 3)
    mgr.palette.toggle(); _pump(app, 3)
    mgr.palette.toggle(); _pump(app, 3)

    # HUD: every action key + real button clicks (openers stubbed)
    pet._show_hud()
    _pump(app, 4)
    monkeypatch.setattr(mgr, "open_creator", lambda *a, **k: opened.update(hud_creator=True))
    monkeypatch.setattr(pet, "open_journal", lambda *a, **k: opened.update(hud_journal=True))
    from vpet.pet_hud import PetHUD
    for key in list(PetHUD.ACTION_ICONS.keys()) + ["signature"]:
        pet._hud_action(key)
        _pump(app, 3)
    if pet._hud is not None:
        for btn in list(pet._hud.action_buttons.values()):
            btn.click()
            _pump(app, 3)
    pet._hud_action("laser"); _pump(app, 3)
    pet._hud_action("laser"); _pump(app, 3)

    # furniture: place/move/lock/unlock/remove every kind
    from vpet.furniture import KINDS as FURNITURE_KINDS
    for kind in FURNITURE_KINDS:
        win = mgr.add_furniture(kind)
        _pump(app, 3)
        if win is not None:
            win.move(win.x() + 30, win.y() + 12)
            win._set_locked(True)
            _pump(app, 2)
            win._set_locked(False)
            mgr.remove_furniture(win)
            _pump(app, 3)

    # cowork toggle + simulated input pulses
    mgr._toggle_cowork(True)
    _pump(app, 4)
    mgr.cowork.poll_once()
    mgr.cowork.detector.feed({"KeyA", "KeyB", "Space"})
    mgr.cowork.detector.feed({"KeyA"})
    _pump(app, 4)
    mgr._toggle_cowork(False)
    _pump(app, 3)

    # soundscape layers + master toggle
    from vpet.soundscape import LAYERS
    mgr._toggle_soundscape(True)
    for layer in LAYERS:
        mgr.set_soundscape_volume(layer, 0.7)
        mgr.set_soundscape_volume(layer, 0.0)
        mgr.set_soundscape_volume(layer, 0.4)
        _pump(app, 2)
    mgr._toggle_soundscape(False)
    _pump(app, 3)

    # audio spam (rapid stop/play on shared effects)
    if getattr(mgr, "audio", None) is not None:
        for _ in range(25):
            mgr.audio.play("munch")
            mgr.audio.play_family("dog", "excited")

    # to-dos add/check/uncheck/remove
    mgr.add_todo("torture task one")
    mgr.add_todo("torture task two")
    mgr.toggle_todo(0)
    _pump(app, 4)
    mgr.toggle_todo(0, done=False)
    mgr.settings.get("todos", []).pop()
    mgr.save_all()
    _pump(app, 3)

    # GIF capture (start, let the poll/encode cycle finish)
    mgr.start_gif_capture(pet)
    for _ in range(120):
        _pump(app, 2, delay=0.05)
        if mgr._gif_job is None and mgr._gif_queue.empty():
            break
    _pump(app, 4)

    # Cel import wizard: real sheet preview + malformed file handling
    from PyQt6.QtGui import QImage, QColor, QPainter, QBrush
    sheet = QImage(300, 140, QImage.Format.Format_ARGB32)
    sheet.fill(QColor("#00FF00"))
    p = QPainter(sheet)
    p.setBrush(QBrush(QColor("#E8A24E"))); p.setPen(QColor("#2B211C"))
    p.drawEllipse(40, 50, 90, 60)
    p.drawEllipse(110, 30, 55, 50)
    p.end()
    sheet_path = str(tmp_path / "wiz_sheet.png")
    sheet.save(sheet_path)
    bad_path = tmp_path / "bad.png"
    bad_path.write_bytes(b"this is not an image at all")
    from vpet.hub import _CelImportDialog
    dlg = _CelImportDialog(mgr, hub)
    dlg.show()
    dlg._set_source(sheet_path)
    _pump(app, 12, delay=0.05)
    assert dlg.save_btn.isEnabled()
    dlg._set_source(str(bad_path))
    _pump(app, 12, delay=0.05)
    assert dlg.error_label.text() or not dlg.save_btn.isEnabled()
    dlg.close(); dlg.deleteLater()
    _pump(app, 4)

    # Journal + Creator lifecycles (constructed directly, no modal exec)
    from vpet.progression import build_journal_dialog
    jdlg = build_journal_dialog(pet.journal_snapshot(), None)
    jdlg.show(); _pump(app, 4)
    jdlg.close(); jdlg.deleteLater(); _pump(app, 3)

    from vpet.creator import PetCreatorDialog
    cdlg = PetCreatorDialog(None, pet.to_record(), sprite_packs=mgr.sprite_packs)
    cdlg.show(); _pump(app, 4)
    cdlg.breed_combo.setCurrentIndex(2)
    _pump(app, 4)
    cdlg._apply_preset("Crimson Dragon")
    cdlg.eye_style_combo.setCurrentIndex(1)
    _pump(app, 4)
    cdlg.close(); cdlg.deleteLater(); _pump(app, 3)

    # remove ALL pets while bubbles + HUDs are live
    for victim in list(mgr.pets):
        victim.say("bye!", 2.0)
        victim._show_hud()
        _pump(app, 3)
        mgr.remove_pet(victim)
        _pump(app, 6)
    assert mgr.pets == []

    # fresh pet, hub close + reopen, clean quit
    fresh = mgr.spawn_pet(storage.new_pet_record("corgi", "Fresh", "playful", cfg={}))
    _pump(app, 4)
    hub.close(); _pump(app, 3)
    mgr.open_hub(fresh); _pump(app, 6)
    mgr.quit_all()
    _pump(app, 6)

    # zero unhandled exceptions / Qt criticals in the persistent log
    text = ""
    if os.path.exists(log_path):
        text = open(log_path, encoding="utf-8", errors="replace").read()
    assert "UNHANDLED" not in text
    assert "Qt CRITICAL" not in text
    assert "Qt FATAL" not in text


def test_static_ui_audit_no_emoji_no_messagebox_no_checkbox():
    """Source-level guarantees for the Quiet Luxury UI."""
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    emoji = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u2B00-\u2BFF"
                       "\u2665\u2666\u266B\u2328]")
    for rel in ("vpet/hub.py", "vpet/pet_hud.py", "vpet/app.py",
                "vpet/bubbles.py", "vpet/focus.py", "vpet/theme.py",
                "vpet/widgets.py"):
        src = open(os.path.join(root, rel), encoding="utf-8").read()
        assert not emoji.search(src), f"raw emoji in {rel}: {emoji.findall(src)[:4]}"
        assert "QMessageBox(" not in src, rel
        assert "import QMessageBox" not in src, rel
    # no raw square checkbox left in the Hub Settings view
    from PyQt6.QtWidgets import QCheckBox
    from vpet import storage
    from vpet.app import PetManager
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        old = storage.data_path
        storage.data_path = lambda: os.path.join(td, "pets.json")
        try:
            mgr = PetManager(app)
            mgr.spawn_pet(storage.new_pet_record("corgi", "Audit", "playful"))
            hub = mgr.open_hub()
            _pump(app, 3)
            settings_page = hub.stack.widget(3)
            assert settings_page.findChildren(QCheckBox) == []
            from vpet.widgets import ToggleSwitch
            assert settings_page.findChildren(ToggleSwitch)
            hub.close()
            mgr.quit_all()
            _pump(app, 2)
        finally:
            storage.data_path = old
