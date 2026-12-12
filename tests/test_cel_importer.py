"""Cel importer tests: background keying (interior-white preservation,
chroma despill), island/grid slicing, foot-baseline alignment, and
end-to-end pack building + loading/rendering."""
import json, os, subprocess, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _draw_cat(p, x, y, s=1.0, fur="#F2EFE6"):
    """White-fur cat-ish pose: outlined body, interior white eye w/ pupil."""
    p.setPen(QColor("#2B211C"))
    p.setBrush(QBrush(QColor(fur)))
    p.drawEllipse(int(x), int(y), int(60 * s), int(38 * s))
    p.drawEllipse(int(x + 44 * s), int(y - 16 * s), int(34 * s), int(30 * s))
    p.setBrush(QBrush(QColor("#20242A")))
    p.drawEllipse(int(x + 58 * s), int(y - 8 * s), int(14 * s), int(12 * s))
    p.setBrush(QBrush(QColor("#FFFFFF")))          # interior white eye
    p.drawEllipse(int(x + 63 * s), int(y - 5 * s), int(5 * s), int(5 * s))
    p.setBrush(QBrush(QColor(fur)))
    p.drawRect(int(x + 6 * s), int(y + 32 * s), int(10 * s), int(14 * s))
    p.drawRect(int(x + 42 * s), int(y + 32 * s), int(10 * s), int(14 * s))


def _sheet(tmp_path, name, w, h, bg, painter_fn):
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(bg))
    p = QPainter(img)
    painter_fn(p)
    p.end()
    path = tmp_path / name
    img.save(str(path))
    return str(path)


def _px(img, x, y):
    c = img.pixelColor(x, y)
    return c.alpha(), c.red(), c.green(), c.blue()


# ---------------------------------------------------------------- keying
def test_flood_fill_preserves_interior_whites(app, tmp_path):
    from vpet.cel_importer import remove_background
    src = _sheet(tmp_path, "white.png", 300, 140, "#FFFFFF",
                 lambda p: _draw_cat(p, 40, 50, 1.0))
    img = QImage(src)
    out = remove_background(img, "auto", 28)
    # background corners are transparent
    assert _px(out, 2, 2)[0] == 0
    assert _px(out, 297, 137)[0] == 0
    # interior white eye highlight survived (inside the dark eye patch)
    assert _px(out, 40 + 65, 50 - 3)[0] > 200
    assert _px(out, 40 + 65, 50 - 3)[1] > 230
    # white fur body survived
    assert _px(out, 40 + 20, 50 + 18)[0] > 200
    assert _px(out, 40 + 20, 50 + 18)[1] > 230


def test_chroma_green_despill(app, tmp_path):
    from vpet.cel_importer import remove_background
    src = _sheet(tmp_path, "green.png", 320, 240, "#00FF00",
                 lambda p: [_draw_cat(p, gx, gy, 1.0, fur="#5A6E46")
                            for (gx, gy) in ((10, 20), (170, 140))])
    out = remove_background(QImage(src), "auto", 30)
    assert _px(out, 2, 2)[0] == 0                      # green bg keyed out
    bad = 0
    for y in range(out.height()):
        for x in range(out.width()):
            a, r, g, b = _px(out, x, y)
            if a > 200 and g > 190 and r < 90 and b < 90:
                bad += 1                                # leftover pure green
    assert bad == 0
    # character still present (opaque pixels exist)
    opaque = sum(1 for y in range(out.height()) for x in range(out.width())
                 if _px(out, x, y)[0] > 200)
    assert opaque > 1000


