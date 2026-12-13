"""VPet application manager: tray icon, multi-pet spawning, items,
sounds, startup-on-boot and persistence glue."""
from __future__ import annotations
import logging, os, queue, random, sys, threading, uuid
from pathlib import Path

from PyQt6.QtCore import QLockFile, QTimer, Qt
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import (QApplication, QInputDialog, QMenu, QSlider, QSystemTrayIcon,
                             QWidgetAction)

from . import storage
from .audio import SoundPlayer, clamp01
from .bubbles import ToastNotification
from .cowork import CoworkService
from .data import BREED_BY_ID
from .focus import PRESETS, FocusPill, FocusTimer
from .furniture import KINDS as FURNITURE_KINDS, FurnitureWindow, sanitize_furniture
from .hub import CompanionHub
from .ledges import ledge_by_hwnd, make_provider
from .palette import CommandPalette
from .pet_window import PetWindow, ItemWindow, _all_screen_bounds
from .creator import PetCreatorDialog
from .progression import build_journal_dialog
from .recorder import capture_widget_frames, encode_gif
from .renderer import render_pixmap
from .soundscape import LAYERS as SOUNDSCAPE_LAYERS, SoundscapePlayer
from .sprites import discover_default_packs, import_media
from .theme import apply_theme, broadcast_theme, menu_qss
from .toys import LaserPointer

logger = logging.getLogger(__name__)

