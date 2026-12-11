#!/usr/bin/env python3
"""Build the standalone VPet.exe with PyInstaller.

  pip install -r requirements-dev.txt
  python scripts/build_exe.py            # icon + full one-file build
  python scripts/build_exe.py --icon-only

The icon is rendered from the procedural corgi (same renderer as the app)
at 16/24/32/48/64/128/256px and packed as a multi-size .ico with
PNG-compressed entries.  The PyInstaller spec lives in ../vpet.spec.
"""
from __future__ import annotations
import io, os, struct, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def _png_bytes(pixmap) -> bytes:
    from PyQt6.QtCore import QBuffer, QIODevice
    buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buf, "PNG")
    data = bytes(buf.data()); buf.close()
    return data


def make_icon(out_path=None):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPixmap, QPainter
    from vpet.data import BREED_BY_ID
    from vpet.renderer import render_pixmap

    entries = []
    for size in ICON_SIZES:
        pet_h = int(size * 220 / 280)
        pet_w = size
        pet = render_pixmap(BREED_BY_ID["corgi"], {}, state="idle", t=0.8, w=pet_w, h=pet_h)
        canvas = QPixmap(size, size); canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.drawPixmap((size - pet_w) // 2, size - pet_h - max(1, size // 16), pet)
        p.end()
        entries.append(_png_bytes(canvas))

    out = Path(out_path) if out_path else ROOT / "asset" / "vpet.ico"
    out.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = len(header) + 16 * len(entries)
    directory = b""
    blobs = b""
    for size, blob in zip(ICON_SIZES, entries):
        w_byte = 0 if size == 256 else size
        directory += struct.pack("<BBBBHHII", w_byte, w_byte, 0, 0, 1, 32,
                                 len(blob), offset + len(blobs))
        blobs += blob
    out.write_bytes(header + directory + blobs)
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    icon = make_icon()
    print(f"icon: {icon} ({icon.stat().st_size} bytes)")
    if "--icon-only" in argv:
        return 0
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller not installed. Run: pip install -r requirements-dev.txt",
              file=sys.stderr)
        return 2
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           str(ROOT / "vpet.spec")]
    print("+", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT), check=True)
    exe = ROOT / "dist" / ("VPet.exe" if sys.platform.startswith("win") else "VPet")
    print(f"built: {exe}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
