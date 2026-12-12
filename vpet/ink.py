"""Tapered brush-ink stroker + vintage cel-gouache shading helpers.

Classic hand-drawn cel look: contours are not uniform digital strokes.
Each contour is converted into a *filled ribbon* whose width swells and
thins along its length — thick (2.6-3.2 units in pet-canvas space) on
shadow undersides, weight-bearing paws and jawlines; delicate (0.8-1.2)
on lit crowns, snout bridges and fur tufts.  Warm charcoal-sepia ink
``#2B211C`` throughout, matching the Xerox pencil-and-ink warmth of
1960s-90s Disney features.

All functions operate in whatever user space the painter currently has
(the pet canvas in renderer.draw_pet).  Widths are in those units.
"""
from __future__ import annotations
import math
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen

INK = QColor("#2B211C")
INK_SOFT = QColor("#4A382C")


def C(hexs, darker=100, alpha=None):
    c = QColor(hexs) if isinstance(hexs, str) else QColor(hexs)
    if darker != 100:
        c = c.darker(darker)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


# ------------------------------------------------------------------ curves
def catmull(points, closed=False, samples=6):
    """Sample a Catmull-Rom spline through points -> dense polyline.

    Endpoints are duplicated (or wrapped when closed) so the curve passes
    through every control point with smooth tangents — the backbone of
    the unified organic silhouette (no polygon corners, no ellipse arcs).
    """
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        return pts
    if closed:
        ext = [pts[-1]] + pts + [pts[0], pts[1]]
    else:
        ext = [pts[0]] + pts + [pts[-1]]
    out = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        for s in range(samples):
            u = s / samples
            u2, u3 = u * u, u * u * u
            out.append((
                0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * u +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * u2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * u3),
                0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * u +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * u2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * u3),
            ))
    out.append(ext[-2] if closed else ext[-2])
    return out


def smooth_path(points, closed=True, samples=6):
    """QPainterPath through a Catmull-Rom spline of the control points."""
    pts = catmull(points, closed=closed, samples=samples)
    path = QPainterPath()
    if not pts:
        return path
    path.moveTo(*pts[0])
    for pt in pts[1:]:
        path.lineTo(*pt)
    if closed:
        path.closeSubpath()
    return path


def _normals(pts, closed=False):
    """Per-point unit normals (left of travel direction)."""
    n = len(pts)
    out = []
    for i in range(n):
        if closed:
            prev, nxt = pts[(i - 1) % n], pts[(i + 1) % n]
        else:
            prev = pts[max(0, i - 1)]
            nxt = pts[min(n - 1, i + 1)]
        tx, ty = nxt[0] - prev[0], nxt[1] - prev[1]
        ln = math.hypot(tx, ty) or 1.0
        out.append((-ty / ln, tx / ln))
    return out


def ribbon_path(points, widths, closed=False):
    """Filled thick-to-thin ribbon polygon along a polyline.

    ``widths`` is a per-point half-width list (same length as points).
    Ends taper naturally when the caller drives widths to 0 there.
    """
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        return QPainterPath()
    nrms = _normals(pts, closed)
    left, right = [], []
    for (x, y), (nx, ny), w in zip(pts, nrms, widths):
        left.append((x + nx * w, y + ny * w))
        right.append((x - nx * w, y - ny * w))
    path = QPainterPath()
    path.moveTo(*left[0])
    for pt in left[1:]:
        path.lineTo(*pt)
    for pt in reversed(right):
        path.lineTo(*pt)
    path.closeSubpath()
    return path


# ------------------------------------------------------------------ strokes
def _fill(painter, path, color):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(color))
    painter.drawPath(path)


