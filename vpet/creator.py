"""Pet Creator dialog: species/breed picker, custom-request generator and
live animated preview (the same renderer the desktop pets use)."""
from __future__ import annotations
import math, random, time
from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                             QSlider, QVBoxLayout, QWidget)

from .data import (BREEDS, BREED_BY_ID, CATEGORIES, FAMILIES, PERSONALITIES, PATTERNS,
                   ART_STYLES, ACCESSORIES, parse_custom_request)
from .renderer import CANVAS_W, CANVAS_H, draw_pet, render_pixmap


class PreviewWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(330, 280)
        self.breed_id, self.cfg = "corgi", {}
        self.state = "walk"
        self.timer = QTimer(self); self.timer.timeout.connect(self.update); self.timer.start(60)
    def set_pet(self, breed_id, cfg):
        self.breed_id, self.cfg = breed_id, dict(cfg); self.update()
    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#fdf6e9"))
        # ground line
        p.setPen(QColor("#d8c9a8")); p.drawLine(10, 246, 320, 246)
        breed = BREED_BY_ID[self.breed_id]
        cfg = dict(self.cfg); cfg["_look"] = (0.4 * math.sin(time.monotonic() * .7), 0.1)
        t = time.monotonic()
        if cfg.get("style") == "pixel":
            small = render_pixmap(breed, cfg, state=self.state, t=t, w=84, h=66)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawPixmap(self.rect(), small, small.rect())
        else:
            p.save(); p.translate(25, 24); s = 280 / CANVAS_W; p.scale(s, s)
            draw_pet(p, breed, cfg, state=self.state, t=t, facing=1,
                     look=(0.4 * math.sin(t * .7), 0.1), blink=(t % 3.9) < .13, happy=True)
            p.restore()
        p.end()


