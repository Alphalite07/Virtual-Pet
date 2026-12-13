"""Auto-keying cel sprite-sheet importer.

Turns any real hand-drawn / AI-generated sprite sheet (solid white,
cream or green background), animated GIF, or folder of PNG frames into
a playable VPet sprite pack — pure Python + Qt ``QImage``, zero new
dependencies.

Pipeline
--------
1. **Background removal**
   * *Corner flood-fill* (default): BFS from the image edges through
     pixels within ``tolerance`` of the corner colour. Interior whites
     (eyes, white-tiger fur, teeth) are enclosed by opaque outlines and
     are never reached, so they survive untouched. A 1px anti-aliased
     soft edge is applied to boundary pixels.
   * *Chroma-key + despill* for bright green / magenta sheets: keys out
     the key colour and pulls the dominant-channel spill off remaining
     edge pixels.
   * *Keep alpha* for sheets that are already transparent.
2. **Frame slicing** — fixed grid (``rows`` x ``cols`` with a per-row
   state assignment) or *auto island detection* (projection
   segmentation: transparent row/column gaps split the sheet into
   separated poses, robust to uneven spacing).
3. **Foot-baseline alignment** — every frame is tight-cropped, then
   placed on a common canvas with its lowest opaque pixel on the same
   floor line and horizontally centred, so the pet never jitters.
4. **Pack writing** — one ``sheet.png`` (rows = states) + ``pack.json``
   in the standard format understood by :mod:`vpet.sprites`, including
   the per-pack ``pixel_art`` scaling flag.
"""
from __future__ import annotations
import ctypes, json, logging, math
from array import array
from collections import deque
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QImageReader, QPainter

from .sprites import PackError, _sanitize_id, _unique_pack_dir, load_pack

logger = logging.getLogger(__name__)

ROW_STATE_DEFAULTS = ["idle", "walk", "sleep", "happy", "eat", "picked",
                      "focus_buddy", "jump"]

# "Classic 4x3 Cel" preset: 3 rows x 4 cols sheets mapped to rich states.
# state -> (sheet_row, sheet_col, frames, extra manifest keys)
PRESET43_MAP = {
    "idle": (0, 0, 4, {"sequence": [0, 0, 0, 1, 0, 2, 3, 0], "fps": 5}),
    "walk": (1, 0, 4, {"fps": 9}),
    "run": (1, 0, 4, {"fps": 13}),
    "swim": (1, 0, 4, {"fps": 9}),
    "play": (2, 0, 1, {}),
    "prowl": (2, 0, 1, {}),
    "stalk": (2, 0, 1, {}),
    "picked": (2, 0, 1, {}),
    "jump": (2, 0, 1, {}),
    "happy": (2, 1, 1, {}),
    "eat": (2, 1, 1, {}),
    "mini_roar": (2, 1, 1, {}),
    "roar": (2, 1, 1, {}),
    "jaw_chomp": (2, 1, 1, {}),
    "breath_puff": (2, 1, 1, {}),
    "petted": (2, 1, 1, {}),
    "focus_buddy": (2, 2, 1, {}),
    "sit": (2, 2, 1, {}),
    "bask": (2, 2, 1, {}),
    "sleep": (2, 3, 1, {}),
}

# pack id (sheet filename stem) -> real breed_id for voice/traits/actions
PRESET_BREED_MAP = {
    "corgi": "corgi", "calico_cat": "calico", "lion_cub": "lion",
    "baby_trex": "mini_trex", "axolotl": "pink_axolotl",
    "white_tiger": "white_tiger", "bengal_tiger": "bengal_tiger",
    "black_panther": "black_panther", "snow_leopard": "snow_leopard",
    "baby_dragon": "baby_dragon", "alligator": "alligator",
    "red_fox": "fox", "arctic_wolf": "arctic_wolf",
    "giant_panda": "giant_panda", "golden_retriever": "golden_retriever",
    "kitsune_fox": "kitsune", "panda": "panda",
}
STATE_CHOICES = ROW_STATE_DEFAULTS + ["run"]
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".apng"}
_MAX_SOURCE = 2048
_MAX_FRAME = 512


# --------------------------------------------------------------------------
# pixel buffer helpers (RGBA8888 via ctypes — fast, no per-pixel Qt calls)
# --------------------------------------------------------------------------
def _to_rgba(img):
    return img.convertToFormat(QImage.Format.Format_RGBA8888)


def _buffer(img):
    """(bytearray RGBA, w, h) — assumes RGBA8888 stride == w*4 (Qt pads to
    4-byte alignment and RGBA8888 has no extra padding)."""
    img = _to_rgba(img)
    w, h = img.width(), img.height()
    raw = ctypes.string_at(int(img.bits()), img.sizeInBytes())
    return bytearray(raw), w, h


