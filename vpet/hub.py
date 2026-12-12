"""Companion Hub: unified control center (Companion chat, My Pets &
Adopt, Focus Studio, Journal & Wardrobe, Packs & Settings).

Chat commands are parsed offline by parse_command(); an optional
OpenAI-compatible endpoint (Settings) can answer free-form chat instead.
"""
from __future__ import annotations
import json, logging, queue, re, threading, urllib.request

logger = logging.getLogger(__name__)

from .data import BREEDS, BREED_BY_ID, FAMILIES, FEATURED_BREEDS, archetype_of
from .progression import TRICKS, xp_progress

_TRICK_PHRASES = {"roll over": "roll_over", "backflip": "backflip",
                  "zoomies": "zoomies", "bring me a gift": "gift_bring",
                  "bring a gift": "gift_bring", "gift": "gift_bring"}


def _find_pet(text, pets, active):
    low = text.lower()
    for pet in pets:
        if pet.name.lower() in low:
            return pet
    return active


def parse_command(text, pets=(), active=None):
    """Parse a chat line into {kind, pet, arg, minutes, confirm}.
    Pure and deterministic — execution happens in CompanionHub."""
    raw = (text or "").strip()
    low = raw.lower()
    pet = _find_pet(low, pets, active)
    cmd = {"kind": "chat", "pet": pet, "arg": None, "minutes": None, "confirm": False, "raw": raw}

    if re.search(r"\b(release|rehome|goodbye|let .* go)\b", low):
        cmd.update(kind="release", confirm=True)
        return cmd
    if "focus" in low and "pause" in low:
        cmd["kind"] = "focus_pause"; return cmd
    if "focus" in low and "stop" in low:
        cmd["kind"] = "focus_stop"; return cmd
    m = re.search(r"(\d{1,3})\s*(m|min|mins|minutes?)\b", low)
    if "focus" in low or "pomodoro" in low or "concentrat" in low:
        cmd.update(kind="focus_start", minutes=int(m.group(1)) if m else 25)
        return cmd
    if "laser" in low and ("off" in low or "stop" in low):
        cmd["kind"] = "laser_off"; return cmd
    if "laser" in low:
        cmd["kind"] = "laser_on"; return cmd
    for phrase, key in _TRICK_PHRASES.items():
        if phrase in low:
            cmd.update(kind="trick", arg=key); return cmd
    _species_words = [("roar", "mini_roar"), ("prowl", "stalk"), ("stalk", "stalk"),
                      ("chomp", "jaw_chomp"), ("bask", "bask"), ("hover", "hover"),
                      ("breath fire", "breath_puff"), ("breath puff", "breath_puff"),
                      ("breathe fire", "breath_puff"), ("swim", "swim")]
    for word, st in _species_words:
        if word in low:
            cmd.update(kind="species_action", arg=st); return cmd
    if "perch" in low or "on my window" in low or "window top" in low:
        cmd["kind"] = "perch"; return cmd
    if re.search(r"\bsummon\b|\badopt\b|\badd a\b|\bget a\b", low):
        for b in BREEDS:
            if b["name"].lower() in low or FAMILIES[b["family"]]["label"].lower() in low:
                cmd.update(kind="summon", arg=b["id"]); return cmd
        words = set(re.findall(r"[a-z]+", low))
        for b in BREEDS:
            name_words = [wd for wd in b["name"].lower().split() if len(wd) > 3]
            if any(wd in words for wd in name_words):
                cmd.update(kind="summon", arg=b["id"]); return cmd
        cmd.update(kind="summon", arg=None); return cmd
    if any(w in low for w in ("feed", "treat", "eat", "hungry", "snack")):
        cmd["kind"] = "feed"; return cmd
    if any(w in low for w in ("play", "fetch", "ball", "toy", "throw")):
        cmd["kind"] = "play"; return cmd
    if any(w in low for w in ("brush", "groom")):
        cmd["kind"] = "groom"; return cmd
    if any(w in low for w in ("bath", "bathe")):
        cmd["kind"] = "bathe"; return cmd
    if any(w in low for w in ("sleep", "nap", "tired")) and "window" not in low:
        cmd["kind"] = "sleep"; return cmd
    if any(w in low for w in ("wake", "good morning")):
        cmd["kind"] = "wake"; return cmd
    if any(w in low for w in ("how are you", "how do you feel", "status", "mood")):
        cmd["kind"] = "status"; return cmd
    if any(w in low for w in ("help", "what can you do")):
        cmd["kind"] = "help"; return cmd
    if re.search(r"^(hi|hello|hey|hiya)\b", low):
        cmd["kind"] = "greet"; return cmd
    return cmd


def offline_reply(cmd, pet):
    """Personality-flavoured offline chat replies (no network)."""
    if pet is None:
        return "Add a pet first (Adopt tab!) — then we can talk. 🐾"
    fam_sound = FAMILIES[pet.breed["family"]]["sound"]
    kind = cmd["kind"]
    if kind == "greet":
        return random_greet(pet)
    if kind == "status":
        s = pet.brain.stats
        mood = "sleepy 😴" if s["sleepiness"] > 70 else "happy 😸" if s["happiness"] > 70 else "okay 🙂"
        hung = "a bit peckish — a snack?" if s["hunger"] < 40 else "well fed"
        return f"I'm feeling {mood} — {hung} Bond Lv {pet.bond.level} with you. {fam_sound}"
    if kind == "help":
        return ('Try: "feed <pet>", "play", "turn on laser", "do a backflip", '
                '"nap on my window", "start 25m focus", "summon a fox", "how are you?"')
    return f"{fam_sound} …tell me more? (try “help” for things I can do)"


def random_greet(pet):
    import random as _r
    fam_sound = FAMILIES[pet.breed["family"]]["sound"]
    return _r.choice([
        f"Hi! {pet.name} here. {fam_sound}",
        f"Hey hey! So glad you stopped by. {fam_sound}",
        f"*happy wiggle* Hi from {pet.name}!",
    ])


def phase_for_hour(hour):
    """Time-of-day diorama phase for a local hour 0-23."""
    h = int(hour) % 24
    if 5 <= h < 8:
        return "sunrise"
    if 8 <= h < 17:
        return "day"
    if 17 <= h < 21:
        return "sunset"
    return "night"


GALLERY_FILTERS = ["All", "Featured", "Big Cats", "Reptiles & Dinos", "Mythical",
                   "Aquatic", "Dogs", "Cats", "Wild & Farm", "Sprite Packs"]

_PORTRAIT_CACHE = {}


def filter_key_for_breed(breed):
    arch = archetype_of(breed)
    return {
        "Big Cat": "Big Cats", "Reptile": "Reptiles & Dinos", "Mythical": "Mythical",
        "Aquatic": "Aquatic", "Dog": "Dogs", "Cat": "Cats",
    }.get(arch, "Wild & Farm")


def _subsequence(needle, haystack):
    it = iter(haystack)
    return all(ch in it for ch in needle)


def breed_matches(breed, query):
    """Fuzzy search over breed name / archetype / family / category.
    Tolerant (substring / word-prefix) without matching unrelated breeds
    the way raw subsequences do ('gator' must not match goat+farm)."""
    if not query:
        return True
    fam = FAMILIES.get(breed.get("family", ""), {})
    hay = (f"{breed.get('name', '')} {archetype_of(breed) if breed.get('family') in FAMILIES else ''} "
           f"{fam.get('label', '')} {fam.get('category', '')}").lower()
    words = hay.split()

    def tok_ok(tok):
        if tok in hay:
            return True
        return any(w.startswith(tok) or tok.startswith(w) for w in words if len(w) >= 3)

    return all(tok_ok(tok) for tok in query.lower().split())