class PetCreatorDialog(QDialog):
    def __init__(self, parent=None, record=None):
        super().__init__(parent)
        self.setWindowTitle("VPet — Pet Creator")
        self.setMinimumSize(900, 620)
        self.editing = record
        self.rng = random.Random()
        breed0 = BREED_BY_ID[record["breed_id"]] if record else BREED_BY_ID["corgi"]
        cfg0 = dict(record.get("cfg", {})) if record else {}

        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.preview = PreviewWidget()
        left.addWidget(self.preview)
        self.blurb = QLabel(breed0.get("blurb", "")); self.blurb.setWordWrap(True)
        self.blurb.setFixedWidth(330)
        left.addWidget(self.blurb)
        # quick animation-state previews
        row = QHBoxLayout()
        for st in ("walk", "eat", "sleep", "play", "petted"):
            b = QPushButton(st); b.clicked.connect(lambda _=False, s=st: setattr(self.preview, "state", s))
            row.addWidget(b)
        left.addLayout(row)
        left.addStretch(1)
        root.addLayout(left)

        form_host = QWidget(); form = QFormLayout(form_host)
        self.cat_combo = QComboBox(); self.cat_combo.addItems(CATEGORIES)
        self.cat_combo.currentTextChanged.connect(self._refill_breeds)
        form.addRow("Category", self.cat_combo)
        self.breed_combo = QComboBox(); self.breed_combo.currentTextChanged.connect(self._breed_changed)
        form.addRow("Species / Breed", self.breed_combo)

        # AI custom request
        self.custom_edit = QLineEdit(); self.custom_edit.setPlaceholderText(
            "e.g. A fluffy white Samoyed puppy · a tiny orange kitten · a blue budgie")
        gen_btn = QPushButton("✨ Generate from description")
        gen_btn.clicked.connect(self._apply_custom)
        self.custom_info = QLabel(""); self.custom_info.setWordWrap(True); self.custom_info.setFixedWidth(420)
        form.addRow("Custom request", self.custom_edit)
        form.addRow("", gen_btn); form.addRow("", self.custom_info)

        self.name_edit = QLineEdit(record.get("name", "Mochi") if record else "Mochi")
        form.addRow("Name", self.name_edit)
        self.pers_combo = QComboBox()
        for k, v in PERSONALITIES.items(): self.pers_combo.addItem(v["label"], k)
        form.addRow("Personality", self.pers_combo)
        self.gender_combo = QComboBox(); self.gender_combo.addItems(["—", "Female", "Male"])
        form.addRow("Gender (optional)", self.gender_combo)
        self.style_combo = QComboBox(); self.style_combo.addItems(ART_STYLES)
        form.addRow("Art style", self.style_combo)
        self.pattern_combo = QComboBox(); self.pattern_combo.addItems(PATTERNS)
        form.addRow("Pattern / markings", self.pattern_combo)
        self.acc_combo = QComboBox(); self.acc_combo.addItems(ACCESSORIES)
        form.addRow("Accessory / outfit", self.acc_combo)

        self.fur_btn = self._color_btn("Fur / feathers / skin", breed0["fur"])
        self.belly_btn = self._color_btn("Belly / secondary", breed0.get("belly", "#f5ead9"))
        self.eye_btn = self._color_btn("Eyes", breed0.get("eye", "#3a2415"))
        self.acc_btn = self._color_btn("Accessory colour", cfg0.get("acc_color", "#d95f5f"))
        for lbl, btn in (("Fur / feather / skin colour", self.fur_btn),
                         ("Belly / secondary colour", self.belly_btn),
                         ("Eye colour", self.eye_btn), ("Accessory colour", self.acc_btn)):
            form.addRow(lbl, btn)

        self.size_slider = QSlider(Qt.Orientation.Horizontal); self.size_slider.setRange(45, 190); self.size_slider.setValue(100)
        self.size_val = QLabel("1.00×")
        srow = QHBoxLayout(); srow.addWidget(self.size_slider); srow.addWidget(self.size_val)
        sw = QWidget(); sw.setLayout(srow); form.addRow("Body size", sw)
        self.speed_slider = QSlider(Qt.Orientation.Horizontal); self.speed_slider.setRange(40, 220); self.speed_slider.setValue(100)
        form.addRow("Movement speed", self.speed_slider)

        rand_btn = QPushButton("🎲 Randomize look")
        rand_btn.clicked.connect(self._randomize)
        form.addRow("", rand_btn)

        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(form_host)
        scroll.setFixedWidth(480)
        root.addWidget(scroll)

        bottom = QVBoxLayout()
        self.ok_btn = QPushButton("Save changes" if record else "Spawn pet on my desktop ♥")
        self.ok_btn.clicked.connect(self._accept)
        cancel = QPushButton("Cancel"); cancel.clicked.connect(self.reject)
        bottom.addWidget(self.ok_btn); bottom.addWidget(cancel)
        root.addLayout(bottom)

        # init controls from breed/record
        self.cat_combo.setCurrentText(FAMILIES[breed0["family"]]["category"])
        self._refill_breeds()
        self.breed_combo.setCurrentIndex(max(0, self.breed_combo.findData(breed0["id"])))
        self.breed_combo.setItemData(self.breed_combo.currentIndex(), breed0["id"])
        if record:
            self.pers_combo.setCurrentIndex(max(0, self.pers_combo.findData(record.get("personality", "playful"))))
            cfg = record.get("cfg", {})
            if "fur" in cfg: self.fur_btn._color = cfg["fur"]
            if "belly" in cfg: self.belly_btn._color = cfg["belly"]
            if "eye" in cfg: self.eye_btn._color = cfg["eye"]
            if "acc_color" in cfg: self.acc_btn._color = cfg["acc_color"]
            if cfg.get("pattern"): self.pattern_combo.setCurrentText(cfg["pattern"])
            if cfg.get("style"): self.style_combo.setCurrentText(cfg["style"])
            if cfg.get("accessory"): self.acc_combo.setCurrentText(cfg["accessory"])
            if cfg.get("gender") and cfg["gender"] in ("Female", "Male"):
                self.gender_combo.setCurrentText(cfg["gender"])
            if cfg.get("scale_mul"):
                self.size_slider.setValue(int(cfg["scale_mul"] * 100))
            if cfg.get("speed_mul"):
                self.speed_slider.setValue(int(cfg["speed_mul"] * 100))
            for b in (self.fur_btn, self.belly_btn, self.eye_btn, self.acc_btn): b._refresh()
        for w in (self.style_combo, self.pattern_combo, self.acc_combo, self.gender_combo,
                  self.size_slider, self.speed_slider):
            sig = w.currentTextChanged if hasattr(w, "currentTextChanged") else w.valueChanged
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
            b.setStyleSheet(f"background:{b._color};color:{'#222' if QColor(b._color).lightness()>150 else '#fff'};font-weight:bold")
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
        # adopt breed defaults (unless user already specialised colours of
        # the same breed, preview picks them up only on first select)
        self.fur_btn._color = breed["fur"]; self.belly_btn._color = breed.get("belly", "#f5ead9")
        self.eye_btn._color = breed.get("eye", "#3a2415")
        if breed.get("pattern") in PATTERNS: self.pattern_combo.setCurrentText(breed["pattern"])
        for b in (self.fur_btn, self.belly_btn, self.eye_btn): b._refresh()
        self._refresh_preview()

    def _apply_custom(self):
        res = parse_custom_request(self.custom_edit.text())
        bid = res["breed_id"]; breed = BREED_BY_ID[bid]
        ov = res["overrides"]
        self.cat_combo.setCurrentText(FAMILIES[breed["family"]]["category"])
        self._refill_breeds()
        idx = self.breed_combo.findData(bid)
        if idx >= 0: self.breed_combo.setCurrentIndex(idx)
        if "fur" in ov: self.fur_btn._color = ov["fur"]; self.fur_btn._refresh()
        if "pattern" in ov: self.pattern_combo.setCurrentText(ov["pattern"])
        if "scale_mul" in ov: self.size_slider.setValue(int(ov["scale_mul"] * 100))
        if ov.get("fluffy"): self._custom_fluffy = True
        self.custom_info.setText(res["description"])
        self._refresh_preview()

    def _randomize(self):
        breed = BREED_BY_ID[self.breed_combo.currentData() or "corgi"]
        for btn, lo, hi in ((self.fur_btn, 60, 235), (self.belly_btn, 140, 255), (self.eye_btn, 30, 160)):
            c = QColor(self.rng.randint(lo, hi), self.rng.randint(lo, hi), self.rng.randint(lo, hi))
            btn._color = c.name(); btn._refresh()
        self.pattern_combo.setCurrentText(self.rng.choice(PATTERNS))
        self.acc_combo.setCurrentText(self.rng.choice(ACCESSORIES))
        self.style_combo.setCurrentText(self.rng.choice(ART_STYLES))
        self.size_slider.setValue(self.rng.randint(60, 160))
        self._refresh_preview()

    def collect_cfg(self):
        breed = BREED_BY_ID[self.breed_combo.currentData() or "corgi"]
        cfg = dict(fur=self.fur_btn._color, belly=self.belly_btn._color, eye=self.eye_btn._color,
                   pattern=self.pattern_combo.currentText(), style=self.style_combo.currentText(),
                   accessory=self.acc_combo.currentText(), acc_color=self.acc_btn._color,
                   gender=self.gender_combo.currentText() if self.gender_combo.currentText() != "—" else "",
                   scale_mul=self.size_slider.value() / 100.0,
                   speed_mul=self.speed_slider.value() / 100.0)
        if getattr(self, "_custom_fluffy", False): cfg["fluffy"] = True
        elif self.editing and self.editing.get("cfg", {}).get("fluffy"): cfg["fluffy"] = True
        return cfg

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
