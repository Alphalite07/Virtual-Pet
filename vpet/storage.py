"""Persistence: pets + settings as JSON (portable, easy to hand-edit).

Schema v1.  Saves are atomic (unique temp file + fsync + os.replace).
Corrupt or hand-mangled files are backed up next to the original and
replaced with sanitised defaults — never silently discarded, never a
startup crash.  Legacy files without ``schema_version`` are migrated.
"""
from __future__ import annotations
import glob
import json
import logging
import math
import os
import shutil
import time
import uuid
from datetime import datetime, timezone

from PyQt6.QtCore import QCoreApplication, QStandardPaths

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2
_DEFAULT_SETTINGS = {"sound": True, "volume": 0.8, "perch": True, "startup": False,
                     "global_speed": 1.0, "focus_pill": True, "focus_break": True}
_STAT_KEYS = ("hunger", "thirst", "happiness", "energy", "affection", "cleanliness", "sleepiness")


def _defaults():
    return {"schema_version": SCHEMA_VERSION, "pets": [], "settings": dict(_DEFAULT_SETTINGS)}


def data_path():
    app = QCoreApplication.instance()
    if app is not None:
        if not app.applicationName():
            app.setApplicationName("VPet")
        if not app.organizationName():
            app.setOrganizationName("VPet")
    d = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    if not d:
        d = os.path.join(os.path.expanduser("~"), ".vpet")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "pets.json")


def _finite_float(value, fallback):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return fallback
    return f if math.isfinite(f) else fallback


def _normalize_settings(raw):
    out = dict(_DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        if raw is not None:
            logger.warning("settings was %s, not an object; using defaults", type(raw).__name__)
        return out
    out.update(raw)  # preserve unknown keys for forward compatibility
    out["sound"] = bool(raw.get("sound", True))
    out["volume"] = max(0.0, min(1.0, _finite_float(raw.get("volume", 0.8), 0.8)))
    out["perch"] = bool(raw.get("perch", True))
    out["focus_pill"] = bool(raw.get("focus_pill", True))
    out["focus_break"] = bool(raw.get("focus_break", True))
    out["startup"] = bool(raw.get("startup", False))
    speed = _finite_float(raw.get("global_speed", 1.0), 1.0)
    out["global_speed"] = max(0.2, min(3.0, speed))
    return out


def _normalize_stats(raw):
    out = {}
    if isinstance(raw, dict):
        for k in _STAT_KEYS:
            if k in raw:
                out[k] = max(0.0, min(100.0, _finite_float(raw[k], 50.0)))
    return out


def _normalize_pos(raw):
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        x = _finite_float(raw[0], None)
        y = _finite_float(raw[1], None)
        if x is not None and y is not None:
            return [int(x), int(y)]
    return None


def _normalize_pet(raw):
    """Return a shape-safe pet record, or None if the row is unusable."""
    if not isinstance(raw, dict):
        logger.warning("dropping non-object pet record: %r", raw)
        return None
    breed_id = raw.get("breed_id")
    if not isinstance(breed_id, str) or not breed_id:
        logger.warning("dropping pet record without a breed_id: %r", raw)
        return None
    updated = _finite_float(raw.get("updated_at"), time.time())
    from .progression import normalize_bond  # local import: no cycle at module load
    cfg = dict(raw["cfg"]) if isinstance(raw.get("cfg"), dict) else {}
    # HD Cel auto-upgrade: legacy chibi packs remap to their HD successors;
    # pets with no pack chosen ("" / missing) adopt their breed's HD Cel
    # pack automatically. An explicit "none" (procedural opt-out) is kept.
    if cfg.get("sprite_pack") != "none":
        from .sprites import LEGACY_PACK_MAP, default_pack_for_breed
        sp = cfg.get("sprite_pack")
        if sp in LEGACY_PACK_MAP:
            cfg["sprite_pack"] = LEGACY_PACK_MAP[sp]
        elif not sp:
            _pid = default_pack_for_breed(breed_id)
            if _pid:
                cfg["sprite_pack"] = _pid
    return {
        "id": str(raw.get("id") or uuid.uuid4()),
        "breed_id": breed_id,
        "name": str(raw.get("name") or "Pet"),
        "personality": str(raw.get("personality") or "playful"),
        "cfg": cfg,
        "stats": _normalize_stats(raw.get("stats")),
        "pos": _normalize_pos(raw.get("pos")),
        "bond": normalize_bond(raw.get("bond")),  # v1 saves migrate to sane defaults
        "updated_at": updated,
    }


def _normalize(data):
    if not isinstance(data, dict):
        return None
    out = _defaults()
    for k, v in data.items():  # keep unknown top-level keys (forward compat)
        if k not in ("pets", "settings", "schema_version"):
            out[k] = v
    out["settings"] = _normalize_settings(data.get("settings"))
    pets = data.get("pets")
    if not isinstance(pets, list):
        if pets is not None:
            logger.warning("pets was %s, not a list; starting with none", type(pets).__name__)
        pets = []
    out["pets"] = [p for p in (_normalize_pet(r) for r in pets) if p is not None]
    return out


def _backup_corrupt(path):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = f"{path}.corrupt-{stamp}.bak"
    try:
        shutil.copy2(path, backup)
        logger.warning("corrupt save backed up to %s", backup)
    except OSError as e:
        logger.error("could not back up corrupt save %s: %s", path, e)


def load(path=None):
    path = path or data_path()
    if not os.path.exists(path):
        return _defaults()
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        logger.warning("could not read save %s (%s); backing it up and starting fresh", path, e)
        _backup_corrupt(path)
        return _defaults()
    normalized = _normalize(raw)
    if normalized is None:
        logger.warning("save %s is not a JSON object; backing it up and starting fresh", path)
        _backup_corrupt(path)
        return _defaults()
    return normalized


def save(data, path=None):
    """Atomically replace the save file.  Raises OSError on failure."""
    path = path or data_path()
    payload = dict(data)
    payload["schema_version"] = SCHEMA_VERSION
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def new_pet_record(breed_id, name, personality, cfg=None, stats=None):
    from .progression import normalize_bond
    return dict(id=str(uuid.uuid4()), breed_id=breed_id, name=name,
                personality=personality, cfg=cfg or {}, stats=stats or {},
                bond=normalize_bond(None),
                pos=None, updated_at=time.time())
