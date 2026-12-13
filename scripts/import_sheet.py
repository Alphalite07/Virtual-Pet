#!/usr/bin/env python3
"""Batch-convert raw sprite sheets into playable VPet packs.

Drop raw generated sheets (PNG/JPG/WebP/GIF, even on white/cream/green
backgrounds) or folders of PNG frames into ``asset/raw_sheets/``, then:

    python scripts/import_sheet.py                # convert everything there
    python scripts/import_sheet.py hero.png --rows 4 --cols 3
    python scripts/import_sheet.py sheet.png --mode islands --pixel-art

Converted packs land in ``asset/packs/<id>/`` ready to use in the app
(Hub -> Packs, or pick the pack in the Pet Creator).
"""
from __future__ import annotations
import argparse, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QGuiApplication

from vpet import cel_importer


def main(argv=None):
    ap = argparse.ArgumentParser(description="Convert sprite sheets to VPet packs")
    ap.add_argument("sources", nargs="*", help="sheet files/folders (default: asset/raw_sheets/)")
    ap.add_argument("--dest", default=str(ROOT / "asset" / "packs"),
                    help="packs output directory (default: asset/packs)")
    ap.add_argument("--mode", choices=["preset43", "grid", "islands"], default=None,
                    help="preset43 = Classic 4x3 Cel preset (default), or grid/islands slicing")
    ap.add_argument("--breed-id", default=None,
                    help="link pack to a breed_id (voice/traits/signature actions)")
    ap.add_argument("--rows", type=int, default=None)
    ap.add_argument("--cols", type=int, default=None)
    ap.add_argument("--tolerance", type=int, default=28,
                    help="background tolerance 0-90 (default 28)")
    ap.add_argument("--bg", choices=["auto", "flood", "chroma-green",
                                     "chroma-magenta", "keep"], default="auto")
    ap.add_argument("--pixel-art", action="store_true",
                    help="crisp nearest-neighbor scaling for this pack")
    ap.add_argument("--fps", type=float, default=12.0)
    ap.add_argument("--name", default=None, help="pack display name (single-file runs)")
    args = ap.parse_args(argv)

    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 (QImage needs a gui app)
    sources = list(args.sources)
    if not sources:
        raw_dir = ROOT / "asset" / "raw_sheets"
        if raw_dir.is_dir():
            sources = [str(p) for p in sorted(raw_dir.iterdir()) if p.is_file()]
        if not sources:
            print(f"no sources given and {raw_dir} has no files to convert")
            return 2
    mode = args.mode or ("grid" if (args.rows or args.cols) else "preset43")
    rows, cols = args.rows or 1, args.cols or 1
    failed = 0
    for src in sources:
        try:
            pack = cel_importer.build_pack(
                src, args.dest, name=args.name if len(sources) == 1 else None,
                mode=mode, rows=rows, cols=cols, tolerance=args.tolerance,
                bg_mode=args.bg, pixel_art=args.pixel_art, fps=args.fps,
                breed_id=args.breed_id)
            states = ", ".join(f"{s}×{spec['frames']}" for s, spec in pack.states.items())
            print(f"OK  {pack.id} ({pack.name})  {pack.frame_w}x{pack.frame_h}  [{states}]")
        except Exception as e:
            failed += 1
            print(f"FAIL {src}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
