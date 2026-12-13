"""VPet brand mark: a botanical-sage squircle with a warm alabaster
companion silhouette.  Vector-drawn with QPainterPath so it is crisp at
every DPI, and exported to docs/logo.png + multi-size asset/vpet.ico.
"""
from __future__ import annotations

import logging
import struct
from pathlib import Path

logger = logging.getLogger(__name__)

SAGE = "#4F7D45"
SAGE_DEEP = "#3E6737"
ALABASTER = "#FAF6EE"

_CACHE = {}


def _companion_path(w, h):
    """Sitting companion silhouette: head, ears, body, tail, paw.

    Every part is united explicitly (no overlapping sub-paths), so the
    silhouette is one clean shape with no even-odd holes.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPainterPath

    def ellipse(x, y, ww, hh):
        path = QPainterPath()
        path.addEllipse(w * x, h * y, w * ww, h * hh)
        return path

    body = ellipse(0.27, 0.44, 0.46, 0.44)
    head = ellipse(0.30, 0.22, 0.40, 0.36)

    left = QPainterPath()
    left.moveTo(w * 0.30, h * 0.32)
    left.lineTo(w * 0.34, h * 0.14)
    left.lineTo(w * 0.45, h * 0.28)
    left.closeSubpath()

    right = QPainterPath()
    right.moveTo(w * 0.70, h * 0.32)
    right.lineTo(w * 0.66, h * 0.14)
    right.lineTo(w * 0.55, h * 0.28)
    right.closeSubpath()

    tail = QPainterPath()
    tail.moveTo(w * 0.27, h * 0.70)
    tail.cubicTo(w * 0.10, h * 0.72, w * 0.08, h * 0.52, w * 0.18, h * 0.50)
    tail.cubicTo(w * 0.13, h * 0.62, w * 0.20, h * 0.66, w * 0.28, h * 0.62)
    tail.closeSubpath()

    path = body.united(head).united(left).united(right).united(tail)
    path.setFillRule(Qt.FillRule.WindingFill)
    return path


def emblem_pixmap(size=128):
    """Rendered brand emblem (transparent background)."""
    size = max(16, int(size))
    if size in _CACHE:
        return _CACHE[size]
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap

    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    inset = size * 0.045
    box = QRectF(inset, inset, size - 2 * inset, size - 2 * inset)
    radius = size * 0.245
    squircle = QPainterPath()
    squircle.addRoundedRect(box, radius, radius)
    grad = QLinearGradient(box.topLeft(), box.bottomRight())
    grad.setColorAt(0.0, QColor(SAGE))
    grad.setColorAt(1.0, QColor(SAGE_DEEP))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawPath(squircle)

    # companion silhouette, clipped inside the squircle
    p.save()
    p.setClipPath(squircle)
    cw = size * 0.60
    ch = size * 0.62
    cx = (size - cw) / 2.0
    cy = size * 0.235
    p.translate(cx, cy)
    p.setBrush(QColor(ALABASTER))
    p.setPen(Qt.PenStyle.NoPen)
    companion = _companion_path(cw, ch)
    companion.setFillRule(Qt.FillRule.WindingFill)
    p.drawPath(companion)
    # eyes + nose knock-outs
    p.setBrush(QColor(SAGE_DEEP))
    eye = max(1.0, size * 0.028)
    p.drawEllipse(QRectF(cw * 0.40, ch * 0.36, eye, eye))
    p.drawEllipse(QRectF(cw * 0.55, ch * 0.36, eye, eye))
    p.restore()
    p.end()
    _CACHE[size] = pm
    return pm


def brand_icon():
    from PyQt6.QtGui import QIcon
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(emblem_pixmap(size))
    return icon


def png_bytes(pixmap):
    from PyQt6.QtCore import QBuffer, QIODevice
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return data


def write_logo(path, size=512):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    emblem_pixmap(int(size)).save(str(path), "PNG")
    return path


def write_ico(path, sizes=(16, 24, 32, 48, 64, 128, 256)):
    """Multi-size PNG-compressed ICO (Windows Vista+)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blobs = [(int(s), png_bytes(emblem_pixmap(int(s)))) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(blobs))
    offset = len(header) + 16 * len(blobs)
    directory = b""
    payload = b""
    for size, blob in blobs:
        dim = 0 if size >= 256 else size
        directory += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32,
                                 len(blob), offset + len(payload))
        payload += blob
    path.write_bytes(header + directory + payload)
    return path


def ensure_assets(root=None):
    """Create docs/logo.png and asset/vpet.ico if the app can write them."""
    try:
        root = Path(root) if root is not None else Path(__file__).resolve().parent.parent
        logo = root / "docs" / "logo.png"
        ico = root / "asset" / "vpet.ico"
        if not logo.exists():
            write_logo(logo)
        if not ico.exists():
            write_ico(ico)
        return logo, ico
    except OSError:
        logger.debug("brand assets not writable", exc_info=True)
        return None, None
