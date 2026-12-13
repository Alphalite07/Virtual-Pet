#!/usr/bin/env python3
"""Export the 14 HD Classic Cel packs for the GitHub Pages playground.

Writes compact transparent PNG sheets + a single manifest into
``docs/web_pets/`` so ``docs/index.html`` works from a static web root
(no build step, no server).
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication, QImage

PETS = [
    ("white_tiger", "White Tiger", "Roar"),
    ("baby_dragon", "Baby Dragon", "Fire"),
    ("alligator", "Alligator", "Chomp"),
    ("black_panther", "Black Panther", "Roar"),
    ("snow_leopard", "Snow Leopard", "Roar"),
    ("corgi", "Corgi Puppy", "Happy"),
    ("calico_cat", "Calico Kitten", "Happy"),
    ("axolotl", "Pink Axolotl", "Happy"),
    ("bengal_tiger", "Bengal Tiger", "Roar"),
    ("lion_cub", "Lion Cub", "Roar"),
    ("red_fox", "Red Fox", "Happy"),
    ("kitsune_fox", "Kitsune Fox", "Fire"),
    ("baby_trex", "Baby T-Rex", "Chomp"),
    ("golden_retriever", "Golden Retriever", "Happy"),
]

# state -> (row, col, frames) — matches PRESET43_MAP in vpet/cel_importer.py
STATES = {
    "idle": (0, 0, 4),
    "walk": (1, 0, 4),
    "play": (2, 0, 1),
    "happy": (2, 1, 1),
    "eat": (2, 1, 1),
    "focus": (2, 2, 1),
    "sleep": (2, 3, 1),
}

FRAME_H = 150  # web display height for one frame (crisp on 2x screens)


def main():
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    out_dir = ROOT / "docs" / "web_pets"
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    for pid, name, action in PETS:
        pack = ROOT / "asset" / "packs" / pid
        meta = json.loads((pack / "pack.json").read_text(encoding="utf-8"))
        sheet = QImage(str(pack / "sheet.png"))
        if sheet.isNull():
            raise SystemExit(f"missing sheet for {pid}")
        fw, fh = meta["frame_w"], meta["frame_h"]
        rows = 1 + max(s["row"] for s in meta["states"].values())
        scale = FRAME_H / fh
        new_fw = max(1, round(fw * scale))
        new_fh = FRAME_H
        new_w, new_h = new_fw * 4, new_fh * rows
        web = sheet.scaled(new_w, new_h, Qt.AspectRatioMode.IgnoreAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        dest = out_dir / f"{pid}.png"
        if not web.save(str(dest), "PNG"):
            raise SystemExit(f"could not write {dest}")
        # crisp picker thumbnail from idle frame 0
        thumb = sheet.copy(0, 0, fw, fh).scaled(
            96, 96, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        thumb.save(str(out_dir / f"{pid}_thumb.png"), "PNG")
        manifest.append({
            "id": pid, "name": name, "action": action,
            "src": f"web_pets/{pid}.png",
            "thumb": f"web_pets/{pid}_thumb.png",
            "frameW": new_fw, "frameH": new_fh, "rows": rows,
            "fps": float(meta.get("fps", 9)),
            "states": {k: {"row": r, "col": c, "frames": n}
                       for k, (r, c, n) in STATES.items()},
        })
        print(f"OK {pid:18s} {new_w}x{new_h}  {dest.stat().st_size // 1024} KB")
    (out_dir / "pets.json").write_text(
        json.dumps(manifest, indent=1), encoding="utf-8")
    total = sum((out_dir / f"{p[0]}.png").stat().st_size for p in PETS)
    print(f"manifest: {len(manifest)} pets, sheets total {total // 1024} KB")


if __name__ == "__main__":
    main()
