"""Speech bubbles & toast notifications (non-focus-stealing overlays).

SpeechBubbleWindow tracks its pet every frame, springs in (0.85->1.0
scale + fade), wraps text, flips below/around at screen edges, and
points a tail at the pet's head.  ToastNotification is the corner
card that replaces modal QMessageBox popups entirely.
"""
from __future__ import annotations
import logging, math, time

logger = logging.getLogger(__name__)

try:
    from PyQt6.QtCore import QRectF, Qt, QTimer, QPointF
    from PyQt6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QPainter,
                             QPen, QPainterPath)
    from PyQt6.QtWidgets import QWidget
    from .theme import bubble_colors
except Exception:  # pragma: no cover
    QWidget = None  # type: ignore

MAX_TEXT_W = 200
_PAD_X, _PAD_Y = 14, 10


def bubble_fill(dark=False, alpha=232):
    """Frosted-glass fill color for bubbles/toasts (translucent card)."""
    from PyQt6.QtGui import QColor as _QC
    fill, _border, _text = bubble_colors(dark)
    c = _QC(fill)
    c.setAlpha(alpha)
    return c


def wrap_text(text, font, max_w=MAX_TEXT_W):
    """Word-wrap respecting explicit newlines; returns list of lines.
    Always at least one line; long words are hard-broken by characters."""
    fm = QFontMetrics(font)
    lines = []
    for para in str(text).split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for word in words:
            trial = (cur + " " + word).strip()
            if fm.horizontalAdvance(trial) <= max_w:
                cur = trial
                continue
            if cur:
                lines.append(cur)
                cur = word
            else:
                # single word longer than max_w: hard-break it
                chunk = ""
                for ch in word:
                    if fm.horizontalAdvance(chunk + ch) > max_w and chunk:
                        lines.append(chunk)
                        chunk = ch
                    else:
                        chunk += ch
                cur = chunk
        if cur:
            lines.append(cur)
    return lines or [""]


def bubble_position(bw, bh, anchor, bounds_list):
    """Pure placement: returns (x, y, tail_x_rel, below).

    Prefers above the anchor, horizontally centred on it; flips below
    when there isn't headroom; always clamped inside the screen that
    contains the anchor centre (never into dead space / off-screen)."""
    ax = anchor[0] + anchor[2] / 2
    ay = anchor[1]
    screen = None
    for (l, t, r, b) in bounds_list:
        if l <= ax <= r and t <= anchor[1] + anchor[3] / 2 <= b:
            screen = (l, t, r, b)
            break
    if screen is None and bounds_list:
        # anchor between screens: nearest screen by clamped distance
        screen = min(bounds_list, key=lambda s: (max(s[0] - ax, 0, ax - s[2])) ** 2 +
                                                (max(s[1] - ay, 0, ay - s[3])) ** 2)
    if screen is None:
        return ax - bw / 2, ay - bh - 10, bw / 2, False
    l, t, r, b = screen
    below = (ay - bh - 12) < t + 6
    x = ax - bw / 2
    x = max(l + 6, min(r - bw - 5, x))
    y = ay + anchor[3] + 10 if below else ay - bh - 12
    y = max(t + 4, min(b - bh - 4, y))
    tail_x = max(16, min(bw - 16, ax - x))
    return x, y, tail_x, below


def toast_position(index, tw, th, screen):
    """Bottom-right stack slot (index 0 = lowest)."""
    l, t, r, b = screen
    return r - tw - 16, b - th - 16 - index * (th + 10)


