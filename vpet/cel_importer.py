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
from collections import deque
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QImageReader, QPainter

from .sprites import PackError, _sanitize_id, _unique_pack_dir, load_pack

logger = logging.getLogger(__name__)

ROW_STATE_DEFAULTS = ["idle", "walk", "sleep", "happy", "eat", "picked",
                      "focus_buddy", "jump"]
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
    """Key out `key` colour with a soft ramp + channel despill."""
    t1 = max(2.0, tolerance * 1.05)
    t2 = t1 + max(6.0, tolerance * 1.6)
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
        # despill: pull the key-dominant channel back toward the others
        r, g, b = buf[i], buf[i + 1], buf[i + 2]
        if kind == "green":
            mx = max(r, b)
            if g > mx:
                buf[i + 1] = int(mx + (g - mx) * 0.25)
        elif kind == "magenta":
            mx = max(g, b)
            if r > mx:
                buf[i] = int(mx + (r - mx) * 0.25)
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


# --------------------------------------------------------------------------
# alignment
# --------------------------------------------------------------------------
def align_frames(frames):
    """Tight-crop + foot-baseline/centre alignment onto a common canvas.

    Returns (aligned_frames, canvas_w, canvas_h).  No per-frame rescale
    (beyond a uniform cap), so poses keep their authored proportions.
    """
    tights = []
    for f in frames:
        t = tight_crop(f)
        if t is not None:
            tights.append(t)
    if not tights:
        return [], 1, 1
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
    if mode == "islands":
        grouped = slice_islands(img)
        if not grouped:
            grouped = [[img]]
        for i, row_cells in enumerate(grouped):
            st = row_states[i] if i < len(row_states) else ROW_STATE_DEFAULTS[i % len(ROW_STATE_DEFAULTS)]
            for cell in row_cells:
                add(st, cell)
    else:
        grid = slice_grid(img, max(1, rows), max(1, cols))
        for i, row_cells in enumerate(grid):
            st = row_states[i] if i < len(row_states) else ROW_STATE_DEFAULTS[i % len(ROW_STATE_DEFAULTS)]
            for cell in row_cells:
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


def build_pack(source, dest_root, *, name=None, mode="grid", rows=1, cols=1,
               row_states=None, tolerance=28, bg_mode="auto",
               pixel_art=False, fps=12):
    """Convert `source` into a sprite pack under `dest_root`; returns the
    loaded SpritePack."""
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
    (pack_dir / "pack.json").write_text(json.dumps(manifest, indent=2),
                                        encoding="utf-8")
    return load_pack(pack_dir)