def test_keep_alpha_preserves_transparency(app, tmp_path):
    from vpet.cel_importer import remove_background
    img = QImage(80, 60, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    _draw_cat(p, 10, 10, 0.8)
    p.end()
    path = str(tmp_path / "alpha.png")
    img.save(path)
    out = remove_background(QImage(path), "keep", 28)
    assert _px(out, 2, 2)[0] == 0
    assert _px(out, 25, 25)[0] > 200


# ---------------------------------------------------------------- slicing
def test_island_slicing_uneven_spacing(app, tmp_path):
    from vpet.cel_importer import slice_islands, remove_background
    def draw(p):
        _draw_cat(p, 12, 50, 1.0)
        _draw_cat(p, 170, 72, 0.8)      # smaller + lower: uneven spacing
    src = _sheet(tmp_path, "uneven.png", 320, 160, "#FFFFFF", draw)
    out = remove_background(QImage(src), "auto", 28)
    rows = slice_islands(out)
    assert len(rows) == 1 and len(rows[0]) == 2
    a, b = rows[0]
    assert a.width() > b.width()        # poses kept their authored sizes
    assert a.height() > b.height()


def test_grid_slicing_and_row_states(app, tmp_path):
    from vpet.cel_importer import build_pack
    def draw(p):
        for (gx, gy) in ((10, 20), (170, 20), (10, 140), (170, 140)):
            _draw_cat(p, gx, gy, 1.0, fur="#5A6E46")
    src = _sheet(tmp_path, "grid.png", 320, 240, "#00FF00", draw)
    pack = build_pack(src, tmp_path / "packs", mode="grid", rows=2, cols=2,
                      row_states=["idle", "walk"], bg_mode="auto")
    assert pack.states["idle"]["frames"] == 2
    assert pack.states["walk"]["frames"] == 2
    assert pack.frame("idle", 0, 1) is not None
    assert pack.frame("walk", 0.05, 1) is not None


def test_foot_baseline_alignment(app, tmp_path):
    from vpet.cel_importer import align_frames, tight_crop
    def draw(p):
        _draw_cat(p, 12, 30, 1.0)       # tall pose
        _draw_cat(p, 150, 60, 0.7)      # short pose, different offset
    src = _sheet(tmp_path, "align.png", 300, 160, "#FFFFFF", draw)
    from vpet.cel_importer import remove_background, slice_islands
    out = remove_background(QImage(src), "auto", 28)
    cells = slice_islands(out)[0]
    aligned, cw, ch = align_frames(cells)
    bottoms = []
    centers = []
    for fr in aligned:
        t = tight_crop(fr)
        # actual last opaque row of the aligned frame
        last = max(y for y in range(fr.height())
                   if any(_px(fr, x, y)[0] > 24 for x in range(fr.width())))
        bottoms.append(last)
        centers.append((fr.width() - t.width()) // 2 + t.width() / 2)
    assert len(set(bottoms)) == 1     # common floor line
    assert bottoms[0] == ch - 1
    assert max(centers) - min(centers) <= 1     # horizontally centred


# ------------------------------------------------------- end-to-end packs
def test_build_pack_end_to_end(app, tmp_path):
    from vpet.cel_importer import build_pack
    from vpet.sprites import load_pack
    src = _sheet(tmp_path, "hero.png", 300, 140, "#FFFFFF",
                 lambda p: (_draw_cat(p, 12, 50, 1.0), _draw_cat(p, 160, 58, 0.9)))
    pack = build_pack(src, tmp_path / "packs", mode="islands", pixel_art=True)
    assert (pack.dir / "pack.json").is_file()
    assert (pack.dir / "sheet.png").is_file()
    manifest = json.loads((pack.dir / "pack.json").read_text(encoding="utf-8"))
    assert manifest["pixel_art"] is True
    assert manifest["anchor"] == [0.5, 0.98]
    again = load_pack(pack.dir)
    assert again.id == pack.id and again.pixel_art is True
    assert again.frame("idle", 0, 1) is not None
    assert again.frame("walk", 0.1, 1) is not None


def test_folder_and_preview_pipeline(app, tmp_path):
    from vpet.cel_importer import build_pack, preview_state_frames
    folder = tmp_path / "frames"; folder.mkdir()
    for i, (nm, dy) in enumerate((("walk_1.png", 50), ("walk_2.png", 54), ("sleep_1.png", 58))):
        img = QImage(140, 120, QImage.Format.Format_ARGB32)
        img.fill(QColor("#FFFFFF"))
        p = QPainter(img); _draw_cat(p, 30, dy, 0.9); p.end()
        img.save(str(folder / nm))
    prev = preview_state_frames(str(folder), bg_mode="auto", tolerance=28)
    assert "walk" in prev and len(prev["walk"]) == 2
    pack = build_pack(str(folder), tmp_path / "packs2", bg_mode="auto")
    assert set(pack.states) >= {"walk", "sleep", "idle"}
    assert pack.frame("walk", 0, 1) is not None


def test_cli_batch_convert(app, tmp_path):
    src = _sheet(tmp_path, "cli_sheet.png", 200, 120, "#FFFFFF",
                 lambda p: _draw_cat(p, 20, 40, 1.0))
    dest = tmp_path / "cli_packs"
    env = dict(os.environ); env["QT_QPA_PLATFORM"] = "offscreen"
    proc = subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(__file__), "..", "scripts", "import_sheet.py"),
         src, "--dest", str(dest), "--mode", "islands"],
        capture_output=True, text=True, timeout=180, env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (dest / "cli_sheet" / "pack.json").is_file()
