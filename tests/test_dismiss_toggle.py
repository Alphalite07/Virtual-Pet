"""Adopt / Active / Dismiss toggle in Hub -> Pets, and the 0-pet Home state.

One click adopts; the same card turns Active and a second click dismisses
the pet cleanly.  Dismissing the last pet must never break Home, Focus, the
HUD, the palette or save_all().
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QEvent, QPointF
from PyQt6.QtGui import QEnterEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _hub(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    mgr = PetManager(app)
    hub = mgr.open_hub()
    app.processEvents()
    return mgr, hub


def _card(hub, pack_id):
    for card in hub._hd_pack_cards:
        if card.property("breed_id") == pack_id:
            return card
    raise AssertionError(f"no card for {pack_id}")


def _btn(hub, pack_id):
    return _card(hub, pack_id)._toggle_btn


def _hover(btn, on):
    if on:
        QApplication.sendEvent(btn, QEnterEvent(QPointF(1, 1), QPointF(1, 1), QPointF(1, 1)))
    else:
        QApplication.sendEvent(btn, QEvent(QEvent.Type.Leave))


def test_adopt_active_hover_dismiss_cycle(app, tmp_path, monkeypatch):
    mgr, hub = _hub(app, tmp_path, monkeypatch)
    try:
        btn = _btn(hub, "corgi")
        assert btn.text() == "Adopt" and btn.isEnabled()
        _hover(btn, True)                     # inactive buttons stay "Adopt"
        assert btn.text() == "Adopt"

        btn.click(); app.processEvents()
        assert len(mgr.pets) == 1
        assert mgr.pets[0].cfg.get("sprite_pack") == "corgi"

        btn = _btn(hub, "corgi")
        assert btn.text() == "Active"
        assert btn.isEnabled(), "Active must stay clickable to dismiss"
        _hover(btn, True)
        assert btn.text() == "Dismiss"
        assert "rgba" in btn.styleSheet()     # muted coral hover tint
        _hover(btn, False)
        assert btn.text() == "Active"

        # the HUD and bubble must not keep running after dismissal
        pet = mgr.pets[0]
        pet._show_hud(); pet.say("bye", 5); app.processEvents()
        assert pet._hud is not None

        btn.click(); app.processEvents()
        assert mgr.pets == []
        assert pet._closed and pet._timer.isActive() is False
        assert _btn(hub, "corgi").text() == "Adopt"
    finally:
        hub.close(); hub.deleteLater()
        mgr.quit_all(); app.processEvents()


def test_last_pet_dismiss_shows_clean_empty_home(app, tmp_path, monkeypatch):
    mgr, hub = _hub(app, tmp_path, monkeypatch)
    try:
        _btn(hub, "corgi").click(); app.processEvents()
        assert len(mgr.pets) == 1
        _btn(hub, "corgi").click(); app.processEvents()
        assert mgr.pets == []

        assert hub._empty_card.isVisibleTo(hub)
        assert not hub._hero_card.isVisibleTo(hub)
        assert not hub._chat_card.isVisibleTo(hub)
        assert hub._browse_btn.text() == "Browse Pets"

        # nothing on the other pages or in persistence may raise
        hub._refresh_dynamic()
        hub._refresh_focus_stats()
        hub.refresh_pets()
        mgr.save_all()
        from vpet import storage
        assert storage.load().get("pets") == []
        if mgr.palette is not None:
            mgr.palette._build_commands()
        hub._send_chat()
        hub._chip_clicked("How are you feeling?")
        app.processEvents()

        # Browse Pets is the one way forward
        hub._browse_btn.click()
        QTest.qWait(300)
        assert hub.stack.currentIndex() == 1
        assert hub._nav_buttons[1].isChecked()
    finally:
        hub.close(); hub.deleteLater()
        mgr.quit_all(); app.processEvents()


def test_reattach_after_empty_and_multiple_instances(app, tmp_path, monkeypatch):
    mgr, hub = _hub(app, tmp_path, monkeypatch)
    try:
        _btn(hub, "white_tiger").click(); app.processEvents()
        # a second copy can arrive from the tray / Creator path
        mgr.quick_adopt("white_tiger"); app.processEvents()
        hub.refresh_pets(); app.processEvents()
        assert len(mgr.pets) == 2, "two instances of one pack"
        assert _btn(hub, "white_tiger").text() == "Active"

        _btn(hub, "white_tiger").click(); app.processEvents()
        assert mgr.pets == [], "dismiss removes every matching instance"
        assert _btn(hub, "white_tiger").text() == "Adopt"
        assert hub._empty_card.isVisibleTo(hub)

        _btn(hub, "white_tiger").click(); app.processEvents()
        assert len(mgr.pets) == 1
        assert _btn(hub, "white_tiger").text() == "Active"
        assert not hub._empty_card.isVisibleTo(hub)
    finally:
        hub.close(); hub.deleteLater()
        mgr.quit_all(); app.processEvents()


def test_right_click_menu_keeps_dismiss():
    import inspect
    from vpet import pet_window, app
    src = inspect.getsource(pet_window.PetWindow)
    assert "Dismiss pet" in src
    assert "Dismiss pet" in inspect.getsource(app)
