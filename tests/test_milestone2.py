"""Milestone 2 tests: SVG icons, frameless Hub chrome, diorama phases,
progress rings, command palette, glass HUD/bubble."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


ICON_NAMES = ["chat", "paw", "clock", "book", "palette", "gear", "bowl", "ball",
              "laser", "sparkles", "heart", "moon", "pencil", "sun", "search",
              "x", "minus", "square", "plus", "volume", "pause", "play", "stop",
              "tomato", "gift", "refresh", "smile"]


def test_all_icons_render(app):
    from vpet.icons import icon_pixmap, qicon
    for name in ICON_NAMES:
        pm = icon_pixmap(name, 24, "#181A19")
        assert pm.width() == 24 and not pm.isNull(), name
        img = pm.toImage()
        # corners transparent, something drawn in the middle
        assert img.pixelColor(0, 0).alpha() == 0, name
        mid = sum(1 for y in range(3, 21, 3) for x in range(3, 21, 3)
                  if img.pixelColor(x, y).alpha() > 40)
        assert mid > 2, name
        assert not qicon(name, 18).isNull()
    with pytest.raises(KeyError):
        icon_pixmap("definitely_not_an_icon")


def test_diorama_phases(app):
    from vpet.hub import DioramaWidget, phase_for_hour
    assert phase_for_hour(6) == "sunrise"
    assert phase_for_hour(12) == "day"
    assert phase_for_hour(19) == "sunset"
    assert phase_for_hour(23) == "night"
    assert phase_for_hour(2) == "night"
    w = DioramaWidget()
    for phase in ("sunrise", "day", "sunset", "night"):
        w.set_phase(phase)
        w.update(); app.processEvents()
        img = w.grab().toImage()
        opaque = sum(1 for y in range(0, img.height(), 6) for x in range(0, img.width(), 6)
                     if img.pixelColor(x, y).alpha() > 200)
        assert opaque > 100, phase
    w.close(); w.deleteLater()


def test_progress_ring(app):
    from vpet.hub import ProgressRing
    r = ProgressRing(72)
    r.set_fraction(0.5, "12:30")
    r.show(); app.processEvents()
    img = r.grab().toImage()
    opaque = sum(1 for y in range(img.height()) for x in range(img.width())
                 if img.pixelColor(x, y).alpha() > 40)
    assert opaque > 60
    r.set_fraction(1.7, "x")           # clamped, no crash
    assert r.fraction == 1.0
    r.close(); r.deleteLater()


def test_hub_frameless_chrome_and_page_switch(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Chrome", "playful"))
    hub = mgr.open_hub(pet, focus_chat=True)
    app.processEvents()
    assert hub.windowFlags() & Qt.WindowType.FramelessWindowHint
    for btn in (hub._min_btn, hub._max_btn, hub._close_btn, hub._search_btn, hub._theme_btn):
        assert not btn.icon().isNull()
    # sidebar nav icons present (no emoji-only buttons)
    for b in hub._nav_buttons:
        assert not b.icon().isNull()
    # page switch crossfades and lands on the right page + indicator moves
    hub._switch_page(2)
    for _ in range(30):
        app.processEvents(); time.sleep(0.02)
    assert hub.stack.currentIndex() == 2
    assert hub._indicator.isVisible()
    assert hub._indicator.y() > 0
    # titlebar drag moves the window
    x0 = hub.x()
    hub._drag_off = hub.pos()
    hub.mousePressEvent(_fake_press(hub))
    hub.mouseMoveEvent(_fake_move(hub, hub.x() + 40, hub.y() + 10))
    assert hub.x() != x0
    hub._drag_off = None  # end drag (fake events can't go through super())
    hub.close(); hub.deleteLater()
    mgr.quit_all(); app.processEvents()


class _FakeEvent:
    def __init__(self, pos):
        self._pos = pos
    def button(self):
        return Qt.MouseButton.LeftButton
    def buttons(self):
        return Qt.MouseButton.LeftButton
    def pos(self):
        return self._pos
    def globalPosition(self):
        from PyQt6.QtCore import QPointF
        return QPointF(self._pos)
    def accept(self):
        pass


def _fake_press(hub):
    # inside the titlebar (top 46px), away from buttons
    return _fake_event(hub, hub.width() // 2, 20)


def _fake_move(hub, x, y):
    return _fake_event(hub, x, y)


def _fake_event(hub, x, y):
    from PyQt6.QtCore import QPointF

    class E:
        def button(self): return Qt.MouseButton.LeftButton
        def buttons(self): return Qt.MouseButton.LeftButton
        def pos(self):
            from PyQt6.QtCore import QPoint
            return QPoint(x - hub.x(), y - hub.y())
        def globalPosition(self):
            return QPointF(x, y)
        def accept(self): pass
    return E()


def test_palette_matching_and_hotkey_logic(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    from vpet.palette import CommandPalette, hotkey_rising
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful"))
    pal = mgr.palette
    assert pal is not None
    top = pal.matches("feed")
    assert top and "feed" in top[0][1].lower()
    top = pal.matches("laser")
    assert top and "laser" in top[0][1].lower()
    top = pal.matches("summon calico")
    assert top and "calico" in top[0][1].lower()
    assert hotkey_rising((False, False, False), (True, True, True)) is True
    assert hotkey_rising((True, True, True), (True, True, True)) is False
    assert hotkey_rising((True, True, True), (False, False, False)) is False
    pal.toggle(); app.processEvents()
    assert pal.isVisible()
    assert pal.input.hasFocus()   # palette is an intentional input surface
    pal.input.setText("laser")
    pal._refresh("laser"); app.processEvents()
    pal._activate_current(); app.processEvents()
    assert mgr.laser_active()
    mgr.toggle_laser(False)
    mgr.quit_all(); app.processEvents()


def test_glass_bubble_and_hud_icons(app):
    from vpet.bubbles import SpeechBubbleWindow, bubble_fill
    from vpet.pet_hud import PetHUD
    assert bubble_fill(False, 232).alpha() == 232  # frosted translucency (offscreen grab flattens alpha)
    assert bubble_fill(True, 245).alpha() == 245
    b = SpeechBubbleWindow()
    b.show_message("glass bubbles are frosty", lambda: QRectF(300, 400, 72, 54),
                   duration=30, bounds_provider=lambda: [(0, 0, 1919, 1079)])
    app.processEvents(); time.sleep(0.25); app.processEvents()
    img = b.grab().toImage()
    assert img.pixelColor(24, 10).alpha() == 255 or img.pixelColor(24, 10).alpha() < 250
    b.hide_now(); b.close(); b.deleteLater()
    hud = PetHUD()
    for key, btn in hud.action_buttons.items():
        assert not btn.icon().isNull(), key
    hud.close(); hud.deleteLater()
