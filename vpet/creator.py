"""Pet Creator dialog: species/breed picker, custom-request generator and
live animated preview (the same renderer the desktop pets use).

Layout is grouped into cozy cards (Animal / Name & personality / Look /
Colours / Size & speed) inside a scroll area; styling comes from the
app-wide QSS theme in vpet.theme.
"""
from __future__ import annotations
import math, random, time
from PyQt6.QtCore import Qt, QRectF, QTimer
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFormLayout,
                             QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

from .data import (BREEDS, BREED_BY_ID, CATEGORIES, FAMILIES, PERSONALITIES, PATTERNS,
                   ART_STYLES, ACCESSORIES, parse_custom_request, signature_actions)
from .pet_window import pixel_dest
from .progression import BONUS_ACCESSORIES, level_for_xp
from .renderer import CANVAS_W, draw_pet, render_pixmap
from .sprites import discover_default_packs, draw_sprite_frame, import_media

PATTERN_LABELS = [("None", "none"), ("Spots", "spots"), ("Stripes", "stripes"),
                  ("Tiger Stripes (curved)", "stripes_curved"), ("Saddle", "saddle"),
                  ("Patches", "patches"), ("Koi Patches", "koi_patches"), ("Points", "points"),
                  ("Rosettes", "rosettes"), ("Calico", "calico"), ("Bandit Mask", "mask"),
                  ("Merle", "merle"), ("Panda Patches", "panda"), ("Penguin Belly", "penguin"),
                  ("Scutes & Belly Plates", "plates"), ("Panther Sheen", "sheen"),
                  ("Tear Marks", "tear"), ("Countershade", "countershade"), ("Mood Shift", "mood")]

EYE_STYLES = [("Auto (species)", ""), ("Round Glossy", "round_glossy"),
              ("Feline Slit", "feline_slit"), ("Reptile Ridge", "reptile_ridge"),
              ("Chibi Sparkle", "chibi_sparkle")]

PALETTE_PRESETS = {
    "White Tiger Frost": dict(fur="#F2EFE6", belly="#FFFFFF", eye="#7FC4E8", pattern="stripes_curved"),
    "Bengal Flame": dict(fur="#E08A3C", belly="#F7E8CF", eye="#2A1A0E", pattern="stripes_curved"),
    "Obsidian Panther": dict(fur="#2A2E38", belly="#3E4656", eye="#57C785", pattern="sheen"),
    "Emerald Gator": dict(fur="#5A6E46", belly="#EFE3C2", eye="#D8A52A", pattern="plates"),
    "Crimson Dragon": dict(fur="#C94F4F", belly="#F2C14E", eye="#FFD98A", pattern="none"),
    "Glacier Ice": dict(fur="#7FC4E8", belly="#EAF6FF", eye="#2A4A66", pattern="none"),
    "Sakura Axolotl": dict(fur="#F7C9D9", belly="#FDEEF5", eye="#4A2F3A", pattern="none"),
    "Golden Lion": dict(fur="#D9A84E", belly="#F2DCA8", eye="#8A5A1E", pattern="none"),
}

PREVIEW_STATES = ("idle", "walk", "eat", "sleep", "play", "petted")


class PreviewWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("previewCard")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(330, 280)
        self.breed_id, self.cfg = "corgi", {}
        self.state = "walk"
        self.timer = QTimer(self); self.timer.timeout.connect(self.update); self.timer.start(50)

    def hideEvent(self, e):
        self.timer.stop(); super().hideEvent(e)

    def showEvent(self, e):
        if not self.timer.isActive(): self.timer.start(50)
        super().showEvent(e)

    def set_pet(self, breed_id, cfg):
        self.breed_id, self.cfg = breed_id, dict(cfg); self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not getattr(self, "transparent_bg", False):
            # soft time-of-day backdrop synced to the system clock
            from PyQt6.QtGui import QLinearGradient as _LG
            _h = time.localtime().tm_hour
            _top, _bot = ("#FFE3C2", "#FFF3E0") if 5 <= _h < 8 else \
                ("#DFF3FF", "#FDF6E9") if 8 <= _h < 17 else \
                ("#FFD9B0", "#FFE9D6") if 17 <= _h < 21 else ("#232C44", "#39466B")
            _grad = _LG(0, 0, 0, self.height())
            _grad.setColorAt(0.0, QColor(_top)); _grad.setColorAt(1.0, QColor(_bot))
            p.fillRect(self.rect(), _grad)
        breed = BREED_BY_ID[self.breed_id]
        cfg = dict(self.cfg)
        t = time.monotonic()
        look = (0.4 * math.sin(t * .7), 0.05)
        pack = getattr(self, "_packs", {}).get(cfg.get("sprite_pack") or "")
        if pack is not None and draw_sprite_frame(p, pack, self.state, t, 1, self.width(), self.height(),
                                                  smooth=(not getattr(pack, "pixel_art", False)
                                                          and cfg.get("style") != "pixel")):
            p.setPen(QColor("#d8c9a8")); p.drawLine(10, 214, 320, 214)
            p.end(); return
        if cfg.get("style") == "pixel":
            sw, sh, dw, dh = pixel_dest(252, 198)
            small = render_pixmap(breed, cfg, state=self.state, t=t, w=sw, h=sh, look=look,
                                  blink=(t % 3.9) < .13, happy=True)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawPixmap(QRectF((self.width() - dw) / 2, (self.height() - dh) / 2, dw, dh),
                         small, QRectF(small.rect()))
        else:
            p.save(); p.translate(25, 24); s = 280 / CANVAS_W; p.scale(s, s)
            draw_pet(p, breed, cfg, state=self.state, t=t, facing=1,
                     look=look, blink=(t % 3.9) < .13, happy=True)
            p.restore()
        p.setPen(QColor("#d8c9a8")); p.drawLine(10, 214, 320, 214)  # ground under the paws (24px offset + GROUND_Y 188)
        p.end()


def _card(title):
    box = QGroupBox(title)
    layout = QFormLayout(box)
    layout.setContentsMargins(14, 18, 14, 14)
    layout.setSpacing(9)
    return box, layout


