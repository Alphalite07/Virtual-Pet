"""VPet application manager: tray icon, multi-pet spawning, items,
sounds, startup-on-boot and persistence glue."""
from __future__ import annotations
import logging, os, random, sys, uuid
from pathlib import Path

from PyQt6.QtCore import QLockFile, QTimer, Qt
from PyQt6.QtGui import QGuiApplication, QIcon
from PyQt6.QtWidgets import (QApplication, QInputDialog, QMenu, QSlider, QSystemTrayIcon,
                             QWidgetAction)

from . import storage
from .audio import SoundPlayer, clamp01
from .bubbles import ToastNotification
from .data import BREED_BY_ID
from .focus import PRESETS, FocusPill, FocusTimer
from .hub import CompanionHub
from .ledges import ledge_by_hwnd, make_provider
from .pet_window import PetWindow, ItemWindow, _all_screen_bounds
from .creator import PetCreatorDialog
from .progression import build_journal_dialog
from .renderer import render_pixmap
from .sprites import discover_default_packs
from .theme import apply_theme, menu_qss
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
        self._hub = None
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
        record.setdefault("id", str(uuid.uuid4()))
        win = PetWindow(self, record)
        if self.settings.get("paused"):
            win.set_paused(True)
        win.show()
        self.pets.append(win)
        self.save_all()
        return win

    def others_of(self, pet):
        return [p for p in self.pets if p is not pet and not p.isHidden()]

    def remove_pet(self, pet):
        self.pets = [p for p in self.pets if p is not pet]
        for other in self.pets:  # nobody keeps chasing/grooming a removed pet
            if other.target_pet is pet:
                other.target_pet = None
        pet._timer.stop(); pet.close(); pet.deleteLater()
        self.save_all()
        self._refresh_tray()

    def toast(self, title, msg, icon="🐾", duration=4.5):
        if ToastNotification is None:
            logger.info("toast (no Qt): %s — %s", title, msg)
            return None
        dark = bool(self.settings.get("theme_dark", False))
        return ToastNotification.show_toast(title, msg, icon=icon, duration=duration, dark=dark)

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
                if win: win.say(f"Hi! I'm {win.name}! ♥", 2.5)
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
                pet.say("☕ break's over — ready!", 2.0)
            self._focus_qttimer.stop()
            if self.focus_pill is not None:
                self.focus_pill.hide()
            self._sync_focus_ui()

    def _celebrate_focus(self):
        self.audio.play("chime")  # completion chime bypasses the focus hush
        for pet in self.pets:
            pet.hearts(6); pet.sparkles(8)
            pet.bond.add_milestone("Completed a focus session 🍅", "🍅")
            pet._bond_gain("focus")
            pet.say("🎉 Focus complete! ☕ break time", 3.0)
        self.toast("🍅 Focus complete!", "Nice work — take a 5-minute break ☕", icon="🍅", duration=6.0)

    def _sync_focus_ui(self):
        t = self.focus_timer
        if self.focus_pill is not None and t.active:
            mode = "🍅 Focus" if t.is_focus else "☕ Break"
            self.focus_pill.set_display(mode, t.label(), t.paused)
        if self._focus_pause_action is not None:
            self._focus_pause_action.setChecked(bool(t.active and t.paused))
            self._focus_pause_action.setText("▶ Resume focus" if t.paused else "⏸ Pause focus")

    # ------------------------------------------------------------- sound
    def play_sound(self, family_id, mood="happy"):
        if self.focus_timer.is_focus and mood != "eat":
            return False  # hushed while focusing (completion chime bypasses via audio.play)
        return self.audio.play_family(family_id, mood)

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
        pm = render_pixmap(BREED_BY_ID["corgi"], {}, state="idle", w=64, h=52)
        return QIcon(pm)

    def setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self._make_icon(), self.app)
        tray.setToolTip("VPet — your desktop animal companions")
        menu = QMenu()
        menu.setStyleSheet(menu_qss(bool(self.settings.get("theme_dark", False))))
        menu.addAction("➕ Add a pet…", lambda: self.open_creator(None))
        pets_menu = menu.addMenu("🐾 My pets")
        self._pets_menu = pets_menu
        menu.addSeparator()
        act_sound = menu.addAction("🔊 Sounds"); act_sound.setCheckable(True); act_sound.setChecked(bool(self.settings.get("sound", True)))
        act_sound.triggered.connect(self._toggle_sound)
        vol_menu = menu.addMenu("🔈 Volume")
        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(int(clamp01(self.settings.get("volume", 0.8)) * 100))
        self._vol_slider.setMinimumWidth(150)
        self._vol_slider.valueChanged.connect(self._on_volume_slider)
        vol_act = QWidgetAction(vol_menu); vol_act.setDefaultWidget(self._vol_slider)
        vol_menu.addAction(vol_act)
        act_perch = menu.addAction("🪟 Perch on open windows")
        act_perch.setCheckable(True); act_perch.setChecked(bool(self.settings.get("perch", True)))
        act_perch.triggered.connect(self._toggle_perch)
        act_laser = menu.addAction("🔴 Laser pointer")
        act_laser.setCheckable(True); act_laser.setChecked(False)
        act_laser.triggered.connect(self.toggle_laser)
        self._laser_action = act_laser
        focus_menu = menu.addMenu("🍅 Focus companion")
        for label, secs in PRESETS.items():
            focus_menu.addAction(f"Start {label}", lambda _=False, s=secs: self.start_focus(s // 60))
        focus_menu.addAction("Custom minutes…", self._start_custom_focus)
        focus_menu.addSeparator()
        act_fpause = focus_menu.addAction("⏸ Pause focus")
        act_fpause.setCheckable(True); act_fpause.setChecked(False)
        act_fpause.triggered.connect(self._set_focus_paused)
        self._focus_pause_action = act_fpause
        focus_menu.addAction("⏹ Stop session", self.stop_focus)
        act_pill = focus_menu.addAction("📌 Show focus pill")
        act_pill.setCheckable(True); act_pill.setChecked(bool(self.settings.get("focus_pill", True)))
        act_pill.triggered.connect(self._toggle_focus_pill)
        act_fbreak = focus_menu.addAction("☕ 5-min break after focus")
        act_fbreak.setCheckable(True); act_fbreak.setChecked(bool(self.settings.get("focus_break", True)))
        act_fbreak.triggered.connect(self._toggle_focus_break)
        act_pause = menu.addAction("⏸ Pause roaming (all pets sit tight)")
        act_pause.setCheckable(True); act_pause.setChecked(bool(self.settings.get("paused", False)))
        act_pause.triggered.connect(self._toggle_pause)
        act_ct = menu.addAction("👆 Click-through: all pets")
        act_ct.setCheckable(True); act_ct.triggered.connect(lambda on: [p.set_click_through(on) for p in self.pets])
        act_start = menu.addAction("🚀 Launch at startup")
        act_start.setCheckable(True); act_start.setChecked(bool(self.settings.get("startup", False)))
        act_start.triggered.connect(self._toggle_startup)
        act_theme = menu.addAction("🌙 Dark cozy theme")
        act_theme.setCheckable(True); act_theme.setChecked(bool(self.settings.get("theme_dark", False)))
        act_theme.triggered.connect(self._toggle_theme)
        menu.addSeparator()
        menu.addAction("❌ Quit VPet", self.quit_all)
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
            sub.addAction("📣 Call", p.call_pet)
            sub.addAction("💤 Sleep / Wake", p.toggle_sleep)
            act = sub.addAction("👆 Click-through"); act.setCheckable(True); act.setChecked(p.click_through)
            act.triggered.connect(lambda on, pet=p: pet.set_click_through(on))
            sub.addAction("🎨 Customize…", lambda pet=p: self.open_creator(pet))
            sub.addAction("📖 Pet Journal", lambda pet=p: self.open_journal(pet))
            sub.addAction("🗑 Remove", lambda pet=p: self.remove_pet(pet))

    def _toggle_theme(self, on):
        self.settings["theme_dark"] = bool(on)
        apply_theme(self.app, bool(on))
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
            self.toast("Startup setting failed", str(e), icon="⚠️", duration=6.0)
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
        if ToastNotification is not None:
            ToastNotification.dismiss_all()
        self.audio.close()
        self.save_all()
        for p in list(self.pets):
            p.close()
            p.deleteLater()
        if self._tray is not None:
            self._tray.hide()
        QApplication.quit()


def main(argv=None):
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("VPet")
    app.setOrganizationName("VPet")
    # Single instance: a second copy would fight over the same save file.
    lock_path = os.path.join(os.path.dirname(storage.data_path()), "vpet.lock")
    lock = QLockFile(lock_path)
    lock.setStaleLockTime(30000)
    if not lock.tryLock(100):
        if ToastNotification is not None:
            ToastNotification.show_toast("VPet is already running",
                                         "See the tray icon — your pets are on duty 🐾",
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
        # friendly first-run default so the app visibly works immediately
        rec = storage.new_pet_record("corgi", "Mochi", "playful", cfg={})
        win = mgr.spawn_pet(rec)
        if win: win.say("Hi! I'm Mochi! ♥ Right-click me!", 4)
    mgr.setup_tray()
    if mgr._tray is None:
        mgr.toast("Welcome to VPet! 🐾",
                  "Right-click your pet to feed, play and customize it — or open the Companion Hub from the pet menu.",
                  duration=8.0)
    rc = app.exec()
    mgr.save_all()
    return rc


if __name__ == "__main__":
    sys.exit(main())
