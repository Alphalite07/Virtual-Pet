"""Placeable desktop furniture props (bed / bowls / toy basket / post).

Translucent, focus-less windows drawn in the cel style, draggable when
unlocked, persisted to pets.json settings by the manager.  Pets navigate
to them autonomously (sleep in the bed, snack at the bowls, play at the
basket, groom at the post).
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

KINDS = {
    "bed": ("Cozy Pet Bed", "#E8A0B4"),
    "bowls": ("Food & Water Bowls", "#7FB3D9"),
    "basket": ("Toy Basket", "#D9A45B"),
    "post": ("Scratching Post", "#B08968"),
}
COLOR_CYCLE = ["#E8A0B4", "#7FB3D9", "#A8D8A8", "#F5D54D", "#C3A6E8", "#FF9E7A"]
SIZES = {"bed": (150, 84), "bowls": (110, 72), "basket": (92, 84), "post": (72, 120)}


def sanitize_furniture(raw):
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict) or item.get("kind") not in KINDS:
            continue
        try:
            x, y = float(item.get("x", 100)), float(item.get("y", 100))
        except (TypeError, ValueError):
            continue
        out.append({"kind": item["kind"], "x": x, "y": y,
                    "color": str(item.get("color") or KINDS[item["kind"]][1]),
                    "locked": bool(item.get("locked", False)),
                    "click_through": bool(item.get("click_through", False))})
    return out


try:
    from PyQt6.QtCore import Qt, QPointF
    from PyQt6.QtGui import QBrush, QColor, QPainter, QPen
    from PyQt6.QtWidgets import QMenu, QWidget

    class FurnitureWindow(QWidget):
        def __init__(self, manager, spec):
            super().__init__(None, Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint
                             | Qt.WindowType.Tool
                             | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.manager = manager
            self.kind = spec["kind"]
            self.color = spec.get("color") or KINDS[self.kind][1]
            self.locked = bool(spec.get("locked", False))
            self.click_through = bool(spec.get("click_through", False))
            w, h = SIZES[self.kind]
            self.setFixedSize(w, h)
            self._xf, self._yf = float(spec.get("x", 100)), float(spec.get("y", 100))
            self._drag_off = None
            self._apply_click_through()
            self.move(int(self._xf), int(self._yf))

        # ------------------------------------------------------------ persistence
        def to_spec(self):
            return {"kind": self.kind, "x": int(self._xf), "y": int(self._yf),
                    "color": self.color, "locked": self.locked,
                    "click_through": self.click_through}

        def rect_tuple(self):
            return (int(self._xf), int(self._yf), self.width(), self.height())

        def center(self):
            return QPointF(self._xf + self.width() / 2, self._yf + self.height() / 2)

        def anchor_point(self):
            """Where a pet stands to use this prop (bottom-center-ish)."""
            return QPointF(self._xf + self.width() / 2,
                           self._yf + self.height() * 0.62)

        # ------------------------------------------------------------ interaction
        def _apply_click_through(self):
            flags = self.windowFlags()
            want = Qt.WindowType.WindowTransparentForInput
            if self.click_through and not (flags & want):
                flags |= want
            elif not self.click_through:
                flags &= ~want
            self.setWindowFlags(flags)
            self.show()

        def mousePressEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton and not self.locked:
                self._drag_off = e.globalPosition().toPoint() - self.pos()
            e.accept()

        def mouseMoveEvent(self, e):
            if self._drag_off is not None and e.buttons() & Qt.MouseButton.LeftButton:
                pos = e.globalPosition().toPoint() - self._drag_off
                self._xf, self._yf = float(pos.x()), float(pos.y())
                self.move(pos)
            e.accept()

        def mouseReleaseEvent(self, e):
            self._drag_off = None
            if self.manager is not None and hasattr(self.manager, "save_furniture"):
                self.manager.save_furniture()
            e.accept()

        def contextMenuEvent(self, e):
            m = QMenu(self)
            act_lock = m.addAction("🔒 Locked" if self.locked else "🔓 Lock position")
            act_lock.setCheckable(True); act_lock.setChecked(self.locked)
            act_lock.triggered.connect(lambda on: self._set_locked(on))
            act_ct = m.addAction("👆 Click-through")
            act_ct.setCheckable(True); act_ct.setChecked(self.click_through)
            act_ct.triggered.connect(lambda on: self._set_click_through(on))
            act_color = m.addAction("🎨 Next color")
            act_color.triggered.connect(self._cycle_color)
            m.addSeparator()
            m.addAction("📦 Pack away (remove)", self._pack_away)
            m.exec(e.globalPos())

        def _set_locked(self, on):
            self.locked = bool(on)
            if self.manager is not None and hasattr(self.manager, "save_furniture"):
                self.manager.save_furniture()

        def _set_click_through(self, on):
            self.click_through = bool(on)
            self._apply_click_through()
            if self.manager is not None and hasattr(self.manager, "save_furniture"):
                self.manager.save_furniture()

        def _cycle_color(self):
            idx = COLOR_CYCLE.index(self.color) if self.color in COLOR_CYCLE else -1
            self.color = COLOR_CYCLE[(idx + 1) % len(COLOR_CYCLE)]
            self.update()
            if self.manager is not None and hasattr(self.manager, "save_furniture"):
                self.manager.save_furniture()

        def _pack_away(self):
            if self.manager is not None and hasattr(self.manager, "remove_furniture"):
                self.manager.remove_furniture(self)
            else:
                self.close(); self.deleteLater()

        # ------------------------------------------------------------ drawing
        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()
            main = QColor(self.color)
            dark = main.darker(128)
            light = main.lighter(122)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(40, 30, 20, 46)))
            p.drawEllipse(QPointF(w / 2, h - 7), w * 0.36, 7)  # ground shadow
            if self.kind == "bed":
                p.setBrush(QBrush(main))
                p.drawRoundedRect(8, h - 34, w - 16, 24, 12, 12)          # mattress
                p.setBrush(QBrush(light))
                p.drawRoundedRect(14, h - 40, w - 28, 18, 9, 9)           # blanket top
                p.setBrush(QBrush(QColor("#FFF6E8")))
                p.drawRoundedRect(18, h - 44, int(w * 0.42), 14, 7, 7)    # pillow
                p.setBrush(QBrush(dark))
                p.drawRoundedRect(8, h - 18, w - 16, 8, 4, 4)             # base shadow
            elif self.kind == "bowls":
                for cx, col in ((w * 0.3, main), (w * 0.68, QColor("#9AD1F2"))):
                    p.setBrush(QBrush(col))
                    p.drawEllipse(QPointF(cx, h - 20), 26, 15)            # bowl body
                    p.setBrush(QBrush(light if col == main else QColor("#CDEFFf")))
                    p.drawEllipse(QPointF(cx, h - 26), 22, 7)             # food/water surface
                p.setBrush(QBrush(dark))
                p.drawRect(int(w * 0.18), int(h - 14), int(w * 0.64), 5)
            elif self.kind == "basket":
                p.setBrush(QBrush(main))
                p.drawRoundedRect(10, h - 44, w - 20, 34, 6, 6)
                p.setBrush(QBrush(dark))
                for yy in (h - 36, h - 26, h - 16):
                    p.drawRect(10, yy, w - 20, 3)
                p.setBrush(QBrush(light))
                p.drawEllipse(QPointF(w * 0.42, h - 46), 11, 9)           # toy ball peeking
                p.drawEllipse(QPointF(w * 0.62, h - 48), 9, 8)
                p.setBrush(QBrush(QColor("#E8735A")))
                p.drawRect(int(w * 0.52), int(h - 52), 5, 9)              # yarn stick
            else:  # post
                p.setBrush(QBrush(main))
                p.drawRoundedRect(w / 2 - 9, 12, 18, h - 26, 8, 8)        # post
                p.setBrush(QBrush(dark))
                for yy in range(18, int(h - 20), 12):
                    p.drawRect(int(w / 2 - 9), yy, 18, 3)                 # rope wraps
                p.setBrush(QBrush(light))
                p.drawEllipse(QPointF(w / 2, 12), 17, 8)                  # top cap
                p.setBrush(QBrush(dark))
                p.drawRoundedRect(8, h - 14, w - 16, 8, 4, 4)             # base
            if self.locked:
                p.setPen(QColor(90, 80, 70, 180))
                p.setFont(p.font())
                p.drawText(QPointF(4, 14), "🔒")
            p.end()
except Exception:  # pragma: no cover
    import logging as _lg
    _lg.getLogger(__name__).exception("furniture unavailable")
    FurnitureWindow = None  # type: ignore