def _from_buffer(buf, w, h):
    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    ctypes.memmove(int(img.bits()), bytes(buf), len(buf))
    return img


def _dist2(buf, i, ref):
    dr = buf[i] - ref[0]
    dg = buf[i + 1] - ref[1]
    db = buf[i + 2] - ref[2]
    return dr * dr + dg * dg + db * db


def _corner_ref(buf, w, h):
    """Median colour of corner/edge sample patches (opaque pixels only)."""
    pts = []
    for cx, cy in ((2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3),
                   (w // 2, 2), (w // 2, h - 3), (2, h // 2), (w - 3, h // 2)):
        if 0 <= cx < w and 0 <= cy < h:
            i = (cy * w + cx) * 4
            if buf[i + 3] > 200:
                pts.append((buf[i], buf[i + 1], buf[i + 2]))
    if not pts:
        return (255, 255, 255)
    pts.sort()
    mid = pts[len(pts) // 2]
    return mid


def _is_saturated_key(ref):
    r, g, b = ref
    if g > 140 and g > r + 55 and g > b + 55:
        return "green"
    if r > 140 and b > 140 and g < r - 55 and g < b - 55:
        return "magenta"
    return None


# --------------------------------------------------------------------------
# background removal
# --------------------------------------------------------------------------
def _flood_fill(buf, w, h, ref, tolerance):
    """Remove the edge-connected background matching `ref` (+ soft edge)."""
    tol_d = max(1.0, tolerance * 2.4)
    tol2 = tol_d * tol_d
    examined = bytearray(w * h)
    removed = bytearray(w * h)
    q = deque()

    def seed(x, y):
        idx = y * w + x
        if examined[idx]:
            return
        examined[idx] = 1
        i = idx * 4
        if buf[i + 3] == 0:
            return
        if _dist2(buf, i, ref) <= tol2:
            removed[idx] = 1
            buf[i + 3] = 0
            q.append(idx)

    for x in range(w):
        seed(x, 0)
        seed(x, h - 1)
    for y in range(h):
        seed(0, y)
        seed(w - 1, y)
    while q:
        idx = q.popleft()
        x = idx % w
        y = idx // w
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if nx < 0 or ny < 0 or nx >= w or ny >= h:
                continue
            nidx = ny * w + nx
            if examined[nidx]:
                continue
            examined[nidx] = 1
            i = nidx * 4
            if buf[i + 3] and _dist2(buf, i, ref) <= tol2:
                removed[nidx] = 1
                buf[i + 3] = 0
                q.append(nidx)
    # 1px soft edge: semi-transparent fringe on pixels bordering removed bg
    soft = tol_d * 0.45 + 8.0
    for idx in range(w * h):
        if removed[idx]:
            continue
        x = idx % w
        y = idx // w
        if (x > 0 and removed[idx - 1]) or (x < w - 1 and removed[idx + 1]) or \
           (y > 0 and removed[idx - w]) or (y < h - 1 and removed[idx + w]):
            i = idx * 4
            if buf[i + 3] == 0:
                continue
            d = math.sqrt(_dist2(buf, i, ref))
            f = (d - tol_d) / soft
            if f < 1.0:
                buf[i + 3] = int(255 * max(0.0, min(1.0, f)))
    return buf


def _chroma(buf, w, h, key, tolerance, kind):
    """Key out `key` colour with a strict pure-neon threshold.

    Only pixels within the soft ramp (adjacent to removed background)
    are despilled — interior colours like bamboo green, emerald eyes or
    warm fire tones are never touched, even when they share the key hue.
    """
    t1 = max(2.0, tolerance * 1.05)
    t2 = t1 + max(6.0, tolerance * 2.2)
    t1sq, t2sq = t1 * t1, t2 * t2
    for idx in range(w * h):
        i = idx * 4
        a = buf[i + 3]
        if a == 0:
            continue
        d2 = _dist2(buf, i, key)
        if d2 <= t1sq:
            buf[i + 3] = 0
            continue
        if d2 < t2sq:
            buf[i + 3] = int(a * (math.sqrt(d2) - t1) / (t2 - t1))
            # despill THIS edge pixel only (adjacent to removed key colour)
            r, g, b = buf[i], buf[i + 1], buf[i + 2]
            if kind == "green":
                mx = max(r, b)
                if g > mx:
                    buf[i + 1] = int(mx + (g - mx) * 0.2)
            elif kind == "magenta":
                mx = max(g, b)
                if r > mx:
                    buf[i] = int(mx + (r - mx) * 0.2)
    # adjacency despill: pixels within 2px of keyed-out background get the
    # key channel clamped, killing neon fringe specks on dark outlines
    # without touching interior colours (eyes, bamboo, bubbles).
    edge = bytearray(w * h)
    q = deque()
    for idx in range(w * h):
        if buf[idx * 4 + 3] == 0:
            edge[idx] = 1
            q.append((idx, 0))
    while q:
        idx, d = q.popleft()
        if d >= 3:
            continue
        x, y = idx % w, idx // w
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                nidx = ny * w + nx
                if not edge[nidx]:
                    edge[nidx] = 1
                    q.append((nidx, d + 1))
    for idx in range(w * h):
        if not edge[idx]:
            continue
        i = idx * 4
        if buf[i + 3] == 0:
            continue
        r, g, b = buf[i], buf[i + 1], buf[i + 2]
        if kind == "green":
            cap = max(r, b) + 24
            if g > cap:
                buf[i + 1] = cap
        elif kind == "magenta":
            cap = g + 24
            if r > cap:
                buf[i] = cap
            if b > cap:
                buf[i + 2] = cap
    return buf


def remove_background(img, mode="auto", tolerance=28):
    """Return an RGBA copy of `img` with the sheet background removed."""
    tolerance = max(0, min(90, int(tolerance)))
    buf, w, h = _buffer(img)
    if w == 0 or h == 0:
        return _to_rgba(img)
    # existing transparency?
    step = max(1, (w * h) // 20000)
    has_alpha = False
    for idx in range(0, w * h, step):
        if buf[idx * 4 + 3] < 250:
            has_alpha = True
            break
    if mode == "keep":
        return _from_buffer(buf, w, h)
    ref = _corner_ref(buf, w, h)
    if mode == "flood" or (mode == "auto" and not has_alpha):
        kind = _is_saturated_key(ref)
        if mode == "auto" and kind:
            # key against the actual corner colour (pure #00FF00 when the
            # sheet uses it, near-pure otherwise) + despill
            buf = _chroma(buf, w, h, ref, max(tolerance, 24), kind)
            return _from_buffer(buf, w, h)
        buf = _flood_fill(buf, w, h, ref, tolerance)
        return _from_buffer(buf, w, h)
    if mode == "chroma_green":
        buf = _chroma(buf, w, h, ref if ref[1] > ref[0] + 55 else (0, 255, 0),
                      max(tolerance, 24), "green")
        return _from_buffer(buf, w, h)
    if mode == "chroma_magenta":
        buf = _chroma(buf, w, h, ref if ref[0] > ref[1] + 55 else (255, 0, 255),
                      max(tolerance, 24), "magenta")
        return _from_buffer(buf, w, h)
    # auto + already transparent: keep alpha as-is
    return _from_buffer(buf, w, h)


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------
def _cap(img, max_side):
    m = max(img.width(), img.height())
    if m <= max_side or m == 0:
        return img
    s = max_side / m
    return img.scaled(max(1, int(img.width() * s)), max(1, int(img.height() * s)),
                      Qt.AspectRatioMode.KeepAspectRatio,
                      Qt.TransformationMode.SmoothTransformation)


def load_source(source):
    """Return (kind, frames, names): kind in {"folder","frames","image"}."""
    path = Path(source)
    if path.is_dir():
        files = sorted(p for p in path.rglob("*")
                       if p.is_file() and p.suffix.lower() in _IMAGE_EXTS)
        frames = []
        for f in files:
            img = QImage(str(f))
            if not img.isNull():
                frames.append((f.name, img))
        if not frames:
            raise PackError(f"no readable images in folder {path}")
        return "folder", frames
    if not path.is_file():
        raise PackError(f"source not found: {path}")
    reader = QImageReader(str(path))
    if not reader.canRead():
        raise PackError(f"cannot read image {path}")
    seq = []
    while len(seq) < 240:
        frame = reader.read()
        if frame.isNull():
            break
        seq.append((path.name, frame))
    if not seq:
        raise PackError(f"empty image {path}")
    if len(seq) > 1:
        return "frames", seq
    return "image", seq


def _folder_state(name):
    low = name.lower()
    if "sleep" in low or "nap" in low:
        return "sleep"
    if "eat" in low or "food" in low or "drink" in low:
        return "eat"
    if "happy" in low or "jump" in low or "joy" in low:
        return "happy"
    if "picked" in low or "drag" in low or "fall" in low or "hang" in low:
        return "picked"
    if "focus" in low or "read" in low or "book" in low or "work" in low:
        return "focus_buddy"
    if "run" in low:
        return "walk"
    if "walk" in low or "move" in low or "trot" in low:
        return "walk"
    if "idle" in low or "stand" in low:
        return "idle"
    return None


# --------------------------------------------------------------------------
# slicing
# --------------------------------------------------------------------------
def _opaque_bbox(img, alpha_thresh=24):
    buf, w, h = _buffer(img)
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        row = y * w * 4
        for x in range(w):
            if buf[row + x * 4 + 3] > alpha_thresh:
                if x < minx: minx = x
                if x > maxx: maxx = x
                if y < miny: miny = y
                if y > maxy: maxy = y
    if maxx < 0:
        return None
    return (minx, miny, maxx + 1, maxy + 1)


def tight_crop(img):
    bb = _opaque_bbox(img)
    if bb is None:
        return None
    x0, y0, x1, y1 = bb
    return img.copy(x0, y0, x1 - x0, y1 - y0)


def slice_grid(img, rows, cols):
    """Split into rows×cols cells [(row i, col j)] using rounded bounds."""
    w, h = img.width(), img.height()
    out = []
    for r in range(rows):
        y0 = r * h // rows
        y1 = (r + 1) * h // rows
        row_cells = []
        for c in range(cols):
            x0 = c * w // cols
            x1 = (c + 1) * w // cols
            row_cells.append(img.copy(x0, y0, x1 - x0, y1 - y0))
        out.append(row_cells)
    return out


def slice_islands(img, min_area=80):
    """Group separated poses into visual rows via transparent-gap
    projection segmentation (robust to uneven spacing)."""
    buf, w, h = _buffer(img)
    row_has = bytearray(h)
    col_has = bytearray(w)
    for y in range(h):
        row = y * w * 4
        any_row = 0
        for x in range(w):
            if buf[row + x * 4 + 3] > 24:
                any_row = 1
                col_has[x] = 1
        row_has[y] = any_row

    def bands(flags):
        out = []
        start = None
        for i, f in enumerate(flags):
            if f and start is None:
                start = i
            elif not f and start is not None:
                out.append((start, i))
                start = None
        if start is not None:
            out.append((start, len(flags)))
        return out

    rows = []
    for (y0, y1) in bands(row_has):
        # columns with content inside this row band only
        col_flags = bytearray(w)
        for y in range(y0, y1):
            base = y * w * 4
            for x in range(w):
                if buf[base + x * 4 + 3] > 24:
                    col_flags[x] = 1
        cells = []
        for (x0, x1) in bands(col_flags):
            crop = img.copy(x0, y0, x1 - x0, y1 - y0)
            t = tight_crop(crop)
            if t is not None and t.width() * t.height() >= min_area:
                cells.append(t)
        if cells:
            rows.append(cells)
    return rows


def _label_components(buf, w, h, alpha_thresh=24):
    """8-connected opaque components: [(label, area, (x0,y0,x1,y1))].

    ``labels`` is returned too so callers can extract only the pixels that
    belong to a given island (no rectangular bleed from a neighbouring
    pose).  Pure Python BFS over opaque pixels only.
    """
    labels = array("i", [0]) * (w * h)
    comps = []
    for start in range(w * h):
        if labels[start] or buf[start * 4 + 3] <= alpha_thresh:
            continue
        label = len(comps) + 1
        labels[start] = label
        stack = [start]
        area = 0
        minx = maxx = start % w
        miny = maxy = start // w
        while stack:
            idx = stack.pop()
            area += 1
            x, y = idx % w, idx // w
            if x < minx: minx = x
            if x > maxx: maxx = x
            if y < miny: miny = y
            if y > maxy: maxy = y
            x0 = x - 1 if x > 0 else 0
            x1 = x + 1 if x < w - 1 else w - 1
            y0 = y - 1 if y > 0 else 0
            y1 = y + 1 if y < h - 1 else h - 1
            for ny in range(y0, y1 + 1):
                base = ny * w
                for nx in range(x0, x1 + 1):
                    nidx = base + nx
                    if not labels[nidx] and buf[nidx * 4 + 3] > alpha_thresh:
                        labels[nidx] = label
                        stack.append(nidx)
        comps.append((label, area, (minx, miny, maxx + 1, maxy + 1)))
    return labels, comps


def _rect_gap(a, b):
    """Shortest pixel gap between two (x0,y0,x1,y1) rects (0 if they touch)."""
    dx = max(0, max(a[0], b[0]) - min(a[2], b[2]))
    dy = max(0, max(a[1], b[1]) - min(a[3], b[3]))
    return math.hypot(dx, dy)


def _cluster_rows(items, rows):
    """Split islands into `rows` bands by vertical centre (1-D k-means),
    then sort each band left-to-right."""
    if not items:
        return []
    cys = sorted((b[1] + b[3]) / 2 for _l, _a, b in items)
    if rows <= 1 or len(items) <= rows:
        return [sorted(items, key=lambda c: (c[2][0] + c[2][2]) / 2)]
    cents = [cys[int((i + 0.5) * len(cys) / rows)] for i in range(rows)]
    cents.sort()
    groups = [[] for _ in range(rows)]
    for _ in range(12):
        groups = [[] for _ in range(rows)]
        for it in items:
            cy = (it[2][1] + it[2][3]) / 2
            gi = min(range(rows), key=lambda k: abs(cents[k] - cy))
            groups[gi].append(it)
        new = []
        for k, grp in enumerate(groups):
            if grp:
                new.append(sum((g[2][1] + g[2][3]) / 2 for g in grp) / len(grp))
            else:
                new.append(cents[k])
        new.sort()
        if all(abs(a - b) < 0.5 for a, b in zip(new, cents)):
            cents = new
            break
        cents = new
    rows_out = [[g for g in groups[k]] for k in range(rows)]
    for r in rows_out:
        r.sort(key=lambda c: (c[2][0] + c[2][2]) / 2)
    return rows_out


def slice_islands_43(img, rows=3, cols=4):
    """Keyed Classic Cel slicer: 12 character islands, zero grid bleed.

    1. Label 8-connected opaque components on the *already keyed* sheet.
    2. Drop sparkle watermarks (tiny, bottom-right corner).
    3. Merge small detached pieces (bubbles, motion lines, overhanging
       claws) into the nearest main character component by bbox gap.
    4. Cluster the 12 mains into 3 visual rows x 4 columns and copy only
       that island's own pixels into a tight crop — a pose can never pick
       up pixels from the pose above/below it.

    Returns a rows x cols list of tight QImages, or None when the sheet
    does not contain a clean 12-pose layout (caller may fall back).
    """
    buf, w, h = _buffer(img)
    if w == 0 or h == 0:
        return None
    labels, comps = _label_components(buf, w, h)
    if not comps:
        return None
    comps.sort(key=lambda c: c[1], reverse=True)
    max_area = comps[0][1]
    main_min = max(120.0, 0.10 * max_area)
    mains = [c for c in comps if c[1] >= main_min]
    smalls = [c for c in comps if c[1] < main_min]
    if len(mains) > rows * cols:
        # keep the biggest 12; the rest may be detached bits to merge
        mains = mains[:rows * cols]
        keep = {c[0] for c in mains}
        smalls = [c for c in comps if c[0] not in keep]
    if len(mains) < rows * cols:
        return None
    # drop tiny bottom-right watermark sparkles before merging
    max_gap = max(6.0, 0.030 * max(w, h))
    kept_smalls = []
    for c in smalls:
        b = c[2]
        cxm, cym = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if c[1] < 0.015 * max_area and cxm > 0.86 * w and cym > 0.86 * h:
            continue  # signature watermark, never part of a pet
        kept_smalls.append(c)
    extra = {c[0]: set() for c in mains}
    for c in kept_smalls:
        best = min(mains, key=lambda m: _rect_gap(c[2], m[2]))
        if _rect_gap(c[2], best[2]) <= max_gap:
            extra[best[0]].add(c[0])
        # isolated far-away specks are ignored entirely
    islands = []
    for label, area, b in mains:
        ids = extra[label] | {label}
        xs = [b[0]] + [c[2][0] for c in kept_smalls if c[0] in ids]
        ys = [b[1]] + [c[2][1] for c in kept_smalls if c[0] in ids]
        xe = [b[2]] + [c[2][2] for c in kept_smalls if c[0] in ids]
        ye = [b[3]] + [c[2][3] for c in kept_smalls if c[0] in ids]
        islands.append((label, area, (min(xs), min(ys), max(xe), max(ye)), ids))
    rows_out = _cluster_rows([(l, a, b) for l, a, b, _ids in islands], rows)
    by_label = {it[0]: it for it in islands}
    clean_rows = []
    used = 0
    for r in range(rows):
        band = rows_out[r] if r < len(rows_out) else []
        band = [by_label[it[0]] for it in band if it[0] in by_label]
        band.sort(key=lambda it: (it[2][0] + it[2][2]) / 2)
        if len(band) > cols:
            band = sorted(band, key=lambda it: it[1], reverse=True)[:cols]
            band.sort(key=lambda it: (it[2][0] + it[2][2]) / 2)
        if len(band) != cols:
            return None
        used += len(band)
        clean_rows.append(band)
    if used != rows * cols:
        return None
    out = []
    for band in clean_rows:
        row_cells = []
        for _label, _area, bbox, ids in band:
            bx0, by0, bx1, by1 = bbox
            bw, bh = bx1 - bx0, by1 - by0
            if bw <= 0 or bh <= 0:
                return None
            cell = bytearray(bw * bh * 4)
            for yy in range(by0, by1):
                src = (yy * w + bx0) * 4
                dst = (yy - by0) * bw * 4
                for xx in range(bw):
                    if labels[(yy * w + bx0) + xx] in ids:
                        si = src + xx * 4
                        cell[dst + xx * 4: dst + xx * 4 + 4] = buf[si: si + 4]
            row_cells.append(_from_buffer(cell, bw, bh))
        out.append(row_cells)
    return out


def remove_watermarks(img):
    """Remove tiny isolated sparkle watermarks from a cell's bottom-right
    corner zone (bottom 20% x right 20%) only: components under 2% of the
    main character's area sitting in that zone. Bubbles/details elsewhere
    (e.g. near an axolotl's face) are never touched."""
    buf, w, h = _buffer(img)
    if w == 0 or h == 0:
        return img
    visited = bytearray(w * h)
    comps = []
    for start in range(w * h):
        if visited[start] or buf[start * 4 + 3] <= 24:
            continue
        # BFS one connected component
        q = deque([start])
        visited[start] = 1
        pixels = []
        minx = maxx = start % w
        miny = maxy = start // w
        while q:
            idx = q.popleft()
            pixels.append(idx)
            x, y = idx % w, idx // w
            if x < minx: minx = x
            if x > maxx: maxx = x
            if y < miny: miny = y
            if y > maxy: maxy = y
            for nidx in ((idx - 1) if x > 0 else -1, (idx + 1) if x < w - 1 else -1,
                         (idx - w) if y > 0 else -1, (idx + w) if y < h - 1 else -1):
                if nidx >= 0 and not visited[nidx] and buf[nidx * 4 + 3] > 24:
                    visited[nidx] = 1
                    q.append(nidx)
        comps.append((pixels, minx, miny, maxx, maxy))
    if not comps:
        return _from_buffer(buf, w, h)
    main_area = max(len(c[0]) for c in comps)
    zx, zy = w * 0.80, h * 0.80
    for pixels, minx, miny, maxx, maxy in comps:
        if len(pixels) >= 0.02 * main_area:
            continue
        # sparkle watermarks overlap the bottom-right corner zone
        if maxx > zx and maxy > zy:
            for idx in pixels:
                buf[idx * 4 + 3] = 0
    return _from_buffer(buf, w, h)


# --------------------------------------------------------------------------
# alignment
# --------------------------------------------------------------------------
def align_frames(frames, target_h=None):
    """Tight-crop + foot-baseline/centre alignment onto a common canvas.

    Returns (aligned_frames, canvas_w, canvas_h).  With ``target_h`` all
    frames are uniformly scaled (one shared factor) so the median pose
    height lands on the target — consistent scale, no per-pose distortion.
    """
    tights = []
    for f in frames:
        t = tight_crop(f)
        if t is not None:
            tights.append(t)
    if not tights:
        return [], 1, 1
    if target_h:
        heights = sorted(t.height() for t in tights)
        median_h = heights[len(heights) // 2] or 1
        s = max(0.4, min(2.5, target_h / median_h))
        tights = [t.scaled(max(1, int(t.width() * s)), max(1, int(t.height() * s)),
                           Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation) for t in tights]
    maxdim = max(max(t.width(), t.height()) for t in tights)
    if maxdim > _MAX_FRAME:
        s = _MAX_FRAME / maxdim
        tights = [t.scaled(max(1, int(t.width() * s)), max(1, int(t.height() * s)),
                           Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation) for t in tights]
    cw = max(t.width() for t in tights)
    ch = max(t.height() for t in tights)
    out = []
    for t in tights:
        canvas = QImage(cw, ch, QImage.Format.Format_ARGB32)
        canvas.fill(QColor(0, 0, 0, 0))
        p = QPainter(canvas)
        p.drawImage((cw - t.width()) // 2, ch - t.height(), t)
        p.end()
        out.append(canvas)
    return out, cw, ch


# --------------------------------------------------------------------------
# pipeline
# --------------------------------------------------------------------------
def collect_state_frames(source, *, mode="grid", rows=1, cols=1,
                         row_states=None, tolerance=28, bg_mode="auto",
                         max_side=None):
    """Run load -> key out -> slice. Returns ordered {state: [QImage]}."""
    max_side = max_side or _MAX_SOURCE
    kind, seq = load_source(source)
    states = {}

    def add(state, img):
        if img is None:
            return
        states.setdefault(state, []).append(img)

    if kind == "folder":
        groups = {}
        unlabelled = []
        for name, img in seq:
            st = _folder_state(name)
            img = remove_background(_cap(img, max_side), bg_mode, tolerance)
            if st:
                groups.setdefault(st, []).append(img)
            else:
                unlabelled.append(img)
        for st, imgs in groups.items():
            for im in imgs:
                add(st, im)
        if unlabelled:
            if "walk" not in states:
                for im in unlabelled:
                    add("walk", im)
            else:
                for im in unlabelled:
                    add("idle", im)
        if "idle" not in states and states:
            first = next(iter(states.values()))
            states["idle"] = list(first)
        if "walk" not in states and len(states.get("idle", [])) > 1:
            states["walk"] = list(states["idle"])
        return states

    if kind == "frames":  # animated GIF / multi-frame image
        frames = [remove_background(_cap(im, max_side), bg_mode, tolerance)
                  for _n, im in seq]
        add("idle", frames[0])
        for fr in frames:
            add("walk", fr)
        return states

    # single sheet image
    img = remove_background(_cap(seq[0][1], max_side), bg_mode, tolerance)
    row_states = list(row_states or ROW_STATE_DEFAULTS)
    if mode == "preset43":
        grid = slice_islands_43(img)
        if grid is None:  # uncommon layout: keep the legacy uniform grid
            grid = slice_grid(img, 3, 4)
            grid = [[remove_watermarks(c) for c in row] for row in grid]
        for st, (r, c0, n, _extra) in PRESET43_MAP.items():
            for cell in grid[r][c0:c0 + n]:
                if tight_crop(cell) is not None:
                    add(st, cell)
    elif mode == "islands":
        grouped = slice_islands(img)
        if not grouped:
            grouped = [[img]]
        # drop standalone sparkle islands (tiny vs the largest pose)
        all_cells = [c for row in grouped for c in row]
        if all_cells:
            max_area = max(c.width() * c.height() for c in all_cells)
            grouped = [[c for c in row if c.width() * c.height() >= 0.02 * max_area]
                       or row for row in grouped]
        for i, row_cells in enumerate(grouped):
            st = row_states[i] if i < len(row_states) else ROW_STATE_DEFAULTS[i % len(ROW_STATE_DEFAULTS)]
            for cell in row_cells:
                add(st, remove_watermarks(cell))
    else:
        grid = slice_grid(img, max(1, rows), max(1, cols))
        for i, row_cells in enumerate(grid):
            st = row_states[i] if i < len(row_states) else ROW_STATE_DEFAULTS[i % len(ROW_STATE_DEFAULTS)]
            for cell in row_cells:
                cell = remove_watermarks(cell)
                if tight_crop(cell) is not None:
                    add(st, cell)
    if "idle" not in states and states:
        first = next(iter(states.values()))
        states["idle"] = list(first)
    if "walk" not in states and "idle" in states and len(states["idle"]) > 1:
        states["walk"] = list(states["idle"])
    return states


def preview_state_frames(source, **kw):
    """Wizard preview: same pipeline on a capped-size copy, aligned."""
    kw.setdefault("max_side", 768)
    raw = collect_state_frames(source, **kw)
    flat = [f for frames in raw.values() for f in frames]
    aligned, cw, ch = align_frames(flat)
    out = {}
    k = 0
    for st, frames in raw.items():
        n = sum(1 for f in frames if tight_crop(f) is not None)
        out[st] = aligned[k:k + n]
        k += n
    if not any(out.values()):
        raise PackError("no character pixels found after background removal")
    return out


def _build_pack_preset43(source, dest_root, *, name, tolerance, bg_mode,
                         pixel_art, fps, breed_id, frame_target_h=208):
    """Classic 4x3 cel sheet -> pack (grid layout preserved in sheet.png,
    rich state mapping with per-state fps + idle blink sequence)."""
    kind, seq = load_source(source)
    if kind != "image":
        raise PackError("the Classic 4x3 preset needs a single sheet image")
    img = remove_background(_cap(seq[0][1], _MAX_SOURCE), bg_mode, tolerance)
    grid = slice_islands_43(img)
    if grid is None:  # uncommon layout: keep the legacy uniform grid
        grid = slice_grid(img, 3, 4)
        grid = [[remove_watermarks(c) for c in row] for row in grid]
    flat = [c for row in grid for c in row]
    aligned, cw, ch = align_frames(flat, target_h=frame_target_h)
    if len(aligned) != 12:
        raise PackError("Classic 4x3 sheet must contain 12 poses "
                        f"(found {len(aligned)} non-empty cells)")
    if ch > 224:  # keep the whole set inside the ~190-220px HD band
        _s = 224 / ch
        cw, ch = max(1, int(cw * _s)), 224
        aligned = [f.scaled(max(1, int(f.width() * _s)), ch,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
                   for f in aligned]
    _display = {"white_tiger": "White Tiger", "bengal_tiger": "Bengal Tiger",
                "black_panther": "Black Panther", "lion_cub": "Lion Cub",
                "snow_leopard": "Snow Leopard", "baby_dragon": "Baby Dragon",
                "alligator": "Alligator",                 "baby_trex": "Baby T-Rex", "corgi": "Corgi Puppy",
                "calico_cat": "Calico Kitten", "red_fox": "Red Fox",
                "arctic_wolf": "Arctic Wolf", "giant_panda": "Giant Panda",
                "axolotl": "Pink Axolotl", "kitsune_fox": "Kitsune Fox",
                "golden_retriever": "Golden Retriever",
                "baby_elephant": "Baby Elephant", "baby_shark": "Baby Shark",
                "green_kitten": "Green Kitten", "panda": "Panda"}
    pack_name = name or _display.get(_sanitize_id(Path(source).stem),
                                     Path(source).stem)
    pack_id = _sanitize_id(Path(source).stem) if not name else _sanitize_id(pack_name)
    pack_dir = _unique_pack_dir(Path(dest_root), pack_id)
    sheet = QImage(cw * 4, ch * 3, QImage.Format.Format_ARGB32)
    sheet.fill(QColor(0, 0, 0, 0))
    pp = QPainter(sheet)
    for i, fr in enumerate(aligned):
        pp.drawImage((i % 4) * cw, (i // 4) * ch, fr)
    pp.end()
    sheet.save(str(pack_dir / "sheet.png"))
    states_meta = {}
    for st, (r, c0, n, extra) in PRESET43_MAP.items():
        spec = {"file": "sheet.png", "col": c0, "row": r, "frames": n}
        spec.update(extra)
        states_meta[st] = spec
    manifest = {"id": pack_id, "name": pack_name, "frame_w": int(cw),
                "frame_h": int(ch), "fps": float(fps) if fps else 9,
                "anchor": [0.5, 0.98], "flip_horizontal": False,
                "pixel_art": bool(pixel_art), "states": states_meta}
    if breed_id:
        manifest["breed_id"] = breed_id
    (pack_dir / "pack.json").write_text(json.dumps(manifest, indent=2),
                                        encoding="utf-8")
    return load_pack(pack_dir)


def build_pack(source, dest_root, *, name=None, mode="grid", rows=1, cols=1,
               row_states=None, tolerance=28, bg_mode="auto",
               pixel_art=False, fps=12, breed_id=None):
    """Convert `source` into a sprite pack under `dest_root`; returns the
    loaded SpritePack."""
    if mode == "preset43":
        return _build_pack_preset43(
            source, dest_root, name=name, tolerance=tolerance,
            bg_mode=bg_mode, pixel_art=pixel_art, fps=fps,
            breed_id=breed_id or PRESET_BREED_MAP.get(_sanitize_id(Path(source).stem)))
    raw = collect_state_frames(source, mode=mode, rows=rows, cols=cols,
                               row_states=row_states, tolerance=tolerance,
                               bg_mode=bg_mode)
    # drop empty states, align everything onto one common canvas
    raw = {s: [f for f in fs if tight_crop(f) is not None]
           for s, fs in raw.items()}
    raw = {s: fs for s, fs in raw.items() if fs}
    if not raw:
        raise PackError("no character pixels found after background removal")
    if "idle" not in raw:
        raw["idle"] = list(next(iter(raw.values())))
    flat = [f for fs in raw.values() for f in fs]
    aligned, cw, ch = align_frames(flat)
    by_state = {}
    k = 0
    for st, fs in raw.items():
        by_state[st] = aligned[k:k + len(fs)]
        k += len(fs)
    pack_name = name or Path(source).stem
    pack_id = _sanitize_id(pack_name)
    pack_dir = _unique_pack_dir(Path(dest_root), pack_id)
    order = [s for s in ROW_STATE_DEFAULTS + ["run"] if s in by_state]
    order += [s for s in by_state if s not in order]
    ncols = max(len(by_state[s]) for s in order)
    sheet = QImage(cw * ncols, ch * len(order), QImage.Format.Format_ARGB32)
    sheet.fill(QColor(0, 0, 0, 0))
    pp = QPainter(sheet)
    states_meta = {}
    for ri, st in enumerate(order):
        for ci, fr in enumerate(by_state[st]):
            pp.drawImage(ci * cw, ri * ch, fr)
        states_meta[st] = {"file": "sheet.png", "col": 0, "row": ri,
                           "frames": len(by_state[st])}
    pp.end()
    sheet.save(str(pack_dir / "sheet.png"))
    manifest = {"id": pack_id, "name": pack_name, "frame_w": int(cw),
                "frame_h": int(ch), "fps": float(fps) if fps else 12,
                "anchor": [0.5, 0.98], "flip_horizontal": False,
                "pixel_art": bool(pixel_art), "states": states_meta}
    if breed_id:
        manifest["breed_id"] = breed_id
    (pack_dir / "pack.json").write_text(json.dumps(manifest, indent=2),
                                        encoding="utf-8")
    return load_pack(pack_dir)
