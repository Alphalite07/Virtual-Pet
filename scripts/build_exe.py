#!/usr/bin/env python3
"""Build the standalone VPet.exe with PyInstaller.

  pip install -r requirements-dev.txt
  python scripts/build_exe.py            # icon + full one-file build
  python scripts/build_exe.py --icon-only

The icon is the VPet brand mark, rendered at 16/24/32/48/64/128/256px and
packed as a multi-size .ico with PNG-compressed entries.  The PyInstaller
spec lives in ../vpet.spec.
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
    from vpet.brand import write_ico, write_logo

    out = Path(out_path) if out_path else ROOT / "asset" / "vpet.ico"
    write_ico(out, ICON_SIZES)
    write_logo(ROOT / "docs" / "logo.png", 512)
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
