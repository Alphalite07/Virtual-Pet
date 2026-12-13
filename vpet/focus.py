"""Cozy Focus / Pomodoro companion timer: pure core + Focus Pill HUD.

FocusTimer is a small deterministic state machine (idle -> focus ->
break -> idle, with pause/resume/stop) driven by tick(dt) so it's fully
unit-testable without Qt.  FocusPill is the compact frameless HUD;
the manager owns both and wires completion celebrations.
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

PRESETS = {"15m": 15 * 60, "25m": 25 * 60, "45m": 45 * 60}
BREAK_S = 5 * 60


class FocusTimer:
    def __init__(self):
        self.state = "idle"        # idle | focus | break
        self.paused = False
        self.remaining_s = 0.0
        self.total_s = 0.0
        self.break_enabled = True
        self.sessions_done = 0

    @property
    def active(self):
        return self.state in ("focus", "break")

    @property
    def is_focus(self):
        return self.state == "focus"

    def start(self, minutes, break_enabled=True):
        mins = max(1, min(480, int(minutes)))
        self.state = "focus"
        self.paused = False
        self.total_s = float(mins * 60)
        self.remaining_s = self.total_s
        self.break_enabled = bool(break_enabled)
        return self.total_s

    def pause(self):
        if self.active:
            self.paused = True

    def resume(self):
        self.paused = False

    def toggle_pause(self):
        if self.active:
            self.paused = not self.paused
        return self.paused

    def stop(self):
        self.state = "idle"
        self.paused = False
        self.remaining_s = 0.0
        self.total_s = 0.0

    def tick(self, dt):
        """Advance; returns event name on transitions ('focus_complete',
        'break_complete') else None."""
        if not self.active or self.paused or dt <= 0:
            return None
        self.remaining_s -= dt
        if self.remaining_s > 0:
            return None
        if self.state == "focus":
            self.sessions_done += 1
            if self.break_enabled:
                self.state = "break"
                self.total_s = float(BREAK_S)
                self.remaining_s = self.total_s
                return "focus_complete"
            self.stop()
            return "focus_complete"
        # break finished
        self.stop()
        return "break_complete"

    def label(self):
        s = max(0, int(self.remaining_s + 0.999))
        return f"{s // 60:02d}:{s % 60:02d}"


# ================================================================ Focus Pill HUD
try:
    from PyQt6.QtCore import Qt, QPoint
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

    class FocusPill(QWidget):
        """Compact frameless, non-focus-stealing HUD: remaining time +
        pause/stop.  Draggable by its background; styled by the app QSS
        (objectName focusPill).  Callbacks: on_pause_toggle, on_stop."""

        def __init__(self):
            super().__init__(None, Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint
                             | Qt.WindowType.Tool
                             | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setObjectName("focusPill")
            self.on_pause_toggle = None
            self.on_stop = None
            self._drag_off = None
            card = QFrame(self); card.setObjectName("focusPillCard")
            lay = QVBoxLayout(card); lay.setContentsMargins(14, 10, 14, 10); lay.setSpacing(2)
            self.mode_label = QLabel("Focus")
            self.time_label = QLabel("25:00")
            self.time_label.setFont(QFont("Segoe UI", 20, QFont.Weight.Bold))
            lay.addWidget(self.mode_label); lay.addWidget(self.time_label)
            row = QHBoxLayout()
            self.pause_btn = QPushButton("Pause")
            self.stop_btn = QPushButton("Stop")
            try:
                from .icons import set_button_icon as _sbi
                _sbi(self.pause_btn, "pause", 15)
                _sbi(self.stop_btn, "stop", 15)
            except Exception:
                pass
            self.pause_btn.clicked.connect(lambda: self.on_pause_toggle() if self.on_pause_toggle else None)
            self.stop_btn.clicked.connect(lambda: self.on_stop() if self.on_stop else None)
            row.addWidget(self.pause_btn); row.addWidget(self.stop_btn)
            lay.addLayout(row)
            outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(card)
            self._card = card
            self._dark = False
            self.mode_label.setObjectName("micro")
            self.time_label.setStyleSheet("background: transparent;")
            self._apply_theme(False)

        def _apply_theme(self, dark):
            from .theme import colors
            c = colors(bool(dark))
            self._dark = bool(dark)
            self._card.setStyleSheet(
                f"QFrame#focusPillCard {{ background: {c['card']};"
                f" border: 1px solid {c['hairline']}; border-radius: 16px; }}"
                f"QLabel {{ background: transparent; color: {c['text']}; }}"
                f"QPushButton {{ background: transparent; color: {c['text']};"
                f" border: 1px solid {c['hairline']}; border-radius: 8px;"
                f" padding: 4px 10px; }}"
                f"QPushButton:hover {{ background: {c['button_hover']}; }}")
            for btn, name in ((self.pause_btn, "pause"), (self.stop_btn, "stop")):
                try:
                    from .icons import set_button_icon as _sbi
                    _sbi(btn, name, 14, c["sub"])
                except Exception:
                    pass
            self.mode_label.setStyleSheet(
                f"background: transparent; color: {c['sub']}; font-size: 11px;")

        def theme_changed(self, dark):
            self._apply_theme(dark)

        def set_display(self, mode_text, time_text, paused):
            self.mode_label.setText(mode_text)
            self.time_label.setText(time_text)
            self.pause_btn.setText("Resume" if paused else "Pause")
            try:
                from .icons import set_button_icon as _sbi
                _sbi(self.pause_btn, "play" if paused else "pause", 15)
            except Exception:
                pass

        def mousePressEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton:
                self._drag_off = e.globalPosition().toPoint() - self.pos()
            e.accept()

        def mouseMoveEvent(self, e):
            if self._drag_off is not None and e.buttons() & Qt.MouseButton.LeftButton:
                self.move(e.globalPosition().toPoint() - self._drag_off)
            e.accept()

        def mouseReleaseEvent(self, e):
            self._drag_off = None
            e.accept()
except Exception:  # pragma: no cover - Qt widgets unavailable
    FocusPill = None  # type: ignore