def tapered_stroke(painter, points, w_start, w_end, color=INK, closed=False,
                   samples=6, smooth=True, end_taper=0.18, swell=1.0,
                   light_from=(-0.45, -0.89)):
    """Hand-inked stroke: filled ribbon with width modulation.

    Thickness swells where the contour turns toward the shadow side
    (downward-facing tangent) and thins on lit tops; open strokes taper
    to points at both ends (brush lift-off), closed contours do not.
    ``light_from`` is the direction *toward* the light in screen space.
    """
    if len(points) < 2:
        return
    pts = catmull(points, closed=closed, samples=samples) if smooth else \
        [(float(x), float(y)) for x, y in points]
    n = len(pts)
    if n < 2:
        return
    widths = []
    lx, ly = light_from
    for i, (x, y) in enumerate(pts):
        if closed:
            prev, nxt = pts[(i - 1) % n], pts[(i + 1) % n]
        else:
            prev = pts[max(0, i - 1)]
            nxt = pts[min(n - 1, i + 1)]
        tx, ty = nxt[0] - prev[0], nxt[1] - prev[1]
        ln = math.hypot(tx, ty) or 1.0
        tx, ty = tx / ln, ty / ln
        # facing the light (tangent running toward it) -> delicate line;
        # running away/downhill -> loaded brush, thicker line
        facing = tx * lx + ty * ly            # +1 lit run, -1 shadow run
        u = i / max(1, n - 1)
        w = (w_start + (w_end - w_start) * u)
        w *= (0.82 - 0.30 * facing) * swell   # 0.52x .. 1.12x
        if not closed and end_taper > 0:
            e = min(u, 1.0 - u) / max(0.001, end_taper)
            w *= max(0.02, min(1.0, e)) ** 0.7
        widths.append(max(0.03, w * 0.5))     # half-width for the ribbon
    _fill(painter, ribbon_path(pts, widths, closed), color)


def contour_stroke(painter, points, w_base=2.4, color=INK, samples=5,
                   underside_boost=1.55, crown_thin=0.55):
    """Variable-width ink contour around a closed silhouette.

    Width is driven by the *outward* normal of each contour point:
    undersides/jawlines/paws (normal pointing down/forward-down) get the
    loaded brush, lit crowns and snout bridges get the fine nib.  The
    ribbon is centred on the edge so the filled silhouette underneath
    keeps its exact outline.
    """
    pts = catmull(points, closed=True, samples=samples)
    n = len(pts)
    if n < 4:
        return
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    widths = []
    for i, (x, y) in enumerate(pts):
        ox, oy = x - cx, y - cy
        ln = math.hypot(ox, oy) or 1.0
        ox, oy = ox / ln, oy / ln                      # outward-ish normal
        # down-facing (underside/jaw) -> thick; up-facing (crown) -> thin;
        # forward-facing weight-bearing edges (chest, paw fronts) -> mid+
        f = 1.0 + (underside_boost - 1.0) * max(0.0, oy) \
            - (1.0 - crown_thin) * max(0.0, -oy) \
            + 0.18 * max(0.0, ox) * max(0.0, oy)
        widths.append(max(0.12, w_base * f * 0.5))
    _fill(painter, ribbon_path(pts, widths, closed=True), color)


def shadow_line(painter, points, w=1.1, color=None, samples=5):
    """Thin soft interior contour line (cheek crease, joint fold...)."""
    tapered_stroke(painter, points, w, w,
                   color=color or QColor(INK_SOFT.red(), INK_SOFT.green(),
                                         INK_SOFT.blue(), 150),
                   samples=samples, end_taper=0.3)


# ------------------------------------------------------------- cel shading
def cel_shadow(painter, clip_path, band_points, depth_col, alpha=88):
    """Warm sepia cel-shadow band clipped inside a silhouette.

    ``band_points`` is a closed polygon hugging the shadow side (e.g. the
    underside strip); the caller sets the clip to the silhouette path.
    Painters shadow is left as found (caller manages save/clip).
    """
    col = QColor(depth_col)
    col.setAlpha(alpha)
    _fill(painter, smooth_path(band_points, closed=True, samples=4), col)


def rim_light(painter, points, width=2.6, color=None, samples=5):
    """Warm cream rim crescent along a lit contour (open polyline)."""
    c = color or QColor(255, 240, 214, 130)
    tapered_stroke(painter, points, width, width * 0.55, color=c,
                   samples=samples, end_taper=0.35, swell=0.8,
                   light_from=(0.45, -0.89))


def drybrush(painter, p1, p2, color, width=1.0):
    """One short dry-brush fur stroke between two points."""
    tapered_stroke(painter, [p1, p2], width, width * 0.4, color=color,
                   samples=2, smooth=False, end_taper=0.4)
