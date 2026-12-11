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

logger = logging.getLogger(__name__)

_FALLBACKS = {
    "run": "walk", "chase_toy": "walk", "chase_pet": "walk", "perch_walk": "walk",
    "laser_chase": "walk", "play": "happy", "petted": "happy", "jump": "happy",
    "perch_sleep": "sleep", "laser_crouch": "idle", "focus_buddy": "idle",
    "eat": "idle", "drink": "idle", "picked": "idle",
}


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
        idx = int(t * self.fps) % max(1, frames)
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


def draw_sprite_frame(painter, pack, state, t, facing, w, h, ground_frac=188 / 220):
    """Draw the current frame anchored into a w×h widget.  Returns True
    if a sprite was drawn (False = caller should use procedural)."""
    pm = pack.frame(state, t, facing)
    if pm is None:
        return False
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
