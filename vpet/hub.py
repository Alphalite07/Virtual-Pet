"""Companion Hub: unified control center (Companion chat, My Pets &
Adopt, Focus Studio, Journal & Wardrobe, Packs & Settings).

Chat commands are parsed offline by parse_command(); an optional
OpenAI-compatible endpoint (Settings) can answer free-form chat instead.
"""
from __future__ import annotations
import json, logging, queue, re, threading, urllib.request

logger = logging.getLogger(__name__)

from .data import BREEDS, BREED_BY_ID, FAMILIES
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
    if "perch" in low or "on my window" in low or "window top" in low:
        cmd["kind"] = "perch"; return cmd
    if re.search(r"\bsummon\b|\badopt\b|\badd a\b|\bget a\b", low):
        for b in BREEDS:
            if b["name"].lower() in low or FAMILIES[b["family"]]["label"].lower() in low:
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


# ================================================================ Hub window
try:
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QPixmap
    from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog,
                                 QFrame, QGridLayout, QHBoxLayout, QInputDialog,
                                 QLabel, QLineEdit, QListWidget, QListWidgetItem,
                                 QProgressBar, QPushButton, QScrollArea, QSlider,
                                 QSpinBox, QStackedWidget, QVBoxLayout, QWidget)
    from .creator import PreviewWidget
    from .renderer import render_pixmap

    class CompanionHub(QDialog):
        def __init__(self, manager, parent=None):
            super().__init__(parent)
            self.manager = manager
            self.setWindowTitle("VPet — Companion Hub")
            self.setMinimumSize(1020, 680)
            self.resize(1080, 720)
            self._llm_queue = queue.SimpleQueue()
            self._active_pet = None

            root = QHBoxLayout(self); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
            side = QWidget(); side.setObjectName("hubSidebar"); side.setFixedWidth(216)
            sl = QVBoxLayout(side); sl.setContentsMargins(14, 16, 14, 14); sl.setSpacing(6)
            title = QLabel("🐾 VPet"); title.setObjectName("h1"); sl.addWidget(title)
            sl.addWidget(QLabel("Companion Hub", objectName="hint"))
            sl.addSpacing(10)
            self.nav_group = QButtonGroup(self); self.nav_group.setExclusive(True)
            self.stack = QStackedWidget()
            for i, (label, builder) in enumerate([
                    ("💬 Companion", self._build_companion),
                    ("🐾 My Pets & Adopt", self._build_pets),
                    ("🍅 Focus Studio", self._build_focus),
                    ("📖 Journal & Wardrobe", self._build_journal),
                    ("🎨 Packs & Settings", self._build_settings)]):
                b = QPushButton(label); b.setObjectName("navBtn"); b.setCheckable(True)
                b.clicked.connect(lambda _=False, idx=i: self.stack.setCurrentIndex(idx))
                self.nav_group.addButton(b, i)
                sl.addWidget(b)
                page = builder()
                self.stack.addWidget(page)
            sl.addStretch(1)
            self._nav_buttons = [self.nav_group.button(i) for i in range(5)]
            if self._nav_buttons:
                self._nav_buttons[0].setChecked(True)
            root.addWidget(side)
            root.addWidget(self.stack, 1)
            self._refresh_timer = QTimer(self)
            self._refresh_timer.timeout.connect(self._refresh_dynamic)
            self._refresh_timer.setInterval(800)
            self._llm_timer = QTimer(self)
            self._llm_timer.timeout.connect(self._drain_llm)
            self._llm_timer.setInterval(200)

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
                self.stack.setCurrentIndex(0)
                if self._nav_buttons:
                    self._nav_buttons[0].setChecked(True)
                self.chat_input.setFocus()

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
            self.preview = PreviewWidget()
            self.preview._packs = getattr(self.manager, "sprite_packs", {})
            row.addWidget(self.preview)
            info = QVBoxLayout()
            self.pet_combo = QComboBox()
            self.pet_combo.currentIndexChanged.connect(lambda _i: self._select_pet(self._combo_pet()))
            info.addWidget(QLabel("Active companion", objectName="hint"))
            info.addWidget(self.pet_combo)
            self.hero_name = QLabel("", objectName="h1")
            self.hero_meta = QLabel("", objectName="hint")
            info.addWidget(self.hero_name); info.addWidget(self.hero_meta)
            self.hero_bar = QProgressBar(); self.hero_bar.setRange(0, 100)
            info.addWidget(self.hero_bar)
            qa = QHBoxLayout(); qa.setSpacing(8)
            for label, fn in [("♥ Pet", lambda: self._quick("pet")), ("🍽 Feed", lambda: self._quick("feed")),
                              ("🎾 Play", lambda: self._quick("play")), ("🔴 Laser", lambda: self._quick("laser")),
                              ("💤 Sleep", lambda: self._quick("sleep"))]:
                b = QPushButton(label); b.setObjectName("pillBtn"); b.setCheckable(label.startswith("🔴"))
                b.clicked.connect(fn); qa.addWidget(b)
                if label.startswith("🔴"):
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

        # -------------------------------------------------------------- My Pets
        def _build_pets(self):
            page = QWidget(); lay = QVBoxLayout(page); lay.setContentsMargins(18, 18, 18, 18); lay.setSpacing(10)
            lay.addWidget(QLabel("My Pets & Adopt", objectName="h1"))
            row = QHBoxLayout()
            self.pet_search = QLineEdit(); self.pet_search.setPlaceholderText("Search pets…")
            self.pet_search.textChanged.connect(lambda _t: self.refresh_pets())
            row.addWidget(self.pet_search, 1)
            self._filter_group = QButtonGroup(self); self._filter_group.setExclusive(True)
            self._filter = "All"
            for i, cat in enumerate(["All"] + ["Dogs", "Cats", "Farm Animals", "Wild Animals", "Small Pets", "Birds"]):
                b = QPushButton(cat); b.setObjectName("pillBtn"); b.setCheckable(True)
                b.clicked.connect(lambda _=False, c=cat: setattr(self, "_filter", c) or self.refresh_pets())
                self._filter_group.addButton(b, i); row.addWidget(b)
            adopt = QPushButton("➕ Adopt a pet"); adopt.setObjectName("primaryBtn")
            adopt.clicked.connect(lambda: self.manager.open_creator(None))
            row.addWidget(adopt)
            lay.addLayout(row)
            scroll = QScrollArea(); scroll.setWidgetResizable(True)
            self.pets_grid_host = QWidget()
            self.pets_grid = QGridLayout(self.pets_grid_host)
            self.pets_grid.setSpacing(12)
            scroll.setWidget(self.pets_grid_host)
            lay.addWidget(scroll, 1)
            return page

        def refresh_pets(self):
            # combo (companion view)
            if hasattr(self, "pet_combo"):
                cur = self.pet_combo.currentData()
                self.pet_combo.blockSignals(True); self.pet_combo.clear()
                for pet in self._pets():
                    self.pet_combo.addItem(pet.name, pet.name)
                if cur:
                    idx = self.pet_combo.findData(cur)
                    if idx >= 0: self.pet_combo.setCurrentIndex(idx)
                self.pet_combo.blockSignals(False)
            if not hasattr(self, "pets_grid"):
                return
            while self.pets_grid.count():
                item = self.pets_grid.takeAt(0)
                w = item.widget()
                if w is not None:
                    w.deleteLater()
            q = (self.pet_search.text() or "").lower() if hasattr(self, "pet_search") else ""
            col = 0
            for pet in self._pets():
                cat = FAMILIES[pet.breed["family"]]["category"]
                if self._filter != "All" and cat != self._filter:
                    continue
                if q and q not in pet.name.lower() and q not in pet.breed["name"].lower():
                    continue
                f = QFrame(); f.setObjectName("card")
                vl = QVBoxLayout(f); vl.setContentsMargins(12, 12, 12, 12)
                pm = render_pixmap(pet.breed, pet.cfg, state="idle", t=0.8, w=200, h=157) \
                    if not pet.cfg.get("sprite_pack") else \
                    (self.manager.get_sprite_pack(pet.cfg.get("sprite_pack")).frame("idle", 0, 1)
                     if self.manager.get_sprite_pack(pet.cfg.get("sprite_pack")) else render_pixmap(pet.breed, pet.cfg, state="idle", t=0.8, w=200, h=157))
                lbl = QLabel(); lbl.setPixmap(pm); lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                vl.addWidget(lbl)
                vl.addWidget(QLabel(f"<b>{pet.name}</b> · {pet.breed['name']}"))
                vl.addWidget(QLabel(f"Bond Lv {pet.bond.level} · {pet.brain.personality}", objectName="hint"))
                brow = QHBoxLayout()
                for label, fn in [("Edit", lambda p=pet: self.manager.open_creator(p)),
                                  ("Call", lambda p=pet: p.call_pet()),
                                  ("Journal", lambda p=pet: self.manager.open_journal(p) if hasattr(self.manager, "open_journal") else p.open_journal()),
                                  ("Release", lambda p=pet: self._release_from_grid(p))]:
                    b = QPushButton(label); b.setObjectName("pillBtn")
                    b.clicked.connect(fn); brow.addWidget(b)
                vl.addLayout(brow)
                self.pets_grid.addWidget(f, col // 3, col % 3)
                col += 1
            if col == 0:
                self.pets_grid.addWidget(QLabel("No pets match — try Adopt 🐾"), 0, 0)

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
            self.focus_pause_btn = QPushButton("⏸ Pause"); self.focus_pause_btn.setObjectName("pillBtn")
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
            self.focus_status = QLabel("No session running — pick a preset to begin.", objectName="hint")
            cl.addWidget(self.focus_status)
            cl.addStretch(1)
            return page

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
                self.focus_pause_btn.setText("▶ Resume" if t.paused else "⏸ Pause")
            else:
                self.focus_status.setText(
                    f"No session running · sessions done: {t.sessions_done} · lifetime: {total} 🍅")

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
            lay.addWidget(QLabel("🎨 Sprite packs", objectName="h2"))
            packs_row = QHBoxLayout()
            packs = getattr(self.manager, "sprite_packs", {}) or {}
            if packs:
                for pack in packs.values():
                    f = QFrame(); f.setObjectName("card")
                    vl = QVBoxLayout(f)
                    pm = pack.frame("idle", 0, 1)
                    lbl = QLabel()
                    if pm is not None:
                        lbl.setPixmap(pm.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
                    vl.addWidget(lbl)
                    vl.addWidget(QLabel(f"<b>{pack.name}</b>"))
                    vl.addWidget(QLabel(pack.id, objectName="hint"))
                    use = QPushButton("Use on active pet"); use.setObjectName("pillBtn")
                    use.clicked.connect(lambda _=False, pid=pack.id: self._apply_pack(pid))
                    vl.addWidget(use)
                    packs_row.addWidget(f)
            else:
                packs_row.addWidget(QLabel("No sprite packs found — drop one into asset/packs/"))
            packs_row.addStretch(1)
            lay.addLayout(packs_row)

            card, cl = self._card(lay)
            cl.addWidget(QLabel("⚙ Settings", objectName="h2"))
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
            ]
            for label, key, fn in toggles:
                cb = QCheckBox(label); cb.setChecked(bool(s.get(key, key in ("perch", "focus_pill"))))
                cb.toggled.connect(fn)
                cl.addWidget(cb)
            cl.addWidget(QLabel("🤖 Optional AI chat (offline by default)", objectName="h2"))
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
            return page

        def _save_ai(self):
            s = self.manager.settings
            s["ai_enabled"] = bool(self.ai_enable_check.isChecked())
            s["ai_endpoint"] = self.ai_endpoint_edit.text().strip()
            s["ai_model"] = self.ai_model_edit.text().strip()
            self.manager.save_all()

        def _apply_pack(self, pack_id):
            pet = self._active_pet or self._combo_pet()
            if pet is None:
                return
            pet.cfg["sprite_pack"] = pack_id
            pet.update()
            self._append_chat("🐾 VPet", f"{pet.name} is now rocking the {pack_id} sprite pack! 🎨") \
                if hasattr(self, "chat_list") else None
except Exception as _hub_exc:  # pragma: no cover
    import logging as _lg
    _lg.getLogger(__name__).exception("hub unavailable: %s", _hub_exc)
    CompanionHub = None  # type: ignore