# ================================================================ Hub window
try:
    from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer
    from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QPixmap
    from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog,
                                 QFileDialog, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
                                 QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                                 QProgressBar, QPushButton, QScrollArea, QSlider,
                                 QSpinBox, QStackedWidget, QVBoxLayout, QWidget)
    from .creator import PreviewWidget
    from .icons import icon_pixmap, set_button_icon
    from .renderer import render_pixmap

    class ProgressRing(QWidget):
        """Custom-painted circular progress ring (focus timer / bond XP)."""
        def __init__(self, size=72):
            super().__init__()
            self.setFixedSize(size, size)
            self.fraction = 0.0
            self.center_text = ""
            self.color = QColor("#6DA34D")
            self.track = QColor(0, 0, 0, 30)

        def set_fraction(self, frac, text=""):
            self.fraction = max(0.0, min(1.0, float(frac)))
            self.center_text = text
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = min(self.width(), self.height()) / 2 - 6
            rect = self.rect().adjusted(6, 6, -6, -6)
            p.setPen(QPen(self.track, 7))
            p.drawArc(rect, 0, 360 * 16)
            p.setPen(QPen(self.color, 7))
            p.setCapStyle(Qt.PenCapStyle.RoundCap) if hasattr(p, "setCapStyle") else None
            p.drawArc(rect, 90 * 16, -int(self.fraction * 360 * 16))
            if self.center_text:
                p.setPen(QColor(self.palette().color(self.foregroundRole())) if False else QColor("#888888"))
                from PyQt6.QtGui import QFont as _QF
                p.setFont(_QF("Segoe UI", 11, _QF.Weight.Bold))
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.center_text)
            p.end()

    class DioramaWidget(QWidget):
        """Cozy time-of-day room backdrop with the live pet preview inside."""
        PHASES = {
            "sunrise": ("#FFE3C2", "#FFB98A", "#F7C59F", "#E8B4B8"),
            "day":     ("#DFF3FF", "#FFF3D6", "#CDEBC0", "#A8D8A8"),
            "sunset":  ("#FFD9B0", "#FF9E7A", "#F2A65A", "#9A7BB8"),
            "night":   ("#141B2D", "#1E2A44", "#2C3E63", "#1F2A1F"),
        }

        def __init__(self):
            super().__init__()
            self.setFixedSize(340, 300)
            self.phase = "day"
            self._preview = None

        def set_preview(self, widget):
            self._preview = widget
            widget.setParent(self)
            self._place_preview()

        def _place_preview(self):
            if self._preview is not None:
                self._preview.move((self.width() - self._preview.width()) // 2,
                                   self.height() - self._preview.height() - 8)

        def resizeEvent(self, e):
            self._place_preview()
            super().resizeEvent(e)

        def set_phase(self, phase):
            if phase != self.phase:
                self.phase = phase
                self.update()

        def paintEvent(self, _):
            sky1, sky2, hill1, hill2 = self.PHASES.get(self.phase, self.PHASES["day"])
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            grad = QLinearGradient(0, 0, 0, self.height())
            grad.setColorAt(0.0, QColor(sky1)); grad.setColorAt(1.0, QColor(sky2))
            p.fillRect(self.rect(), grad)
            p.setPen(Qt.PenStyle.NoPen)
            if self.phase == "night":
                p.setBrush(QColor("#F5F0D6"))
                p.drawEllipse(self.width() - 92, 26, 34, 34)
                p.setBrush(QColor(sky1))
                p.drawEllipse(self.width() - 82, 20, 30, 30)
                p.setBrush(QColor(255, 255, 255, 200))
                import random as _r
                rnd = _r.Random(42)
                for _ in range(36):
                    p.drawEllipse(rnd.randrange(6, self.width() - 8), rnd.randrange(6, 150), 2, 2)
            else:
                p.setBrush(QColor(255, 214, 140, 210))
                p.drawEllipse(self.width() - 110, 30, 52, 52)
                p.setBrush(QColor(255, 255, 255, 140))
                for (cx, cy, s) in [(40, 48, 1.0), (150, 30, 0.7), (230, 66, 0.85)]:
                    p.drawEllipse(int(cx), int(cy), int(74 * s), int(20 * s))
            p.setBrush(QColor(hill2))
            p.drawEllipse(-60, self.height() - 130, self.width() + 140, 240)
            p.setBrush(QColor(hill1))
            p.drawEllipse(-40, self.height() - 92, self.width() + 90, 220)
            p.end()

    class _GalleryCard(QFrame):
        """Gallery card with hover portrait swap via native enter/leave
        events (no event filters — filtering during reparenting crashes)."""
        _portrait_label = None
        _pm_idle = None
        _pm_hover = None

        def enterEvent(self, e):
            if self._portrait_label is not None and self._pm_hover is not None:
                self._portrait_label.setPixmap(self._pm_hover)
            super().enterEvent(e)

        def leaveEvent(self, e):
            if self._portrait_label is not None and self._pm_idle is not None:
                self._portrait_label.setPixmap(self._pm_idle)
            super().leaveEvent(e)

    class _CelPreview(QWidget):
        """Animated 12 fps pack preview on checkerboard/light/dark."""

        def __init__(self):
            super().__init__()
            self.setFixedSize(430, 300)
            self._states = {}
            self._order = []
            self._idx = 0
            self.pixel_art = False
            self.backdrop = "checker"
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._advance)
            self._timer.setInterval(83)

        def set_frames(self, states_by_state, pixel_art=False):
            self._states = {s: fs for s, fs in states_by_state.items() if fs}
            self._order = list(self._states.keys())
            self._idx = 0
            self.pixel_art = pixel_art
            if self._order:
                self._timer.start()
            else:
                self._timer.stop()
            self.update()

        def _advance(self):
            self._idx += 1
            self.update()

        def _current(self):
            if not self._order:
                return None
            st = self._order[(self._idx // 3) % len(self._order)]
            frames = self._states[st]
            return frames[(self._idx) % len(frames)]

        def set_backdrop(self, mode):
            self.backdrop = mode
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = self.rect()
            if self.backdrop == "dark":
                p.fillRect(r, QColor("#23262B"))
            elif self.backdrop == "light":
                p.fillRect(r, QColor("#FFFFFF"))
            else:
                p.fillRect(r, QColor("#FFFFFF"))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor("#C9CED6")))
                cell = 14
                for yy in range(0, r.height(), cell):
                    for xx in range(0, r.width(), cell):
                        if ((xx // cell) + (yy // cell)) % 2 == 0:
                            p.fillRect(xx, yy, cell, cell, QBrush(QColor("#C9CED6")))
            img = self._current()
            if img is not None:
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                                not self.pixel_art)
                pm = QPixmap.fromImage(img)
                scaled = pm.scaled(r.width() - 16, r.height() - 16,
                                   Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation
                                   if not self.pixel_art else
                                   Qt.TransformationMode.FastTransformation)
                p.drawPixmap((r.width() - scaled.width()) // 2,
                             (r.height() - scaled.height()) // 2, scaled)
            p.end()

    class _CelImportDialog(QDialog):
        """Import Sprite Sheet / Cel Art wizard: drop a sheet/GIF/folder,
        tune keying + slicing, preview live at 12 fps, save & spawn."""

        def __init__(self, manager, parent=None):
            super().__init__(parent)
            self.manager = manager
            self.setAcceptDrops(True)
            self.setWindowTitle("Import Sprite Sheet / Cel Art")
            self.setMinimumSize(760, 560)
            self._source = None
            self._debounce = QTimer(self)
            self._debounce.setSingleShot(True)
            self._debounce.setInterval(160)
            self._debounce.timeout.connect(self._refresh_preview)
            lay = QVBoxLayout(self)
            lay.setContentsMargins(16, 16, 16, 16); lay.setSpacing(10)
            lay.addWidget(QLabel("Import Sprite Sheet / Cel Art", objectName="h1"))
            lay.addWidget(QLabel("Drop a sprite sheet PNG/JPG/WebP, animated GIF, or a folder "
                                 "of PNG frames anywhere on this window — solid white, cream "
                                 "or green backgrounds are keyed out automatically.",
                                 objectName="hint"))
            row = QHBoxLayout()
            browse = QPushButton("Choose file or folder…"); browse.setObjectName("primaryBtn")
            try:
                set_button_icon(browse, "import", 16, "#FFFFFF")
            except Exception:
                pass
            browse.clicked.connect(self._browse)
            row.addWidget(browse)
            self.src_label = QLabel("No sheet chosen yet", objectName="hint")
            row.addWidget(self.src_label, 1)
            lay.addLayout(row)

            form = QGridLayout(); form.setSpacing(8)
            form.addWidget(QLabel("Slicing"), 0, 0)
            self.mode_combo = QComboBox()
            self.mode_combo.addItem("Auto-detect poses (islands)", "islands")
            self.mode_combo.addItem("Fixed grid (rows × cols)", "grid")
            self.mode_combo.currentIndexChanged.connect(lambda *_: self._schedule())
            form.addWidget(self.mode_combo, 0, 1)
            self.rows_spin = QSpinBox(); self.rows_spin.setRange(1, 16); self.rows_spin.setValue(4)
            self.cols_spin = QSpinBox(); self.cols_spin.setRange(1, 16); self.cols_spin.setValue(4)
            for sp in (self.rows_spin, self.cols_spin):
                sp.valueChanged.connect(lambda *_: self._schedule())
            grid_row = QHBoxLayout()
            grid_row.addWidget(QLabel("Rows")); grid_row.addWidget(self.rows_spin)
            grid_row.addWidget(QLabel("Cols")); grid_row.addWidget(self.cols_spin)
            grid_row.addStretch(1)
            gw = QWidget(); gw.setLayout(grid_row)
            form.addWidget(gw, 0, 2)
            form.addWidget(QLabel("Background"), 1, 0)
            self.bg_combo = QComboBox()
            for label, val in [("Auto (detect)", "auto"), ("Corner flood-fill", "flood"),
                               ("Chroma green", "chroma_green"),
                               ("Chroma magenta", "chroma_magenta"),
                               ("Keep existing transparency", "keep")]:
                self.bg_combo.addItem(label, val)
            self.bg_combo.currentIndexChanged.connect(lambda *_: self._schedule())
            form.addWidget(self.bg_combo, 1, 1)
            self.tol_slider = QSlider(Qt.Orientation.Horizontal)
            self.tol_slider.setRange(0, 90); self.tol_slider.setValue(28)
            self.tol_slider.valueChanged.connect(self._tol_changed)
            tol_row = QHBoxLayout()
            tol_row.addWidget(self.tol_slider, 1)
            self.tol_label = QLabel("28")
            tol_row.addWidget(self.tol_label)
            tw = QWidget(); tw.setLayout(tol_row)
            form.addWidget(tw, 1, 2)
            form.addWidget(QLabel("Row states"), 2, 0)
            self.row_state_combos = []
            mapper = QHBoxLayout()
            from .cel_importer import ROW_STATE_DEFAULTS as _RSD
            for i in range(4):
                cb = QComboBox()
                for sname in _RSD:
                    cb.addItem(sname, sname)
                cb.setCurrentIndex(i if i < len(_RSD) else 0)
                cb.currentIndexChanged.connect(lambda *_: self._schedule())
                self.row_state_combos.append(cb)
                mapper.addWidget(QLabel(f"Row {i + 1}"))
                mapper.addWidget(cb)
            mw = QWidget(); mw.setLayout(mapper)
            form.addWidget(mw, 2, 1, 1, 2)
            form.addWidget(QLabel("Scaling"), 3, 0)
            self.pixel_check = QCheckBox("Crisp pixel scaling (pixel-art pack)")
            self.pixel_check.toggled.connect(lambda *_: self._schedule())
            form.addWidget(self.pixel_check, 3, 1)
            form.addWidget(QLabel("Pack name"), 4, 0)
            self.name_edit = QLineEdit()
            form.addWidget(self.name_edit, 4, 1, 1, 2)
            lay.addLayout(form)

            prev_row = QHBoxLayout()
            self.preview = _CelPreview()
            prev_row.addWidget(self.preview)
            bd_col = QVBoxLayout()
            bd_col.addWidget(QLabel("Backdrop", objectName="hint"))
            self._bd_group = QButtonGroup(self); self._bd_group.setExclusive(True)
            for label, mode in (("Checkerboard", "checker"), ("Light", "light"), ("Dark", "dark")):
                b = QPushButton(label); b.setObjectName("pillBtn"); b.setCheckable(True)
                if mode == "checker":
                    b.setChecked(True)
                b.clicked.connect(lambda _=False, m=mode: self.preview.set_backdrop(m))
                self._bd_group.addButton(b)
                bd_col.addWidget(b)
            bd_col.addStretch(1)
            prev_row.addLayout(bd_col)
            lay.addLayout(prev_row)
            self.state_label = QLabel("", objectName="hint")
            lay.addWidget(self.state_label)
            self.error_label = QLabel("", objectName="hint")
            self.error_label.setWordWrap(True)
            lay.addWidget(self.error_label)
            btn_row = QHBoxLayout()
            cancel = QPushButton("Cancel"); cancel.clicked.connect(self.reject)
            self.save_btn = QPushButton("Save pack & spawn pet"); self.save_btn.setObjectName("primaryBtn")
            try:
                set_button_icon(self.save_btn, "plus", 16, "#FFFFFF")
            except Exception:
                pass
            self.save_btn.clicked.connect(self._save_and_spawn)
            self.save_btn.setEnabled(False)
            btn_row.addStretch(1)
            btn_row.addWidget(cancel); btn_row.addWidget(self.save_btn)
            lay.addLayout(btn_row)

        # -- helpers ------------------------------------------------------
        def _tol_changed(self, v):
            self.tol_label.setText(str(v))
            self._schedule()

        def _schedule(self):
            if self._source:
                self._debounce.start()

        def _kwargs(self):
            from .cel_importer import ROW_STATE_DEFAULTS as _RSD
            return dict(mode=self.mode_combo.currentData() or "islands",
                        rows=self.rows_spin.value(), cols=self.cols_spin.value(),
                        row_states=[cb.currentData() for cb in self.row_state_combos]
                        or list(_RSD),
                        tolerance=self.tol_slider.value(),
                        bg_mode=self.bg_combo.currentData() or "auto")

        def _browse(self):
            path, _sel = QFileDialog.getOpenFileName(
                self, "Choose a sprite sheet", "",
                "Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp)")
            if not path:
                folder = QFileDialog.getExistingDirectory(self, "Or choose a folder of frames")
                path = folder or ""
            if path:
                self._set_source(path)

        def _set_source(self, path):
            from pathlib import Path as _P
            self._source = path
            self.src_label.setText(_P(path).name)
            if not self.name_edit.text().strip():
                self.name_edit.setText(_P(path).stem.replace("_", " ").title())
            self.error_label.setText("")
            self._schedule()

        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls():
                e.acceptProposedAction()
            else:
                e.ignore()

        def dropEvent(self, e):
            paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
            if paths:
                self._set_source(paths[0])
                e.acceptProposedAction()
            else:
                e.ignore()

        def _refresh_preview(self):
            if not self._source:
                return
            from .cel_importer import preview_state_frames
            try:
                frames = preview_state_frames(self._source, **self._kwargs())
            except Exception as exc:
                self.preview.set_frames({})
                self.error_label.setText(f"Could not read that sheet: {exc}")
                self.save_btn.setEnabled(False)
                return
            self.error_label.setText("")
            self.preview.set_frames(frames, pixel_art=self.pixel_check.isChecked())
            total = sum(len(v) for v in frames.values())
            self.state_label.setText(
                "Found: " + ", ".join(f"{s} × {len(fs)}" for s, fs in frames.items())
                + f"  ({total} frames)")
            self.save_btn.setEnabled(True)

        def _save_and_spawn(self):
            if not self._source:
                return
            from .cel_importer import build_pack
            from . import storage as _storage
            try:
                pack = build_pack(self._source, self.manager.user_pack_dir(),
                                  name=self.name_edit.text().strip() or None,
                                  pixel_art=self.pixel_check.isChecked(),
                                  **self._kwargs())
            except Exception as exc:
                self.error_label.setText(f"Save failed: {exc}")
                return
            self.manager.register_pack(pack)
            rec = _storage.new_pet_record("corgi", pack.name, "playful",
                                          cfg={"sprite_pack": pack.id})
            win = self.manager.spawn_pet(rec)
            if win is not None and hasattr(win, "say"):
                win.say(f"Hi! I'm {win.name}! ♥", 2.5)
            if hasattr(self.manager, "toast"):
                self.manager.toast(f"{pack.name} is alive!", "Your imported cel pack is on the desktop.")
            self.accept()

    class CompanionHub(QDialog):
        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls():
                e.acceptProposedAction()
            else:
                e.ignore()

        def dropEvent(self, e):
            paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
            if paths and hasattr(self.manager, "import_media"):
                self.manager.import_media(paths)
                e.acceptProposedAction()
                return
            e.ignore()

        def __init__(self, manager, parent=None):
            super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAcceptDrops(True)
            self.manager = manager
            self.setWindowTitle("VPet — Companion Hub")
            self.setMinimumSize(1020, 680)
            self.resize(1080, 720)
            self._llm_queue = queue.SimpleQueue()
            self._active_pet = None
            self._drag_off = None
            self._maximized = False
            dark = bool(getattr(manager, "settings", {}).get("theme_dark", False))
            icon_c = "#F2F4F3" if dark else "#181A19"

            outer = QVBoxLayout(self); outer.setContentsMargins(14, 14, 14, 14)
            card = QFrame(); card.setObjectName("hubCard")
            from PyQt6.QtWidgets import QGraphicsDropShadowEffect
            shadow = QGraphicsDropShadowEffect(card)
            shadow.setBlurRadius(28); shadow.setOffset(0, 5)
            shadow.setColor(QColor(20, 16, 10, 90))
            card.setGraphicsEffect(shadow)
            outer.addWidget(card)
            self._hub_card = card
            card_lay = QVBoxLayout(card); card_lay.setContentsMargins(0, 0, 0, 0); card_lay.setSpacing(0)

            # ---- custom titlebar (drag, status pill, search/theme/min/max/close) ----
            bar = QWidget(); bar.setObjectName("hubTitlebar"); bar.setFixedHeight(46)
            self._titlebar = bar
            bl = QHBoxLayout(bar); bl.setContentsMargins(14, 6, 10, 6); bl.setSpacing(8)
            mark = QLabel(); mark.setPixmap(icon_pixmap("paw", 22, "#6DA34D")); bl.addWidget(mark)
            tlabel = QLabel("VPet Companion Hub"); tlabel.setObjectName("h2"); bl.addWidget(tlabel)
            self._status_pill = QLabel("no pets yet", objectName="badge"); bl.addWidget(self._status_pill)
            bl.addStretch(1)
            self._theme_btn = QPushButton(); self._theme_btn.setObjectName("titleBtn")
            self._theme_btn.clicked.connect(self._toggle_theme_from_hub)
            self._search_btn = QPushButton(); self._search_btn.setObjectName("titleBtn")
            self._search_btn.clicked.connect(lambda: self.manager.open_palette()
                                             if hasattr(self.manager, "open_palette") else None)
            self._min_btn = QPushButton(); self._min_btn.setObjectName("titleBtn")
            self._min_btn.clicked.connect(self.showMinimized)
            self._max_btn = QPushButton(); self._max_btn.setObjectName("titleBtn")
            self._max_btn.clicked.connect(self._toggle_maximized)
            self._close_btn = QPushButton(); self._close_btn.setObjectName("titleBtn")
            self._close_btn.clicked.connect(self.hide)
            for b in (self._search_btn, self._theme_btn, self._min_btn, self._max_btn, self._close_btn):
                bl.addWidget(b)
            card_lay.addWidget(bar)
            self._refresh_chrome_icons(dark)

            body = QHBoxLayout(); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(0)
            side = QWidget(); side.setObjectName("hubSidebar"); side.setFixedWidth(216)
            sl = QVBoxLayout(side); sl.setContentsMargins(14, 14, 14, 14); sl.setSpacing(6)
            sl.addWidget(QLabel("Your cozy corner of the desktop", objectName="hint"))
            sl.addSpacing(8)
            self.nav_group = QButtonGroup(self); self.nav_group.setExclusive(True)
            self.stack = QStackedWidget()
            self._page_effect = QGraphicsOpacityEffect(self.stack)
            self.stack.setGraphicsEffect(self._page_effect)
            for i, (label, icon_name, builder) in enumerate([
                    ("Companion", "chat", self._build_companion),
                    ("My Pets & Adopt", "paw", self._build_pets),
                    ("Focus Studio", "clock", self._build_focus),
                    ("Journal & Wardrobe", "book", self._build_journal),
                    ("Packs & Settings", "gear", self._build_settings)]):
                b = QPushButton(label); b.setObjectName("navBtn"); b.setCheckable(True)
                try:
                    set_button_icon(b, icon_name, 18, "#6DA34D")
                except Exception:
                    pass
                b.clicked.connect(lambda _=False, idx=i: self._switch_page(idx))
                self.nav_group.addButton(b, i)
                sl.addWidget(b)
                page = builder()
                self.stack.addWidget(page)
            sl.addStretch(1)
            self._nav_buttons = [self.nav_group.button(i) for i in range(5)]
            if self._nav_buttons:
                self._nav_buttons[0].setChecked(True)
            # animated sidebar indicator (slides to the active nav button)
            self._indicator = QFrame(side); self._indicator.setObjectName("navIndicator")
            self._indicator.setFixedSize(3, 22); self._indicator.hide()
            self._indicator_anim = QPropertyAnimation(self._indicator, b"pos", self)
            self._indicator_anim.setDuration(190)
            self._indicator_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            body.addWidget(side)
            body.addWidget(self.stack, 1)
            card_lay.addLayout(body, 1)
            # resize grip (bottom-right corner)
            self._grip = QPushButton("", self)
            self._grip.setFixedSize(18, 18); self._grip.setObjectName("titleBtn")
            self._grip.setCursor(Qt.CursorShape.SizeFDiagCursor)
            self._grip.mousePressEvent = self._grip_press
            self._grip.mouseMoveEvent = self._grip_move
            self._grip.mouseReleaseEvent = lambda e: setattr(self, "_grip_off", None)
            self._grip_off = None
            self._refresh_timer = QTimer(self)
            self._refresh_timer.timeout.connect(self._refresh_dynamic)
            self._refresh_timer.setInterval(800)
            self._llm_timer = QTimer(self)
            self._llm_timer.timeout.connect(self._drain_llm)
            self._llm_timer.setInterval(200)

        # ------------------------------------------------------------ chrome helpers
        def _refresh_chrome_icons(self, dark):
            c = "#F2F4F3" if dark else "#181A19"
            try:
                set_button_icon(self._search_btn, "search", 17, c)
                set_button_icon(self._theme_btn, "sun" if dark else "moon", 17, c)
                set_button_icon(self._min_btn, "minus", 17, c)
                set_button_icon(self._max_btn, "square", 15, c)
                set_button_icon(self._close_btn, "x", 17, c)
            except Exception:
                logger.debug("chrome icon refresh failed", exc_info=True)

        def _toggle_theme_from_hub(self):
            dark = not bool(self.manager.settings.get("theme_dark", False))
            if hasattr(self.manager, "_toggle_theme"):
                self.manager._toggle_theme(dark)
            self._refresh_chrome_icons(dark)

        def _toggle_maximized(self):
            if self.isMaximized():
                self.showNormal(); self._maximized = False
            else:
                self.showMaximized(); self._maximized = True

        def _switch_page(self, idx):
            if idx == self.stack.currentIndex():
                self._move_indicator(idx, animate=True)
                return
            from PyQt6.QtCore import QSequentialAnimationGroup
            # keep the nav highlight in sync for programmatic switches too
            if getattr(self, "_nav_buttons", None) and idx < len(self._nav_buttons):
                for _i, _b in enumerate(self._nav_buttons):
                    _b.setChecked(_i == idx)
            # (re)install the fade effect; cleared again when the fade ends —
            # a lingering QGraphicsOpacityEffect misplaces the page in
            # widget grabs and can offset compositing at scaled DPRs.
            self._page_effect.setOpacity(1.0)
            self.stack.setGraphicsEffect(self._page_effect)
            fade_out = QPropertyAnimation(self._page_effect, b"opacity", self)
            fade_out.setDuration(80); fade_out.setStartValue(1.0); fade_out.setEndValue(0.0)
            fade_in = QPropertyAnimation(self._page_effect, b"opacity", self)
            fade_in.setDuration(170); fade_in.setStartValue(0.0); fade_in.setEndValue(1.0)
            fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)
            group = QSequentialAnimationGroup(self)
            group.addAnimation(fade_out); group.addAnimation(fade_in)
            def _swap():
                self.stack.setCurrentIndex(idx)
            def _cleanup():
                self._page_effect.setOpacity(1.0)
                self.stack.setGraphicsEffect(None)
                group.deleteLater()
            fade_out.finished.connect(_swap)
            group.finished.connect(_cleanup)
            group.start()
            self._move_indicator(idx, animate=True)

        def _move_indicator(self, idx, animate=True):
            if idx >= len(self._nav_buttons):
                return
            btn = self._nav_buttons[idx]
            target = QPoint(3, btn.y() + (btn.height() - self._indicator.height()) // 2)
            if self._indicator.isVisible() and animate:
                self._indicator_anim.stop()
                self._indicator_anim.setStartValue(self._indicator.pos())
                self._indicator_anim.setEndValue(target)
                self._indicator_anim.start()
            else:
                self._indicator.move(target)
            self._indicator.show()
            self._indicator.raise_()

        # titlebar drag (frameless window)
        def mousePressEvent(self, e):
            if e.button() == Qt.MouseButton.LeftButton and not self.isMaximized():
                bar_rect = self._titlebar.geometry()
                if bar_rect.contains(e.pos()):
                    self._drag_off = e.globalPosition().toPoint() - self.pos()
                    e.accept(); return
            super().mousePressEvent(e)

        def mouseMoveEvent(self, e):
            if self._drag_off is not None and e.buttons() & Qt.MouseButton.LeftButton:
                self.move(e.globalPosition().toPoint() - self._drag_off)
                e.accept(); return
            super().mouseMoveEvent(e)

        def mouseReleaseEvent(self, e):
            self._drag_off = None
            super().mouseReleaseEvent(e)

        def _grip_press(self, e):
            self._grip_off = (e.globalPosition().toPoint(), self.size())

        def _grip_move(self, e):
            if getattr(self, "_grip_off", None) and e.buttons() & Qt.MouseButton.LeftButton:
                start_pos, start_size = self._grip_off
                delta = e.globalPosition().toPoint() - start_pos
                self.resize(max(self.minimumWidth(), start_size.width() + delta.x()),
                            max(self.minimumHeight(), start_size.height() + delta.y()))

        def resizeEvent(self, e):
            super().resizeEvent(e)
            if hasattr(self, "_grip"):
                self._grip.move(self.width() - 26, self.height() - 26)
                self._grip.raise_()

        # -------------------------------------------------------------- helpers
        def _pets(self):
            return list(getattr(self.manager, "pets", []) or [])

        def _card(self, parent_layout=None):
            f = QFrame(); f.setObjectName("card")
            lay = QVBoxLayout(f); lay.setContentsMargins(16, 14, 16, 14); lay.setSpacing(10)
            if parent_layout is not None:
                parent_layout.addWidget(f)
            return f, lay

        def _append_chat(self, who, text):
            item = QListWidgetItem(f"{who}: {text}")
            item.setData(Qt.ItemDataRole.UserRole, who)
            self.chat_list.addItem(item)
            self.chat_list.scrollToBottom()

        def show_for(self, pet=None, focus_chat=False):
            self.refresh_pets()
            if pet is not None:
                self._select_pet(pet)
            self.show(); self.raise_(); self.activateWindow()
            self._refresh_timer.start()
            if hasattr(self, "_journal_timer"):
                self._journal_timer.start()
                self._refresh_journal_view()
            if focus_chat:
                if self._nav_buttons:
                    self._nav_buttons[0].setChecked(True)
                self._switch_page(0)
                self.chat_input.setFocus()
            else:
                self._move_indicator(self.stack.currentIndex(), animate=False)
            dark = bool(self.manager.settings.get("theme_dark", False)) \
                if hasattr(self.manager, "settings") else False
            self._refresh_chrome_icons(dark)

        def closeEvent(self, e):
            self._refresh_timer.stop(); self._llm_timer.stop()
            super().closeEvent(e)

        def _refresh_dynamic(self):
            if self.isVisible():
                self._refresh_hero()
                self._refresh_focus_stats()

        # -------------------------------------------------------------- Companion
        def _build_companion(self):
            page = QWidget(); lay = QVBoxLayout(page); lay.setContentsMargins(18, 18, 18, 18); lay.setSpacing(12)
            hero, hl = self._card(lay)
            row = QHBoxLayout()
            self.diorama = DioramaWidget()
            self.preview = PreviewWidget()
            self.preview.transparent_bg = True
            self.preview._packs = getattr(self.manager, "sprite_packs", {})
            self.diorama.set_preview(self.preview)
            row.addWidget(self.diorama)
            info = QVBoxLayout()
            self.pet_combo = QComboBox()
            self.pet_combo.currentIndexChanged.connect(lambda _i: self._select_pet(self._combo_pet()))
            info.addWidget(QLabel("Active companion", objectName="hint"))
            info.addWidget(self.pet_combo)
            self.hero_name = QLabel("", objectName="h1")
            self.hero_meta = QLabel("", objectName="hint")
            info.addWidget(self.hero_name); info.addWidget(self.hero_meta)
            self.hero_bar = QProgressBar(); self.hero_bar.setRange(0, 100)
            self.bond_ring = ProgressRing(64)
            bar_row = QHBoxLayout()
            bar_row.addWidget(self.bond_ring); bar_row.addWidget(self.hero_bar, 1)
            info.addLayout(bar_row)
            qa = QHBoxLayout(); qa.setSpacing(8)
            for label, icon_name, fn in [("Pet", "heart", lambda: self._quick("pet")),
                                         ("Feed", "bowl", lambda: self._quick("feed")),
                                         ("Play", "ball", lambda: self._quick("play")),
                                         ("Laser", "laser", lambda: self._quick("laser")),
                                         ("Sleep", "moon", lambda: self._quick("sleep"))]:
                b = QPushButton(label); b.setObjectName("pillBtn"); b.setCheckable(icon_name == "laser")
                try:
                    set_button_icon(b, icon_name, 16, "#6DA34D")
                except Exception:
                    pass
                b.clicked.connect(fn); qa.addWidget(b)
                if icon_name == "laser":
                    self._hero_laser_btn = b
            info.addLayout(qa)
            info.addStretch(1)
            row.addLayout(info, 1)
            hl.addLayout(row)

            self.chat_list = QListWidget()
            lay.addWidget(self.chat_list, 1)
            input_row = QHBoxLayout()
            self.chat_input = QLineEdit()
            self.chat_input.setObjectName("chatInput")
            self.chat_input.setPlaceholderText("Talk to your pet… try “feed Mochi”, “start 25m focus”, “do a backflip”")
            self.chat_input.returnPressed.connect(self._send_chat)
            send = QPushButton("Send"); send.setObjectName("primaryBtn")
            send.clicked.connect(self._send_chat)
            input_row.addWidget(self.chat_input, 1); input_row.addWidget(send)
            lay.addLayout(input_row)
            return page

        def _combo_pet(self):
            idx = self.pet_combo.currentIndex()
            pets = self._pets()
            return pets[idx] if 0 <= idx < len(pets) else (pets[0] if pets else None)

        def _select_pet(self, pet):
            self._active_pet = pet
            if pet is None:
                self.hero_name.setText("No pets yet")
                self.hero_meta.setText("Head to My Pets & Adopt 🐾")
                return
            self.preview.set_pet(pet.breed["id"], dict(pet.cfg))
            self._refresh_hero()

        def _refresh_hero(self):
            pet = self._active_pet or self._combo_pet()
            if pet is None:
                return
            self._active_pet = pet
            lvl, into, need = xp_progress(pet.bond.xp)
            self.hero_name.setText(f"{pet.name} · {pet.breed['name']}")
            s = pet.brain.stats
            self.hero_meta.setText(
                f"{pet.brain.personality} · Bond Lv {lvl} · ♥{s['happiness']:.0f} ⚡{s['energy']:.0f} 🍗{s['hunger']:.0f}")
            self.hero_bar.setRange(0, need if need else max(1, into))
            self.hero_bar.setValue(int(into))
            self.hero_bar.setFormat(f"{pet.bond.xp:.0f} XP" + (f" — {int(need - into)} to Lv {lvl + 1}" if need else " (max)"))
            if hasattr(self, "bond_ring"):
                self.bond_ring.set_fraction((into / need) if need else 1.0, f"Lv{lvl}")
            if hasattr(self, "diorama"):
                from datetime import datetime as _dt
                self.diorama.set_phase(phase_for_hour(_dt.now().hour))
            if hasattr(self, "_status_pill"):
                mood = "😴" if s["sleepiness"] > 75 else "😸" if s["happiness"] > 70 else "😊"
                self._status_pill.setText(f"{pet.name} {mood} · Lv {lvl}")
            if hasattr(self, "_hero_laser_btn"):
                self._hero_laser_btn.setChecked(bool(self.manager.laser_active())
                                                if hasattr(self.manager, "laser_active") else False)
            if self.pet_combo.currentData() != pet.name:
                idx = self.pet_combo.findData(pet.name)
                if idx >= 0:
                    self.pet_combo.blockSignals(True); self.pet_combo.setCurrentIndex(idx); self.pet_combo.blockSignals(False)

        def _quick(self, action):
            pet = self._active_pet or self._combo_pet()
            if pet is None:
                return
            self._execute({"kind": action, "pet": pet, "arg": None, "minutes": None, "confirm": False, "raw": action})

        # -------------------------------------------------------------- chat
        def _send_chat(self):
            text = self.chat_input.text().strip()
            if not text:
                return
            self.chat_input.clear()
            self._append_chat("You", text)
            pets = self._pets()
            active = self._active_pet or (pets[0] if pets else None)
            cmd = parse_command(text, pets, active)
            if cmd["kind"] == "chat" and self.manager.settings.get("ai_enabled"):
                self._ask_llm(text, cmd["pet"])
                return
            pet = cmd["pet"]
            reply = self._execute(cmd, from_chat=True)
            if reply:
                self._append_chat(f"🐾 {pet.name if pet else 'VPet'}", reply)

        def _ask_llm(self, text, pet):
            settings = self.manager.settings
            endpoint = settings.get("ai_endpoint", "http://localhost:11434/v1/chat/completions")
            model = settings.get("ai_model", "llama3.2")
            name = pet.name if pet else "friend"
            payload = {"model": model, "messages": [
                {"role": "system", "content": f"You are {name}, a cute virtual desktop pet. Reply short and in character."},
                {"role": "user", "content": text}], "stream": False}
            def run():
                try:
                    req = urllib.request.Request(endpoint, data=json.dumps(payload).encode(),
                                                 headers={"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        data = json.loads(resp.read().decode())
                    reply = data["choices"][0]["message"]["content"].strip()
                except Exception as e:
                    reply = f"(AI endpoint unreachable: {e} — I'm still happy offline! 🐾)"
                self._llm_queue.put((name, reply))
            self._append_chat("🐾 …", "thinking…")
            self._llm_timer.start()
            threading.Thread(target=run, daemon=True).start()

        def _drain_llm(self):
            try:
                while True:
                    name, reply = self._llm_queue.get_nowait()
                    self._append_chat(f"🐾 {name} (AI)", reply)
            except queue.Empty:
                pass

        def _execute(self, cmd, from_chat=False):
            pet = cmd.get("pet") or self._active_pet or self._combo_pet()
            kind = cmd["kind"]
            mgr = self.manager
            if kind == "release":
                if pet is None:
                    return "No pet selected to release."
                if from_chat:
                    self._confirm_release(pet)
                    return f"Are you sure you want to release {pet.name}? (confirm below)"
                mgr.remove_pet(pet); self.refresh_pets()
                return f"Goodbye, {pet.name}… thanks for the memories 🐾"
            if kind == "focus_start":
                mgr.start_focus(cmd["minutes"] or 25)
                return f"🍅 Focus started for {cmd['minutes'] or 25}m — I'll keep you company quietly."
            if kind == "focus_pause":
                mgr.toggle_focus_pause(); return "Focus paused ⏸"
            if kind == "focus_stop":
                mgr.stop_focus(); return "Focus session stopped."
            if kind == "laser_on":
                mgr.toggle_laser(True); return "🔴 Laser on — watch me chase it!"
            if kind == "laser_off":
                mgr.toggle_laser(False); return "Laser off. So dark, so empty…"
            if kind == "summon":
                if cmd.get("arg"):
                    mgr.open_creator(None, initial_breed_id=cmd["arg"])
                    return "Opening the Creator for your new friend…"
                return "Which animal? Try “summon a fox” 🦊"
            if pet is None:
                return "Add a pet first (My Pets & Adopt) 🐾"
            if kind == "greet":
                return random_greet(pet)
            if kind == "status":
                return offline_reply({**cmd, "kind": "status"}, pet)
            if kind == "help":
                return offline_reply({**cmd, "kind": "help"}, pet)
            if kind == "feed":
                fam = FAMILIES[pet.breed["family"]]
                pet._feed(fam["foods"][0], "food")
                return f"🍽 Dropping {fam['foods'][0]} for {pet.name}…"
            if kind == "play":
                fam = FAMILIES[pet.breed["family"]]
                pet._throw_toy(fam["toys"][0])
                return f"🎾 {fam['toys'][0]} — go get it, {pet.name}!"
            if kind == "laser":
                mgr.toggle_laser(not mgr.laser_active())
                return "🔴 Laser toggled — chase time!"
            if kind == "groom":
                pet.brush(); return "✨ All brushed and shiny."
            if kind == "bathe":
                pet.bathe(); return "🫧 Splish splash!"
            if kind == "sleep":
                pet.toggle_sleep(); return "💤 Going to sleep… good night."
            if kind == "wake":
                pet.toggle_sleep(); return "☀️ Awake and ready!"
            if kind == "perch":
                pet.brain.set_state("perch_walk")
                return "🪟 Climbing onto a window ledge…"
            if kind == "trick":
                key = cmd["arg"]
                if pet.perform_trick(key):
                    return f"✨ {TRICKS[key][0]}!"
                return offline_reply(cmd, pet)
            if kind == "species_action":
                pet.perform_species_action(cmd["arg"])
                _labels = {"mini_roar": "ROAR! 🦁", "stalk": "prowling… 🐾",
                           "jaw_chomp": "chomp! 🐊", "bask": "basking in the warm spot ☀️",
                           "hover": "wheee — hovering! 🪽", "breath_puff": "puff! ✨",
                           "swim": "swim spin! 🌀"}
                return _labels.get(cmd["arg"], "✨")
            if kind == "pet":
                pet.brain.react_petted(); pet.hearts(4); pet._bond_gain("pet")
                return "♥ hehe~"
            return offline_reply(cmd, pet)

        def _confirm_release(self, pet):
            row = QWidget(); lay = QHBoxLayout(row); lay.setContentsMargins(30, 2, 30, 2)
            lay.addWidget(QLabel(f"Release {pet.name}? This can't be undone."))
            yes = QPushButton("Yes, release"); yes.setObjectName("primaryBtn")
            no = QPushButton("Keep ♥")
            item = QListWidgetItem()
            def do_release():
                row_idx = self.chat_list.row(item)
                if row_idx >= 0:
                    self.chat_list.takeItem(row_idx)
                self._execute({"kind": "release", "pet": pet, "arg": None, "minutes": None,
                               "confirm": False, "raw": ""})
                self._append_chat("🐾 VPet", f"{pet.name} released. Take care, little friend 🐾")
            yes.clicked.connect(do_release)
            no.clicked.connect(lambda: row.setVisible(False))
            lay.addWidget(yes); lay.addWidget(no); lay.addStretch(1)
            item.setSizeHint(row.sizeHint())
            self.chat_list.addItem(item)
            self.chat_list.setItemWidget(item, row)
            self.chat_list.scrollToBottom()

        # -------------------------------------------------------------- Adopt gallery
        def _build_pets(self):
            page = QWidget(); lay = QVBoxLayout(page); lay.setContentsMargins(18, 18, 18, 18); lay.setSpacing(10)
            lay.addWidget(QLabel("Adopt & Species Gallery", objectName="h1"))
            lay.addWidget(QLabel("Featured companions", objectName="h2"))
            # compact spotlight row: 5 cards sized to fit even the hub's
            # minimum width (5*146 + 4*8 = 762 <= content width at min size)
            feat_host = QWidget(); feat_row = QHBoxLayout(feat_host); feat_row.setSpacing(8)
            feat_row.setContentsMargins(0, 0, 0, 0)
            self._featured_cards = []
            for bid in FEATURED_BREEDS:
                card = self._breed_card(BREED_BY_ID[bid], featured=True)
                if card is not None:
                    feat_row.addWidget(card)
                    self._watch_card(card)
                    self._featured_cards.append(card)
            feat_row.addStretch(1)
            lay.addWidget(feat_host)

            row = QHBoxLayout()
            self.pet_search = QLineEdit(); self.pet_search.setPlaceholderText("Search species… try “white tiger”, “gator”, “dragon”")
            self.pet_search.textChanged.connect(lambda _t: self._refresh_catalog())
            row.addWidget(self.pet_search, 1)
            adopt = QPushButton("Adopt via Creator"); adopt.setObjectName("primaryBtn")
            try:
                from .icons import set_button_icon as _sbi
                _sbi(adopt, "plus", 16, "#FFFFFF")
            except Exception:
                pass
            adopt.clicked.connect(lambda: self.manager.open_creator(None))
            row.addWidget(adopt)
            lay.addLayout(row)

            # two rows of filter pills so all ten fit at minimum hub width
            self._filter_group = QButtonGroup(self); self._filter_group.setExclusive(True)
            self._filter = "All"
            _pill_icons = {"All": "paw", "Featured": "sparkles", "Big Cats": "search",
                           "Reptiles & Dinos": "moon", "Mythical": "sparkles", "Aquatic": "ball",
                           "Dogs": "paw", "Cats": "heart", "Wild & Farm": "paw", "Sprite Packs": "palette"}
            for _row_i, row_cats in enumerate((GALLERY_FILTERS[:5], GALLERY_FILTERS[5:])):
                pills = QHBoxLayout(); pills.setSpacing(6)
                for cat in row_cats:
                    b = QPushButton(cat); b.setObjectName("pillBtn"); b.setCheckable(True)
                    try:
                        from .icons import set_button_icon as _sbi2
                        _sbi2(b, _pill_icons.get(cat, "paw"), 14, "#6DA34D")
                    except Exception:
                        pass
                    b.clicked.connect(lambda _=False, c=cat: self._set_filter(c))
                    self._filter_group.addButton(b, len(self._filter_group.buttons()))
                    pills.addWidget(b)
                pills.addStretch(1)
                lay.addLayout(pills)

            scroll = QScrollArea(); scroll.setWidgetResizable(True)
            host = QWidget(); host_lay = QVBoxLayout(host); host_lay.setSpacing(12)
            host_lay.addWidget(QLabel("Your companions", objectName="h2"))
            self.pets_grid_host = QWidget()
            self.pets_grid = QGridLayout(self.pets_grid_host); self.pets_grid.setSpacing(12)
            self.pets_grid.setColumnStretch(3, 1)  # slack to trailing col, cards stay left
            host_lay.addWidget(self.pets_grid_host)
            self._catalog_title = QLabel("Adopt a companion", objectName="h2")
            host_lay.addWidget(self._catalog_title)
            self.catalog_grid_host = QWidget()
            self.catalog_grid = QGridLayout(self.catalog_grid_host); self.catalog_grid.setSpacing(12)
            self.catalog_grid.setColumnStretch(3, 1)
            host_lay.addWidget(self.catalog_grid_host)
            host_lay.addStretch(1)
            scroll.setWidget(host)
            lay.addWidget(scroll, 1)
            return page

        def _set_filter(self, cat):
            self._filter = cat
            self._catalog_title.setText(
                "Sprite packs" if cat == "Sprite Packs" else "Adopt a companion")
            self._refresh_catalog()

        def _clear_grid(self, grid):
            while grid.count():
                item = grid.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()

        def _portrait(self, breed, cfg=None):
            cfg = cfg or {}
            key = (breed["id"], cfg.get("sprite_pack", ""), cfg.get("style", ""),
                   cfg.get("fur", ""), cfg.get("belly", ""), cfg.get("eye", ""),
                   cfg.get("pattern", ""), cfg.get("eyes", ""), cfg.get("accessory", ""))
            if key in _PORTRAIT_CACHE:
                return _PORTRAIT_CACHE[key]
            pack = self.manager.get_sprite_pack(cfg.get("sprite_pack")) \
                if hasattr(self.manager, "get_sprite_pack") and cfg.get("sprite_pack") else None
            if pack is not None:
                pm = pack.frame("idle", 0, 1)
            else:
                pm = render_pixmap(breed, cfg, state="idle", t=0.8, w=200, h=157)
            if pm is None:
                pm = render_pixmap(breed, cfg, state="idle", t=0.8, w=200, h=157)
            try:
                hover = (pack.frame("walk", 0.2, 1) if pack is not None else
                         render_pixmap(breed, cfg, state="walk", t=0.35, w=200, h=157))
            except Exception:
                hover = pm
            if hover is None:
                hover = pm
            _PORTRAIT_CACHE[key] = (pm, hover)
            return pm, hover

        def _make_card(self, breed, title, subtitle, badge, buttons, width=216, stack_buttons=False, cfg=None):
            f = _GalleryCard(); f.setObjectName("card"); f.setFixedWidth(width)
            f.setProperty("breed_id", breed["id"])
            vl = QVBoxLayout(f); vl.setContentsMargins(12, 12, 12, 12); vl.setSpacing(6)
            pm_idle, pm_hover = self._portrait(breed, cfg or {})
            _pw = width - 24
            if pm_idle is not None and pm_idle.width() > _pw:
                pm_idle = pm_idle.scaled(_pw, _pw, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
            if pm_hover is not None and pm_hover.width() > _pw:
                pm_hover = pm_hover.scaled(_pw, _pw, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
            lbl = QLabel(); lbl.setPixmap(pm_idle); lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            f._portrait_label = lbl; f._pm_idle = pm_idle; f._pm_hover = pm_hover
            # NOTE: never install event filters on these cards before they are
            # laid out — hover swap is native to _GalleryCard (enter/leave).
            vl.addWidget(lbl)
            vl.addWidget(QLabel(f"<b>{title}</b>"))
            badge_lbl = QLabel(badge); badge_lbl.setObjectName("badge")
            vl.addWidget(badge_lbl)
            sub_lbl = QLabel(subtitle, objectName="hint"); sub_lbl.setWordWrap(True)
            vl.addWidget(sub_lbl)
            brow = QVBoxLayout() if stack_buttons else QHBoxLayout()
            brow.setSpacing(6)
            for label, fn, primary in buttons:
                b = QPushButton(label); b.setObjectName("primaryBtn" if primary else "pillBtn")
                b.clicked.connect(fn); brow.addWidget(b)
            vl.addLayout(brow)
            return f

        def _breed_card(self, breed, featured=False):
            arch = archetype_of(breed)
            traits = breed.get("traits", {})
            top = ", ".join(k.capitalize() for k, _v in
                            sorted(traits.items(), key=lambda kv: -kv[1])[:2]) if traits else ""
            def do_adopt(b=breed):
                mgr = self.manager
                if hasattr(mgr, "quick_adopt"):
                    mgr.quick_adopt(b["id"])
                self.refresh_pets()
            def do_customize(b=breed):
                self.manager.open_creator(None, initial_breed_id=b["id"])
            if featured:
                # compact spotlight card: top trait only, buttons stacked
                _top1 = top.split(",")[0] if top else arch
                return self._make_card(
                    breed, breed["name"], _top1, arch,
                    [("Adopt", do_adopt, True), ("Customize", do_customize, False)],
                    width=146, stack_buttons=True)
            return self._make_card(
                breed, breed["name"], f"{arch} · {top}" if top else arch, arch,
                [("Adopt", do_adopt, True), ("Customize", do_customize, False)])

        def _pack_card(self, pack):
            f = _GalleryCard(); f.setObjectName("card"); f.setFixedWidth(216)
            f.setProperty("breed_id", pack.id)
            vl = QVBoxLayout(f); vl.setContentsMargins(12, 12, 12, 12); vl.setSpacing(6)
            _tm = (Qt.TransformationMode.FastTransformation if getattr(pack, "pixel_art", False)
                   else Qt.TransformationMode.SmoothTransformation)
            pm = pack.frame("idle", 0, 1)
            lbl = QLabel()
            if pm is not None:
                lbl.setPixmap(pm.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, _tm))
            f._portrait_label = lbl; f._pm_idle = lbl.pixmap()
            try:
                _wm = pack.frame("walk", 0.2, 1)
            except Exception:
                _wm = None
            f._pm_hover = (_wm.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, _tm)
                           if _wm is not None else lbl.pixmap())
            vl.addWidget(lbl)
            vl.addWidget(QLabel(f"<b>{pack.name}</b>"))
            vl.addWidget(QLabel("Pixel art" if getattr(pack, "pixel_art", False) else "HD cel",
                                objectName="badge"))
            _meta = f"{pack.frame_w}×{pack.frame_h} · {len(pack.states)} states · {pack.fps:g} fps"
            vl.addWidget(QLabel(_meta, objectName="hint"))
            use = QPushButton("Use on active pet"); use.setObjectName("primaryBtn")
            use.clicked.connect(lambda _=False, pid=pack.id: self._apply_sprite_pack(pid))
            vl.addWidget(use)
            spawn = QPushButton("Spawn pet"); spawn.setObjectName("pillBtn")
            spawn.clicked.connect(lambda _=False, pid=pack.id: self._spawn_with_pack(pid))
            vl.addWidget(spawn)
            return f

        def _apply_sprite_pack(self, pack_id):
            pet = self._active_pet or (self._pets()[0] if self._pets() else None)
            if pet is None:
                self.manager.open_creator(None)
                return
            pet.cfg["sprite_pack"] = pack_id
            pet.update()
            if hasattr(self.manager, "toast"):
                self.manager.toast("Sprite pack applied", f"{pet.name} is rocking {pack_id}!")

        def _watch_card(self, card):
            return card  # hover swap is native to _GalleryCard (no filters)

        def _refresh_catalog(self):
            if not hasattr(self, "catalog_grid"):
                return
            self._clear_grid(self.catalog_grid)
            q = (self.pet_search.text() or "") if hasattr(self, "pet_search") else ""
            col = 0
            if self._filter == "Sprite Packs":
                for pack in (getattr(self.manager, "sprite_packs", {}) or {}).values():
                    if q and not breed_matches({"name": pack.name, "family": "sprite"}, q):
                        continue
                    _pc = self._pack_card(pack)
                    self.catalog_grid.addWidget(_pc, col // 3, col % 3)
                    self._watch_card(_pc)
                    col += 1
            else:
                for breed in BREEDS:
                    if self._filter == "Featured":
                        if breed["id"] not in FEATURED_BREEDS:
                            continue
                    elif self._filter != "All":
                        if filter_key_for_breed(breed) != self._filter:
                            continue
                    if not breed_matches(breed, q):
                        continue
                    _bc = self._breed_card(breed)
                    self.catalog_grid.addWidget(_bc, col // 3, col % 3)
                    self._watch_card(_bc)
                    col += 1
            if col == 0:
                self.catalog_grid.addWidget(QLabel("No companions match — try another search 🐾"), 0, 0)

        def _refresh_owned(self):
            if not hasattr(self, "pets_grid"):
                return
            self._clear_grid(self.pets_grid)
            q = (self.pet_search.text().lower() if hasattr(self, "pet_search") else "")
            col = 0
            for pet in self._pets():
                if q and q not in pet.name.lower() and q not in pet.breed["name"].lower():
                    continue
                arch = archetype_of(pet.breed)
                card = self._make_card(
                    pet.breed, pet.name,
                    f"{pet.breed['name']} · Bond Lv {pet.bond.level} · {pet.brain.personality}",
                    arch,
                    [("Edit", lambda p=pet: self.manager.open_creator(p), False),
                     ("Call", lambda p=pet: p.call_pet(), False),
                     ("Journal", lambda p=pet: self.manager.open_journal(p) if hasattr(self.manager, "open_journal") else p.open_journal(), False),
                     ("Release", lambda p=pet: self._release_from_grid(p), False)],
                    cfg=getattr(pet, "cfg", {}))
                self.pets_grid.addWidget(card, col // 3, col % 3)
                self._watch_card(card)
                col += 1
            if col == 0:
                self.pets_grid.addWidget(QLabel("No companions yet — adopt one below 🐾"), 0, 0)

        def refresh_pets(self):
            if hasattr(self, "pet_combo"):
                cur = self.pet_combo.currentData()
                self.pet_combo.blockSignals(True); self.pet_combo.clear()
                for pet in self._pets():
                    self.pet_combo.addItem(pet.name, pet.name)
                if cur:
                    idx = self.pet_combo.findData(cur)
                    if idx >= 0: self.pet_combo.setCurrentIndex(idx)
                self.pet_combo.blockSignals(False)
            self._refresh_owned()
            self._refresh_catalog()

        def _release_from_grid(self, pet):
            self.manager.remove_pet(pet)
            self.refresh_pets()

        # -------------------------------------------------------------- Focus
        def _build_focus(self):
            page = QWidget(); lay = QVBoxLayout(page); lay.setContentsMargins(18, 18, 18, 18); lay.setSpacing(12)
            lay.addWidget(QLabel("Focus Studio", objectName="h1"))
            card, cl = self._card(lay)
            cl.addWidget(QLabel("🍅 Pomodoro companion timer", objectName="h2"))
            cl.addWidget(QLabel("Pets settle as calm buddies, sounds hush, and needs decay slowly.", objectName="hint"))
            row = QHBoxLayout()
            for label, mins in (("15m", 15), ("25m", 25), ("45m", 45)):
                b = QPushButton(f"Start {label}"); b.setObjectName("pillBtn")
                b.clicked.connect(lambda _=False, m=mins: self.manager.start_focus(m))
                row.addWidget(b)
            self.focus_custom = QSpinBox(); self.focus_custom.setRange(1, 480); self.focus_custom.setValue(50)
            self.focus_custom.setSuffix(" min")
            row.addWidget(self.focus_custom)
            b = QPushButton("Start custom"); b.setObjectName("primaryBtn")
            b.clicked.connect(lambda: self.manager.start_focus(self.focus_custom.value()))
            row.addWidget(b)
            cl.addLayout(row)
            row2 = QHBoxLayout()
            self.focus_pause_btn = QPushButton("Pause"); self.focus_pause_btn.setObjectName("pillBtn")
            self.focus_pause_btn.clicked.connect(self.manager.toggle_focus_pause)
            stop = QPushButton("⏹ Stop"); stop.setObjectName("pillBtn")
            stop.clicked.connect(self.manager.stop_focus)
            row2.addWidget(self.focus_pause_btn); row2.addWidget(stop)
            self.focus_pill_check = QCheckBox("Show focus pill")
            self.focus_pill_check.setChecked(bool(self.manager.settings.get("focus_pill", True)))
            self.focus_pill_check.toggled.connect(self.manager._toggle_focus_pill)
            row2.addWidget(self.focus_pill_check)
            self.focus_break_check = QCheckBox("5-minute break after focus")
            self.focus_break_check.setChecked(bool(self.manager.settings.get("focus_break", True)))
            self.focus_break_check.toggled.connect(self.manager._toggle_focus_break)
            row2.addWidget(self.focus_break_check)
            cl.addLayout(row2)
            self.focus_ring = ProgressRing(84)
            frow = QHBoxLayout()
            frow.addWidget(self.focus_ring)
            self.focus_status = QLabel("No session running — pick a preset to begin.", objectName="hint")
            frow.addWidget(self.focus_status, 1)
            cl.addLayout(frow)

            # ambient soundscape mixer (procedural loops)
            snd_card, snd_lay = self._card(cl)
            snd_lay.addWidget(QLabel("🌧 Soundscape mixer", objectName="h2"))
            from .soundscape import LAYERS as _LAYERS
            self._snd_master = QCheckBox("Soundscape on")
            self._snd_master.setChecked(bool(self.manager.settings.get("soundscape_enabled", False)))
            self._snd_master.toggled.connect(self.manager._toggle_soundscape)
            snd_lay.addWidget(self._snd_master)
            for layer in _LAYERS:
                srow = QHBoxLayout()
                srow.addWidget(QLabel(layer.capitalize()))
                sl = QSlider(Qt.Orientation.Horizontal)
                sl.setRange(0, 100)
                vols = getattr(self.manager, "soundscape", None)
                base = vols.volumes.get(layer, 0.5) if vols else 0.5
                sl.setValue(int(base * 100))
                sl.valueChanged.connect(lambda v, L=layer: self.manager.set_soundscape_volume(L, v / 100.0))
                srow.addWidget(sl, 1)
                snd_lay.addLayout(srow)

            # daily to-dos & habits
            todo_card, todo_lay = self._card(cl)
            todo_lay.addWidget(QLabel("✅ Daily to-dos & habits", objectName="h2"))
            todo_lay.addWidget(QLabel("Checking one off makes your buddy celebrate (+Bond XP & a treat).", objectName="hint"))
            todo_row = QHBoxLayout()
            self.todo_input = QLineEdit()
            self.todo_input.setPlaceholderText("Add a task… e.g. Ship the thing 🚀")
            self.todo_input.returnPressed.connect(self._add_todo_from_input)
            add_btn = QPushButton("Add"); add_btn.setObjectName("primaryBtn")
            add_btn.clicked.connect(self._add_todo_from_input)
            todo_row.addWidget(self.todo_input, 1); todo_row.addWidget(add_btn)
            todo_lay.addLayout(todo_row)
            self.todo_list = QListWidget()
            self.todo_list.setFixedHeight(128)
            self.todo_list.itemChanged.connect(self._todo_item_changed)
            self._todo_updating = False
            todo_lay.addWidget(self.todo_list)
            cl.addStretch(1)
            self._refresh_todos()
            scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(page)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            return scroll

        def _add_todo_from_input(self):
            text = self.todo_input.text().strip()
            if not text:
                return
            self.manager.add_todo(text)
            self.todo_input.clear()
            self._refresh_todos()

        def _todo_item_changed(self, item):
            if getattr(self, "_todo_updating", False):
                return
            row = self.todo_list.row(item)
            self.manager.toggle_todo(row, item.checkState() == Qt.CheckState.Checked)
            self._refresh_todos()

        def _refresh_todos(self):
            if not hasattr(self, "todo_list"):
                return
            self._todo_updating = True
            self.todo_list.clear()
            for entry in (self.manager.settings.get("todos") or []):
                item = QListWidgetItem(entry.get("text", ""))
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if entry.get("done") else Qt.CheckState.Unchecked)
                self.todo_list.addItem(item)
            self._todo_updating = False

        def _refresh_focus_stats(self):
            if not hasattr(self, "focus_status"):
                return
            t = self.manager.focus_timer
            total = sum(p.bond.counters.get("focus", 0) for p in self._pets())
            if t.active:
                mode = "Focus" if t.is_focus else "Break"
                self.focus_status.setText(
                    f"{mode}: {t.label()}{' (paused)' if t.paused else ''} · "
                    f"sessions done: {t.sessions_done} · lifetime focus completions: {total} 🍅")
                self.focus_pause_btn.setText("Resume" if t.paused else "Pause")
                frac = (t.remaining_s / t.total_s) if t.total_s else 0.0
                self.focus_ring.set_fraction(frac, t.label())
            else:
                self.focus_status.setText(
                    f"No session running · sessions done: {t.sessions_done} · lifetime: {total} 🍅")
                self.focus_ring.set_fraction(0.0, "🍅")
            if hasattr(self, "todo_list"):
                sig = [(e.get("text"), e.get("done")) for e in (self.manager.settings.get("todos") or [])]
                if getattr(self, "_todo_sig", None) != sig:
                    self._todo_sig = sig
                    self._refresh_todos()

        # -------------------------------------------------------------- Journal
        def _build_journal(self):
            page = QWidget(); lay = QVBoxLayout(page); lay.setContentsMargins(18, 18, 18, 18); lay.setSpacing(10)
            lay.addWidget(QLabel("Journal & Wardrobe", objectName="h1"))
            row = QHBoxLayout()
            row.addWidget(QLabel("Pet:"))
            self.journal_combo = QComboBox()
            self.journal_combo.currentIndexChanged.connect(lambda _i: self._refresh_journal_view())
            row.addWidget(self.journal_combo, 1)
            btn = QPushButton("Open full journal"); btn.setObjectName("pillBtn")
            btn.clicked.connect(lambda: (self.manager.open_journal(self._journal_pet())
                                         if self._journal_pet() else None))
            row.addWidget(btn)
            lay.addLayout(row)
            self.journal_body = QLabel("No pets yet.", objectName="hint")
            self.journal_body.setWordWrap(True)
            lay.addWidget(self.journal_body)
            self.journal_list = QListWidget()
            lay.addWidget(self.journal_list, 1)
            self._journal_timer = QTimer(self)
            self._journal_timer.timeout.connect(self._refresh_journal_view)
            self._journal_timer.setInterval(1500)
            return page

        def _journal_pet(self):
            pets = self._pets()
            idx = self.journal_combo.currentIndex() if hasattr(self, "journal_combo") else -1
            return pets[idx] if 0 <= idx < len(pets) else (pets[0] if pets else None)

        def _refresh_journal_view(self):
            if not hasattr(self, "journal_combo"):
                return
            pets = self._pets()
            cur = self.journal_combo.currentData()
            self.journal_combo.blockSignals(True); self.journal_combo.clear()
            for p in pets:
                self.journal_combo.addItem(p.name, p.name)
            if cur:
                idx = self.journal_combo.findData(cur)
                if idx >= 0: self.journal_combo.setCurrentIndex(idx)
            self.journal_combo.blockSignals(False)
            pet = self._journal_pet()
            if pet is None:
                self.journal_body.setText("No pets yet — Adopt one to start your story 🐾")
                self.journal_list.clear()
                return
            lvl, into, need = xp_progress(pet.bond.xp)
            tricks = pet.bond.unlocked_tricks()
            accs = pet.bond.unlocked_accessories()
            trick_txt = ", ".join(TRICKS[k][0] for k in sorted(tricks)) or "none yet"
            acc_txt = ", ".join(sorted(accs)) or "none yet"
            keep = ", ".join(k["name"] for k in pet.bond.keepsakes[-8:]) or "none yet"
            self.journal_body.setText(
                f"{pet.name} · {pet.breed['name']} — Bond Lv {lvl} ({pet.bond.xp:.0f} XP)\n"
                f"✨ Tricks: {trick_txt}\n🎀 Bonus accessories: {acc_txt}\n🎁 Keepsakes: {keep}")
            self.journal_list.clear()
            from datetime import datetime
            for m in reversed(pet.bond.milestones):
                when = datetime.fromtimestamp(m["t"]).strftime("%Y-%m-%d %H:%M") if m["t"] else "—"
                self.journal_list.addItem(f"{m['icon']} {m['text']} · {when}")
            if not pet.bond.milestones:
                self.journal_list.addItem("(no milestones yet)")

        # -------------------------------------------------------------- Packs & Settings
        def _build_settings(self):
            page = QWidget(); lay = QVBoxLayout(page); lay.setContentsMargins(18, 18, 18, 18); lay.setSpacing(12)
            lay.addWidget(QLabel("Packs & Settings", objectName="h1"))
            self._settings_page = page
            scroll = QScrollArea(); scroll.setWidgetResizable(True)
            host = QWidget(); hlay = QVBoxLayout(host); hlay.setSpacing(12)
            hlay.addWidget(QLabel("Sprite packs", objectName="h2"))
            hero_row = QHBoxLayout()
            import_btn = QPushButton("Import sprite sheet / cel art")
            import_btn.setObjectName("primaryBtn")
            try:
                set_button_icon(import_btn, "import", 16, "#FFFFFF")
            except Exception:
                pass
            import_btn.clicked.connect(self._open_cel_wizard)
            hero_row.addWidget(import_btn)
            hero_row.addWidget(QLabel("Real artwork in seconds: drop a sheet, GIF or PNG "
                                      "folder — background auto-keyed, poses aligned.",
                                      objectName="hint"))
            hero_row.addStretch(1)
            hlay.addLayout(hero_row)
            packs = getattr(self.manager, "sprite_packs", {}) or {}
            packs_grid = QGridLayout(); packs_grid.setSpacing(12)
            packs_grid.setColumnStretch(3, 1)
            if packs:
                for ci, pack in enumerate(packs.values()):
                    packs_grid.addWidget(self._pack_hero_card(pack), ci // 3, ci % 3)
            else:
                packs_grid.addWidget(
                    QLabel("No sprite packs yet — import your first sheet above, "
                           "or drop packs into asset/packs/"), 0, 0)
            hlay.addLayout(packs_grid)

            card, cl = self._card(hlay)
            cl.addWidget(QLabel("Settings", objectName="h2"))
            s = self.manager.settings
            vol_row = QHBoxLayout()
            vol_row.addWidget(QLabel("Volume"))
            self.set_volume_slider = QSlider(Qt.Orientation.Horizontal)
            from .audio import clamp01
            self.set_volume_slider.setRange(0, 100)
            self.set_volume_slider.setValue(int(clamp01(s.get("volume", 0.8)) * 100))
            self.set_volume_slider.valueChanged.connect(self.manager._on_volume_slider)
            vol_row.addWidget(self.set_volume_slider, 1)
            self.set_mute_check = QCheckBox("Sounds on")
            self.set_mute_check.setChecked(bool(s.get("sound", True)))
            self.set_mute_check.toggled.connect(self.manager._toggle_sound)
            vol_row.addWidget(self.set_mute_check)
            cl.addLayout(vol_row)
            toggles = [
                ("Perch on open windows", "perch", self.manager._toggle_perch),
                ("Dark cozy theme", "theme_dark", self.manager._toggle_theme),
                ("Launch at startup", "startup", self.manager._toggle_startup),
                ("Show focus pill", "focus_pill", self.manager._toggle_focus_pill),
                ("Co-Working buddy (typing rhythm, privacy-safe)", "cowork", self.manager._toggle_cowork),
                ("Seasonal flair (snow/petals/leaves)", "seasonal", self.manager._toggle_seasonal),
            ]
            for label, key, fn in toggles:
                cb = QCheckBox(label); cb.setChecked(bool(s.get(key, key in ("perch", "focus_pill"))))
                cb.toggled.connect(fn)
                cl.addWidget(cb)
            cl.addWidget(QLabel("Optional AI chat (offline by default)", objectName="h2"))
            self.ai_enable_check = QCheckBox("Use OpenAI-compatible endpoint for free-form chat")
            self.ai_enable_check.setChecked(bool(s.get("ai_enabled", False)))
            self.ai_enable_check.toggled.connect(lambda on: self._save_ai())
            cl.addWidget(self.ai_enable_check)
            self.ai_endpoint_edit = QLineEdit(s.get("ai_endpoint", "http://localhost:11434/v1/chat/completions"))
            self.ai_endpoint_edit.setPlaceholderText("Endpoint URL")
            self.ai_endpoint_edit.editingFinished.connect(self._save_ai)
            cl.addWidget(self.ai_endpoint_edit)
            self.ai_model_edit = QLineEdit(s.get("ai_model", "llama3.2"))
            self.ai_model_edit.setPlaceholderText("Model name")
            self.ai_model_edit.editingFinished.connect(self._save_ai)
            cl.addWidget(self.ai_model_edit)
            cl.addWidget(QLabel("Commands like “feed Mochi” always run locally; the endpoint is only asked for free-form chat.", objectName="hint"))
            cl.addStretch(1)
            hlay.addStretch(1)
            scroll.setWidget(host)
            lay.addWidget(scroll, 1)
            return page

        def _save_ai(self):
            s = self.manager.settings
            s["ai_enabled"] = bool(self.ai_enable_check.isChecked())
            s["ai_endpoint"] = self.ai_endpoint_edit.text().strip()
            s["ai_model"] = self.ai_model_edit.text().strip()
            self.manager.save_all()

        def _is_user_pack(self, pack):
            try:
                from pathlib import Path as _P
                root = _P(self.manager.user_pack_dir()).resolve()
                return root in _P(pack.dir).resolve().parents
            except Exception:
                return False

        def _pack_hero_card(self, pack):
            f = _GalleryCard(); f.setObjectName("card"); f.setFixedWidth(238)
            f.setProperty("breed_id", pack.id)
            vl = QVBoxLayout(f); vl.setContentsMargins(12, 12, 12, 12); vl.setSpacing(6)
            _tm = (Qt.TransformationMode.FastTransformation if getattr(pack, "pixel_art", False)
                   else Qt.TransformationMode.SmoothTransformation)
            pm = pack.frame("idle", 0, 1)
            lbl = QLabel(); lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setFixedHeight(132)
            if pm is not None:
                lbl.setPixmap(pm.scaled(190, 132, Qt.AspectRatioMode.KeepAspectRatio, _tm))
            f._portrait_label = lbl; f._pm_idle = lbl.pixmap()
            try:
                _wm = pack.frame("walk", 0.2, 1)
            except Exception:
                _wm = None
            f._pm_hover = (_wm.scaled(190, 132, Qt.AspectRatioMode.KeepAspectRatio, _tm)
                           if _wm is not None else lbl.pixmap())
            vl.addWidget(lbl)
            vl.addWidget(QLabel(f"<b>{pack.name}</b>"))
            vl.addWidget(QLabel("Pixel art" if getattr(pack, "pixel_art", False) else "HD cel",
                                objectName="badge"))
            vl.addWidget(QLabel(f"{pack.frame_w}×{pack.frame_h} · {len(pack.states)} states · {pack.fps:g} fps",
                                objectName="hint"))
            use = QPushButton("Use on active pet"); use.setObjectName("primaryBtn")
            try:
                set_button_icon(use, "paw", 15, "#FFFFFF")
            except Exception:
                pass
            use.clicked.connect(lambda _=False, pid=pack.id: self._apply_pack(pid))
            vl.addWidget(use)
            brow = QHBoxLayout()
            spawn = QPushButton("Spawn pet"); spawn.setObjectName("pillBtn")
            spawn.clicked.connect(lambda _=False, pid=pack.id: self._spawn_with_pack(pid))
            brow.addWidget(spawn)
            if self._is_user_pack(pack):
                rm = QPushButton("Remove"); rm.setObjectName("pillBtn")
                try:
                    set_button_icon(rm, "trash", 14, "#6DA34D")
                except Exception:
                    pass
                rm.clicked.connect(lambda _=False, pid=pack.id: self._remove_pack_and_refresh(pid))
                brow.addWidget(rm)
            vl.addLayout(brow)
            return f

        def _spawn_with_pack(self, pack_id):
            from . import storage as _storage
            pack = self.manager.get_sprite_pack(pack_id) if hasattr(self.manager, "get_sprite_pack") else None
            if pack is None:
                return
            name = pack.name
            existing = {p.name for p in self._pets()}
            base, n = name, 2
            while name in existing:
                name = f"{base} {n}"; n += 1
            rec = _storage.new_pet_record("corgi", name, "playful",
                                          cfg={"sprite_pack": pack.id})
            win = self.manager.spawn_pet(rec)
            if win is not None and hasattr(win, "say"):
                win.say(f"Hi! I'm {win.name}!", 2.5)
            self.refresh_pets()

        def _remove_pack_and_refresh(self, pack_id):
            if self.manager.remove_pack(pack_id):
                if hasattr(self.manager, "toast"):
                    self.manager.toast("Pack removed", pack_id)
                self._refresh_settings_page()

        def _refresh_settings_page(self):
            old = getattr(self, "_settings_page", None)
            if old is None:
                return
            idx = self.stack.indexOf(old)
            if idx < 0:
                return
            new = self._build_settings()
            self.stack.insertWidget(idx, new)
            self.stack.removeWidget(old)
            old.hide(); old.setParent(None); old.deleteLater()
            self._settings_page = new

        def _open_cel_wizard(self):
            dlg = _CelImportDialog(self.manager, self)
            dlg.exec()
            self._refresh_settings_page()
            self.refresh_pets()

        def _apply_pack(self, pack_id):
            pet = self._active_pet or self._combo_pet()
            if pet is None:
                return
            pet.cfg["sprite_pack"] = pack_id
            pet.update()
            self._append_chat("VPet", f"{pet.name} is now rocking the {pack_id} sprite pack!") \
                if hasattr(self, "chat_list") else None
except Exception as _hub_exc:  # pragma: no cover
    import logging as _lg
    _lg.getLogger(__name__).exception("hub unavailable: %s", _hub_exc)
    CompanionHub = None  # type: ignore
