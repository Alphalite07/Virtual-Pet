"""Pass 1 tests: speech bubbles, toasts, mini-HUD, Companion Hub chat."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


BOUNDS = [(0, 0, 1919, 1079), (-1280, 0, -1, 719)]


# ------------------------------------------------------------------ placement
def test_bubble_position_above_and_edge_flip():
    from vpet.bubbles import bubble_position
    # middle of screen: above anchor, tail points at anchor centre
    x, y, tail, below = bubble_position(180, 60, (900, 500, 72, 54), BOUNDS)
    assert not below and y == 500 - 60 - 12
    assert abs((x + tail) - (900 + 36)) < 2
    # near top: flips below the anchor
    x, y, tail, below = bubble_position(180, 60, (900, 4, 72, 54), BOUNDS)
    assert below and y == 4 + 54 + 10
    # near right edge: clamped fully inside the screen
    x, y, tail, below = bubble_position(180, 60, (1850, 500, 72, 54), BOUNDS)
    assert x + 180 <= 1919
    # in the L-notch (x<0, y>719): clamped onto a real screen, not the gap.
    # anchor centre (-640, 900): nearest screen is the left one (bottom=719)
    x, y, tail, below = bubble_position(180, 60, (-676, 873, 72, 54), BOUNDS)
    assert x >= -1280 and x + 180 <= 1919
    assert y + 60 <= 1079  # inside primary bounds vertically either way


def test_wrap_text_respects_width_and_newlines(app):
    from vpet.bubbles import wrap_text
    from PyQt6.QtGui import QFont, QFontMetrics
    font = QFont("Segoe UI", 11)
    fm = QFontMetrics(font)
    lines = wrap_text("hello world this is a fairly long sentence to wrap around nicely", font, max_w=120)
    assert len(lines) > 1
    assert all(fm.horizontalAdvance(l) <= 120 for l in lines)
    lines2 = wrap_text("first line\nsecond line here", font, max_w=400)
    assert lines2 == ["first line", "second line here"]
    long_word = wrap_text("x" * 60, font, max_w=60)
    assert len(long_word) > 1 and all(fm.horizontalAdvance(l) <= 60 for l in long_word)


# ------------------------------------------------------------------ bubbles
class _StubMgr:
    settings = {"sound": False, "global_speed": 1.0, "perch": False, "theme_dark": False}
    def others_of(self, pet): return []
    def save_all(self): pass
    def play_sound(self, *a): pass
    def mark_dirty(self): pass
    def focus_active(self): return False


def test_speech_bubble_tracks_and_expires(app):
    from vpet import storage
    from vpet.pet_window import PetWindow
    pet = PetWindow(_StubMgr(), storage.new_pet_record("corgi", "Bubbly", "playful"))
    pet.show(); app.processEvents()
    pet.say("hello there!", dur=0.6)
    app.processEvents()
    assert pet._bubble is not None and pet._bubble.active
    assert pet._bubble.isVisible()
    # anchor moves with the pet
    x1 = pet._bubble.x()
    pet._xf += 120; pet._apply_pos()
    pet._bubble._update_position()
    assert pet._bubble.x() != x1
    # replacement never stacks: same single window, new text
    first = pet._bubble
    pet.say("second message replaces the first one entirely", dur=0.6)
    assert pet._bubble is first and pet._bubble.active
    # expires cleanly, timer stopped (no stuck bubble)
    for _ in range(40):
        app.processEvents(); time.sleep(0.05)
        if not pet._bubble.active:
            break
    assert not pet._bubble.active and not pet._bubble._timer.isActive()
    assert not pet._bubble.isVisible()
    pet.close(); pet.deleteLater(); app.processEvents()  # overlay torn down with pet
    assert pet._closed


def test_toast_lifecycle_and_no_qmessagebox():
    from vpet.bubbles import ToastNotification, toast_position
    x, y = toast_position(0, 320, 84, (0, 0, 1919, 1079))
    assert (x, y) == (1919 - 320 - 16, 1079 - 84 - 16)
    x2, y2 = toast_position(1, 320, 84, (0, 0, 1919, 1079))
    assert y2 == y - 94
    t = ToastNotification.show_toast("Saved!", "Your photo is in Pictures/VPet", duration=0.4)
    assert t.isVisible()
    assert t.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert t.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    # no QMessageBox anywhere in app/pet code anymore
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for rel in ("vpet/app.py", "vpet/pet_window.py", "vpet/hub.py"):
        src = open(os.path.join(root, rel), encoding="utf-8").read()
        assert "QMessageBox" not in src, rel


# ------------------------------------------------------------------ HUD
def test_hud_hover_show_and_stats(app):
    from vpet import storage
    from vpet.pet_window import PetWindow
    pet = PetWindow(_StubMgr(), storage.new_pet_record("corgi", "Huddy", "playful"))
    pet.show(); app.processEvents()
    pet._hud_hover_since = time.monotonic() - 1.0   # pretend hovered >250ms
    # cursor is wherever the test runner left it; force the over-check path
    pet._hud_cursor_over = lambda: True
    pet._tick(); app.processEvents()
    assert pet._hud is not None and pet._hud.visible_now
    # hover shows the capsule without activating it; only a click into the
    # Quick-Chat pill (or a double-click on the pet) may take the keyboard
    assert pet._hud.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert not (pet._hud.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
    assert pet._hud.name_label.text() == "Huddy"
    assert pet._hud.bars["hunger"].value == pet.brain.stats["hunger"]
    assert "Lv" in pet._hud.bond_label.text()
    pet.close(); pet.deleteLater(); app.processEvents()


# ------------------------------------------------------------------ hub/chat
def test_chat_parser_offline_commands():
    from vpet.hub import parse_command

    class FakePet:
        name = "Mochi"
    pets = [FakePet()]
    cases = {
        "feed Mochi": "feed",
        "give her a treat": "feed",
        "play fetch": "play",
        "turn on the laser": "laser_on",
        "laser off please": "laser_off",
        "start 25m focus": "focus_start",
        "pomodoro 45 minutes": "focus_start",
        "pause focus": "focus_pause",
        "do a backflip": "trick",
        "roll over!": "trick",
        "nap on my window": "perch",
        "how are you?": "status",
        "summon a fox": "summon",
        "hi there": "greet",
        "release Mochi": "release",
        "help": "help",
    }
    for text, kind in cases.items():
        cmd = parse_command(text, pets, pets[0])
        assert cmd["kind"] == kind, (text, cmd)
    assert parse_command("start 25m focus", pets, pets[0])["minutes"] == 25
    assert parse_command("summon a fox", pets, pets[0])["arg"] == "fox"
    assert parse_command("do a backflip", pets, pets[0])["arg"] == "backflip"
    assert parse_command("release Mochi", pets, pets[0])["confirm"] is True
    assert parse_command("feed Mochi", pets, pets[0])["pet"] is pets[0]


def test_hub_builds_and_chat_executes(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful"))
    mgr.open_hub(pet, focus_chat=True)
    app.processEvents()
    hub = mgr._hub
    assert hub is not None and hub.isVisible()
    assert hub.stack.count() == 4
    assert [b.text() for b in hub._nav_buttons] == ["Home", "Pets", "Focus", "Settings"]
    hub.chat_input.setText("how are you?")
    hub._send_chat(); app.processEvents()
    assert hub.chat_list.count() >= 2
    hub.chat_input.setText("start 1m focus")
    hub._send_chat(); app.processEvents()
    assert mgr.focus_active()
    hub.chat_input.setText("turn on the laser")
    hub._send_chat(); app.processEvents()
    assert mgr.laser_active()
    hub.chat_input.setText("laser off")
    hub._send_chat()
    assert not mgr.laser_active()
    mgr.stop_focus()
    hub.close(); hub.deleteLater()
    mgr.quit_all(); app.processEvents()
