"""Persistence: pets + settings as JSON (portable, easy to hand-edit)."""
from __future__ import annotations
import json, os, time, uuid
from PyQt6.QtCore import QStandardPaths

def data_path():
    d = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    if not d:
        d = os.path.join(os.path.expanduser("~"), ".vpet")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "pets.json")

def load(path=None):
    path = path or data_path()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "pets" in data:
            return data
    except (OSError, ValueError):
        pass
    return {"pets": [], "settings": {"sound": True, "startup": False, "global_speed": 1.0}}

def save(data, path=None):
    path = path or data_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def new_pet_record(breed_id, name, personality, cfg=None, stats=None):
    return dict(id=str(uuid.uuid4()), breed_id=breed_id, name=name,
                personality=personality, cfg=cfg or {}, stats=stats or {},
                pos=None, updated_at=time.time())
