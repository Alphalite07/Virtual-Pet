#!/usr/bin/env python3
"""Capture the docs screenshots from the live app (offscreen, isolated data).

  python scripts/capture_docs.py

Writes docs/logo.png, docs/showcase.png, docs/hub_light.png, docs/hub_dark.png
and docs/pets_gallery.png.  Never touches the user's real pets.json.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "1.5")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _pump(app, n=8, delay=0.04):
    for _ in range(n):
        app.processEvents()
        time.sleep(delay)


def main():
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    app.setApplicationName("VPet")
    app.setOrganizationName("VPet")
    # The offscreen Qt platform has no system font database; load the UI
    # face explicitly so screenshots show real text, not missing glyphs.
    from PyQt6.QtGui import QFontDatabase
    for font_file in ("segoeui.ttf", "segoeuib.ttf", "seguisb.ttf"):
        path = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / font_file
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))

    from vpet import storage
    from vpet.brand import write_logo, write_ico
    from vpet.theme import colors

    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    write_logo(docs / "logo.png", 512)
    write_ico(ROOT / "asset" / "vpet.ico")

    tmp = tempfile.TemporaryDirectory(prefix="vpet-docs-")
    old_path = storage.data_path
    storage.data_path = lambda: os.path.join(tmp.name, "pets.json")
    try:
        from vpet.app import PetManager
        from vpet.theme import apply_theme, broadcast_theme
        from vpet import theme as theme_mod

        mgr = PetManager(app)
        apply_theme(app, False)
        corgi = mgr.spawn_pet(storage.new_pet_record("corgi", "Mochi", "playful", cfg={}))
        _pump(app, 4)
        if corgi is not None:
            corgi.hide()  # the desktop pet must not sit on the Hub grab
        hub = mgr.open_hub(corgi)
        hub.resize(1060, 700)
        _pump(app, 10)

        def snap(dark, out_name):
            mgr._toggle_theme(dark)
            apply_theme(app, dark)
            broadcast_theme(app, dark)
            _pump(app, 8)
            hub.resize(1060, 700)
            _pump(app, 6)
            card = hub._hub_card
            pm = card.grab()
            dpr = pm.devicePixelRatio() or 1.0
            canvas = QPixmap(int((pm.width() / dpr + 48) * dpr),
                             int((pm.height() / dpr + 48) * dpr))
            canvas.setDevicePixelRatio(dpr)
            canvas.fill(QColor(colors(dark)["bg"]))
            p = QPainter(canvas)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.drawPixmap(24, 24, pm)
            p.end()
            canvas.save(str(docs / out_name), "PNG")
            return canvas

        snap(False, "hub_light.png")
        snap(True, "hub_dark.png")

        # Pets museum gallery (light theme)
        mgr._toggle_theme(False)
        apply_theme(app, False)
        broadcast_theme(app, False)
        hub._switch_page(1)
        _pump(app, 10)
        hub.resize(1060, 780)
        _pump(app, 8)
        card = hub._hub_card.grab()
        dpr = card.devicePixelRatio() or 1.0
        canvas = QPixmap(int((card.width() / dpr + 48) * dpr),
                         int((card.height() / dpr + 48) * dpr))
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(QColor(theme_mod.LIGHT["bg"]))
        p = QPainter(canvas)
        p.drawPixmap(24, 24, card)
        p.end()
        canvas.save(str(docs / "pets_gallery.png"), "PNG")

        # Showcase: all 14 HD Cel pets on a calm alabaster board
        from vpet.hub import FEATURED_PACK_ORDER
        cols, cell_w, cell_h = 7, 210, 250
        rows = 2
        W, H = cols * cell_w + 80, rows * cell_h + 90
        board = QPixmap(W, H)
        board.fill(QColor(theme_mod.LIGHT["bg"]))
        p = QPainter(board)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        title = QFont("Segoe UI", 17)
        title.setWeight(QFont.Weight.DemiBold)
        p.setFont(title)
        p.setPen(QColor(theme_mod.LIGHT["text"]))
        p.drawText(QRectF(40, 22, W - 80, 34), Qt.AlignmentFlag.AlignLeft, "VPet · HD Classic Cel")
        name_font = QFont("Segoe UI", 10)
        name_font.setWeight(QFont.Weight.DemiBold)
        for i, pid in enumerate(FEATURED_PACK_ORDER[:14]):
            pack = mgr.sprite_packs.get(pid)
            if pack is None:
                continue
            col, row = i % cols, i // cols
            cx, cy = 40 + col * cell_w, 74 + row * cell_h
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(QRectF(cx + 6, cy + 6, cell_w - 12, cell_h - 24), 16, 16)
            frame = pack.frame("idle", 0.0, 1)
            if frame is not None:
                scaled = frame.scaled(cell_w - 54, cell_h - 92,
                                      Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
                p.drawPixmap(int(cx + (cell_w - scaled.width()) / 2),
                             int(cy + 20 + (cell_h - 92 - scaled.height()) / 2), scaled)
            p.setFont(name_font)
            p.setPen(QColor(theme_mod.LIGHT["text"]))
            from vpet.hub import pack_display_name
            p.drawText(QRectF(cx, cy + cell_h - 62, cell_w, 26),
                       Qt.AlignmentFlag.AlignCenter, pack_display_name(pack))
        p.end()
        board.save(str(docs / "showcase.png"), "PNG")

        hub.close()
        mgr.quit_all()
        _pump(app, 3)
    finally:
        storage.data_path = old_path
        tmp.cleanup()

    for name in ("logo.png", "showcase.png", "hub_light.png", "hub_dark.png",
                 "pets_gallery.png"):
        path = docs / name
        print(f"{name}: {path.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
