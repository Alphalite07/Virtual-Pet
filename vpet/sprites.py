"""Custom sprite pack support.

A pack is a directory with pack.json + PNGs:

    {"id": "pixel_slime", "name": "Pixel Slime", "frame_w": 32, "frame_h": 32,
     "fps": 8, "anchor": [0.5, 0.95], "flip_horizontal": false,
     "states": {"idle":  {"file": "slime.png", "col": 0, "row": 0, "frames": 1},
                "walk":  {"file": "slime.png", "col": 1, "row": 0, "frames": 2},
                "sleep": {"file": "slime.png", "col": 3, "row": 0, "frames": 1},
                "happy": {"file": "slime.png", "col": 4, "row": 0, "frames": 1}}}

Per-state files work too (frames auto-detected from width when omitted).
Discovery checks the repo's asset/packs first, then the per-user
<AppData>/packs.  Malformed packs are logged and skipped; states a pack
doesn't define fall back (walk/run/chase -> walk, petted -> happy,
everything else -> idle) and finally to the procedural renderer.
"""
from __future__ import annotations
import json, logging, os
from pathlib import Path

from PyQt6.QtGui import QPainter

logger = logging.getLogger(__name__)

_FALLBACKS = {
    "run": "walk", "chase_toy": "walk", "chase_pet": "walk", "perch_walk": "walk",
    "laser_chase": "walk", "play": "happy", "petted": "happy", "jump": "happy",
    "perch_sleep": "sleep", "laser_crouch": "idle", "focus_buddy": "idle",
    "eat": "idle", "drink": "idle", "picked": "idle",
}

# breed_id -> bundled HD Classic Cel pack id (the default visual for that
# species everywhere: saved-pet migration, Adopt, Creator, chat, palette)
DEFAULT_PACK_FOR_BREED = {
    "corgi": "corgi",
    "white_tiger": "white_tiger",
    "bengal_tiger": "bengal_tiger",
    "black_panther": "black_panther",
    "lion": "lion_cub",
    "snow_leopard": "snow_leopard",
    "baby_dragon": "baby_dragon",
    "alligator": "alligator",
    "crocodile": "alligator",
    "mini_trex": "baby_trex",
    "calico": "calico_cat",
    "fox": "red_fox",
    "arctic_wolf": "arctic_wolf",
    "giant_panda": "giant_panda",
    "axolotl": "axolotl",
    "pink_axolotl": "axolotl",
}

# retired bundled packs -> their HD successors
LEGACY_PACK_MAP = {
    "chibi_corgi": "corgi",
    "chibi_calico": "calico_cat",
    "chibi_fox": "red_fox",
}


def default_pack_for_breed(breed_id):
    """HD Cel pack id for a breed, or None when the breed has no bundled
    HD pack (procedural fallback / user-imported packs still apply)."""
    return DEFAULT_PACK_FOR_BREED.get(breed_id)


class PackError(ValueError):
    pass