class PetCreatorDialog(QDialog):
    def __init__(self, parent=None, record=None, sprite_packs=None, initial_breed_id=None):
        self._sprite_packs = sprite_packs if sprite_packs is not None else discover_default_packs()
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setWindowTitle("VPet — Pet Creator")
        self.setMinimumSize(900, 620)
        self.editing = record
        self.rng = random.Random()
        if record:
            breed0 = BREED_BY_ID[record["breed_id"]]
        elif initial_breed_id in BREED_BY_ID:
            breed0 = BREED_BY_ID[initial_breed_id]
        else:
            breed0 = BREED_BY_ID["corgi"]
        cfg0 = dict(record.get("cfg", {})) if record else {}

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14); root.setSpacing(14)

        # ---- left: preview card -------------------------------------------
        left_card = QFrame(); left_card.setObjectName("previewCard")
        left_card.setFixedWidth(372)
        left = QVBoxLayout(left_card); left.setContentsMargins(10, 10, 10, 10)
        self.preview = PreviewWidget()
        self.preview._packs = self._sprite_packs
        left.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.blurb = QLabel(breed0.get("blurb", "")); self.blurb.setWordWrap(True)
        self.blurb.setFixedWidth(330); self.blurb.setObjectName("hint")
        left.addWidget(self.blurb, alignment=Qt.AlignmentFlag.AlignHCenter)
        row = QGridLayout(); row.setSpacing(6)
        self._preview_btn_layout = row
        self._preview_buttons = {}
        left.addLayout(row)
        left.addSpacing(10)
        self.ok_btn = QPushButton("Save changes" if record else "Spawn pet on my desktop ")
        self.ok_btn.setObjectName("primaryBtn")
        self.ok_btn.clicked.connect(self._accept)
        cancel = QPushButton("Cancel"); cancel.clicked.connect(self.reject)
        left.addWidget(self.ok_btn); left.addWidget(cancel)
        left.addStretch(1)
        root.addWidget(left_card)

        # ---- right: grouped cards ------------------------------------------
        form_host = QWidget(); cards = QVBoxLayout(form_host)
        cards.setSpacing(12); cards.setContentsMargins(2, 2, 8, 2)

        animal_box, animal = _card(" Animal")
        self.cat_combo = QComboBox(); self.cat_combo.addItems(CATEGORIES)
        self.cat_combo.currentTextChanged.connect(self._refill_breeds)
        animal.addRow("Category", self.cat_combo)
        self.breed_combo = QComboBox(); self.breed_combo.currentTextChanged.connect(self._breed_changed)
        animal.addRow("Species / Breed", self.breed_combo)
        self.custom_edit = QLineEdit()
        self.custom_edit.setPlaceholderText("e.g. A fluffy white Samoyed puppy · a tiny orange kitten · a blue budgie")
        gen_btn = QPushButton(" Generate from description")
        gen_btn.clicked.connect(self._apply_custom)
        self.custom_info = QLabel(""); self.custom_info.setWordWrap(True); self.custom_info.setObjectName("hint")
        animal.addRow("Custom request", self.custom_edit)
        animal.addRow("", gen_btn)
        animal.addRow("", self.custom_info)
        cards.addWidget(animal_box)

        who_box, who = _card(" Name & personality")
        self.name_edit = QLineEdit(record.get("name", "Mochi") if record else "Mochi")
        who.addRow("Name", self.name_edit)
        self.pers_combo = QComboBox()
        for k, v in PERSONALITIES.items(): self.pers_combo.addItem(v["label"], k)
        who.addRow("Personality", self.pers_combo)
        self.gender_combo = QComboBox(); self.gender_combo.addItems(["—", "Female", "Male"])
        who.addRow("Gender (optional)", self.gender_combo)
        cards.addWidget(who_box)

        look_box, look = _card(" Look")
        self.sprite_combo = QComboBox()
        self.sprite_combo.addItem("Procedural / Custom Colors", "none")
        for pack in self._sprite_packs.values():
            self.sprite_combo.addItem(f"{pack.name}", pack.id)
        look.addRow("Custom Sprite Pack", self.sprite_combo)
        import_btn = QPushButton("Import GIF / APNG / PNG / Shimeji folder…")
        import_btn.setObjectName("pillBtn")
        import_btn.clicked.connect(self._import_dialog)
        look.addRow("", import_btn)
        look.addRow("", QLabel("…or drop image files onto this window", objectName="hint"))
        self.style_combo = QComboBox(); self.style_combo.addItems(ART_STYLES)
        look.addRow("Art style", self.style_combo)
        self.eye_style_combo = QComboBox()
        for label, val in EYE_STYLES:
            self.eye_style_combo.addItem(label, val)
        look.addRow("Eye style", self.eye_style_combo)
        self.pattern_combo = QComboBox()
        for label, val in PATTERN_LABELS:
            self.pattern_combo.addItem(label, val)
        look.addRow("Pattern / markings", self.pattern_combo)
        self.acc_combo = QComboBox()
        for acc in ACCESSORIES:
            self.acc_combo.addItem(acc, acc)
        bond_xp = (record or {}).get("bond", {}).get("xp", 0) if record else 0
        pet_level = level_for_xp(bond_xp or 0)
        for key, (label, req) in BONUS_ACCESSORIES.items():
            if pet_level >= req or cfg0.get("accessory") == key:
                self.acc_combo.addItem(f"{label} ", key)
        look.addRow("Accessory / outfit", self.acc_combo)
        from .widgets import ToggleSwitch
        self.fluffy_check = ToggleSwitch(bool(cfg0.get("fluffy", breed0.get("fluffy", False))))
        _fluffy_row = QHBoxLayout()
        _fluffy_row.addWidget(self.fluffy_check)
        _fluffy_row.addWidget(QLabel("Fluffy coat"))
        _fluffy_row.addStretch(1)
        _fluffy_w = QWidget(); _fluffy_w.setLayout(_fluffy_row)
        look.addRow("Coat", _fluffy_w)
        cards.addWidget(look_box)

        color_box, colors = _card(" Colours")
        preset_grid = QGridLayout(); preset_grid.setSpacing(6)
        for i, (pname, pvals) in enumerate(PALETTE_PRESETS.items()):
            pb = QPushButton(pname); pb.setObjectName("pillBtn")
            pb.clicked.connect(lambda _=False, n=pname: self._apply_preset(n))
            preset_grid.addWidget(pb, i // 3, i % 3)
        pw = QWidget(); pw.setLayout(preset_grid)
        colors.addRow(QLabel("Palette presets", objectName="hint"))
        colors.addRow(pw)
        self.fur_btn = self._color_btn("Fur / feathers / skin", breed0["fur"])
        self.belly_btn = self._color_btn("Belly / secondary", breed0.get("belly", "#f5ead9"))
        self.eye_btn = self._color_btn("Eyes", breed0.get("eye", "#3a2415"))
        self.acc_btn = self._color_btn("Accessory colour", cfg0.get("acc_color", "#d95f5f"))
        grid = QHBoxLayout()
        for lbl, btn in (("Fur", self.fur_btn), ("Belly", self.belly_btn),
                         ("Eyes", self.eye_btn), ("Accessory", self.acc_btn)):
            col = QVBoxLayout()
            cap = QLabel(lbl); cap.setObjectName("hint")
            col.addWidget(cap); col.addWidget(btn)
            grid.addLayout(col)
        gw = QWidget(); gw.setLayout(grid)
        colors.addRow(gw)
        cards.addWidget(color_box)

        size_box, sizing = _card(" Size & speed")
        self.size_slider = QSlider(Qt.Orientation.Horizontal); self.size_slider.setRange(45, 190); self.size_slider.setValue(100)
        self.size_val = QLabel("1.00×")
        srow = QHBoxLayout(); srow.addWidget(self.size_slider); srow.addWidget(self.size_val)
        sw = QWidget(); sw.setLayout(srow); sizing.addRow("Body size", sw)
        self.speed_slider = QSlider(Qt.Orientation.Horizontal); self.speed_slider.setRange(40, 220); self.speed_slider.setValue(100)
        sizing.addRow("Movement speed", self.speed_slider)
        rand_btn = QPushButton(" Randomize look")
        rand_btn.clicked.connect(self._randomize)
        sizing.addRow("", rand_btn)
        cards.addWidget(size_box)
        cards.addStretch(1)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(form_host)
        scroll.setFixedWidth(470); scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll)

        # init controls from breed/record
        self.cat_combo.setCurrentText(FAMILIES[breed0["family"]]["category"])
        self._refill_breeds()
        self.breed_combo.setCurrentIndex(max(0, self.breed_combo.findData(breed0["id"])))
        if record:
            self.pers_combo.setCurrentIndex(max(0, self.pers_combo.findData(record.get("personality", "playful"))))
            cfg = record.get("cfg", {})
            if "fur" in cfg: self.fur_btn._color = cfg["fur"]
            if "belly" in cfg: self.belly_btn._color = cfg["belly"]
            if "eye" in cfg: self.eye_btn._color = cfg["eye"]
            if "acc_color" in cfg: self.acc_btn._color = cfg["acc_color"]
            if cfg.get("pattern"):
                _pi = self.pattern_combo.findData(cfg["pattern"])
                if _pi >= 0: self.pattern_combo.setCurrentIndex(_pi)
            if cfg.get("eyes") is not None:
                _ei = self.eye_style_combo.findData(cfg.get("eyes") or "")
                if _ei >= 0: self.eye_style_combo.setCurrentIndex(_ei)
            if cfg.get("style"): self.style_combo.setCurrentText(cfg["style"])
            if cfg.get("accessory"):
                idx = self.acc_combo.findData(cfg["accessory"])
                if idx >= 0: self.acc_combo.setCurrentIndex(idx)
                else: self.acc_combo.setCurrentText(cfg["accessory"])
            if cfg.get("sprite_pack"):
                sidx = self.sprite_combo.findData(cfg["sprite_pack"])
                if sidx >= 0: self.sprite_combo.setCurrentIndex(sidx)
            if cfg.get("gender") and cfg["gender"] in ("Female", "Male"):
                self.gender_combo.setCurrentText(cfg["gender"])
            if cfg.get("scale_mul"):
                self.size_slider.setValue(int(cfg["scale_mul"] * 100))
            if cfg.get("speed_mul"):
                self.speed_slider.setValue(int(cfg["speed_mul"] * 100))
            for b in (self.fur_btn, self.belly_btn, self.eye_btn, self.acc_btn): b._refresh()
        self.fluffy_check.setChecked(bool(cfg0.get("fluffy", breed0.get("fluffy", False))))
        for w in (self.style_combo, self.pattern_combo, self.acc_combo, self.gender_combo,
                  self.size_slider, self.speed_slider, self.fluffy_check, self.sprite_combo,
                  self.eye_style_combo):
            sig = w.currentTextChanged if hasattr(w, "currentTextChanged") else \
                (w.valueChanged if hasattr(w, "valueChanged") else w.toggled)
            sig.connect(self._refresh_preview)
        self._refresh_preview()

    # ------------------------------------------------------------ helpers
    def _color_btn(self, label, hexv):
        b = QPushButton(hexv); b._color = hexv
        def pick():
            c = QColorDialog.getColor(QColor(b._color), self, label)
            if c.isValid(): b._color = c.name(); b._refresh(); self._refresh_preview()
        b.clicked.connect(pick)
        def refresh():
            b.setText(b._color)
            b.setStyleSheet(f"background:{b._color};color:{'#222' if QColor(b._color).lightness()>150 else '#fff'};font-weight:bold;border-radius:10px;padding:8px 4px")
        b._refresh = refresh; refresh()
        return b

    def _refill_breeds(self):
        cat = self.cat_combo.currentText()
        self.breed_combo.blockSignals(True)
        self.breed_combo.clear()
        for b in BREEDS:
            if FAMILIES[b["family"]]["category"] == cat:
                self.breed_combo.addItem(b["name"], b["id"])
        self.breed_combo.blockSignals(False)
        self._breed_changed()

    def _breed_changed(self, *_):
        bid = self.breed_combo.currentData()
        if not bid: return
        breed = BREED_BY_ID[bid]
        self.blurb.setText(breed.get("blurb", ""))
        self.fur_btn._color = breed["fur"]; self.belly_btn._color = breed.get("belly", "#f5ead9")
        self.eye_btn._color = breed.get("eye", "#3a2415")
        if breed.get("pattern") in PATTERNS:
            _pi = self.pattern_combo.findData(breed["pattern"])
            if _pi >= 0: self.pattern_combo.setCurrentIndex(_pi)
        self.fluffy_check.setChecked(bool(breed.get("fluffy", False)))
        for b in (self.fur_btn, self.belly_btn, self.eye_btn): b._refresh()
        # breeds with a bundled HD Cel pack auto-select it in the preview
        _combo = getattr(self, "sprite_combo", None)
        if _combo is not None:
            from .sprites import default_pack_for_breed as _dpfb
            _pid = _dpfb(bid)
            if _pid:
                _si = _combo.findData(_pid)
                if _si >= 0:
                    _combo.setCurrentIndex(_si)
        self._rebuild_preview_buttons(breed)
        self._refresh_preview()

    def _rebuild_preview_buttons(self, breed):
        layout = getattr(self, "_preview_btn_layout", None)
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                # detach immediately: a merely deleteLater()'d button lingers
                # as a huge invisible sibling painted over the preview
                w.hide(); w.setParent(None); w.deleteLater()
        self._preview_buttons = {}
        base = [("idle", "Idle"), ("walk", "Walk"), ("sleep", "Sleep"), ("petted", "Happy")]
        sig = [(st, label) for (st, label, _icon) in signature_actions(breed)]
        for i, (st, label) in enumerate(base + sig):
            b = QPushButton(label); b.setObjectName("pillBtn")
            b.clicked.connect(lambda _=False, s=st: setattr(self.preview, "state", s))
            layout.addWidget(b, i // 3, i % 3)
            self._preview_buttons[st] = b

    def _apply_custom(self):
        res = parse_custom_request(self.custom_edit.text())
        bid = res["breed_id"]; breed = BREED_BY_ID[bid]
        ov = res["overrides"]
        self.cat_combo.setCurrentText(FAMILIES[breed["family"]]["category"])
        self._refill_breeds()
        idx = self.breed_combo.findData(bid)
        if idx >= 0: self.breed_combo.setCurrentIndex(idx)
        if "fur" in ov: self.fur_btn._color = ov["fur"]; self.fur_btn._refresh()
        if "pattern" in ov:
            _pi = self.pattern_combo.findData(ov["pattern"])
            if _pi >= 0: self.pattern_combo.setCurrentIndex(_pi)
        if "scale_mul" in ov: self.size_slider.setValue(int(ov["scale_mul"] * 100))
        self.fluffy_check.setChecked(bool(ov.get("fluffy", breed.get("fluffy", False))))
        self.custom_info.setText(res["description"])
        self._refresh_preview()

    def _randomize(self):
        for btn, lo, hi in ((self.fur_btn, 60, 235), (self.belly_btn, 140, 255), (self.eye_btn, 30, 160)):
            c = QColor(self.rng.randint(lo, hi), self.rng.randint(lo, hi), self.rng.randint(lo, hi))
            btn._color = c.name(); btn._refresh()
        _pi = self.pattern_combo.findData(self.rng.choice(PATTERNS))
        if _pi >= 0: self.pattern_combo.setCurrentIndex(_pi)
        self.acc_combo.setCurrentText(self.rng.choice(ACCESSORIES))
        self.style_combo.setCurrentText(self.rng.choice(ART_STYLES))
        self.size_slider.setValue(self.rng.randint(60, 160))
        self.fluffy_check.setChecked(self.rng.random() < .4)
        self._refresh_preview()

    def _apply_preset(self, name):
        vals = PALETTE_PRESETS[name]
        self.fur_btn._color = vals["fur"]; self.belly_btn._color = vals["belly"]
        self.eye_btn._color = vals["eye"]
        _pi = self.pattern_combo.findData(vals["pattern"])
        if _pi >= 0: self.pattern_combo.setCurrentIndex(_pi)
        for b in (self.fur_btn, self.belly_btn, self.eye_btn): b._refresh()
        self._refresh_preview()

    def _import_files(self, paths):
        from . import storage as _storage
        from pathlib import Path as _P
        dest = _P(_storage.data_path()).parent / "packs"
        media_paths, sheet_paths = [], []
        for raw in paths:
            p = _P(raw)
            # still-image sheets go through the cel importer (background
            # keying + island slicing); GIFs/folders keep the media importer
            if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
                sheet_paths.append(raw)
            else:
                media_paths.append(raw)
        packs = []
        if media_paths:
            packs += import_media(media_paths, dest)
        if sheet_paths:
            from .cel_importer import build_pack as _build_cel_pack
            for sp in sheet_paths:
                try:
                    packs.append(_build_cel_pack(sp, dest, mode="islands"))
                except Exception:
                    packs += import_media([sp], dest)
        for pack in packs:
            self._sprite_packs[pack.id] = pack
            self.sprite_combo.addItem(f"{pack.name}", pack.id)
        if packs:
            self.sprite_combo.setCurrentIndex(self.sprite_combo.findData(packs[-1].id))
            self._refresh_preview()
        return packs

    def _import_dialog(self):
        from PyQt6.QtWidgets import QFileDialog
        files, _ = QFileDialog.getOpenFileNames(
            self, "Import sprite art", "",
            "Images (*.gif *.png *.webp *.apng *.jpg *.bmp);;All files (*)")
        if files:
            self._import_files(files)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self._import_files(paths)
            e.acceptProposedAction()
        else:
            e.ignore()

    def collect_cfg(self):
        return dict(fur=self.fur_btn._color, belly=self.belly_btn._color, eye=self.eye_btn._color,
                    eyes=self.eye_style_combo.currentData() or "",
                    pattern=self.pattern_combo.currentData() or self.pattern_combo.currentText(),
                    style=self.style_combo.currentText(),
                    accessory=self.acc_combo.currentData() or self.acc_combo.currentText(),
                    sprite_pack=self.sprite_combo.currentData() or "none",
                    acc_color=self.acc_btn._color,
                    fluffy=self.fluffy_check.isChecked(),
                    gender=self.gender_combo.currentText() if self.gender_combo.currentText() != "—" else "",
                    scale_mul=self.size_slider.value() / 100.0,
                    speed_mul=self.speed_slider.value() / 100.0)

    def _refresh_preview(self, *_):
        breed_id = self.breed_combo.currentData() or "corgi"
        self.preview.set_pet(breed_id, self.collect_cfg())
        self.size_val.setText(f"{self.size_slider.value()/100:.2f}×")

    def _accept(self):
        if not self.name_edit.text().strip():
            self.name_edit.setText(BREED_BY_ID[self.breed_combo.currentData() or "corgi"]["name"])
        self.accept()

    def result_record(self):
        breed_id = self.breed_combo.currentData() or "corgi"
        rec = dict(self.editing or {})
        rec.update(breed_id=breed_id, name=self.name_edit.text().strip(),
                   personality=self.pers_combo.currentData(), cfg=self.collect_cfg())
        return rec