class PetManager:
    def __init__(self, app):
        self.app = app
        self.data = storage.load()
        self.settings = self.data.setdefault("settings", {})
        self.settings.setdefault("sound", True)
        self.settings.setdefault("volume", 0.8)
        self.settings.setdefault("perch", True)
        self.settings.setdefault("global_speed", 1.0)
        self.settings.setdefault("paused", False)
        self.settings.setdefault("ai_enabled", False)
        self.settings.setdefault("ai_endpoint", "http://localhost:11434/v1/chat/completions")
        self.settings.setdefault("ai_model", "llama3.2")
        self.settings.setdefault("cowork", False)
        self.settings.setdefault("seasonal", True)
        self.settings.setdefault("todos", [])
        self.settings.setdefault("soundscape_enabled", False)
        self.settings.setdefault("soundscape_volumes", {})
        self.settings.setdefault("furniture", [])
        self._hub = None
        self._save_cheer_at = {}
        # co-working pulse service (opt-in, privacy-safe by design)
        self.cowork = CoworkService(on_save=self._cowork_save,
                                    on_work_minute=self._cowork_work_minute,
                                    on_stretch=self._cowork_stretch)
        if self.settings.get("cowork"):
            self.cowork.start(app)
        # ambient soundscape layers
        _snd_dir = os.path.join(os.path.dirname(storage.data_path()), "soundscape")
        self.soundscape = SoundscapePlayer(
            _snd_dir, master_enabled=bool(self.settings.get("soundscape_enabled")),
            volumes=self.settings.get("soundscape_volumes") or {})
        # furniture props (persisted in settings)
        self.furniture = []
        for spec in sanitize_furniture(self.settings.get("furniture")):
            self._spawn_furniture(spec)
        # GIF capture job state
        self._gif_job = None
        self._gif_queue = queue.SimpleQueue()
        self._gif_poll = QTimer(app)
        self._gif_poll.timeout.connect(self._drain_gif_queue)
        self._gif_poll.setInterval(200)
        self.pets = []
        self.items = []
        self.rng = random.Random()
        self._tray = None
        self._dirty = False
        # soft synthesized audio (silent-safe headless)
        cache_dir = os.path.join(os.path.dirname(storage.data_path()), "sounds")
        self.audio = SoundPlayer(cache_dir,
                                 volume=clamp01(self.settings.get("volume", 0.8)),
                                 muted=not bool(self.settings.get("sound", True)))
        # window ledges (Win32 provider; no-op elsewhere), polled at ~5 Hz
        self._ledge_provider = make_provider()
        self.ledges = []
        self._ledge_timer = QTimer(app)
        self._ledge_timer.timeout.connect(self._poll_ledges)
        if self._ledge_provider.available:
            self._ledge_timer.start(200)
        # laser pointer (click-through dot; pets chase via manager state)
        self.laser = LaserPointer() if LaserPointer is not None else None
        self._laser_action = None
        if self.laser is not None:
            self.laser.on_exit = lambda: self.toggle_laser(False)
        # NOTE: no QApplication event filter for Esc — an app-level filter
        # + laser show/move crashed natively (0xC0000409) in testing; the
        # laser's global Win32 key poll covers Esc/right-click instead.
        # custom sprite packs (repo asset/packs + per-user packs)
        self.sprite_packs = discover_default_packs()
        # cozy focus companion
        self.focus_timer = FocusTimer()
        self.focus_timer.break_enabled = bool(self.settings.get("focus_break", True))
        self.focus_pill = FocusPill() if FocusPill is not None else None
        self._focus_pause_action = None
        if self.focus_pill is not None:
            self.focus_pill.on_pause_toggle = self.toggle_focus_pause
            self.focus_pill.on_stop = self.stop_focus
        self._focus_qttimer = QTimer(app)
        self._focus_qttimer.timeout.connect(self._focus_tick)
        self._focus_qttimer.setInterval(250)
        # floating quick-command palette (Ctrl+Shift+Space poll)
        self.palette = CommandPalette(self) if CommandPalette is not None else None
        if self.palette is not None:
            self.palette.start_hotkey()
        # One shared autosave timer for the whole menagerie (previously
        # every pet carried its own 15 s timer, all rewriting the file).
        self._save_timer = QTimer(app)
        self._save_timer.timeout.connect(self._save_if_dirty)
        self._save_timer.start(15000)
        gui = QGuiApplication.instance()
        if gui is not None:
            gui.screenAdded.connect(lambda *_: self._on_screens_changed())
            gui.screenRemoved.connect(lambda *_: self._on_screens_changed())

    def mark_dirty(self):
        self._dirty = True

    def _save_if_dirty(self):
        if getattr(self, "_dirty", False):
            self.save_all()

    def _on_screens_changed(self):
        for pet in self.pets:
            pet.normalize_position()
            pet.wander_target = None
            pet._apply_pos()
        for item in self.items:
            item.normalize_position()

    # ------------------------------------------------------------- pets
    def spawn_pet(self, record):
        if not isinstance(record, dict) or record.get("breed_id") not in BREED_BY_ID:
            logger.warning("skipping pet record with unknown breed: %r",
                           record.get("breed_id") if isinstance(record, dict) else record)
            return None
        # HD Cel defaults everywhere: remap retired packs and attach the
        # breed's bundled HD pack unless the user opted out ("none")
        try:
            from .sprites import LEGACY_PACK_MAP, default_pack_for_breed
            _cfg = record.setdefault("cfg", {})
            if _cfg.get("sprite_pack") != "none":
                _sp = _cfg.get("sprite_pack")
                if _sp in LEGACY_PACK_MAP:
                    _cfg["sprite_pack"] = LEGACY_PACK_MAP[_sp]
                elif not _sp:
                    _pid = default_pack_for_breed(record.get("breed_id"))
                    if _pid:
                        _cfg["sprite_pack"] = _pid
        except Exception:
            logger.exception("HD pack auto-attach failed for %r", record.get("breed_id"))
        record.setdefault("id", str(uuid.uuid4()))
        win = PetWindow(self, record)
        if self.settings.get("paused"):
            win.set_paused(True)
        win.show()
        self.pets.append(win)
        self.save_all()
        return win

    def quick_adopt(self, breed_id):
        """1-click adopt from the gallery: sensible default name/personality."""
        from .data import breed_traits as _bt
        breed = BREED_BY_ID.get(breed_id)
        if breed is None:
            return None
        traits = _bt(breed)
        top = max(traits, key=lambda k: traits[k])
        personality = {"energy": "energetic", "play": "playful", "social": "affectionate",
                       "curious": "curious", "friend": "calm", "lazy": "lazy"}.get(top, "playful")
        name = breed["name"].split("(")[0].strip()
        rec = storage.new_pet_record(breed_id, name, personality, cfg={})
        win = self.spawn_pet(rec)
        if win is not None:
            win.say(f"Hi! I'm {win.name}!", 2.5)
            if hasattr(self, "toast"):
                self.toast(f"{win.name} joined the family", f"{breed['name']} · {personality}")
        return win

    def others_of(self, pet):
        return [p for p in self.pets if p is not pet and not p.isHidden()]

    def remove_pet(self, pet):
        """Dismiss one pet: stop its timers, HUD and bubble, then save."""
        if pet is None:
            return
        self.pets = [p for p in self.pets if p is not pet]
        for other in self.pets:  # nobody keeps chasing/grooming a removed pet
            if other.target_pet is pet:
                other.target_pet = None
        try:
            pet._timer.stop()
            pet.close()          # closeEvent hides + closes the HUD and bubble
            pet.deleteLater()
        except RuntimeError:
            logger.debug("pet window already gone", exc_info=True)
        self.save_all()
        self._refresh_tray()
        hub = getattr(self, "_hub", None)
        if hub is not None and hub.isVisible():
            try:
                hub.refresh_pets()
            except Exception:
                logger.exception("hub refresh after pet removal failed")

    def toast(self, title, msg, icon="paw", duration=4.5):
        if ToastNotification is None:
            logger.info("toast (no Qt): %s — %s", title, msg)
            return None
        dark = bool(self.settings.get("theme_dark", False))
        return ToastNotification.show_toast(title, msg, icon=icon, duration=duration, dark=dark)

    def open_palette(self):
        if self.palette is not None:
            self.palette.toggle()
            return self.palette
        return None

    def open_hub(self, pet=None, focus_chat=False):
        if CompanionHub is None:
            logger.warning("Companion Hub unavailable on this platform")
            return None
        if self._hub is None:
            self._hub = CompanionHub(self)
        self._hub.show_for(pet, focus_chat=focus_chat)
        return self._hub

    def open_creator(self, pet=None, initial_breed_id=None):
        dlg = PetCreatorDialog(None, pet.to_record() if pet else None,
                               sprite_packs=self.sprite_packs,
                               initial_breed_id=initial_breed_id)
        if dlg.exec() and dlg.result():
            rec = dlg.result_record()
            if pet is None:
                rec.setdefault("stats", {})
                win = self.spawn_pet(rec)
                if win: win.say(f"Hi! I'm {win.name}!", 2.5)
            else:
                keep = pet.to_record()
                rec["id"] = keep["id"]; rec["stats"] = keep.get("stats", {}); rec["pos"] = keep.get("pos")
                pet.apply_record(rec)
                self.save_all()
        self._refresh_tray()

    # ------------------------------------------------------------- items
    def spawn_item_for(self, pet, kind, name, icon, thrown=False):
        c = pet.center()
        scr = pet.screen() or QApplication.primaryScreen()
        geo = scr.availableGeometry()
        if thrown:
            dx = self.rng.choice([-1, 1]) * self.rng.uniform(180, 380)
            x = max(geo.left() + 10, min(c.x() + dx, geo.right() - 70))
            y = max(geo.top() + 40, c.y() - self.rng.uniform(140, 260))
            vel = (dx * 1.1, -170)
        else:
            x = c.x() + (110 if pet.facing > 0 else -170)
            x = max(geo.left() + 10, min(x, geo.right() - 70))
            y = geo.bottom() - 64
            vel = (0, 0)
        item = ItemWindow(kind, name, icon, (x, y), vel)
        item.on_done = self._item_done
        item.ledges_provider = self.get_ledges
        item.furniture_provider = self.furniture_rects
        item.show()
        self.items.append(item)
        pet.target_item = item
        if kind == "toy":
            pet.brain.set_state("chase_toy")
        else:
            pet.brain.set_state("walk")
        return item

    def _item_done(self, item):
        self.items = [i for i in self.items if i is not item]
        for pet in self.pets:
            if pet.target_item is item:
                pet.target_item = None

    def active_ball(self):
        """Newest live thrown toy on the desktop (drives the confused beat)."""
        for item in reversed(self.items):
            if (getattr(item, "kind", "") == "toy" and not item.consumed
                    and not getattr(item, "fading", False)):
                return item
        return None

    # ------------------------------------------------------------- ledges & laser
    def _poll_ledges(self):
        self.ledges = self._ledge_provider.snapshot(_all_screen_bounds())

    def get_ledges(self):
        return list(self.ledges)

    def ledge_by_hwnd(self, hwnd):
        return ledge_by_hwnd(self.ledges, hwnd)

    def laser_active(self):
        return bool(self.laser is not None and self.laser.active)

    def laser_position(self):
        return self.laser.pos if self.laser_active() else None

    def toggle_laser(self, on):
        if self.laser is None:
            logger.info("laser pointer unavailable on this platform")
            return False
        on = bool(on)
        if on:
            self.laser.start()
        elif self.laser.active:
            self.laser.stop()
            for pet in self.pets:
                pet.on_laser_gone()
        if self._laser_action is not None:
            self._laser_action.setChecked(self.laser.active)
        return self.laser.active

    # ------------------------------------------------------------- sprites & journal
    def get_sprite_pack(self, pack_id):
        return self.sprite_packs.get(pack_id) if pack_id else None

    def user_pack_dir(self):
        return Path(storage.data_path()).parent / "packs"

    def register_pack(self, pack):
        self.sprite_packs[pack.id] = pack
        return pack

    def remove_pack(self, pack_id):
        """Delete an imported (per-user) pack; bundled packs are kept."""
        pack = self.sprite_packs.get(pack_id)
        if pack is None:
            return False
        root = self.user_pack_dir().resolve()
        try:
            target = Path(pack.dir).resolve()
        except Exception:
            return False
        if root not in target.parents:
            return False  # bundled pack — never delete shipped art
        import shutil
        shutil.rmtree(target, ignore_errors=True)
        del self.sprite_packs[pack_id]
        return True

    def import_media(self, paths):
        """Drag-and-drop import (GIF/APNG/WebP/sheets/Shimeji folders)
        into the per-user packs dir; registers packs immediately."""
        dest = Path(storage.data_path()).parent / "packs"
        packs = import_media(paths, dest)
        for pack in packs:
            self.sprite_packs[pack.id] = pack
        if packs:
            self.toast("Sprite pack imported",
                       ", ".join(p.name for p in packs) + " — open Pets to adopt it.",
                       icon="image", duration=5.0)
        else:
            self.toast("Nothing imported", "Those files couldn't be used as sprite packs.", icon="x")
        return packs

    def open_journal(self, pet):
        dlg = build_journal_dialog(pet.journal_snapshot(), None)
        dlg.exec()

    # ------------------------------------------------------------- focus companion
    def focus_active(self):
        return self.focus_timer.is_focus

    def start_focus(self, minutes):
        self.focus_timer.start(minutes, bool(self.settings.get("focus_break", True)))
        self._focus_qttimer.start()
        self._sync_focus_ui()
        if self.focus_pill is not None and self.settings.get("focus_pill", True):
            scr = QApplication.primaryScreen()
            if scr is not None:
                geo = scr.availableGeometry()
                self.focus_pill.move(geo.center().x() - self.focus_pill.width() // 2,
                                     geo.top() + 12)
            self.focus_pill.show()
        logger.info("focus session started: %s min", minutes)

    def _start_custom_focus(self):
        mins, ok = QInputDialog.getInt(None, "Focus companion", "Focus minutes:", 25, 1, 480)
        if ok:
            self.start_focus(mins)

    def toggle_focus_pause(self):
        if not self.focus_timer.active:
            return
        self.focus_timer.toggle_pause()
        self._sync_focus_ui()

    def _set_focus_paused(self, on):
        if on:
            self.focus_timer.pause()
        else:
            self.focus_timer.resume()
        self._sync_focus_ui()

    def _toggle_focus_break(self, on):
        self.settings["focus_break"] = bool(on)
        self.focus_timer.break_enabled = bool(on)
        self.save_all()

    def stop_focus(self):
        self.focus_timer.stop()
        self._focus_qttimer.stop()
        if self.focus_pill is not None:
            self.focus_pill.hide()
        self._sync_focus_ui()

    def _toggle_focus_pill(self, on):
        self.settings["focus_pill"] = bool(on)
        if self.focus_pill is not None:
            if on and self.focus_timer.active:
                self.focus_pill.show()
            elif not on:
                self.focus_pill.hide()
        self.save_all()

    def _focus_tick(self):
        ev = self.focus_timer.tick(0.25)
        self._sync_focus_ui()
        if ev == "focus_complete":
            self._celebrate_focus()
        elif ev == "break_complete":
            self.audio.play("pop")
            for pet in self.pets:
                pet.say("Break's over — ready?", 2.0)
            self._focus_qttimer.stop()
            if self.focus_pill is not None:
                self.focus_pill.hide()
            self._sync_focus_ui()

    def _celebrate_focus(self):
        self.audio.play("chime")  # completion chime bypasses the focus hush
        for pet in self.pets:
            pet.hearts(6); pet.sparkles(8)
            pet.bond.add_milestone("Completed a focus session", "clock")
            pet._bond_gain("focus")
            pet.say("Focus complete. Break time.", 3.0)
        self.toast("Focus complete", "Nice work — take a 5-minute break.", icon="clock", duration=6.0)

    def _sync_focus_ui(self):
        t = self.focus_timer
        if self.focus_pill is not None and t.active:
            mode = "Focus" if t.is_focus else "Break"
            self.focus_pill.set_display(mode, t.label(), t.paused)
        if self._focus_pause_action is not None:
            self._focus_pause_action.setChecked(bool(t.active and t.paused))
            self._focus_pause_action.setText("Resume focus" if t.paused else "Pause focus")

    # ------------------------------------------------------------- sound
    def play_sound(self, family_id, mood="happy"):
        if self.focus_timer.is_focus and mood != "eat":
            return False  # hushed while focusing (completion chime bypasses via audio.play)
        return self.audio.play_family(family_id, mood)

    # ------------------------------------------------------------- co-working
    def cowork_rate(self):
        return self.cowork.rate() if hasattr(self, "cowork") else 0.0

    def _cowork_save(self):
        import time as _time
        for pet in self.pets:
            if pet.brain.state in ("sleep", "perch_sleep"):
                continue
            last = self._save_cheer_at.get(pet.record.get("id"), 0)
            if _time.monotonic() - last < 2.0:
                continue
            self._save_cheer_at[pet.record.get("id")] = _time.monotonic()
            pet.brain.set_state("jump", short=True)
            pet.hearts(2)
            break  # only the active companion cheers

    def _cowork_work_minute(self):
        for pet in self.pets:
            if pet.brain.state not in ("sleep", "perch_sleep"):
                pet._bond_gain("work")
                break

    def _cowork_stretch(self):
        for pet in self.pets:
            if pet.brain.state not in ("sleep", "perch_sleep"):
                pet.call_pet()
                pet.say("Time for a 2-minute stretch?", 3.0)
                break

    def _toggle_cowork(self, on):
        self.settings["cowork"] = bool(on)
        if on:
            self.cowork.start(self.app)
        else:
            self.cowork.stop()
        self.save_all()

    # ------------------------------------------------------------- soundscape & todos
    def set_soundscape_volume(self, layer, v):
        self.soundscape.set_volume(layer, v)
        vols = dict(self.settings.get("soundscape_volumes") or {})
        vols[layer] = clamp01(v)
        self.settings["soundscape_volumes"] = vols
        self.mark_dirty()

    def _toggle_seasonal(self, on):
        self.settings["seasonal"] = bool(on)
        self.save_all()

    def _toggle_soundscape(self, on):
        self.settings["soundscape_enabled"] = bool(on)
        self.soundscape.set_master(bool(on))
        self.save_all()

    def add_todo(self, text):
        text = (text or "").strip()
        if not text:
            return None
        import time as _time
        item = {"text": text, "done": False, "t": _time.time()}
        self.settings.setdefault("todos", []).append(item)
        self.save_all()
        return item

    def toggle_todo(self, index, done=None):
        todos = self.settings.get("todos") or []
        if not (0 <= index < len(todos)):
            return None
        todos[index]["done"] = (not todos[index]["done"]) if done is None else bool(done)
        if todos[index]["done"]:
            for pet in self.pets:
                if pet.brain.state not in ("sleep", "perch_sleep"):
                    pet.brain.set_state("jump", short=True)
                    pet.particles.confetti(10)
                    pet._bond_gain("todo")
                    pet.say(f" Done: {todos[index]['text']}", 2.2)
                    self.spawn_item_for(pet, "food", "Treat biscuit", "cookie")
                    break
        self.save_all()
        return todos[index]

    # ------------------------------------------------------------- furniture
    def _spawn_furniture(self, spec):
        if FurnitureWindow is None:
            return None
        win = FurnitureWindow(self, spec)
        win.show()
        self.furniture.append(win)
        return win

    def add_furniture(self, kind, x=None, y=None):
        if FurnitureWindow is None or kind not in FURNITURE_KINDS:
            return None
        scr = QApplication.primaryScreen()
        geo = scr.availableGeometry() if scr else None
        spec = {"kind": kind,
                "x": x if x is not None else (geo.center().x() - 80 if geo else 200),
                "y": y if y is not None else (geo.bottom() - 180 if geo else 300),
                "color": FURNITURE_KINDS[kind][1], "locked": False, "click_through": False}
        win = self._spawn_furniture(spec)
        self.save_furniture()
        return win

    def save_furniture(self):
        self.settings["furniture"] = [f.to_spec() for f in self.furniture]
        self.save_all()

    def remove_furniture(self, win):
        self.furniture = [f for f in self.furniture if f is not win]
        win.close(); win.deleteLater()
        self.save_furniture()

    def furniture_rects(self):
        return [f.rect_tuple() for f in self.furniture]

    def nearest_furniture(self, kind, center, maxd=900):
        best, bd = None, 1e18
        for f in self.furniture:
            if f.kind != kind:
                continue
            d = (f.center() - center).manhattanLength()
            if d < bd and d <= maxd:
                best, bd = f, d
        return best

    # ------------------------------------------------------------- GIF capture
    def start_gif_capture(self, pet):
        if self._gif_job is not None:
            self.toast("Already capturing", "One GIF at a time.", icon="video")
            return None
        self._gif_job = {"pet": pet, "frames": [], "left": 30}
        self._gif_poll.setInterval(100)
        self._gif_poll.start()
        pet.say("Recording 3 seconds…", 1.2)
        return True

    def _gif_collect_step(self):
        job = self._gif_job
        if job is None:
            return
        pet = job["pet"]
        frames = capture_widget_frames(pet, count=1, interval_s=0)
        if frames:
            job["frames"].append(frames[0])
        job["left"] -= 1
        if job["left"] <= 0:
            self._gif_poll.stop()
            frames_copy = list(job["frames"])
            name = pet.name
            self._gif_job = None
            def _encode():
                try:
                    import time as _time
                    out_dir = os.path.join(os.path.expanduser("~/Pictures"), "VPet")
                    os.makedirs(out_dir, exist_ok=True)
                    path = os.path.join(out_dir, f"{name}_{int(_time.time())}.gif")
                    with open(path, "wb") as fh:
                        fh.write(encode_gif(frames_copy, delay_cs=10))
                    self._gif_queue.put((True, path))
                except Exception as e:
                    self._gif_queue.put((False, str(e)))
            threading.Thread(target=_encode, daemon=True).start()

    def _drain_gif_queue(self):
        if self._gif_job is not None:
            self._gif_collect_step()
            return
        try:
            while True:
                ok, payload = self._gif_queue.get_nowait()
                if ok:
                    self.toast("GIF saved", os.path.basename(payload), icon="video", duration=6.0)
                else:
                    self.toast("GIF capture failed", str(payload), icon="x")
        except queue.Empty:
            pass
        if self._gif_job is None and self._gif_queue.empty():
            self._gif_poll.stop()
            self._gif_poll.setInterval(200)

    # ------------------------------------------------------------- save
    def save_all(self):
        try:
            self.data["pets"] = [p.to_record() for p in self.pets]
            self.data["settings"] = self.settings
            storage.save(self.data)
            self._dirty = False
        except Exception:
            logger.exception("failed to save pets/settings")

    # ------------------------------------------------------------- tray
    def _make_icon(self):
        from .brand import brand_icon
        return brand_icon()

    def setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self._make_icon(), self.app)
        tray.setToolTip("VPet — your desktop animal companions")
        menu = QMenu()
        menu.setStyleSheet(menu_qss(bool(self.settings.get("theme_dark", False))))
        menu.addAction("Add a pet…", lambda: self.open_creator(None))
        menu.addAction("Quick commands  (Ctrl+Shift+Space)", lambda: self.open_palette())
        pets_menu = menu.addMenu("My pets")
        self._pets_menu = pets_menu
        menu.addSeparator()
        act_sound = menu.addAction("Sounds"); act_sound.setCheckable(True); act_sound.setChecked(bool(self.settings.get("sound", True)))
        act_sound.triggered.connect(self._toggle_sound)
        vol_menu = menu.addMenu("Volume")
        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(int(clamp01(self.settings.get("volume", 0.8)) * 100))
        self._vol_slider.setMinimumWidth(150)
        self._vol_slider.valueChanged.connect(self._on_volume_slider)
        vol_act = QWidgetAction(vol_menu); vol_act.setDefaultWidget(self._vol_slider)
        vol_menu.addAction(vol_act)
        act_perch = menu.addAction("Perch on open windows")
        act_perch.setCheckable(True); act_perch.setChecked(bool(self.settings.get("perch", True)))
        act_perch.triggered.connect(self._toggle_perch)
        act_laser = menu.addAction("Laser pointer")
        act_laser.setCheckable(True); act_laser.setChecked(False)
        act_laser.triggered.connect(self.toggle_laser)
        self._laser_action = act_laser
        act_cowork = menu.addAction("Co-Working buddy (typing rhythm)")
        act_cowork.setCheckable(True); act_cowork.setChecked(bool(self.settings.get("cowork", False)))
        act_cowork.triggered.connect(self._toggle_cowork)
        furn_menu = menu.addMenu("Place furniture")
        for kind, (label, _c) in FURNITURE_KINDS.items():
            furn_menu.addAction(label, lambda _=False, k=kind: self.add_furniture(k))
        focus_menu = menu.addMenu("Focus companion")
        for label, secs in PRESETS.items():
            focus_menu.addAction(f"Start {label}", lambda _=False, s=secs: self.start_focus(s // 60))
        focus_menu.addAction("Custom minutes…", self._start_custom_focus)
        focus_menu.addSeparator()
        act_fpause = focus_menu.addAction("Pause focus")
        act_fpause.setCheckable(True); act_fpause.setChecked(False)
        act_fpause.triggered.connect(self._set_focus_paused)
        self._focus_pause_action = act_fpause
        focus_menu.addAction("Stop session", self.stop_focus)
        act_pill = focus_menu.addAction("Show focus pill")
        act_pill.setCheckable(True); act_pill.setChecked(bool(self.settings.get("focus_pill", True)))
        act_pill.triggered.connect(self._toggle_focus_pill)
        act_fbreak = focus_menu.addAction("5-min break after focus")
        act_fbreak.setCheckable(True); act_fbreak.setChecked(bool(self.settings.get("focus_break", True)))
        act_fbreak.triggered.connect(self._toggle_focus_break)
        act_pause = menu.addAction("Pause roaming (all pets sit tight)")
        act_pause.setCheckable(True); act_pause.setChecked(bool(self.settings.get("paused", False)))
        act_pause.triggered.connect(self._toggle_pause)
        act_ct = menu.addAction("Click-through: all pets")
        act_ct.setCheckable(True); act_ct.triggered.connect(lambda on: [p.set_click_through(on) for p in self.pets])
        act_start = menu.addAction("Launch at startup")
        act_start.setCheckable(True); act_start.setChecked(bool(self.settings.get("startup", False)))
        act_start.triggered.connect(self._toggle_startup)
        act_theme = menu.addAction("Dark cozy theme")
        act_theme.setCheckable(True); act_theme.setChecked(bool(self.settings.get("theme_dark", False)))
        act_theme.triggered.connect(self._toggle_theme)
        menu.addSeparator()
        menu.addAction("Quit VPet", self.quit_all)
        try:
            from .icons import icon_pixmap
            _tray_icons = {
                "Add a pet": "plus", "Quick commands": "sparkles", "My pets": "paw",
                "Sounds": "volume", "Volume": "volume", "Perch on open windows": "window",
                "Laser pointer": "laser", "Co-Working buddy": "keyboard",
                "Place furniture": "bed", "Focus companion": "clock",
                "Pause roaming": "pause", "Click-through": "mouse",
                "Launch at startup": "power", "Dark cozy theme": "moon",
                "Quit VPet": "x", "Pause focus": "pause", "Stop session": "stop",
                "Show focus pill": "clock", "5-min break after focus": "clock",
                "Custom minutes": "plus",
            }
            _c = "#F4F3EF" if self.settings.get("theme_dark") else "#161615"
            for act in menu.actions():
                label = act.text()
                for prefix, name in _tray_icons.items():
                    if label.startswith(prefix):
                        act.setIcon(QIcon(icon_pixmap(name, 15, _c)))
                        break
            for act in vol_menu.actions():
                if act.text():
                    act.setIcon(QIcon(icon_pixmap("volume", 15, _c)))
            for act in furn_menu.actions():
                act.setIcon(QIcon(icon_pixmap("bed", 15, _c)))
            for act in focus_menu.actions():
                if act.text() and act.icon().isNull():
                    act.setIcon(QIcon(icon_pixmap("clock", 15, _c)))
        except Exception:
            logger.debug("tray icons unavailable", exc_info=True)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda r: self.open_hub() if r in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        tray.show()
        self._tray = tray
        self._refresh_tray()

    def _refresh_tray(self):
        if not hasattr(self, "_pets_menu"): return
        self._pets_menu.clear()
        if not self.pets:
            a = self._pets_menu.addAction("(no pets — right-click a pet or Add a pet)"); a.setEnabled(False); return
        for p in self.pets:
            sub = self._pets_menu.addMenu(f"{p.name} the {p.breed['name']}")
            try:
                from .icons import icon_pixmap as _ip
                _c = "#F4F3EF" if self.settings.get("theme_dark") else "#161615"
                sub.menuAction().setIcon(QIcon(_ip("paw", 15, _c)))
                _pet_icons = {"Call": "chat", "Sleep": "moon", "Click-through": "mouse",
                              "Customize": "palette", "Pet Journal": "book",
                              "Capture": "video", "Dismiss": "trash"}
                for _act in sub.actions():
                    for _p, _n in _pet_icons.items():
                        if _act.text().startswith(_p):
                            _act.setIcon(QIcon(_ip(_n, 15, _c)))
                            break
            except Exception:
                pass
            sub.addAction("Call", p.call_pet)
            sub.addAction("Sleep / Wake", p.toggle_sleep)
            act = sub.addAction("Click-through"); act.setCheckable(True); act.setChecked(p.click_through)
            act.triggered.connect(lambda on, pet=p: pet.set_click_through(on))
            sub.addAction("Customize…", lambda pet=p: self.open_creator(pet))
            sub.addAction("Pet Journal", lambda pet=p: self.open_journal(pet))
            sub.addAction("Capture 3s GIF", lambda pet=p: self.start_gif_capture(pet))
            sub.addAction("Dismiss pet", lambda pet=p: self.remove_pet(pet))

    def _toggle_theme(self, on):
        self.settings["theme_dark"] = bool(on)
        apply_theme(self.app, bool(on))
        broadcast_theme(self.app, bool(on))
        if self._tray is not None and self._tray.contextMenu() is not None:
            self._tray.contextMenu().setStyleSheet(menu_qss(bool(on)))
        self.save_all()

    def _toggle_sound(self, on):
        self.settings["sound"] = bool(on)
        self.audio.set_muted(not bool(on))
        self.save_all()

    def _on_volume_slider(self, value):
        frac = clamp01(value / 100.0)
        self.settings["volume"] = frac
        self.audio.set_volume(frac)
        self.mark_dirty()

    def _toggle_perch(self, on):
        self.settings["perch"] = bool(on)
        if not on:
            for pet in self.pets:
                if pet._perch_hwnd is not None:
                    pet.drop_perch(surprise=False)
        self.save_all()

    def _toggle_pause(self, on):
        self.settings["paused"] = bool(on)
        for p in self.pets:
            p.set_paused(bool(on))
        self.save_all()

    # ------------------------------------------------------------- startup
    @staticmethod
    def _entrypoint():
        # Absolute path to this repo's main.py — never CWD-relative, so the
        # startup entry works no matter where the app was launched from.
        # (Frozen builds use sys._MEIPASS instead; see _startup_command.)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return str(Path(meipass) / "main.py")
        return str(Path(__file__).resolve().parent.parent / "main.py")

    @staticmethod
    def _startup_command():
        """Command line for launch-at-startup.
        Frozen .exe: the executable itself, nothing else.
        From source: pythonw.exe (no console window) when available,
        else sys.executable, plus the absolute main.py path."""
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}"'
        exe = sys.executable
        if sys.platform.startswith("win"):
            pythonw = Path(exe).with_name("pythonw.exe")
            if pythonw.exists():
                exe = str(pythonw)
        return f'"{exe}" "{PetManager._entrypoint()}"'

    def _toggle_startup(self, on):
        on = bool(on)
        try:
            if sys.platform.startswith("win"):
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                    r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                                    winreg.KEY_SET_VALUE) as key:
                    if on:
                        winreg.SetValueEx(key, "VPet", 0, winreg.REG_SZ,
                                          self._startup_command())
                    else:
                        try:
                            winreg.DeleteValue(key, "VPet")
                        except FileNotFoundError:
                            pass  # already gone — that's the desired end state
            elif sys.platform.startswith("linux"):
                path = os.path.expanduser("~/.config/autostart/vpet.desktop")
                if on:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(f"[Desktop Entry]\nType=Application\nName=VPet\nExec={self._startup_command()}\nX-GNOME-Autostart-enabled=true\n")
                elif os.path.exists(path):
                    os.remove(path)
            else:
                logger.info("launch-at-startup not implemented on %s", sys.platform)
                return
        except OSError as e:
            logger.exception("could not change launch-at-startup setting")
            self.toast("Startup setting failed", str(e), icon="x", duration=6.0)
            sender = self.app.sender()
            if sender is not None and hasattr(sender, "setChecked"):
                sender.setChecked(not on)
            return
        self.settings["startup"] = on  # record only after the OS accepted it
        self.save_all()

    def quit_all(self):
        for timer_name in ("_save_timer", "_ledge_timer"):
            timer = getattr(self, timer_name, None)
            if timer is not None:
                timer.stop()
        if self.laser is not None:
            self.laser.stop()
        self._focus_qttimer.stop()
        if self.focus_pill is not None:
            self.focus_pill.hide(); self.focus_pill.deleteLater()
        if self._hub is not None:
            self._hub.close(); self._hub.deleteLater(); self._hub = None
        if self.palette is not None:
            self.palette.stop_hotkey(); self.palette.close(); self.palette.deleteLater()
        if ToastNotification is not None:
            ToastNotification.dismiss_all()
        if hasattr(self, "cowork"):
            self.cowork.stop()
        if hasattr(self, "soundscape"):
            self.soundscape.close()
        for f in list(getattr(self, "furniture", [])):
            f.close(); f.deleteLater()
        self._gif_poll.stop()
        self.audio.close()
        self.save_all()
        for p in list(self.pets):
            p.close()
            p.deleteLater()
        if self._tray is not None:
            self._tray.hide()
        QApplication.quit()


