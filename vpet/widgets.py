"""Hand-built minimal controls: ToggleSwitch and ProgressRing.

Both are custom-painted (no platform QCheckBox squares, no chunky progress
bars), antialiased, and re-theme live through ``theme_changed(dark)``.
Ints only in every QPainter geometry call — paint slots must never raise.
"""
from __future__ import annotations

from PyQt6.QtCore import (QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt,
                          pyqtProperty)
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QAbstractButton, QWidget

from .theme import colors


class ToggleSwitch(QAbstractButton):
    """macOS/Linear-style animated pill toggle."""

    def __init__(self, checked=False, parent=None, dark=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._dark = None
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)
        self.set_dark(bool(dark) if dark is not None else False)

    # -- animation property ------------------------------------------------
    def get_knob(self):
        return self._pos

    def set_knob(self, value):
        self._pos = max(0.0, min(1.0, float(value)))
        self.update()

    knob = pyqtProperty(float, fget=get_knob, fset=set_knob)

    def _animate(self, on):
        self._anim.stop()
        self._anim.setStartValue(float(self._pos))
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    # -- theme -------------------------------------------------------------
    def set_dark(self, dark):
        self._dark = bool(dark)
        self.update()

    def theme_changed(self, dark):
        self.set_dark(dark)

    def sizeHint(self):
        return QSize(42, 24)

    def minimumSizeHint(self):
        return QSize(42, 24)

    def paintEvent(self, _):
        c = colors(bool(self._dark))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = min(24, self.height())
        w = min(int(self.width()) if self.width() else 42, 42)
        y = (self.height() - h) / 2.0
        radius = h / 2.0
        track_off = QColor(c["border"])
        track_on = QColor(c["accent"])
        if self.isEnabled():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(track_on if self.isChecked() else track_off)
            p.drawRoundedRect(QRectF(0.0, y, float(w), float(h)), radius, radius)
            knob_d = h - 6.0
            x_off = 3.0
            x_on = w - knob_d - 3.0
            kx = x_off + (x_on - x_off) * float(self._pos)
            p.setBrush(QColor("#FFFFFF"))
            p.drawEllipse(QRectF(kx, y + 3.0, knob_d, knob_d))
        else:
            p.setOpacity(0.45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(track_off)
            p.drawRoundedRect(QRectF(0.0, y, float(w), float(h)), radius, radius)
        p.end()


class ProgressRing(QWidget):
    """Hair-thin animated progress ring with tabular numerals."""

    def __init__(self, size=180, thickness=3, parent=None):
        super().__init__(parent)
        self.setFixedSize(int(size), int(size))
        self.fraction = 0.0
        self.center_text = ""
        self.thickness = int(thickness)
        self._dark = False
        self._shown = 0.0
        self._anim = QPropertyAnimation(self, b"shown", self)
        self._anim.setDuration(420)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def get_shown(self):
        return self._shown

    def set_shown(self, value):
        self._shown = max(0.0, min(1.0, float(value)))
        self.update()

    shown = pyqtProperty(float, fget=get_shown, fset=set_shown)

    def set_fraction(self, frac, text="", animate=True):
        self.fraction = max(0.0, min(1.0, float(frac)))
        if text is not None:
            self.center_text = str(text)
        if animate:
            self._anim.stop()
            self._anim.setStartValue(float(self._shown))
            self._anim.setEndValue(float(self.fraction))
            self._anim.start()
        else:
            self.set_shown(self.fraction)
        self.update()

    def set_dark(self, dark):
        self._dark = bool(dark)
        self.update()

    def theme_changed(self, dark):
        self.set_dark(dark)

    def paintEvent(self, _):
        c = colors(self._dark)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = float(min(self.width(), self.height()))
        pad = self.thickness / 2.0 + 2.0
        rect = QRectF(pad, pad, side - 2 * pad, side - 2 * pad)
        p.setPen(QPen(QColor(c["border"]), float(self.thickness)))
        p.drawEllipse(rect)
        if self._shown > 0.0:
            pen = QPen(QColor(c["accent"]), float(self.thickness))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            span = int(-360 * 16 * float(self._shown))
            p.drawArc(rect, 90 * 16, span)
        if self.center_text:
            font = QFont("Segoe UI", max(9, int(side * 0.15)))
            font.setWeight(QFont.Weight.DemiBold)
            font.setStyleHint(QFont.StyleHint.SansSerif)
            try:  # tabular numerals (Qt >= 6.7); harmless elsewhere
                font.setFeature("tnum", 1)
            except Exception:
                pass
            p.setFont(font)
            p.setPen(QColor(c["text"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.center_text)
        p.end()


class Hairline(QWidget):
    """One-pixel hairline divider that follows the theme."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(1)
        self._dark = False

    def set_dark(self, dark):
        self._dark = bool(dark)
        self.update()

    def theme_changed(self, dark):
        self.set_dark(dark)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(colors(self._dark)["border"]))
        p.end()
