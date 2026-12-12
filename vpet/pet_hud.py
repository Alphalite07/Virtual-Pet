"""Floating pet mini-HUD: name/mood/bond pill, 2x2 stat bars, and a
one-click action pill bar.  Appears on hover (250 ms) or pet click,
anchored above the pet with screen-edge flipping; never takes keyboard
focus (mouse-only, WindowDoesNotAcceptFocus)."""
from __future__ import annotations
import logging, time

logger = logging.getLogger(__name__)

try:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QBrush, QColor, QPainter
    from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
    from .bubbles import bubble_position
    from .icons import set_button_icon
    from .theme import LIGHT as _L, DARK as _D

    class StatBar(QWidget):
        def __init__(self, color="#6DA34D"):
            super().__init__()
            self.setFixedHeight(8)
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
            p.setBrush(QBrush(QColor(self.color.red(), self.color.green(), self.color.blue(), 45)))
            p.drawRoundedRect(0, 0, w, h, 4, 4)
            fw = int(w * self.value / 100.0)
            if fw >= 6:
                p.setBrush(QBrush(self.color))
                p.drawRoundedRect(0, 0, fw, h, 4, 4)
            p.end()

    class PetHUD(QWidget):
        ACTIONS = [("feed", "Feed"), ("play", "Play"), ("laser", "Laser"),
                   ("tricks", "Tricks"), ("talk", "Talk"), ("gif", "GIF"),
                   ("journal", "Journal"), ("customize", "Edit")]
        ACTION_ICONS = {"feed": "bowl", "play": "ball", "laser": "laser",
                        "tricks": "sparkles", "talk": "chat", "gif": "video",
                        "journal": "book", "customize": "pencil"}

        def __init__(self):
            super().__init__(None, Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint
                             | Qt.WindowType.Tool
                             | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setObjectName("petHud")
            self.visible_now = False
            self.on_action = None   # callable(action_key)
            self._fade_t0 = 0.0
            self._fade_dir = 1
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._fade_tick)
            self._timer.setInterval(33)

            card = QFrame(self); card.setObjectName("hudCard")
            outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(card)
            lay = QVBoxLayout(card); lay.setContentsMargins(14, 10, 14, 12); lay.setSpacing(8)

            head = QHBoxLayout()
            self.name_label = QLabel("Pet")
            self.name_label.setObjectName("h2")
            self.mood_label = QLabel("😊")
            self.mood_label.setObjectName("badge")
            self.bond_label = QLabel("Bond Lv 1")
            self.bond_label.setObjectName("badge")
            head.addWidget(self.name_label); head.addWidget(self.mood_label)
            head.addStretch(1); head.addWidget(self.bond_label)
            lay.addLayout(head)

            self.bars = {}
            grid = QHBoxLayout(); grid.setSpacing(14)
            for col, keys in enumerate((("hunger", "energy"), ("happiness", "affection"))):
                cell = QVBoxLayout(); cell.setSpacing(4)
                for key in keys:
                    lbl = QLabel({"hunger": "🍗 Hunger", "energy": "⚡ Energy",
                                  "happiness": "♥ Happy", "affection": "💗 Affection"}[key])
                    lbl.setObjectName("hint")
                    bar = StatBar("#E8A33D" if key == "hunger" else "#6DA34D")
                    cell.addWidget(lbl); cell.addWidget(bar)
                    self.bars[key] = bar
                grid.addLayout(cell)
            lay.addLayout(grid)

            row = QHBoxLayout(); row.setSpacing(6)
            self._action_row = row
            self.action_buttons = {}
            for key, label in self.ACTIONS:
                b = QPushButton(label)
                b.setObjectName("pillBtn")
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.clicked.connect(lambda _=False, k=key: self.on_action(k) if self.on_action else None)
                row.addWidget(b)
                self.action_buttons[key] = b
            lay.addLayout(row)
            self._apply_card_style(False)

        def _apply_card_style(self, dark):
            if getattr(self, "_style_dark", None) is bool(dark):
                return  # refresh() runs per-tick; don't churn stylesheets
            self._style_dark = bool(dark)
            c = _D if dark else _L
            _rgb = QColor(c["card"])
            _glass = f"rgba({_rgb.red()},{_rgb.green()},{_rgb.blue()},238)"
            for _k, _ic in self.ACTION_ICONS.items():
                if _k in self.action_buttons:
                    set_button_icon(self.action_buttons[_k], _ic, 15, c["text"])
            self.setStyleSheet(
                f"QFrame#hudCard {{ background: {_glass}; border: 1px solid {c['border']};"
                f" border-radius: 16px; }}"
                f"QLabel#badge {{ background: {c['button']}; border: 1px solid {c['border']};"
                f" border-radius: 9px; padding: 2px 8px; font-size: 11px; font-weight: 600; }}"
                f"QPushButton#pillBtn {{ background: {c['button']}; border: 1px solid {c['border']};"
                f" border-radius: 12px; padding: 5px 9px; font-size: 11px; }}"
                f"QPushButton#pillBtn:hover {{ background: {c['button_hover']}; }}")

        def set_signature_action(self, label, icon_name="sparkles"):
            """Species signature move button (Roar, Chomp, Swim Spin…)."""
            if getattr(self, "_signature_btn", None) is not None:
                self._signature_btn.deleteLater()
            b = QPushButton(label)
            b.setObjectName("pillBtn")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            try:
                from .icons import set_button_icon as _sbi
                _sbi(b, icon_name, 15, "#6DA34D")
            except Exception:
                pass
            b.clicked.connect(lambda _=False: self.on_action("signature") if self.on_action else None)
            self._action_row.insertWidget(self._action_row.count(), b)
            self._signature_btn = b
            return b

        # ---------------------------------------------------------- data/visibility
        def refresh(self, name, mood_emoji, bond_level, stats, dark=False, laser_on=False):
            self.name_label.setText(name)
            self.mood_label.setText(mood_emoji)
            self.bond_label.setText(f"Bond Lv {bond_level}")
            for key, bar in self.bars.items():
                bar.set_value(stats.get(key, 50))
            self._apply_card_style(dark)
            self.action_buttons["laser"].setText("Laser ON" if laser_on else "Laser")
            self.action_buttons["laser"].setChecked(False)

        def place_above(self, pet_rect, bounds):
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