def main(argv=None):
    try:
        from .crashlog import install as _install_crashlog
        _install_crashlog()
    except Exception:
        pass
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("VPet")
    app.setOrganizationName("VPet")
    try:
        from .crashlog import refresh_path as _refresh_crashlog
        _refresh_crashlog()
    except Exception:
        pass
    try:
        from .brand import brand_icon
        app.setWindowIcon(brand_icon())
    except Exception:
        logger.debug("brand icon unavailable", exc_info=True)
    # Single instance: a second copy would fight over the same save file.
    lock_path = os.path.join(os.path.dirname(storage.data_path()), "vpet.lock")
    lock = QLockFile(lock_path)
    lock.setStaleLockTime(30000)
    if not lock.tryLock(100):
        if ToastNotification is not None:
            ToastNotification.show_toast("VPet is already running",
                                         "See the tray icon — your pets are on duty ",
                                         duration=3.0)
            QTimer.singleShot(1600, app.quit)
            return app.exec()
        return 0
    app._single_instance_lock = lock  # keep alive for the process lifetime
    mgr = PetManager(app)
    apply_theme(app, bool(mgr.settings.get("theme_dark", False)))
    app._manager = mgr  # keep alive
    records = mgr.data.get("pets", [])
    if records:
        for rec in records:
            mgr.spawn_pet(rec)
    else:
        # friendly first-run default: a real bundled sprite pack is the
        # hero experience (procedural art is the fallback only)
        _first_cfg = {}
        if getattr(mgr, "sprite_packs", {}).get("corgi") is not None:
            _first_cfg["sprite_pack"] = "corgi"
        elif getattr(mgr, "sprite_packs", {}).get("chibi_corgi") is not None:
            _first_cfg["sprite_pack"] = "chibi_corgi"
        rec = storage.new_pet_record("corgi", "Mochi", "playful", cfg=_first_cfg)
        win = mgr.spawn_pet(rec)
        if win: win.say("Hi! I'm Mochi!", 4)
    mgr.setup_tray()
    if mgr._tray is None:
        mgr.toast("Welcome to VPet! ",
                  "Right-click your pet to feed, play and customize it — or open the Companion Hub from the pet menu.",
                  duration=8.0)
    rc = app.exec()
    mgr.save_all()
    return rc


if __name__ == "__main__":
    sys.exit(main())