class SpritePack:
    def __init__(self, pack_dir, manifest):
        self.dir = Path(pack_dir)
        self.id = str(manifest["id"])
        self.name = str(manifest.get("name", self.id))
        self.frame_w = int(manifest["frame_w"])
        self.frame_h = int(manifest["frame_h"])
        if self.frame_w <= 0 or self.frame_h <= 0:
            raise PackError(f"{self.id}: frame size must be positive")
        self.fps = float(manifest.get("fps", 8)) or 8.0
        # pixel_art packs scale with crisp nearest-neighbor; HD cel packs
        # scale smooth. Declared per-pack in pack.json ("pixel_art": true).
        self.pixel_art = bool(manifest.get("pixel_art", False))
        # optional species link: spawning this pack uses the real breed
        # (voice, personality, signature actions) as the pet's chassis
        self.breed_id = manifest.get("breed_id") or None
        anchor = manifest.get("anchor", [0.5, 0.95])
        self.anchor = (float(anchor[0]), float(anchor[1])) if len(anchor) == 2 else (0.5, 0.95)
        self.flip_horizontal = bool(manifest.get("flip_horizontal", False))
        self.states = {}
        self._images = {}
        raw_states = manifest.get("states")
        if not isinstance(raw_states, dict) or not raw_states:
            raise PackError(f"{self.id}: manifest needs a non-empty 'states' object")
        for state_name, spec in raw_states.items():
            if not isinstance(spec, dict) or "file" not in spec:
                raise PackError(f"{self.id}.{state_name}: missing 'file'")
            path = self.dir / str(spec["file"])
            if not path.is_file():
                raise PackError(f"{self.id}.{state_name}: file not found: {path}")
            self.states[str(state_name)] = dict(spec)

    def _image(self, spec):
        key = str(spec["file"])
        if key not in self._images:
            from PyQt6.QtGui import QPixmap
            pm = QPixmap(str(self.dir / key))
            if pm.isNull():
                raise PackError(f"{key} is not a readable image")
            self._images[key] = pm
        return self._images[key]

    def _resolve_state(self, state):
        if state in self.states:
            return state
        alt = _FALLBACKS.get(state)
        if alt and alt in self.states:
            return alt
        return "idle" if "idle" in self.states else None

    def frame_info(self, state):
        """(resolved_state, frames, col0, row) or None."""
        name = self._resolve_state(state)
        if name is None:
            return None
        spec = self.states[name]
        img = self._image(spec)
        frames = spec.get("frames")
        if frames is None:
            frames = max(1, img.width() // self.frame_w) if "col" not in spec else 1
        return name, int(frames), int(spec.get("col", 0)), int(spec.get("row", 0)), img

    def frame(self, state, t=0.0, facing=1):
        """Current frame QPixmap for a display state, or None to fall
        back to procedural rendering."""
        info = self.frame_info(state)
        if info is None:
            return None
        _name, frames, col0, row, img = info
        spec = self.states[_name]
        spec_fps = float(spec.get("fps", self.fps)) or self.fps
        seq = spec.get("sequence")
        if seq:
            idx = int(seq[int(t * spec_fps) % len(seq)])
        else:
            idx = int(t * spec_fps) % max(1, frames)
        x = (col0 + idx) * self.frame_w
        y = row * self.frame_h
        if x + self.frame_w > img.width() or y + self.frame_h > img.height():
            logger.warning("%s: frame %s out of bounds in %s", self.id, state, img)
            return None
        pm = img.copy(x, y, self.frame_w, self.frame_h)
        effective = facing * (-1 if self.flip_horizontal else 1)
        if effective < 0:
            pm = pm.toImage().mirrored(True, False)
            from PyQt6.QtGui import QPixmap
            pm = QPixmap.fromImage(pm)
        return pm


def load_pack(pack_dir):
    pack_dir = Path(pack_dir)
    manifest_path = pack_dir / "pack.json"
    if not manifest_path.is_file():
        raise PackError(f"no pack.json in {pack_dir}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise PackError(f"bad JSON in {manifest_path}: {e}") from e
    if not isinstance(manifest, dict) or "id" not in manifest or "frame_w" not in manifest:
        raise PackError(f"{pack_dir}: manifest missing id/frame_w/frame_h")
    return SpritePack(pack_dir, manifest)


def discover_packs(dirs):
    """Load every valid pack under each root dir; skip (and log) the rest.
    Later dirs override earlier ones on id collision (user > bundled)."""
    packs = {}
    for root in dirs:
        root = Path(root)
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            try:
                pack = load_pack(child)
            except Exception as e:
                logger.warning("skipping sprite pack %s: %s", child, e)
                continue
            packs[pack.id] = pack
    return packs


def resource_root():
    """Where bundled assets live: PyInstaller's _MEIPASS when frozen,
    the repo root when running from source."""
    import sys
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def default_pack_dirs():
    repo_asset = resource_root() / "asset" / "packs"
    try:
        from . import storage
        appdata = Path(storage.data_path()).parent / "packs"
    except Exception:
        appdata = repo_asset
    return [repo_asset, appdata]


def discover_default_packs():
    return discover_packs(default_pack_dirs())


_IMAGE_EXTS = {".png", ".gif", ".webp", ".apng", ".jpg", ".jpeg", ".bmp"}


def _sanitize_id(text):
    import re
    cleaned = re.sub(r"[^a-z0-9_-]+", "_", str(text).lower()).strip("_")
    return cleaned or "imported_pack"


def _unique_pack_dir(dest_root, base_id):
    dest_root = Path(dest_root)
    dest_root.mkdir(parents=True, exist_ok=True)
    candidate = dest_root / base_id
    n = 2
    while candidate.exists():
        candidate = dest_root / f"{base_id}_{n}"
        n += 1
    candidate.mkdir(parents=True)
    return candidate


def _cap_image(img, max_side=256):
    w, h = img.width(), img.height()
    m = max(w, h)
    if m <= max_side or m == 0:
        return img
    from PyQt6.QtCore import Qt
    s = max_side / m
    return img.scaled(max(1, int(w * s)), max(1, int(h * s)),
                      Qt.AspectRatioMode.IgnoreAspectRatio,
                      Qt.TransformationMode.FastTransformation)


def _write_manifest(pack_dir, pack_id, name, frame_w, frame_h, states, pixel_art=False):
    manifest = {"id": pack_id, "name": name, "frame_w": int(frame_w),
                "frame_h": int(frame_h), "fps": 8, "anchor": [0.5, 0.95],
                "flip_horizontal": False, "pixel_art": bool(pixel_art),
                "states": states}
    (Path(pack_dir) / "pack.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def import_media(paths, dest_root):
    """Import animated images / sprite sheets / Shimeji folders as packs.

    Returns list of loaded SpritePack objects (malformed inputs are
    logged and skipped, never raising)."""
    from PyQt6.QtGui import QColor, QImage, QImageReader, QPainter
    packs = []
    for raw in paths:
        path = Path(raw)
        try:
            if path.is_dir():
                pack = _import_shimeji_folder(path, dest_root)
            elif path.is_file() and path.suffix.lower() in _IMAGE_EXTS:
                pack = _import_image_file(path, dest_root)
            else:
                logger.warning("skipping unsupported import: %s", path)
                continue
            if pack is not None:
                packs.append(pack)
        except Exception as e:
            logger.warning("import failed for %s: %s", path, e)
    return packs


def _import_image_file(path, dest_root):
    from PyQt6.QtGui import QColor, QImage, QImageReader, QPainter
    reader = QImageReader(str(path))
    if not reader.canRead():
        raise PackError(f"cannot read {path}")
    first = reader.read()
    if first.isNull():
        raise PackError(f"empty image {path}")
    # collect remaining frames by sequential reads (jumpToImage is
    # unreliable across Qt image plugins; read() advances frame by frame)
    _seq = [first]
    while len(_seq) < 120:
        nxt = reader.read()
        if nxt.isNull():
            break
        _seq.append(nxt)
    frame_count = len(_seq)
    base_id = _sanitize_id(path.stem)
    pack_dir = _unique_pack_dir(dest_root, base_id)
    if frame_count > 1:
        frames = [_cap_image(f) for f in _seq]
        fw = max(f.width() for f in frames); fh = max(f.height() for f in frames)
        sheet = QImage(fw * len(frames), fh, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(0, 0, 0, 0))
        pp = QPainter(sheet)
        for i, fr in enumerate(frames):
            pp.drawImage(i * fw, 0, fr)
        pp.end()
        sheet.save(str(pack_dir / "sheet.png"))
        fname = "sheet.png"
        states = {
            "idle": {"file": fname, "col": 0, "row": 0, "frames": 1},
            "walk": {"file": fname, "col": 0, "row": 0, "frames": len(frames)},
            "happy": {"file": fname, "col": 0, "row": 0, "frames": len(frames)},
        }
    else:
        img = _cap_image(first)
        fw, fh = img.width(), img.height()
        img.save(str(pack_dir / "sheet.png"))
        fname = "sheet.png"
        states = {"idle": {"file": fname, "col": 0, "row": 0, "frames": 1}}
    manifest = _write_manifest(pack_dir, base_id, path.stem, fw, fh, states)
    return SpritePack(pack_dir, manifest)


def _import_shimeji_folder(folder, dest_root):
    from PyQt6.QtGui import QColor, QImage, QPainter
    files = sorted(p for p in folder.rglob("*")
                   if p.is_file() and p.suffix.lower() in _IMAGE_EXTS)
    if not files:
        raise PackError(f"no images in {folder}")
    groups = {}
    for f in files:
        name = f.name.lower()
        if "sleep" in name: key = "sleep"
        elif "eat" in name or "food" in name: key = "eat"
        elif "happy" in name or "jump" in name: key = "happy"
        elif "picked" in name or "drag" in name or "fall" in name: key = "picked"
        elif "focus" in name or "read" in name or "book" in name: key = "focus_buddy"
        elif "walk" in name or "run" in name or "move" in name: key = "walk"
        else: key = "idle"
        groups.setdefault(key, []).append(f)
    base_id = _sanitize_id(folder.name)
    pack_dir = _unique_pack_dir(dest_root, base_id)
    states = {}
    frame_w = frame_h = 0
    for key, group in groups.items():
        imgs = []
        for f in group:
            img = QImage(str(f))
            if img.isNull():
                continue
            imgs.append(_cap_image(img, max_side=160))
        if not imgs:
            continue
        fh = max(im.height() for im in imgs)
        fw = max(im.width() for im in imgs)
        frame_w = max(frame_w, fw); frame_h = max(frame_h, fh)
        sheet = QImage(fw * len(imgs), fh, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(0, 0, 0, 0))
        pp = QPainter(sheet)
        for i, im in enumerate(imgs):
            pp.drawImage(i * fw, 0, im)
        pp.end()
        fname = f"{key}.png"
        sheet.save(str(pack_dir / fname))
        states[key] = {"file": fname, "col": 0, "row": 0, "frames": len(imgs)}
    if not states:
        raise PackError(f"no readable images in {folder}")
    if "idle" not in states:
        first = next(iter(states.values()))
        states["idle"] = dict(first)
    manifest = _write_manifest(pack_dir, base_id, folder.name, frame_w, frame_h, states)
    return SpritePack(pack_dir, manifest)


def draw_sprite_frame(painter, pack, state, t, facing, w, h, ground_frac=188 / 220, smooth=None):
    """Draw the current frame anchored into a w×h widget.  Returns True
    if a sprite was drawn (False = caller should use procedural).

    Scaling mode: pixel-art packs always use crisp nearest-neighbor;
    HD cel packs use smooth interpolation unless the caller forces
    ``smooth=False`` (e.g. the user's pixel art style)."""
    pm = pack.frame(state, t, facing)
    if pm is None:
        return False
    if smooth is None:
        smooth = not getattr(pack, "pixel_art", False)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, bool(smooth))
    ax, ay = pack.anchor
    dest_h = h * 0.86
    dest_w = dest_h * pack.frame_w / pack.frame_h
    if dest_w > w * 0.96:
        dest_w = w * 0.96
        dest_h = dest_w * pack.frame_h / pack.frame_w
    dx = w / 2 - ax * dest_w
    dy = h * ground_frac - ay * dest_h
    from PyQt6.QtCore import QRectF
    painter.drawPixmap(QRectF(dx, dy, dest_w, dest_h), pm, QRectF(pm.rect()))
    return True
