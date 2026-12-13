"""Companion Hub: a calm four-view studio (Home, Pets, Focus, Settings).

Chat commands are parsed offline by parse_command(); an optional
OpenAI-compatible endpoint (Settings) can answer free-form chat instead.
The Home hero always renders the active pet's real HD Classic Cel pack.
"""
from __future__ import annotations
import json, logging, queue, re, threading, urllib.request

logger = logging.getLogger(__name__)

from .data import (BREEDS, BREED_BY_ID, FAMILIES, archetype_of,
                   signature_actions)
from .progression import TRICKS, xp_progress
from .theme import colors
from .widgets import Hairline, ProgressRing, ToggleSwitch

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
    cmd = {"kind": "chat", "pet": pet, "arg": None, "minutes": None,
           "confirm": False, "raw": raw}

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
        return "Add a pet first (Pets view) — then we can talk."
    fam_sound = FAMILIES[pet.breed["family"]]["sound"]
    kind = cmd["kind"]
    if kind == "greet":
        return random_greet(pet)
    if kind == "status":
        s = pet.brain.stats
        mood = "sleepy" if s["sleepiness"] > 70 else "happy" if s["happiness"] > 70 else "okay"
        hung = "a bit peckish — a snack?" if s["hunger"] < 40 else "well fed"
        return f"I'm feeling {mood} — {hung} Bond Lv {pet.bond.level} with you. {fam_sound}"
    if kind == "help":
        return ('Try: "feed", "play", "turn on laser", "do a backflip", '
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
    """Time-of-day stage phase for a local hour 0-23."""
    h = int(hour) % 24
    if 5 <= h < 8:
        return "sunrise"
    if 8 <= h < 17:
        return "day"
    if 17 <= h < 21:
        return "sunset"
    return "night"


# Pets gallery: HD Classic Cel packs only (procedural breeds are legacy)
GALLERY_FILTERS = ["All", "Big Cats", "Mythical & Reptiles", "Cozy & Wild"]

_BIG_CATS = {"white_tiger", "bengal_tiger", "black_panther", "lion",
             "lion_cub", "snow_leopard"}
_MYTHICAL = {"baby_dragon", "alligator", "baby_trex", "kitsune_fox"}
_AQUATIC = {"axolotl", "baby_shark", "green_kitten"}

FEATURED_PACK_ORDER = ["white_tiger", "baby_dragon", "alligator", "black_panther",
                       "snow_leopard", "corgi", "calico_cat", "axolotl",
                       "bengal_tiger", "lion_cub", "red_fox", "kitsune_fox",
                       "baby_trex", "golden_retriever"]

_PACK_FILTER_ICONS = {"All": "paw", "Big Cats": "search",
                      "Mythical & Reptiles": "sparkles", "Cozy & Wild": "heart"}

_PORTRAIT_CACHE = {}


def pack_filter_key(pack):
    """Gallery filter bucket for an HD Cel pack."""
    bid = getattr(pack, "breed_id", None) or getattr(pack, "id", "")
    if bid in _BIG_CATS:
        return "Big Cats"
    if bid in _MYTHICAL:
        return "Mythical & Reptiles"
    if bid in _AQUATIC:
        return "Cozy & Wild"
    return "Cozy & Wild"


def pack_display_name(pack):
    """Clean human name: never show a raw id like kitsune_fox."""
    name = str(getattr(pack, "name", "") or getattr(pack, "id", ""))
    if name == getattr(pack, "id", None) or "_" in name:
        name = name.replace("_", " ").strip().title()
    return name


def _pack_sort_key(pack):
    if pack.id in FEATURED_PACK_ORDER:
        return (0, FEATURED_PACK_ORDER.index(pack.id), pack.name)
    return (1, 0, pack.name)


def filter_key_for_breed(breed):
    """Legacy breed helper kept for the (hidden) procedural catalog."""
    arch = archetype_of(breed)
    return {"Big Cat": "Big Cats", "Reptile": "Mythical & Reptiles",
            "Mythical": "Mythical & Reptiles",
            "Aquatic": "Cozy & Wild"}.get(arch, "Cozy & Wild")


def _subsequence(needle, haystack):
    it = iter(haystack)
    return all(ch in it for ch in needle)


def breed_matches(breed, query):
    """Fuzzy search over breed name / archetype / family / category."""
    if not query:
        return True
    fam = FAMILIES.get(breed.get("family", ""), {})
    hay = (f"{breed.get('name', '')} "
           f"{archetype_of(breed) if breed.get('family') in FAMILIES else ''} "
           f"{fam.get('label', '')} {fam.get('category', '')}").lower()
    words = hay.split()

    def tok_ok(tok):
        if tok in hay:
            return True
        return any(w.startswith(tok) or tok.startswith(w) for w in words if len(w) >= 3)

    return all(tok_ok(tok) for tok in query.lower().split())


# ================================================================ Hub window
try:
    from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
    from PyQt6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter,
                             QPainterPath, QPen, QPixmap, QRadialGradient)
    from PyQt6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFileDialog,
                                 QFrame, QGraphicsDropShadowEffect,
                                 QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
                                 QLabel, QLineEdit, QListWidget, QListWidgetItem,
                                 QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                                 QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)
    from .brand import emblem_pixmap
    from .icons import icon_pixmap, set_button_icon
    from .renderer import render_pixmap
    from .sprites import default_pack_for_breed

    # ------------------------------------------------------------- hero stage
    class DioramaWidget(QWidget):
        """Calm day/night stage rendering the real HD Cel sprite frames.

        Never falls back to procedural art when a pack is present; with no
        pack it shows a quiet plinth instead of a made-up animal.
        """

        PHASES = {
            "sunrise": ("#F7EFE3", "#F0E3CE"),
            "day":     ("#F5F3EE", "#ECE7DC"),
            "sunset":  ("#F4E8DD", "#E9DCCB"),
            "night":   ("#1C2129", "#12151A"),
        }

        def __init__(self, width=336, height=312):
            super().__init__()
            self.setFixedSize(int(width), int(height))
            self.phase = "day"
            self._dark = False
            self._pack = None
            self._t0 = __import__("time").monotonic()
            self._paused = False
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.setInterval(50)
            self._timer.start()

        def _tick(self):
            if not self._paused and self.isVisible():
                self.update()

        def set_pack(self, pack):
            self._pack = pack
            self.update()

        def set_paused(self, paused):
            self._paused = bool(paused)

        def set_phase(self, phase):
            if phase != self.phase:
                self.phase = phase
                self.update()

        def set_dark(self, dark):
            self._dark = bool(dark)
            self.update()

        def theme_changed(self, dark):
            self.set_dark(dark)

        def showEvent(self, e):
            super().showEvent(e)
            if not self._timer.isActive():
                self._timer.start()

        def hideEvent(self, e):
            self._timer.stop()
            super().hideEvent(e)

        def paintEvent(self, _):
            c = colors(self._dark)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()
            if self._dark or self.phase == "night":
                top = QColor(self.PHASES["night"][0])
                bottom = QColor(self.PHASES["night"][1])
            else:
                top = QColor(self.PHASES.get(self.phase, self.PHASES["day"])[0])
                bottom = QColor(self.PHASES.get(self.phase, self.PHASES["day"])[1])
            panel = QPainterPath()
            panel.addRoundedRect(QRectF(0.0, 0.0, float(w), float(h)), 16.0, 16.0)
            p.setClipPath(panel)
            grad = QLinearGradient(0, 0, 0, h)
            grad.setColorAt(0.0, top)
            grad.setColorAt(1.0, bottom)
            p.fillRect(self.rect(), grad)

            if self._dark or self.phase == "night":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(250, 246, 238, 54))
                p.drawEllipse(QRectF(w - 96.0, 28.0, 40.0, 40.0))
                p.setBrush(top)
                p.drawEllipse(QRectF(w - 86.0, 22.0, 34.0, 34.0))
                p.setBrush(QColor(255, 255, 255, 18))
                rnd = __import__("random").Random(11)
                for _ in range(18):
                    p.drawEllipse(QRectF(float(rnd.randrange(12, w - 12)),
                                         float(rnd.randrange(14, h // 2)), 2.0, 2.0))
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 236, 200, 110))
                p.drawEllipse(QRectF(w - 104.0, 34.0, 54.0, 54.0))

            # grounded floor band
            floor_y = h * 0.80
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 16) if not self._dark else QColor(255, 255, 255, 10))
            p.drawEllipse(QRectF(w * 0.16, floor_y - 10.0, w * 0.68, 34.0))

            if self._pack is not None:
                t = __import__("time").monotonic() - self._t0
                state = "idle"
                pm = self._pack.frame(state, t, 1) or self._pack.frame("idle", 0.0, 1)
                if pm is not None and not pm.isNull():
                    smooth = not getattr(self._pack, "pixel_art", False)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, bool(smooth))
                    dest_h = h * 0.60
                    ratio = pm.width() / max(1, pm.height())
                    dest_w = dest_h * ratio
                    max_w = w * 0.74
                    if dest_w > max_w:
                        dest_w = max_w
                        dest_h = dest_w / max(1.0, ratio)
                    breathe = 1.0 + 0.008 * __import__("math").sin(t * 1.5)
                    dest_w *= breathe
                    dest_h *= breathe
                    dx = (w - dest_w) / 2.0
                    dy = floor_y - dest_h
                    p.drawPixmap(QRectF(dx, dy, dest_w, dest_h), pm, QRectF(pm.rect()))
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 12) if not self._dark else QColor(255, 255, 255, 10))
                p.drawRoundedRect(QRectF(w * 0.30, floor_y - 26.0, w * 0.40, 26.0), 8.0, 8.0)
                paw = icon_pixmap("paw", 44, c["sub"])
                p.setOpacity(0.55)
                p.drawPixmap(int(w / 2 - 22), int(floor_y - 88), paw)
                p.setOpacity(1.0)
            p.setClipping(False)
            p.setBrush(Qt.BrushStyle.NoBrush)
            edge = QColor(255, 255, 255, 30) if self._dark else QColor(c["border"])
            p.setPen(QPen(edge, 1.0))
            p.drawRoundedRect(QRectF(0.5, 0.5, float(w) - 1.0, float(h) - 1.0), 16.0, 16.0)
            p.end()

    class _GalleryCard(QFrame):
        """Museum card with hover portrait swap (native enter/leave)."""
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

    class _PackToggleButton(QPushButton):
        """One Adopt / Active / Dismiss pill for a gallery card.

        Inactive: a primary "Adopt" button.  Active: a quiet "Active" pill
        that stays clickable; hovering it turns into a muted coral
        "Dismiss" so the same click removes the pet again.
        """

        def __init__(self, dark=False):
            super().__init__()
            self._active = False
            self._dark = bool(dark)
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self._sync()

        def set_dark(self, dark):
            self._dark = bool(dark)
            self._sync()

        def set_active(self, active):
            self._active = bool(active)
            self._sync()

        def is_active(self):
            return self._active

        @staticmethod
        def _tint(hex_color, alpha):
            h = hex_color.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return f"rgba({r}, {g}, {b}, {alpha})"

        def _sync(self):
            c = colors(self._dark)
            if not self._active:
                self.setObjectName("primaryBtn")
                self.setStyleSheet("")
                self.setText("Adopt")
                self.setToolTip("Spawn this companion on the desktop")
                return
            self.setObjectName("pillBtn")
            self._paint_active(c)
            self.setToolTip("Click to dismiss this companion from the desktop")

        def _paint_active(self, c):
            self.setText("Active")
            self.setStyleSheet(
                "QPushButton { background: transparent; border: 1px solid %s;"
                " border-radius: 13px; padding: 5px 12px; font-size: 12px;"
                " color: %s; }" % (c["hairline_solid"], c["sub"]))

        def _paint_dismiss(self, c):
            self.setText("Dismiss")
            self.setStyleSheet(
                "QPushButton { background: %s; border: 1px solid %s;"
                " border-radius: 13px; padding: 5px 12px; font-size: 12px;"
                " font-weight: 600; color: %s; }"
                % (self._tint(c["coral"], "0.12"), c["coral"], c["coral"]))

        def enterEvent(self, e):
            if self._active:
                self._paint_dismiss(colors(self._dark))
            super().enterEvent(e)

        def leaveEvent(self, e):
            if self._active:
                self._paint_active(colors(self._dark))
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
            return frames[self._idx % len(frames)]

        def set_backdrop(self, mode):
            self.backdrop = mode
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = self.rect()
            if self.backdrop == "dark":
                p.fillRect(r, QColor("#15171B"))
            elif self.backdrop == "light":
                p.fillRect(r, QColor("#FFFFFF"))
            else:
                p.fillRect(r, QColor("#FFFFFF"))
                cell = 14
                p.setPen(Qt.PenStyle.NoPen)
                for yy in range(0, r.height(), cell):
                    for xx in range(0, r.width(), cell):
                        if ((xx // cell) + (yy // cell)) % 2 == 0:
                            p.fillRect(xx, yy, cell, cell, QBrush(QColor("#D9D6D0")))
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
        """Import Sprite Sheet / Cel Art: drop art, tune keying + slicing,
        preview live at 12 fps, save & spawn."""

        def __init__(self, manager, parent=None):
            super().__init__(parent)
            self.manager = manager
            self.setAcceptDrops(True)
            self.setWindowTitle("Import Cel Sheet")
            self.setMinimumSize(760, 560)
            self._source = None
            self._debounce = QTimer(self)
            self._debounce.setSingleShot(True)
            self._debounce.setInterval(160)
            self._debounce.timeout.connect(self._refresh_preview)
            lay = QVBoxLayout(self)
            lay.setContentsMargins(18, 18, 18, 18); lay.setSpacing(10)
            lay.addWidget(QLabel("Import Cel Sheet", objectName="h1"))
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
            self.mode_combo.addItem("Classic 4×3 cel sheet (preset)", "preset43")
            self.mode_combo.addItem("Auto-detect poses (islands)", "islands")
            self.mode_combo.addItem("Fixed grid (rows × cols)", "grid")
            self.mode_combo.currentIndexChanged.connect(lambda *_: (self._sync_mode_widgets(), self._schedule()))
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
            self.pixel_check = ToggleSwitch(False)
            pcell = QHBoxLayout()
            pcell.addWidget(self.pixel_check)
            pcell.addWidget(QLabel("Crisp pixel scaling (pixel-art pack)"))
            pcell.addStretch(1)
            pw = QWidget(); pw.setLayout(pcell)
            self.pixel_check.toggled.connect(lambda *_: self._schedule())
            form.addWidget(pw, 3, 1)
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
            self._sync_mode_widgets()

        def _sync_mode_widgets(self):
            preset = (self.mode_combo.currentData() == "preset43")
            self.rows_spin.setEnabled(not preset)
            self.cols_spin.setEnabled(not preset)
            for cb in self.row_state_combos:
                cb.setEnabled(not preset)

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
            from .data import BREED_BY_ID as _BBI
            _breed = getattr(pack, "breed_id", None)
            if _breed not in _BBI:
                _breed = "corgi"
            rec = _storage.new_pet_record(_breed, pack.name, "playful",
                                          cfg={"sprite_pack": pack.id})
            win = self.manager.spawn_pet(rec)
            if win is not None and hasattr(win, "say"):
                win.say(f"Hi! I'm {win.name}!", 2.5)
            if hasattr(self.manager, "toast"):
                self.manager.toast(f"{pack.name} is alive!", "Your imported cel pack is on the desktop.")
            self.accept()

    # ---------------------------------------------------------------- the Hub
    class CompanionHub(QDialog):
        _SOUND_LABELS = {"rain": "Rain", "fire": "Fireplace", "brown": "Brown Noise",
                         "crickets": "Crickets", "chimes": "Chimes"}
        _SOUND_ICONS = {"rain": "drop", "fire": "flame", "brown": "wave",
                        "crickets": "leaf", "chimes": "music"}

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
            self.setObjectName("companionHub")
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAcceptDrops(True)
            self.manager = manager
            self.setWindowTitle("VPet")
            self.setMinimumSize(980, 660)
            self.resize(1060, 700)
            self._llm_queue = queue.SimpleQueue()
            self._active_pet = None
            self._drag_off = None
            self._maximized = False
            self._filter = "All"
            self._preset_minutes = 25
            self._dark = bool(getattr(manager, "settings", {}).get("theme_dark", False))
            self._toggle_switches = []
            self._hairlines = []
            self._dark_toggle = None

            outer = QVBoxLayout(self); outer.setContentsMargins(12, 12, 12, 12)
            card = QFrame(); card.setObjectName("hubCard")
            shadow = QGraphicsDropShadowEffect(card)
            shadow.setBlurRadius(30); shadow.setOffset(0, 6)
            shadow.setColor(QColor(0, 0, 0, 60 if self._dark else 40))
            card.setGraphicsEffect(shadow)
            outer.addWidget(card)
            self._hub_card = card
            self._shadow = shadow
            card_lay = QVBoxLayout(card); card_lay.setContentsMargins(0, 0, 0, 0); card_lay.setSpacing(0)

            # ---- titlebar: brand emblem + wordmark, theme + window controls ----
            bar = QWidget(); bar.setObjectName("hubTitlebar"); bar.setFixedHeight(52)
            self._titlebar = bar
            bl = QHBoxLayout(bar); bl.setContentsMargins(18, 8, 12, 8); bl.setSpacing(8)
            mark = QLabel(); mark.setPixmap(emblem_pixmap(22)); bl.addWidget(mark)
            word = QLabel("VPet"); word.setObjectName("brandWord"); bl.addWidget(word)
            bl.addStretch(1)
            self._search_btn = QPushButton(); self._search_btn.setObjectName("titleBtn")
            self._search_btn.setToolTip("Quick commands  Ctrl+Shift+Space")
            self._search_btn.clicked.connect(lambda: self.manager.open_palette()
                                             if hasattr(self.manager, "open_palette") else None)
            self._theme_btn = QPushButton(); self._theme_btn.setObjectName("titleBtn")
            self._theme_btn.setToolTip("Toggle light / dark")
            self._theme_btn.clicked.connect(self._toggle_theme_from_hub)
            self._min_btn = QPushButton(); self._min_btn.setObjectName("titleBtn")
            self._min_btn.clicked.connect(self.showMinimized)
            self._max_btn = QPushButton(); self._max_btn.setObjectName("titleBtn")
            self._max_btn.clicked.connect(self._toggle_maximized)
            self._close_btn = QPushButton(); self._close_btn.setObjectName("titleBtn")
            self._close_btn.clicked.connect(self.hide)
            for b in (self._search_btn, self._theme_btn, self._min_btn,
                      self._max_btn, self._close_btn):
                bl.addWidget(b)
            card_lay.addWidget(bar)

            body = QHBoxLayout(); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(0)
            side = QWidget(); side.setObjectName("hubSidebar"); side.setFixedWidth(176)
            sl = QVBoxLayout(side); sl.setContentsMargins(16, 10, 16, 16); sl.setSpacing(4)
            sl.addSpacing(6)
            self.nav_group = QButtonGroup(self); self.nav_group.setExclusive(True)
            self.stack = QStackedWidget()
            self.stack.setObjectName("hubPage")
            for i, (label, icon_name, builder) in enumerate([
                    ("Home", "home", self._build_home),
                    ("Pets", "paw", self._build_pets),
                    ("Focus", "clock", self._build_focus),
                    ("Settings", "gear", self._build_settings)]):
                b = QPushButton(label); b.setObjectName("navBtn"); b.setCheckable(True)
                try:
                    set_button_icon(b, icon_name, 18, "#78756E")
                except Exception:
                    pass
                b.clicked.connect(lambda _=False, idx=i: self._switch_page(idx))
                self.nav_group.addButton(b, i)
                sl.addWidget(b)
                self.stack.addWidget(builder())
            sl.addStretch(1)
            self._nav_buttons = [self.nav_group.button(i) for i in range(4)]
            if self._nav_buttons:
                self._nav_buttons[0].setChecked(True)
            self._indicator = QFrame(side); self._indicator.setObjectName("navIndicator")
            self._indicator.setFixedSize(2, 18); self._indicator.hide()
            self._indicator_anim = QPropertyAnimation(self._indicator, b"pos", self)
            self._indicator_anim.setDuration(180)
            self._indicator_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            body.addWidget(side)
            body.addWidget(self.stack, 1)
            card_lay.addLayout(body, 1)

            self._grip = QPushButton("", self)
            self._grip.setFixedSize(18, 18); self._grip.setObjectName("titleBtn")
            self._grip.setCursor(Qt.CursorShape.SizeFDiagCursor)
            self._grip.mousePressEvent = self._grip_press
            self._grip.mouseMoveEvent = self._grip_move
            self._grip.mouseReleaseEvent = lambda e: setattr(self, "_grip_off", None)
            self._grip_off = None

            self._refresh_timer = QTimer(self)
            self._refresh_timer.timeout.connect(self._refresh_dynamic)
            self._refresh_timer.setInterval(900)
            self._llm_timer = QTimer(self)
            self._llm_timer.timeout.connect(self._drain_llm)
            self._llm_timer.setInterval(200)
            self._refresh_chrome_icons(self._dark)
            self._apply_custom_theme(self._dark)

        # ------------------------------------------------------- theme handling
        def _refresh_chrome_icons(self, dark):
            c = colors(dark)
            try:
                set_button_icon(self._search_btn, "search", 17, c["text"])
                set_button_icon(self._theme_btn, "sun" if dark else "moon", 17, c["text"])
                set_button_icon(self._min_btn, "minus", 17, c["text"])
                set_button_icon(self._max_btn, "square", 15, c["text"])
                set_button_icon(self._close_btn, "x", 17, c["text"])
                for i, name in enumerate(("home", "paw", "clock", "gear")):
                    if i < len(self._nav_buttons):
                        set_button_icon(self._nav_buttons[i], name, 18, c["sub"])
            except Exception:
                logger.debug("chrome icon refresh failed", exc_info=True)

        def _apply_custom_theme(self, dark):
            for w in (self.diorama, self.focus_ring):
                if w is not None and hasattr(w, "set_dark"):
                    w.set_dark(dark)
            if hasattr(self, "bond_ring") and self.bond_ring is not None:
                self.bond_ring.set_dark(dark)
            for sw in getattr(self, "_toggle_switches", []):
                try:
                    sw.set_dark(dark)
                except RuntimeError:
                    continue
            for line in getattr(self, "_hairlines", []):
                try:
                    line.set_dark(dark)
                except RuntimeError:
                    continue
            toggle = getattr(self, "_dark_toggle", None)
            if toggle is not None:
                try:
                    if toggle.isChecked() != bool(dark):
                        toggle.blockSignals(True)
                        toggle.setChecked(bool(dark))
                        toggle.blockSignals(False)
                except RuntimeError:
                    pass
            self._shadow.setColor(QColor(0, 0, 0, 70 if dark else 40))
            self._refresh_action_icons(dark)

        def _refresh_action_icons(self, dark):
            c = colors(dark)
            icons = getattr(self, "_hero_action_icons", {})
            for btn, name in icons.items():
                try:
                    set_button_icon(btn, name, 16, c["sub"])
                except RuntimeError:
                    continue

        def theme_changed(self, dark):
            self._dark = bool(dark)
            self._refresh_chrome_icons(self._dark)
            self._apply_custom_theme(self._dark)
            if hasattr(self, "pet_search"):
                self.pet_search.setStyleSheet("")
            self._refresh_catalog()
            self.update()

        def _toggle_theme_from_hub(self):
            dark = not bool(self.manager.settings.get("theme_dark", False))
            if hasattr(self.manager, "_toggle_theme"):
                self.manager._toggle_theme(dark)

        def _toggle_maximized(self):
            if self.isMaximized():
                self.showNormal(); self._maximized = False
            else:
                self.showMaximized(); self._maximized = True

        def _switch_page(self, idx):
            if idx >= self.stack.count():
                return
            if idx == self.stack.currentIndex():
                self._move_indicator(idx, animate=True)
                return
            from PyQt6.QtCore import QSequentialAnimationGroup
            if getattr(self, "_nav_buttons", None) and idx < len(self._nav_buttons):
                for _i, _b in enumerate(self._nav_buttons):
                    _b.setChecked(_i == idx)
            _effect = QGraphicsOpacityEffect(self.stack)
            _effect.setOpacity(1.0)
            self._page_effect = _effect
            self.stack.setGraphicsEffect(_effect)
            fade_out = QPropertyAnimation(_effect, b"opacity", self)
            fade_out.setDuration(70); fade_out.setStartValue(1.0); fade_out.setEndValue(0.0)
            fade_in = QPropertyAnimation(_effect, b"opacity", self)
            fade_in.setDuration(160); fade_in.setStartValue(0.0); fade_in.setEndValue(1.0)
            fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)
            group = QSequentialAnimationGroup(self)
            group.addAnimation(fade_out); group.addAnimation(fade_in)

            def _swap():
                self.stack.setCurrentIndex(idx)

            def _cleanup():
                self.stack.setGraphicsEffect(None)
                if getattr(self, "_page_effect", None) is _effect:
                    self._page_effect = None
                group.deleteLater()

            fade_out.finished.connect(_swap)
            group.finished.connect(_cleanup)
            group.start()
            self._move_indicator(idx, animate=True)

        def _move_indicator(self, idx, animate=True):
            if idx >= len(self._nav_buttons):
                return
            btn = self._nav_buttons[idx]
            target = QPoint(18, btn.y() + (btn.height() - self._indicator.height()) // 2)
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
            pets = list(getattr(self.manager, "pets", []) or [])
            if getattr(self, "_active_pet", None) is not None and \
                    not any(p is self._active_pet for p in pets):
                self._active_pet = None
            return pets

        def _card(self, parent_layout=None):
            f = QFrame(); f.setObjectName("card")
            lay = QVBoxLayout(f); lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(10)
            if parent_layout is not None:
                parent_layout.addWidget(f)
            return f, lay

        def _hairline(self):
            line = Hairline()
            line.set_dark(self._dark)
            self._hairlines.append(line)
            return line

        def _append_chat(self, who, text):
            item = QListWidgetItem(f"{who}  ·  {text}" if who else str(text))
            item.setData(Qt.ItemDataRole.UserRole, who)
            self.chat_list.addItem(item)
            self.chat_list.scrollToBottom()

        def show_for(self, pet=None, focus_chat=False):
            self.refresh_pets()
            if pet is not None:
                self._select_pet(pet)
            self.show(); self.raise_(); self.activateWindow()
            self._refresh_timer.start()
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
            self._seed_greeting()

        def closeEvent(self, e):
            self._refresh_timer.stop(); self._llm_timer.stop()
            super().closeEvent(e)

        def _refresh_dynamic(self):
            if self.isVisible():
                self._refresh_hero()
                self._refresh_focus_stats()

        # -------------------------------------------------------------- Home
        def _build_home(self):
            page = QWidget(); page.setObjectName("hubPage")
            lay = QVBoxLayout(page); lay.setContentsMargins(24, 18, 24, 20); lay.setSpacing(14)

            hero, hl = self._card(lay)
            self._hero_card = hero
            row = QHBoxLayout(); row.setSpacing(32)
            row.addStretch(0)
            self.diorama = DioramaWidget()
            row.addWidget(self.diorama)
            info = QVBoxLayout(); info.setSpacing(6)
            info.addStretch(1)
            self.hero_name = QLabel("", objectName="heroName")
            self.hero_meta = QLabel("", objectName="hint")
            info.addWidget(self.hero_name)
            info.addWidget(self.hero_meta)
            self.pet_combo = QComboBox()
            self.pet_combo.setVisible(False)
            self.pet_combo.setFixedWidth(190)
            self.pet_combo.currentIndexChanged.connect(lambda _i: self._select_pet(self._combo_pet()))
            info.addWidget(self.pet_combo)
            info.addSpacing(8)
            self.hero_bar = QProgressBar(); self.hero_bar.setObjectName("bondBar")
            self.hero_bar.setRange(0, 100); self.hero_bar.setValue(0)
            self.hero_bar.setTextVisible(False)
            self.hero_bar.setFixedHeight(4)
            info.addWidget(self.hero_bar)
            self.bond_meta = QLabel("", objectName="micro")
            info.addWidget(self.bond_meta)
            info.addSpacing(10)
            qa = QHBoxLayout(); qa.setSpacing(8)
            self._hero_action_icons = {}
            actions = [("Pet", "heart", lambda: self._quick("pet")),
                       ("Feed", "bowl", lambda: self._quick("feed")),
                       ("Play", "ball", lambda: self._quick("play")),
                       ("Laser", "laser", lambda: self._quick("laser"))]
            sig = None
            for label, icon_name, fn in actions:
                b = QPushButton(label); b.setObjectName("ghostBtn")
                try:
                    set_button_icon(b, icon_name, 16, colors(self._dark)["sub"])
                except Exception:
                    pass
                b.clicked.connect(fn); qa.addWidget(b)
                self._hero_action_icons[b] = icon_name
                if icon_name == "laser":
                    self._hero_laser_btn = b
            self._signature_btn = None
            self._signature_row = qa
            qa.addStretch(1)
            info.addLayout(qa)
            info.addStretch(1)
            row.addLayout(info, 0)
            row.addStretch(1)
            hl.addLayout(row)
            self.bond_ring = None

            # quiet 0-pet state: one line and one way forward
            self._build_home_empty(lay)

            # chat card fills the page (no dead space)
            chat_card, cl = self._card(lay)
            self._chat_card = chat_card
            head = QHBoxLayout()
            title = QLabel("Companion", objectName="h2"); head.addWidget(title)
            head.addStretch(1)
            self._mood_dot = QLabel("", objectName="micro"); head.addWidget(self._mood_dot)
            cl.addLayout(head)
            chips = QHBoxLayout(); chips.setSpacing(8)
            for text in ("How are you feeling?", "Start 25m focus", "Do a trick!",
                         "Place a pet bed"):
                chip = QPushButton(text); chip.setObjectName("chipBtn")
                chip.clicked.connect(lambda _=False, t=text: self._chip_clicked(t))
                chips.addWidget(chip)
            chips.addStretch(1)
            cl.addLayout(chips)
            self.chat_list = QListWidget(); self.chat_list.setObjectName("chatList")
            cl.addWidget(self.chat_list, 1)
            input_row = QHBoxLayout(); input_row.setSpacing(8)
            self.chat_input = QLineEdit()
            self.chat_input.setObjectName("chatInput")
            self.chat_input.setPlaceholderText("Talk to your pet… try “feed”, “start 25m focus”, “do a backflip”")
            self.chat_input.returnPressed.connect(self._send_chat)
            send = QPushButton("Send"); send.setObjectName("primaryBtn")
            send.clicked.connect(self._send_chat)
            input_row.addWidget(self.chat_input, 1); input_row.addWidget(send)
            cl.addLayout(input_row)
            return page

        def _build_home_empty(self, lay):
            # a quiet card, centred in the page instead of stretching
            wrap = QWidget(); wrap.setObjectName("hubPage")
            wl = QVBoxLayout(wrap); wl.setContentsMargins(0, 0, 0, 0); wl.setSpacing(0)
            wl.addStretch(1)
            card, cl = self._card()
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            cl.setContentsMargins(18, 24, 18, 24)
            cl.setSpacing(8)
            paw = QLabel()
            paw.setPixmap(icon_pixmap("paw", 34, colors(self._dark)["sub"]))
            paw.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(paw)
            title = QLabel("No companions on your desktop", objectName="heroName")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(title)
            hint = QLabel("Adopt one and it appears on your desktop right away.",
                          objectName="hint")
            hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(hint)
            row = QHBoxLayout()
            row.addStretch(1)
            browse = QPushButton("Browse Pets"); browse.setObjectName("primaryBtn")
            try:
                set_button_icon(browse, "paw", 16, "#FFFFFF")
            except Exception:
                pass
            browse.clicked.connect(self._browse_pets)
            row.addWidget(browse); row.addStretch(1)
            cl.addLayout(row)
            wl.addWidget(card)
            wl.addStretch(1)
            wrap.setVisible(False)
            lay.addWidget(wrap, 1)
            self._empty_card = wrap
            self._browse_btn = browse

        def _browse_pets(self):
            """Empty-state jump: show the Pets gallery."""
            if getattr(self, "_nav_buttons", None) and len(self._nav_buttons) > 1:
                self._nav_buttons[1].setChecked(True)
            self._switch_page(1)

        def _show_home_empty(self, on):
            """Toggle the Home page between the hero and the 0-pet card."""
            if not hasattr(self, "_empty_card"):
                return
            on = bool(on)
            self._empty_card.setVisible(on)
            if hasattr(self, "_hero_card"):
                self._hero_card.setVisible(not on)
            if hasattr(self, "_chat_card"):
                self._chat_card.setVisible(not on)
            if on and hasattr(self, "pet_combo"):
                self.pet_combo.setVisible(False)

        def _chip_clicked(self, text):
            low = text.lower()
            if low.startswith("place a pet bed"):
                if hasattr(self.manager, "add_furniture"):
                    self.manager.add_furniture("bed")
                return
            self._append_chat("You", text)
            cmd = parse_command(text, self._pets(), self._active_pet)
            reply = self._execute(cmd, from_chat=True)
            pet = cmd.get("pet") or self._active_pet
            if reply:
                self._append_chat(pet.name if pet else "VPet", reply)

        def _seed_greeting(self):
            if not hasattr(self, "chat_list"):
                return
            if self.chat_list.count():
                return
            pet = self._active_pet or (self._pets()[0] if self._pets() else None)
            if pet is None:
                self._append_chat("VPet", "Welcome. Adopt a companion in the Pets view to begin.")
                return
            sound = FAMILIES[pet.breed["family"]]["sound"]
            self._append_chat(pet.name, f"{sound} I'm glad you're here. Want to play, focus, or just sit together?")

        def _combo_pet(self):
            idx = self.pet_combo.currentIndex()
            pets = self._pets()
            return pets[idx] if 0 <= idx < len(pets) else (pets[0] if pets else None)

        def _pack_for(self, pet):
            cfg = getattr(pet, "cfg", {}) or {}
            pid = cfg.get("sprite_pack")
            if pid in (None, "", "none"):
                pid = default_pack_for_breed(pet.breed["id"]) if pid != "none" else None
            return self.manager.get_sprite_pack(pid) if pid else None

        def _select_pet(self, pet):
            self._active_pet = pet
            if pet is None:
                self.hero_name.setText("No companions yet")
                self.hero_meta.setText("Adopt a pet in the Pets view")
                self.diorama.set_pack(None)
                self._show_home_empty(True)
                return
            self._show_home_empty(False)
            self.diorama.set_pack(self._pack_for(pet))
            self._refresh_hero()

        def _refresh_hero(self):
            pet = self._active_pet or self._combo_pet()
            if pet is None:
                self._show_home_empty(True)
                return
            self._show_home_empty(False)
            self._active_pet = pet
            lvl, into, need = xp_progress(pet.bond.xp)
            self.hero_name.setText(pet.name)
            self.hero_meta.setText(f"{pet.breed['name']} · {pet.brain.personality.capitalize()} · Bond Lv. {lvl}")
            self.hero_bar.setRange(0, max(1, int(need or 1)))
            self.hero_bar.setValue(int(max(0, min(into, need or 1))))
            self.bond_meta.setText(f"{int(pet.bond.xp)} XP" +
                                   (f" · {int(max(0, need - into))} to Lv. {lvl + 1}" if need else " · max"))
            s = pet.brain.stats
            mood = "Sleepy" if s["sleepiness"] > 75 else "Content" if s["happiness"] > 65 else "Settled"
            self._mood_dot.setText(f"{mood} · Bond Lv. {lvl}")
            self.diorama.set_phase(phase_for_hour(__import__("datetime").datetime.now().hour))
            sig = signature_actions(pet.breed)
            want = sig[0] if sig else None
            if want is not None and self._signature_btn is None:
                b = QPushButton(want[1]); b.setObjectName("ghostBtn")
                try:
                    set_button_icon(b, want[2], 16, colors(self._dark)["sub"])
                except Exception:
                    pass
                b.clicked.connect(lambda: self._quick("signature"))
                self._signature_row.insertWidget(self._signature_row.count() - 1, b)
                self._hero_action_icons[b] = want[2]
                self._signature_btn = b
            if self._signature_btn is not None and want is not None:
                self._signature_btn.setText(want[1])
            if hasattr(self, "_hero_laser_btn"):
                self._hero_laser_btn.setChecked(bool(self.manager.laser_active())
                                                if hasattr(self.manager, "laser_active") else False)
            # switcher only when more than one pet is active
            pets = self._pets()
            self.pet_combo.setVisible(len(pets) > 1)
            if self.pet_combo.currentData() != pet.name:
                idx = self.pet_combo.findData(pet.name)
                if idx >= 0:
                    self.pet_combo.blockSignals(True)
                    self.pet_combo.setCurrentIndex(idx)
                    self.pet_combo.blockSignals(False)

        def _quick(self, action):
            pet = self._active_pet or self._combo_pet()
            if pet is None:
                return
            self._execute({"kind": action, "pet": pet, "arg": None, "minutes": None,
                           "confirm": False, "raw": action})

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
                self._append_chat(pet.name if pet else "VPet", reply)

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
                    reply = f"(AI endpoint unreachable: {e} — I'm still happy offline.)"
                self._llm_queue.put((name, reply))

            self._append_chat("VPet", "thinking…")
            self._llm_timer.start()
            threading.Thread(target=run, daemon=True).start()

        def _drain_llm(self):
            try:
                while True:
                    name, reply = self._llm_queue.get_nowait()
                    self._append_chat(name, reply)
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
                return f"Goodbye, {pet.name}. Thanks for the memories."
            if kind == "focus_start":
                mgr.start_focus(cmd["minutes"] or 25)
                return f"Focus started for {cmd['minutes'] or 25}m — I'll keep you company quietly."
            if kind == "focus_pause":
                mgr.toggle_focus_pause(); return "Focus paused."
            if kind == "focus_stop":
                mgr.stop_focus(); return "Focus session stopped."
            if kind == "laser_on":
                mgr.toggle_laser(True); return "Laser on — watch me chase it."
            if kind == "laser_off":
                mgr.toggle_laser(False); return "Laser off."
            if kind == "summon":
                if cmd.get("arg"):
                    mgr.open_creator(None, initial_breed_id=cmd["arg"])
                    return "Opening the Creator for your new friend…"
                return "Which animal? Try “summon a fox”."
            if pet is None:
                return "Add a pet first (Pets view)."
            if kind == "greet":
                return random_greet(pet)
            if kind == "status":
                return offline_reply({**cmd, "kind": "status"}, pet)
            if kind == "help":
                return offline_reply({**cmd, "kind": "help"}, pet)
            if kind == "feed":
                fam = FAMILIES[pet.breed["family"]]
                pet._feed(fam["foods"][0], "food")
                return f"Dropping {fam['foods'][0]} for {pet.name}…"
            if kind == "play":
                fam = FAMILIES[pet.breed["family"]]
                pet._throw_toy(fam["toys"][0])
                return f"{fam['toys'][0]} — go get it, {pet.name}!"
            if kind == "laser":
                mgr.toggle_laser(not mgr.laser_active())
                return "Laser toggled — chase time."
            if kind == "groom":
                pet.brush(); return "All brushed and shiny."
            if kind == "bathe":
                pet.bathe(); return "Splish splash."
            if kind == "sleep":
                pet.toggle_sleep(); return "Going to sleep… good night."
            if kind == "wake":
                pet.toggle_sleep(); return "Awake and ready."
            if kind == "perch":
                pet.brain.set_state("perch_walk")
                return "Climbing onto a window ledge…"
            if kind == "trick":
                key = cmd["arg"]
                if pet.perform_trick(key):
                    return f"{TRICKS[key][0]}!"
                return offline_reply(cmd, pet)
            if kind in ("signature", "tricks"):
                sig = signature_actions(pet.breed)
                if sig:
                    pet.perform_species_action(sig[0][0])
                    return sig[0][1] + "!"
                return "No signature move for this species."
            if kind == "species_action":
                pet.perform_species_action(cmd["arg"])
                _labels = {"mini_roar": "ROAR!", "stalk": "prowling…",
                           "jaw_chomp": "chomp!", "bask": "basking in the warm spot",
                           "hover": "hovering!", "breath_puff": "a warm puff of ember",
                           "swim": "swim spin!"}
                return _labels.get(cmd["arg"], "…")
            if kind == "pet":
                pet.brain.react_petted(); pet.hearts(4); pet._bond_gain("pet")
                return "hehe~"
            if kind == "hub":
                self.show_for(pet)
                return "Here we are."
            return offline_reply(cmd, pet)

        def _confirm_release(self, pet):
            row = QWidget(); lay = QHBoxLayout(row); lay.setContentsMargins(30, 2, 30, 2)
            lay.addWidget(QLabel(f"Release {pet.name}? This can't be undone."))
            yes = QPushButton("Yes, release"); yes.setObjectName("primaryBtn")
            no = QPushButton("Keep")
            item = QListWidgetItem()

            def do_release():
                row_idx = self.chat_list.row(item)
                if row_idx >= 0:
                    self.chat_list.takeItem(row_idx)
                self._execute({"kind": "release", "pet": pet, "arg": None, "minutes": None,
                               "confirm": False, "raw": ""})
                self._append_chat("VPet", f"{pet.name} released. Take care, little friend.")

            yes.clicked.connect(do_release)
            no.clicked.connect(lambda: row.setVisible(False))
            lay.addWidget(yes); lay.addWidget(no); lay.addStretch(1)
            item.setSizeHint(row.sizeHint())
            self.chat_list.addItem(item)
            self.chat_list.setItemWidget(item, row)
            self.chat_list.scrollToBottom()

        # -------------------------------------------------------------- Pets
        def _hd_packs(self):
            packs = getattr(self.manager, "sprite_packs", {}) or {}
            out = []
            for pack in packs.values():
                if pack.id == "pixel_slime":
                    continue
                user = self._is_user_pack(pack)
                if not user and pack.id not in FEATURED_PACK_ORDER:
                    continue  # museum shows the 14 bundled HD Cel pets only
                if getattr(pack, "pixel_art", False) and not user:
                    continue
                out.append(pack)
            return sorted(out, key=_pack_sort_key)

        def _build_pets(self):
            page = QWidget(); page.setObjectName("hubPage")
            lay = QVBoxLayout(page); lay.setContentsMargins(24, 18, 24, 20); lay.setSpacing(12)
            head = QHBoxLayout()
            col = QVBoxLayout(); col.setSpacing(2)
            col.addWidget(QLabel("Pets", objectName="h1"))
            col.addWidget(QLabel("Fourteen HD Classic Cel companions, plus your imported sheets.",
                                 objectName="hint"))
            head.addLayout(col)
            head.addStretch(1)
            import_btn = QPushButton("Import Sheet"); import_btn.setObjectName("ghostBtn")
            try:
                set_button_icon(import_btn, "import", 16, colors(self._dark)["sub"])
            except Exception:
                pass
            import_btn.clicked.connect(self._open_cel_wizard)
            head.addWidget(import_btn)
            lay.addLayout(head)

            self._filter_group = QButtonGroup(self); self._filter_group.setExclusive(True)
            pills = QHBoxLayout(); pills.setSpacing(8)
            for cat in GALLERY_FILTERS:
                # "&&" renders a literal ampersand (Qt eats a single "&")
                b = QPushButton(cat.replace("&", "&&"))
                b.setObjectName("pillBtn"); b.setCheckable(True)
                b.setChecked(cat == "All")
                b.clicked.connect(lambda _=False, c=cat: self._set_filter(c))
                self._filter_group.addButton(b)
                pills.addWidget(b)
            pills.addStretch(1)
            self.pet_search = QLineEdit()
            self.pet_search.setObjectName("searchPill")
            self.pet_search.setPlaceholderText("Search companions")
            self.pet_search.setFixedWidth(230)
            self.pet_search.textChanged.connect(lambda _t: self._refresh_catalog())
            pills.addWidget(self.pet_search)
            lay.addLayout(pills)

            scroll = QScrollArea(); scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            host = QWidget(); host.setObjectName("hubPage")
            host_lay = QVBoxLayout(host); host_lay.setContentsMargins(0, 4, 8, 4); host_lay.setSpacing(14)
            self._hd_pack_cards = []
            self._featured_cards = []
            self.catalog_grid_host = QWidget(); self.catalog_grid_host.setObjectName("hubPage")
            self.catalog_grid = QGridLayout(self.catalog_grid_host)
            self.catalog_grid.setSpacing(16)
            self.catalog_grid.setContentsMargins(0, 0, 0, 0)
            self.catalog_grid.setColumnStretch(3, 1)
            host_lay.addWidget(self.catalog_grid_host)
            host_lay.addStretch(1)
            scroll.setWidget(host)
            lay.addWidget(scroll, 1)

            # hidden legacy grids kept for compatibility (no procedural UI)
            self.pets_grid_host = QWidget(); self.pets_grid_host.hide()
            self.pets_grid = QGridLayout(self.pets_grid_host)
            self.catalog_grid_host_legacy = None
            self._refresh_catalog()
            return page

        def _set_filter(self, cat):
            self._filter = cat
            self._refresh_catalog()

        def _clear_grid(self, grid):
            while grid.count():
                item = grid.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()

        def _portrait(self, breed, cfg=None):
            cfg = cfg or {}
            _sp = cfg.get("sprite_pack")
            _pid = _sp if _sp not in (None, "", "none") else (
                None if _sp == "none" else default_pack_for_breed(breed["id"]))
            key = (breed["id"], _pid or "", cfg.get("style", ""),
                   cfg.get("fur", ""), cfg.get("belly", ""), cfg.get("eye", ""),
                   cfg.get("pattern", ""), cfg.get("eyes", ""), cfg.get("accessory", ""))
            if key in _PORTRAIT_CACHE:
                return _PORTRAIT_CACHE[key]
            pack = self.manager.get_sprite_pack(_pid) \
                if hasattr(self.manager, "get_sprite_pack") and _pid else None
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

        def _active_pack_ids(self):
            return {p.cfg.get("sprite_pack") for p in self._pets()}

        def _pack_card(self, pack):
            f = _GalleryCard(); f.setObjectName("card")
            f.setProperty("breed_id", pack.id)
            f.setFixedWidth(244)
            vl = QVBoxLayout(f); vl.setContentsMargins(14, 14, 14, 14); vl.setSpacing(8)
            _tm = (Qt.TransformationMode.FastTransformation if getattr(pack, "pixel_art", False)
                   else Qt.TransformationMode.SmoothTransformation)
            pm = pack.frame("idle", 0, 1)
            lbl = QLabel(); lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setFixedHeight(124)
            if pm is not None:
                lbl.setPixmap(pm.scaled(190, 124, Qt.AspectRatioMode.KeepAspectRatio, _tm))
            f._portrait_label = lbl; f._pm_idle = lbl.pixmap()
            try:
                _wm = pack.frame("walk", 0.2, 1)
            except Exception:
                _wm = None
            f._pm_hover = (_wm.scaled(190, 124, Qt.AspectRatioMode.KeepAspectRatio, _tm)
                           if _wm is not None else lbl.pixmap())
            vl.addWidget(lbl)
            label_text = pack_display_name(pack)
            name = QLabel(label_text if len(label_text) <= 18 else label_text[:17] + "…")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name.setStyleSheet("font-size: 14px; font-weight: 600; background: transparent;")
            vl.addWidget(name)
            btn = _PackToggleButton(self._dark)
            btn.set_active(pack.id in self._active_pack_ids())
            btn.clicked.connect(lambda _=False, pid=pack.id: self._toggle_pack(pid))
            f._toggle_btn = btn
            vl.addWidget(btn)
            return f

        def _toggle_pack(self, pack_id):
            """Adopt when the pack is free, dismiss when it is on screen."""
            if pack_id in self._active_pack_ids():
                return self._dismiss_pack(pack_id)
            self._adopt_pack(pack_id)
            return None

        def _dismiss_pack(self, pack_id):
            """Remove every desktop pet of this pack, then refresh the card."""
            victims = [p for p in self._pets()
                       if (getattr(p, "cfg", None) or {}).get("sprite_pack") == pack_id]
            for pet in victims:
                if pet is self._active_pet:
                    self._active_pet = None
                try:
                    self.manager.remove_pet(pet)
                except Exception:
                    logger.exception("could not dismiss pet %r", pack_id)
            self.refresh_pets()
            return len(victims)

        def _adopt_pack(self, pack_id):
            self._spawn_with_pack(pack_id)
            self._refresh_catalog()
            self.refresh_pets()

        def _refresh_catalog(self):
            if not hasattr(self, "catalog_grid"):
                return
            self._clear_grid(self.catalog_grid)
            q = (self.pet_search.text() or "") if hasattr(self, "pet_search") else ""
            col = 0
            self._hd_pack_cards = []
            for pack in self._hd_packs():
                if self._filter != "All" and pack_filter_key(pack) != self._filter:
                    continue
                if q and not breed_matches({"name": pack.name, "family": "sprite"}, q):
                    continue
                card = self._pack_card(pack)
                self.catalog_grid.addWidget(card, col // 3, col % 3)
                self._hd_pack_cards.append(card)
                col += 1
            if col == 0:
                empty = QLabel("No companions match — try another search.")
                empty.setObjectName("hint")
                self.catalog_grid.addWidget(empty, 0, 0)

        def _refresh_owned(self):
            # The gallery is HD-only; owned pets appear as the Active pill.
            if hasattr(self, "catalog_grid"):
                self._refresh_catalog()

        def refresh_pets(self):
            if hasattr(self, "pet_combo"):
                cur = self.pet_combo.currentData()
                self.pet_combo.blockSignals(True); self.pet_combo.clear()
                for pet in self._pets():
                    self.pet_combo.addItem(pet.name, pet.name)
                if cur:
                    idx = self.pet_combo.findData(cur)
                    if idx >= 0:
                        self.pet_combo.setCurrentIndex(idx)
                self.pet_combo.blockSignals(False)
            if hasattr(self, "journal_combo"):
                pass
            self._refresh_catalog()
            pets = self._pets()
            self._select_pet(self._active_pet or (pets[0] if pets else None))

        def _release_from_grid(self, pet):
            self.manager.remove_pet(pet)
            self.refresh_pets()

        # -------------------------------------------------------------- Focus
        def _build_focus(self):
            page = QWidget(); page.setObjectName("hubPage")
            outer = QVBoxLayout(page); outer.setContentsMargins(0, 0, 0, 0)
            scroll = QScrollArea(); scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            host = QWidget(); host.setObjectName("hubPage")
            lay = QVBoxLayout(host); lay.setContentsMargins(24, 18, 24, 20); lay.setSpacing(14)

            title = QLabel("Focus", objectName="h1")
            title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            lay.addWidget(title)
            sub = QLabel("A quiet companion timer. Needs decay slowly while you work.",
                        objectName="hint")
            sub.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            lay.addWidget(sub)

            card, cl = self._card(lay)
            self.focus_ring = ProgressRing(190, 3)
            self.focus_ring.set_fraction(0.0, "25:00", animate=False)
            cl.addWidget(self.focus_ring, alignment=Qt.AlignmentFlag.AlignHCenter)
            presets = QHBoxLayout(); presets.setSpacing(8)
            presets.addStretch(1)
            self._preset_group = QButtonGroup(self); self._preset_group.setExclusive(True)
            for label, mins in (("15m", 15), ("25m", 25), ("45m", 45)):
                b = QPushButton(label); b.setObjectName("pillBtn"); b.setCheckable(True)
                b.setChecked(mins == 25)
                b.clicked.connect(lambda _=False, m=mins: self._select_preset(m))
                self._preset_group.addButton(b)
                presets.addWidget(b)
            presets.addStretch(1)
            cl.addLayout(presets)
            start = QPushButton("Start Focus"); start.setObjectName("primaryBtn")
            start.clicked.connect(lambda: self.manager.start_focus(self._preset_minutes))
            cl.addWidget(start, alignment=Qt.AlignmentFlag.AlignHCenter)
            row2 = QHBoxLayout(); row2.setSpacing(8)
            row2.addStretch(1)
            self.focus_pause_btn = QPushButton("Pause"); self.focus_pause_btn.setObjectName("ghostBtn")
            self.focus_pause_btn.clicked.connect(self.manager.toggle_focus_pause)
            stop = QPushButton("Stop"); stop.setObjectName("ghostBtn")
            try:
                set_button_icon(stop, "stop", 14, colors(self._dark)["sub"])
            except Exception:
                pass
            stop.clicked.connect(self.manager.stop_focus)
            row2.addWidget(self.focus_pause_btn); row2.addWidget(stop)
            row2.addStretch(1)
            cl.addLayout(row2)
            self.focus_status = QLabel("No session running — pick a preset to begin.", objectName="hint")
            self.focus_status.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            cl.addWidget(self.focus_status)

            lay.addWidget(self._hairline())

            snd_card, snd_lay = self._card(lay)
            shead = QHBoxLayout()
            shead.addWidget(QLabel("Ambient Sound", objectName="h2"))
            shead.addStretch(1)
            self._snd_master = ToggleSwitch(bool(self.manager.settings.get("soundscape_enabled", False)),
                                            dark=self._dark)
            self._snd_master.toggled.connect(self.manager._toggle_soundscape)
            self._toggle_switches.append(self._snd_master)
            shead.addWidget(self._snd_master)
            snd_lay.addLayout(shead)
            from .soundscape import LAYERS as _LAYERS
            vols = getattr(self.manager, "soundscape", None)
            self._sound_sliders = {}
            for layer in _LAYERS:
                srow = QHBoxLayout(); srow.setSpacing(12)
                icon = QLabel()
                try:
                    icon.setPixmap(icon_pixmap(self._SOUND_ICONS.get(layer, "wave"), 16,
                                               colors(self._dark)["sub"]))
                except Exception:
                    pass
                srow.addWidget(icon)
                lab = QLabel(self._SOUND_LABELS.get(layer, layer.capitalize()))
                lab.setFixedWidth(96)
                srow.addWidget(lab)
                sl = QSlider(Qt.Orientation.Horizontal)
                sl.setRange(0, 100)
                base = vols.volumes.get(layer, 0.5) if vols else 0.5
                sl.setValue(int(base * 100))
                sl.valueChanged.connect(lambda v, L=layer: self.manager.set_soundscape_volume(L, v / 100.0))
                srow.addWidget(sl, 1)
                pct = QLabel(f"{sl.value()}%", objectName="micro")
                pct.setFixedWidth(38)
                sl.valueChanged.connect(lambda v, l=pct: l.setText(f"{v}%"))
                srow.addWidget(pct)
                snd_lay.addLayout(srow)
                self._sound_sliders[layer] = sl

            lay.addWidget(self._hairline())

            todo_card, todo_lay = self._card(lay)
            todo_lay.addWidget(QLabel("To-Do", objectName="h2"))
            todo_lay.addWidget(QLabel("Checking one off makes your buddy celebrate: bond XP and a treat.",
                                      objectName="hint"))
            todo_row = QHBoxLayout()
            self.todo_input = QLineEdit()
            self.todo_input.setPlaceholderText("Add a task…")
            self.todo_input.returnPressed.connect(self._add_todo_from_input)
            add_btn = QPushButton("Add"); add_btn.setObjectName("primaryBtn")
            add_btn.clicked.connect(self._add_todo_from_input)
            todo_row.addWidget(self.todo_input, 1); todo_row.addWidget(add_btn)
            todo_lay.addLayout(todo_row)
            self.todo_list = QListWidget(); self.todo_list.setObjectName("todoList")
            self.todo_list.setFixedHeight(128)
            self.todo_list.itemChanged.connect(self._todo_item_changed)
            self._todo_updating = False
            todo_lay.addWidget(self.todo_list)

            lay.addStretch(1)
            scroll.setWidget(host)
            outer.addWidget(scroll)
            self._refresh_todos()
            return page

        def _select_preset(self, mins):
            self._preset_minutes = int(mins)
            if not self.manager.focus_timer.active:
                self.focus_ring.set_fraction(0.0, f"{mins:02d}:00")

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
                    f"sessions done: {t.sessions_done} · lifetime: {total}")
                self.focus_pause_btn.setText("Resume" if t.paused else "Pause")
                frac = (t.remaining_s / t.total_s) if t.total_s else 0.0
                self.focus_ring.set_fraction(frac, t.label())
            else:
                self.focus_status.setText(
                    f"No session running · sessions done: {t.sessions_done} · lifetime: {total}")
                if self._preset_group.checkedButton() is None:
                    self.focus_ring.set_fraction(0.0, f"{self._preset_minutes:02d}:00")
            if hasattr(self, "todo_list"):
                sig = [(e.get("text"), e.get("done")) for e in (self.manager.settings.get("todos") or [])]
                if getattr(self, "_todo_sig", None) != sig:
                    self._todo_sig = sig
                    self._refresh_todos()

        # -------------------------------------------------------------- Settings
        def _build_settings(self):
            page = QWidget(); page.setObjectName("hubPage")
            outer = QVBoxLayout(page); outer.setContentsMargins(0, 0, 0, 0)
            scroll = QScrollArea(); scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            host = QWidget(); host.setObjectName("hubPage")
            hlay = QVBoxLayout(host); hlay.setContentsMargins(24, 18, 24, 20); hlay.setSpacing(14)
            hlay.addWidget(QLabel("Settings", objectName="h1"))
            self._settings_page = page
            s = self.manager.settings

            appearance, al = self._card(hlay)
            al.addWidget(QLabel("Appearance", objectName="h2"))
            self._dark_toggle = self._row_toggle(
                al, "Dark Mode", "Obsidian surfaces, calm at night",
                bool(s.get("theme_dark", False)), self.manager._toggle_theme)
            self._row_toggle(al, "Seasonal flair", "Snow, petals and leaves on the desktop",
                             bool(s.get("seasonal", True)), self.manager._toggle_seasonal)

            behaviour, bl = self._card(hlay)
            bl.addWidget(QLabel("Behaviour", objectName="h2"))
            self._row_toggle(bl, "Window Perching", "Pets rest on open window edges",
                             bool(s.get("perch", True)), self.manager._toggle_perch)
            self._row_toggle(bl, "Co-Working Mode", "Calms with your typing rhythm — pulse timestamps only",
                             bool(s.get("cowork", False)), self.manager._toggle_cowork)
            self._row_toggle(bl, "Launch at Startup", "Start VPet when you sign in",
                             bool(s.get("startup", False)), self.manager._toggle_startup)
            self._row_toggle(bl, "Focus Pill", "Show the floating timer while focusing",
                             bool(s.get("focus_pill", True)), self.manager._toggle_focus_pill)

            sound, sl = self._card(hlay)
            sl.addWidget(QLabel("Sound", objectName="h2"))
            self._row_toggle(sl, "Sound", "Pet voices and gentle effects",
                             bool(s.get("sound", True)), self.manager._toggle_sound)
            vol_row = QHBoxLayout()
            vol_row.addWidget(QLabel("Volume"))
            self.set_volume_slider = QSlider(Qt.Orientation.Horizontal)
            from .audio import clamp01
            self.set_volume_slider.setRange(0, 100)
            self.set_volume_slider.setValue(int(clamp01(s.get("volume", 0.8)) * 100))
            self.set_volume_slider.valueChanged.connect(self.manager._on_volume_slider)
            vol_row.addWidget(self.set_volume_slider, 1)
            sl.addLayout(vol_row)

            furn, fl = self._card(hlay)
            fl.addWidget(QLabel("Desktop Furniture", objectName="h2"))
            fl.addWidget(QLabel("Place a prop, then drag it anywhere. Pets use them on their own.",
                                objectName="hint"))
            frow = QHBoxLayout(); frow.setSpacing(8)
            from .furniture import KINDS as FURNITURE_KINDS
            labels = {"bed": "Pet Bed", "bowls": "Bowls", "basket": "Toy Basket", "post": "Scratch Post"}
            for kind in FURNITURE_KINDS:
                b = QPushButton(labels.get(kind, kind.title())); b.setObjectName("ghostBtn")
                b.clicked.connect(lambda _=False, k=kind: self.manager.add_furniture(k))
                frow.addWidget(b)
            frow.addStretch(1)
            fl.addLayout(frow)

            comp, cl = self._card(hlay)
            cl.addWidget(QLabel("Companion", objectName="h2"))
            crow = QHBoxLayout(); crow.setSpacing(8)
            jr = QPushButton("Open Journal"); jr.setObjectName("ghostBtn")
            jr.clicked.connect(self._open_journal)
            imp = QPushButton("Import Cel Sheet"); imp.setObjectName("ghostBtn")
            imp.clicked.connect(self._open_cel_wizard)
            crow.addWidget(jr); crow.addWidget(imp); crow.addStretch(1)
            cl.addLayout(crow)

            hlay.addStretch(1)
            legacy = QPushButton("Legacy Procedural Builder")
            legacy.setObjectName("linkBtn")
            legacy.clicked.connect(lambda: self.manager.open_creator(None))
            hlay.addWidget(legacy, alignment=Qt.AlignmentFlag.AlignLeft)
            scroll.setWidget(host)
            outer.addWidget(scroll)
            return page

        def _row_toggle(self, layout, title, subtitle, checked, fn):
            row = QHBoxLayout(); row.setContentsMargins(0, 6, 0, 6); row.setSpacing(12)
            col = QVBoxLayout(); col.setSpacing(1)
            col.addWidget(QLabel(title))
            sub = QLabel(subtitle, objectName="hint"); sub.setWordWrap(True)
            col.addWidget(sub)
            row.addLayout(col, 1)
            sw = ToggleSwitch(checked, dark=self._dark)
            sw.toggled.connect(fn)
            self._toggle_switches.append(sw)
            row.addWidget(sw)
            layout.addLayout(row)
            layout.addWidget(self._hairline())
            return sw

        def _open_journal(self):
            pet = self._active_pet or (self._pets()[0] if self._pets() else None)
            if pet is None:
                return
            if hasattr(self.manager, "open_journal"):
                self.manager.open_journal(pet)

        def _save_ai(self):
            s = self.manager.settings
            s["ai_enabled"] = bool(getattr(self, "ai_toggle", None) and self.ai_toggle.isChecked())
            self.manager.save_all()

        def _is_user_pack(self, pack):
            try:
                from pathlib import Path as _P
                root = _P(self.manager.user_pack_dir()).resolve()
                return root in _P(pack.dir).resolve().parents
            except Exception:
                return False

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
            _breed = getattr(pack, "breed_id", None)
            if _breed not in BREED_BY_ID:
                _breed = "corgi"
            rec = _storage.new_pet_record(_breed, name, "playful",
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
            self._select_pet(pet)
except Exception as _hub_exc:  # pragma: no cover
    import logging as _lg
    _lg.getLogger(__name__).exception("hub unavailable: %s", _hub_exc)
    CompanionHub = None  # type: ignore
