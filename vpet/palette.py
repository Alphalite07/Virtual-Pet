"""Floating quick-command palette (Spotlight-style).

Frameless, centered-top floating bar with fuzzy autocomplete over live
commands (feed/play/laser/focus/tricks/summon/sleep/hub views).  The
global Ctrl+Shift+Space hotkey is polled (rising-edge) at 100 ms —
cheap, and avoids native event filters entirely.
"""
from __future__ import annotations
import logging, re

logger = logging.getLogger(__name__)

try:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QCursor
    from PyQt6.QtWidgets import QApplication, QFrame, QLabel, QLineEdit, QListWidget, QVBoxLayout, QWidget
    from .data import BREEDS

    def _fuzzy_score(query, text):
        """Higher is better: exact prefix > substring > subsequence."""
        q, t = query.lower(), text.lower()
        if not q:
            return 1
        if t.startswith(q):
            return 100 - len(t)
        idx = t.find(q)
        if idx >= 0:
            return 60 - idx
        # subsequence score
        it = iter(t)
        pos = 0
        for ch in t:
            if pos < len(q) and ch == q[pos]:
                pos += 1
        return (40 - (len(t) - len(q))) if pos == len(q) else -1

    def hotkey_rising(prev, cur):
        """cur/prev are (ctrl, shift, space) bool tuples."""
        return cur == (True, True, True) and prev != (True, True, True)

    def _read_hotkey():
        import sys
        if not sys.platform.startswith("win"):
            return (False, False, False)
        try:
            import ctypes
            u = ctypes.windll.user32
            def down(vk):
                return bool(u.GetAsyncKeyState(vk) & 0x8000)
            return (down(0x11), down(0x10), down(0x20))  # VK_CONTROL, SHIFT, SPACE
        except Exception:
            logger.debug("hotkey poll failed", exc_info=True)
            return (False, False, False)

    class CommandPalette(QWidget):
        def __init__(self, manager):
            super().__init__(None, Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint
                             | Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.manager = manager
            self.setFixedWidth(560)
            card = QFrame(self); card.setObjectName("paletteCard")
            outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(card)
            lay = QVBoxLayout(card); lay.setContentsMargins(14, 12, 14, 12); lay.setSpacing(8)
            self.input = QLineEdit()
            self.input.setObjectName("chatInput")
            self.input.setPlaceholderText("Type a command — feed, laser, focus 25m, summon calico…")
            self.input.textChanged.connect(self._refresh)
            self.input.returnPressed.connect(self._activate_current)
            lay.addWidget(self.input)
            self.results = QListWidget()
            self.results.setFixedHeight(210)
            self.results.itemActivated.connect(lambda _i: self._activate_current())
            lay.addWidget(self.results)
            self.hint = QLabel("↵ run · esc close · Ctrl+Shift+Space reopens", objectName="hint")
            lay.addWidget(self.hint)
            self._commands = []
            self._dark = False
            self._hotkey_prev = (False, False, False)
            self._hotkey_timer = QTimer(self)
            self._hotkey_timer.timeout.connect(self._poll_hotkey)
            self._hotkey_timer.setInterval(100)
            self._build_commands()

        # ------------------------------------------------------------ commands
        def _build_commands(self):
            mgr = self.manager
            pets = getattr(mgr, "pets", []) or []
            cmds = []
            def add(label, hint, fn):
                cmds.append((label, hint, fn))
            for pet in pets:
                add(f"Feed {pet.name}", "drop a snack", lambda p=pet: self._act_feed(p))
                add(f"Play with {pet.name}", "throw a toy", lambda p=pet: self._act_toy(p))
                add(f"Call {pet.name}", "", lambda p=pet: p.call_pet())
                add(f"Open journal — {pet.name}", "", lambda p=pet: mgr.open_journal(p) if hasattr(mgr, "open_journal") else p.open_journal())
            add("Toggle laser pointer", "cats love this", lambda: mgr.toggle_laser(not mgr.laser_active()))
            from .data import signature_actions as _sig_acts
            for pet in pets:
                for _st, _label, _ic in _sig_acts(pet.breed):
                    add(f"{pet.name}: {_label}", "signature move",
                        lambda p=pet, s=_st: p.perform_species_action(s))
            for mins in (15, 25, 45):
                add(f"Start {mins}m focus", "pomodoro", lambda m=mins: mgr.start_focus(m))
            add("Pause/resume focus", "", lambda: mgr.toggle_focus_pause())
            add("Stop focus session", "", lambda: mgr.stop_focus())
            active = pets[0] if pets else None
            add("Sleep / wake active pet", "", lambda: active.toggle_sleep() if active else None)
            add("Open Companion Hub", "", lambda: mgr.open_hub(active))
            add("Open Focus Studio", "", lambda: (mgr.open_hub(active), mgr._hub.stack.setCurrentIndex(2)))
            add("Take a photo", "of the active pet", lambda: active.take_photo() if active else None)
            for b in BREEDS:
                add(f"Summon a {b['name']}", "adopt", lambda bid=b["id"]: mgr.open_creator(None, initial_breed_id=bid))
            self._commands = cmds

        def _act_feed(self, pet):
            from .data import FAMILIES
            pet._feed(FAMILIES[pet.breed["family"]]["foods"][0], "food")

        def _act_toy(self, pet):
            from .data import FAMILIES
            pet._throw_toy(FAMILIES[pet.breed["family"]]["toys"][0])

        # ------------------------------------------------------------ matching
        def matches(self, query):
            self._build_commands()  # pets may have spawned since init
            scored = []
            for label, hint, fn in self._commands:
                s = _fuzzy_score(query, label)
                if s >= 0:
                    scored.append((s, label, hint, fn))
            scored.sort(key=lambda t: -t[0])
            return scored[:8]

        def _refresh(self, text=""):
            self.results.clear()
            for _s, label, hint, _fn in self.matches(text):
                self.results.addItem(f"{label}" + (f"—  {hint}" if hint else ""))
            if self.results.count():
                self.results.setCurrentRow(0)

        # ------------------------------------------------------------ lifecycle
        def toggle(self):
            if self.isVisible():
                self.hide()
            else:
                self.show_at_cursor()

        def theme_changed(self, dark):
            if hasattr(self, "results"):
                self._style_results(dark)
            self.update()

        def _style_results(self, dark):
            from .theme import colors
            c = colors(bool(dark))
            self._dark = bool(dark)
            self.results.setStyleSheet(
                f"QListWidget::item:selected {{ background: {c['button_hover']};"
                f" color: {c['text']}; }}"
                f"QListWidget::item {{ color: {c['text']}; }}")

        def show_at_cursor(self):
            self._build_commands()
            dark = bool(self.manager.settings.get("theme_dark", False)) \
                if hasattr(self.manager, "settings") else False
            self._style_results(dark)
            scr = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            geo = scr.availableGeometry()
            self.adjustSize()
            x = geo.center().x() - self.width() // 2
            y = geo.top() + int(geo.height() * 0.18)
            self.move(int(x), int(y))
            self.show(); self.raise_(); self.activateWindow()
            self.input.clear(); self.input.setFocus()
            self._refresh("")

        def _activate_current(self):
            row = self.results.currentRow()
            found = self.matches(self.input.text())
            if 0 <= row < len(found):
                _s, _label, _hint, fn = found[row]
                self.hide()
                fn()

        def keyPressEvent(self, e):
            if e.key() == Qt.Key.Key_Escape:
                self.hide(); e.accept(); return
            super().keyPressEvent(e)

        def _poll_hotkey(self):
            cur = _read_hotkey()
            if hotkey_rising(self._hotkey_prev, cur):
                self.toggle()
            self._hotkey_prev = cur

        def start_hotkey(self):
            self._hotkey_prev = _read_hotkey()
            self._hotkey_timer.start()

        def stop_hotkey(self):
            self._hotkey_timer.stop()

        def closeEvent(self, e):
            self.stop_hotkey()
            super().closeEvent(e)
except Exception:  # pragma: no cover
    import logging as _lg
    _lg.getLogger(__name__).exception("palette unavailable")
    CommandPalette = None  # type: ignore
    _fuzzy_score = None  # type: ignore
    hotkey_rising = None  # type: ignore
