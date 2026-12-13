"""Floating pet mini-HUD: a slim frosted capsule with icon actions.

Appears on hover (250 ms) or pet click, anchored above the pet with
screen-edge flipping; never takes keyboard focus (mouse-only,
WindowDoesNotAcceptFocus).  Custom-painted so it re-themes live and never
shows a grey QLabel strip.
"""
from __future__ import annotations
import logging, time

logger = logging.getLogger(__name__)

try:
    from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
    from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
    from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit,
                                 QPushButton, QVBoxLayout, QWidget)
    from .bubbles import bubble_position
    from .icons import icon_pixmap, set_button_icon
    from .theme import colors

    _MOOD_COLORS = {
        "happy": "#6FA563", "content": "#6FA563", "settled": "#8A8D93",
        "sleepy": "#8A8D93", "hungry": "#C08A3E", "tired": "#8A8D93",
        "petted": "#C4674F", "playful": "#4F7D45",
    }

    class StatBar(QWidget):
        """Kept for API compatibility (used by the stat readouts)."""

        def __init__(self, color="#4F7D45"):
            super().__init__()
            self.setFixedHeight(4)
            self.value = 50.0
            self.color = QColor(color)

        def set_value(self, v):
            self.value = max(0.0, min(100.0, float(v)))
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(self.color.red(), self.color.green(),
                                     self.color.blue(), 45)))
            p.drawRoundedRect(0, 0, w, h, 2, 2)
            fw = int(w * self.value / 100.0)
            if fw >= 4:
                p.setBrush(QBrush(self.color))
                p.drawRoundedRect(0, 0, fw, h, 2, 2)
            p.end()

    class MoodDot(QWidget):
        def __init__(self):
            super().__init__()
            self.setFixedSize(8, 8)
            self.color = QColor(_MOOD_COLORS["content"])

        def set_mood(self, mood):
            key = str(mood or "").strip().lower()
            self.color = QColor(_MOOD_COLORS.get(key, "#8A8D93"))
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.color)
            p.drawEllipse(QRectF(0.0, 0.0, float(self.width()), float(self.height())))
            p.end()

    class PetHUD(QWidget):
        # key, tooltip, icon
        ACTIONS = [("feed", "Feed", "bowl"), ("play", "Play", "ball"),
                   ("laser", "Laser", "laser"), ("hub", "Open Hub", "home")]
        ACTION_ICONS = {"feed": "bowl", "play": "ball", "laser": "laser",
                        "hub": "home"}

        def __init__(self):
            # Focus is allowed only for the Quick-Chat field: the window is
            # shown without activating, so hover/pass-by never steals typing
            # from another app.  A real click into the pill activates it.
            super().__init__(None, Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint
                             | Qt.WindowType.Tool)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setObjectName("petHud")
            self.visible_now = False
            self.on_action = None   # callable(action_key)
            self.on_chat = None     # callable(text) — Quick-Chat pill
            self._fade_t0 = 0.0
            self._fade_dir = 1
            self._dark = False
            self._laser_on = False
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._fade_tick)
            self._timer.setInterval(33)

            outer = QVBoxLayout(self)
            outer.setContentsMargins(14, 10, 14, 12)
            self._card = QFrame(self)
            self._card.setObjectName("hudCard")
            lay = QHBoxLayout(self._card)
            lay.setContentsMargins(12, 8, 10, 8); lay.setSpacing(9)

            self._mood_dot = MoodDot()
            lay.addWidget(self._mood_dot)
            self.name_label = QLabel("Pet")
            f = QFont("Segoe UI", 10)
            f.setWeight(QFont.Weight.DemiBold)
            self.name_label.setFont(f)
            self.mood_label = QLabel("Content")
            self.mood_label.setObjectName("micro")
            self.bond_label = QLabel("Lv 1")
            self.bond_label.setObjectName("micro")
            names = QVBoxLayout(); names.setSpacing(0)
            names.addWidget(self.name_label)
            row = QHBoxLayout(); row.setSpacing(6)
            row.addWidget(self.mood_label); row.addWidget(self.bond_label)
            names.addLayout(row)
            lay.addLayout(names)
            lay.addSpacing(4)

            self._action_row = QHBoxLayout(); self._action_row.setSpacing(4)
            self.action_buttons = {}
            for key, tip, icon_name in self.ACTIONS:
                b = QPushButton()
                b.setObjectName("titleBtn")
                b.setFixedSize(28, 28)
                b.setToolTip(tip)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.clicked.connect(lambda _=False, k=key: self._fire(k))
                lay.addWidget(b)
                self.action_buttons[key] = b
                self.action_buttons[key].setProperty("iconName", icon_name)
            # quick-chat pill: hidden on plain hover, revealed on pet click
            self.chat_row = QWidget(self._card)
            chat_lay = QHBoxLayout(self.chat_row)
            chat_lay.setContentsMargins(0, 0, 0, 0)
            chat_lay.setSpacing(4)
            self.chat_input = QLineEdit()
            self.chat_input.setObjectName("hudChat")
            self.chat_input.setFixedSize(196, 27)
            self.chat_input.setPlaceholderText("Talk to your pet…")
            self.chat_input.returnPressed.connect(self._send_chat)
            self.chat_send = QPushButton()
            self.chat_send.setObjectName("titleBtn")
            self.chat_send.setFixedSize(27, 27)
            self.chat_send.setToolTip("Send (Enter)")
            self.chat_send.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.chat_send.clicked.connect(self._send_chat)
            chat_lay.addWidget(self.chat_input)
            chat_lay.addWidget(self.chat_send)
            self.chat_row.hide()
            lay.addWidget(self.chat_row)

            # hidden stat readouts keep the public API stable
            self.bars = {}
            for key in ("hunger", "energy", "happiness", "affection"):
                bar = StatBar()
                bar.setParent(self)
                bar.hide()
                self.bars[key] = bar

            self._signature_btn = None
            outer.addWidget(self._card)
            self.setLayout(outer)
            self._apply_theme(False)

        def _fire(self, key):
            if self.on_action is not None:
                self.on_action(key)

        # ------------------------------------------------------- quick chat
        @property
        def chat_open(self):
            return bool(self.chat_row.isVisible())

        def reveal_chat(self, focus=False):
            """Show the inline chat pill; `focus` gives it the keyboard."""
            self.chat_row.show()
            self.adjustSize()
            if focus:
                self.activateWindow()
                self.raise_()
                self.chat_input.setFocus(Qt.FocusReason.MouseFocusReason)

        def hide_chat(self):
            self.chat_input.clear()
            if self.chat_input.hasFocus():
                self.clearFocus()
            self.chat_row.hide()
            self.adjustSize()

        def _send_chat(self):
            text = self.chat_input.text().strip()
            if not text:
                return
            self.chat_input.clear()
            cb = self.on_chat
            if cb is not None:
                try:
                    cb(text)
                except Exception:
                    logger.exception("quick chat failed")
            self.chat_input.setFocus(Qt.FocusReason.OtherFocusReason)

        def keyPressEvent(self, e):
            if e.key() == Qt.Key.Key_Escape:
                self.hide_chat()
                self.hide_animated()
                e.accept()
                return
            super().keyPressEvent(e)

        def event(self, e):
            if e.type() == QEvent.Type.WindowDeactivate and self.chat_open:
                # clicking away from the pet app dismisses the chat cleanly
                self.hide_chat()
                self.hide_animated()
            return super().event(e)

        def _apply_theme(self, dark):
            self._dark = bool(dark)
            c = colors(self._dark)
            for key, btn in self.action_buttons.items():
                icon = self.ACTION_ICONS.get(key, "paw")
                color = c["text"]
                if key == "laser" and self._laser_on:
                    color = c["accent"]
                try:
                    set_button_icon(btn, icon, 15, color)
                except Exception:
                    pass
            if self._signature_btn is not None:
                try:
                    set_button_icon(self._signature_btn, "sparkles", 15, c["accent"])
                except Exception:
                    pass
            self.name_label.setStyleSheet(f"background: transparent; color: {c['text']};")
            self.mood_label.setStyleSheet(f"background: transparent; color: {c['sub']};"
                                          f" font-size: 10px;")
            self.bond_label.setStyleSheet(f"background: transparent; color: {c['sub']};"
                                          f" font-size: 10px;")
            self.chat_input.setStyleSheet(
                f"QLineEdit#hudChat {{ background: {c['bg']}; color: {c['text']};"
                f" border: 1px solid {c['border']}; border-radius: 13px;"
                f" padding: 2px 11px; font-size: 12px;"
                f" selection-background-color: {c['accent_soft']}; }}")
            try:
                set_button_icon(self.chat_send, "send", 14, c["sub"])
            except Exception:
                pass
            self._card.setStyleSheet(
                f"QFrame#hudCard {{ background: {c['card']}; border: 1px solid {c['hairline']};"
                f" border-radius: 14px; }}"
                f"QPushButton {{ background: transparent; border: none; border-radius: 7px; }}"
                f"QPushButton:hover {{ background: {c['button_hover']}; }}")
            self.update()

        def theme_changed(self, dark):
            self._apply_theme(dark)

        def set_signature_action(self, label, icon_name="sparkles"):
            """Species signature move button (Roar, Chomp, Swim Spin…)."""
            if self._signature_btn is not None:
                self._signature_btn.deleteLater()
            b = QPushButton()
            b.setObjectName("titleBtn")
            b.setFixedSize(28, 28)
            b.setToolTip(label)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False: self._fire("signature"))
            self._action_row_count = self._action_row.count()
            self._card.layout().insertWidget(self._card.layout().count() - 2, b)
            self._signature_btn = b
            self._apply_theme(self._dark)
            return b

        # ---------------------------------------------------------- data/visibility
        def refresh(self, name, mood, bond_level, stats, dark=False, laser_on=False):
            placeholder = f"Talk to {name}…"
            if self.chat_input.placeholderText() != placeholder:
                self.chat_input.setPlaceholderText(placeholder)
            self.name_label.setText(name)
            self.mood_label.setText(str(mood).capitalize())
            self._mood_dot.set_mood(mood)
            self.bond_label.setText(f"· Bond Lv {bond_level}")
            for key, bar in self.bars.items():
                bar.set_value(stats.get(key, 50))
            was_laser = self._laser_on
            self._laser_on = bool(laser_on)
            if self._dark is not bool(dark) or was_laser != self._laser_on:
                self._apply_theme(dark)
            elif self._laser_on:
                self.action_buttons["laser"].setToolTip("Laser ON — click to stop")
            else:
                self.action_buttons["laser"].setToolTip("Laser pointer")

        def place_above(self, pet_rect, bounds):
            self.adjustSize()
            x, y, _tx, _below = bubble_position(self.width(), self.height(), pet_rect, bounds)
            self.move(int(x), int(y))

        def show_animated(self):
            self.visible_now = True
            self._fade_dir = 1
            self._fade_t0 = time.monotonic()
            self.setWindowOpacity(0.0)
            self.show()
            if not self._timer.isActive():
                self._timer.start()

        def hide_now(self):
            self._timer.stop()
            self.visible_now = False
            self.hide_chat()
            self.setWindowOpacity(1.0)
            self.hide()

        def hide_animated(self):
            if not self.visible_now:
                return
            self._fade_dir = -1
            self._fade_t0 = time.monotonic()
            if not self._timer.isActive():
                self._timer.start()

        def _fade_tick(self):
            elapsed = time.monotonic() - self._fade_t0
            if self._fade_dir > 0:
                op = min(1.0, elapsed / 0.18)
                self.setWindowOpacity(op)
                if op >= 1.0:
                    self._timer.stop()
            else:
                op = max(0.0, 1.0 - elapsed / 0.15)
                self.setWindowOpacity(op)
                if op <= 0.0:
                    self._timer.stop()
                    self.visible_now = False
                    self.hide()

        def closeEvent(self, e):
            self._timer.stop()
            self.visible_now = False
            super().closeEvent(e)
except Exception:  # pragma: no cover
    PetHUD = None  # type: ignore
    StatBar = None  # type: ignore