if QWidget is not None:
    class _OverlayBase(QWidget):
        def __init__(self):
            super().__init__(None, Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint
                             | Qt.WindowType.Tool
                             | Qt.WindowType.WindowTransparentForInput
                             | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    class SpeechBubbleWindow(_OverlayBase):
        """One bubble per pet.  show_message() replaces any current
        message (never stacks); the internal 33 ms timer drives spring
        pop-in, anchor tracking, and fade-out, then hides & stops —
        so a bubble can never get stuck, even while its pet is paused."""

        def __init__(self):
            super().__init__()
            self.setFixedSize(248, 120)  # resized per message
            self._text = ""
            self._lines = []
            self._anchor_provider = None
            self._bounds_provider = None
            self._below = False
            self._tail_x = 60
            self._t0 = 0.0
            self._dur = 2.4
            self._dark = False
            self.active = False
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.setInterval(33)

        # ---------------------------------------------------------- API
        def show_message(self, text, anchor_provider, duration=2.4, dark=False,
                         bounds_provider=None):
            font = QFont("Segoe UI", 11)
            self._lines = wrap_text(text, font)
            fm = QFontMetrics(font)
            tw = max((fm.horizontalAdvance(l) for l in self._lines), default=0)
            w = int(min(248, tw + _PAD_X * 2 + 12))
            h = int(len(self._lines) * fm.lineSpacing() + _PAD_Y * 2 + 8)
            self.setFixedSize(max(64, w), max(40, h))
            self._text = str(text)
            self._anchor_provider = anchor_provider
            self._bounds_provider = bounds_provider
            self._dark = bool(dark)
            self._dur = max(0.4, float(duration))
            self._t0 = time.monotonic()
            self.active = True
            self._dark = bool(dark)
            self.setWindowOpacity(0.0)
            self._update_position()
            self.show()
            if not self._timer.isActive():
                self._timer.start()

        def theme_changed(self, dark):
            self._dark = bool(dark)
            self.update()

        def hide_now(self):
            self.active = False
            self._timer.stop()
            self.hide()

        def closeEvent(self, e):
            self._timer.stop()
            self.active = False
            super().closeEvent(e)

        # ---------------------------------------------------------- internals
        def _bounds(self):
            if self._bounds_provider is not None:
                return self._bounds_provider()
            return [(0, 0, 10 ** 9, 10 ** 9)]

        def _update_position(self):
            if self._anchor_provider is None:
                return
            try:
                a = self._anchor_provider()
                rect = (float(a.x()), float(a.y()), float(a.width()), float(a.height()))
            except RuntimeError:
                # the pet's C++ widget vanished while the bubble was live
                self.hide_now()
                return
            x, y, tail_x, below = bubble_position(self.width(), self.height(),
                                                  rect, self._bounds())
            self._tail_x, self._below = tail_x, below
            self.move(int(x), int(y))

        def _tick(self):
            if not self.active:
                self._timer.stop()
                return
            elapsed = time.monotonic() - self._t0
            if elapsed >= self._dur:
                self.hide_now()
                return
            self._update_position()
            # alpha: fade in 0.12s, fade out last 0.35s; scale: springy pop
            fade_in = min(1.0, elapsed / 0.12)
            fade_out = min(1.0, max(0.0, (self._dur - elapsed) / 0.35))
            self.setWindowOpacity(fade_in * fade_out)
            self.update()

        def paintEvent(self, _):
            if not self._lines:
                return
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            elapsed = time.monotonic() - self._t0
            # spring pop 0.85 -> 1.0 with slight overshoot around the tail point
            u = min(1.0, elapsed / 0.22)
            back = 1.0 + 2.2 * ((u - 1) ** 3) + 1.2 * ((u - 1) ** 2) if u < 1 else 1.0
            scale = 0.85 + 0.15 * back
            anc_x = self._tail_x
            anc_y = self.height() - 4 if not self._below else 4
            p.translate(anc_x, anc_y); p.scale(scale, scale); p.translate(-anc_x, -anc_y)
            fill, border, text_c = bubble_colors(self._dark)
            w, h = self.width(), self.height()
            # soft shadow (two offset translucent cards)
            for dy, alpha in ((3, 22), (1, 30)):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor(30, 25, 18, alpha)))
                p.drawRoundedRect(QRectF(2, dy, w - 4, h - 12), 14, 14)
            _fill = bubble_fill(self._dark, 232)  # frosted-glass translucency
            p.setBrush(QBrush(_fill))
            p.setPen(QPen(QColor(border), 1.0))
            p.drawRoundedRect(QRectF(2, 1, w - 4, h - 9), 14, 14)
            # tail
            path = QPainterPath()
            tx = self._tail_x
            if self._below:
                path.moveTo(tx - 7, 6); path.lineTo(tx + 7, 6); path.lineTo(tx, -2)
            else:
                path.moveTo(tx - 7, h - 10); path.lineTo(tx + 7, h - 10); path.lineTo(tx, h - 1)
            path.closeSubpath()
            p.setBrush(QBrush(_fill))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(path)
            p.setPen(QColor(text_c))
            p.setFont(QFont("Segoe UI", 11))
            fm = QFontMetrics(p.font())
            y = _PAD_Y + fm.ascent()
            for line in self._lines:
                tw = fm.horizontalAdvance(line)
                p.drawText(QPointF((w - tw) / 2, y), line)
                y += fm.lineSpacing()
            p.end()

    class ToastNotification(_OverlayBase):
        """Corner card replacing modal QMessageBox popups.  Instances
        stack bottom-right via a class-level registry; each slides in,
        auto-dismisses, and deletes itself — no timers leak."""

        _active = []

        def __init__(self):
            super().__init__()
            self.setFixedSize(320, 84)
            self._title = ""
            self._msg = ""
            self._icon = "paw"
            self._dark = False
            self._t0 = 0.0
            self._dur = 4.5
            self._target = (0, 0)
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.setInterval(33)

        @classmethod
        def show_toast(cls, title, msg, icon="paw", duration=4.5, dark=False):
            toast = cls()
            toast._title, toast._msg, toast._icon = str(title), str(msg), icon
            toast._dark = bool(dark)
            toast._dur = max(0.6, float(duration))
            cls._active.insert(0, toast)
            toast._place()
            toast.setWindowOpacity(0.0)
            toast.show()
            toast._t0 = time.monotonic()
            toast._timer.start()
            return toast

        @classmethod
        def dismiss_all(cls):
            for t in list(cls._active):
                t._finish()

        def theme_changed(self, dark):
            self._dark = bool(dark)
            self.update()

        def _screen_bounds(self):
            from PyQt6.QtWidgets import QApplication
            scr = QApplication.primaryScreen()
            if scr is None:
                return (0, 0, 1920, 1080)
            g = scr.availableGeometry()
            return (g.left(), g.top(), g.right(), g.bottom())

        def _place(self):
            idx = type(self)._active.index(self) if self in type(self)._active else 0
            x, y = toast_position(idx, self.width(), self.height(), self._screen_bounds())
            self._target = (x, y)
            self.move(x + 60, y)  # slide-in start; _tick eases to target

        def _tick(self):
            elapsed = time.monotonic() - self._t0
            if elapsed >= self._dur:
                self._finish()
                return
            u = min(1.0, elapsed / 0.28)
            ease = 1 - (1 - u) ** 3
            tx, ty = self._target
            self.move(int(tx + (1 - ease) * 60), ty)
            fade_out = min(1.0, max(0.0, (self._dur - elapsed) / 0.4))
            self.setWindowOpacity(min(1.0, elapsed / 0.15) * fade_out)
            self.update()

        def _finish(self):
            self._timer.stop()
            if self in type(self)._active:
                type(self)._active.remove(self)
            self.hide()
            self.close()
            self.deleteLater()
            # restack survivors upward
            for i, t in enumerate(list(type(self)._active)):
                t._place()

        def closeEvent(self, e):
            self._timer.stop()
            if self in type(self)._active:
                type(self)._active.remove(self)
            super().closeEvent(e)

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            fill, border, text_c = bubble_colors(self._dark)
            w, h = self.width(), self.height()
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(QColor(30, 25, 18, 40)))
            p.drawRoundedRect(QRectF(3, 6, w - 6, h - 6), 16, 16)
            _tf = bubble_fill(self._dark, 245)
            p.setBrush(QBrush(_tf)); p.setPen(QPen(QColor(border), 1.0))
            p.drawRoundedRect(QRectF(2, 2, w - 4, h - 8), 16, 16)
            p.setPen(QColor(text_c)); p.setFont(QFont("Segoe UI Emoji", 20))
            try:
                from .icons import icon_pixmap
                pm = icon_pixmap(str(self._icon), 22, text_c)
                p.drawPixmap(21, 17, pm)
            except Exception:
                p.drawText(QRectF(12, 8, 40, 40), Qt.AlignmentFlag.AlignCenter, "")
            p.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
            p.drawText(QRectF(56, 10, w - 68, 22), self._title)
            p.setFont(QFont("Segoe UI", 10))
            fm = QFontMetrics(p.font())
            lines = wrap_text(self._msg, p.font(), max_w=w - 72)
            y = 36 + fm.ascent()
            for line in lines[:3]:
                p.drawText(QPointF(56, y), line)
                y += fm.lineSpacing()
            p.end()
else:  # pragma: no cover
    SpeechBubbleWindow = None  # type: ignore
    ToastNotification = None  # type: ignore
