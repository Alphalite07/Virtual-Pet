"""VPet application manager: tray icon, multi-pet spawning, items,
sounds, startup-on-boot and persistence glue."""
from __future__ import annotations
import os, random, sys, threading, time

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QPainter, QPixmap, QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QMessageBox

from . import storage
from .data import BREED_BY_ID, FAMILIES
from .pet_window import PetWindow, ItemWindow
from .creator import PetCreatorDialog
from .renderer import render_pixmap

try:
    import winsound
except Exception:  # Linux/macOS: sounds become no-ops (bubbles still show)
    winsound = None

_SOUNDS = {  # (freq, ms) motifs per family group — tiny synthesised chirps
    "dog": [(180, 90), (140, 120)], "cat": [(620, 140), (520, 180)],
    "cow": [(150, 300)], "goat": [(420, 110), (480, 110), (420, 160)],
    "sheep": [(440, 140)], "horse": [(330, 120), (300, 160)],
    "pig": [(240, 90), (200, 120)], "chicken": [(880, 70), (980, 70), (880, 110)],
    "duck": [(300, 140)], "rabbit": [(990, 60), (1100, 80)],
    "fox": [(740, 90), (880, 120)], "wolf": [(392, 400), (330, 500)],
    "deer": [(660, 160)], "panda": [(220, 200)], "redpanda": [(800, 90)],
    "bear": [(120, 320)], "raccoon": [(700, 80), (760, 90)],
    "otter": [(900, 70), (1000, 90)], "penguin": [(520, 150)], "elephant": [(180, 350)],
    "capybara": [(300, 220)], "monkey": [(900, 60), (950, 60), (900, 80)],
    "hamster": [(1200, 50), (1300, 60)], "guineapig": [(850, 160)], "ferret": [(700, 60), (750, 70)],
    "hedgehog": [(600, 80)], "chinchilla": [(950, 70)], "squirrel": [(1000, 60), (1050, 70)],
    "mouse": [(1400, 50)], "rat": [(1100, 60)], "parrot": [(880, 80), (880, 80), (660, 140)],
    "owl": [(440, 200), (440, 260)], "crow": [(500, 130), (480, 150)],
}

class PetManager:
    def __init__(self, app):
        self.app = app
        self.data = storage.load()
        self.settings = self.data.setdefault("settings", {})
        self.settings.setdefault("sound", True)
        self.settings.setdefault("global_speed", 1.0)
        self.pets = []
        self.items = []
        self.rng = random.Random()
        self._tray = None

    # ------------------------------------------------------------- pets
    def spawn_pet(self, record):
        if record["breed_id"] not in BREED_BY_ID: return None
        setdefault = record.setdefault
        setdefault("id", storage.uuid.uuid4().hex if hasattr(storage, "uuid") else str(time.time()))
        win = PetWindow(self, record)
        win.show()
        self.pets.append(win)
        self.save_all()
        return win

    def others_of(self, pet):
        return [p for p in self.pets if p is not pet and not p.isHidden()]

    def remove_pet(self, pet):
        pet._save_timer.stop(); pet._timer.stop(); pet.close()
        self.pets = [p for p in self.pets if p is not pet]
        self.save_all()
        self._refresh_tray()

    def open_creator(self, pet=None):
        dlg = PetCreatorDialog(None, pet.to_record() if pet else None)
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
            vel = (dx * 0.6, -60)
        else:
            x = c.x() + (110 if pet.facing > 0 else -170)
            x = max(geo.left() + 10, min(x, geo.right() - 70))
            y = geo.bottom() - 64
            vel = (0, 0)
        item = ItemWindow(kind, name, icon, (x, y), vel)
        item.show()
        self.items.append(item)
        pet.target_item = item
        if kind == "toy":
            pet.brain.set_state("chase_toy")
        else:
            pet.brain.set_state("walk")
        return item

    # ------------------------------------------------------------- sound
    def play_sound(self, family_id, mood="happy"):
        if not self.settings.get("sound", True) or winsound is None: return
        motif = _SOUNDS.get(family_id, [(500, 120)])
        if mood == "annoyed": motif = [(200, 150)]
        elif mood == "eat": motif = [(700, 60), (650, 60), (700, 80)]
        elif mood == "excited": motif = motif + motif
        def _run():
            try:
                for f, ms in motif: winsound.Beep(int(f), int(ms))
            except Exception: pass
        threading.Thread(target=_run, daemon=True).start()

    # ------------------------------------------------------------- save
    def save_all(self):
        try:
            self.data["pets"] = [p.to_record() for p in self.pets]
            self.data["settings"] = self.settings
            storage.save(self.data)
        except Exception:
            pass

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
        menu.addAction("➕ Add a pet…", lambda: self.open_creator(None))
        pets_menu = menu.addMenu("🐾 My pets")
        self._pets_menu = pets_menu
        menu.addSeparator()
        act_sound = menu.addAction("🔊 Sounds"); act_sound.setCheckable(True); act_sound.setChecked(bool(self.settings.get("sound", True)))
        act_sound.triggered.connect(lambda on: self.settings.__setitem__("sound", on) or self.save_all())
        act_pause = menu.addAction("⏸ Pause roaming (all pets sit tight)")
        act_pause.setCheckable(True)
        act_pause.triggered.connect(self._toggle_pause)
        act_ct = menu.addAction("👆 Click-through: all pets")
        act_ct.setCheckable(True); act_ct.triggered.connect(lambda on: [p.set_click_through(on) for p in self.pets])
        act_start = menu.addAction("🚀 Launch at startup")
        act_start.setCheckable(True); act_start.setChecked(bool(self.settings.get("startup", False)))
        act_start.triggered.connect(self._toggle_startup)
        menu.addSeparator()
        menu.addAction("❌ Quit VPet", self.quit_all)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda r: self.open_creator(None) if r == QSystemTrayIcon.ActivationReason.DoubleClick else None)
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
            sub.addAction("🗑 Remove", lambda pet=p: self.remove_pet(pet))

    def _toggle_pause(self, on):
        self.settings["paused"] = on; self.save_all()
        for p in self.pets:
            p._timer.setInterval(10**9 if on else 33)

    # ------------------------------------------------------------- startup
    def _toggle_startup(self, on):
        self.settings["startup"] = on; self.save_all()
        try:
            if sys.platform.startswith("win"):
                import winreg
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
                if on: winreg.SetValueEx(key, "VPet", 0, winreg.REG_SZ, f'"{sys.executable}" "{os.path.abspath("main.py")}"')
                else: winreg.DeleteValue(key, "VPet")
                winreg.CloseKey(key)
            elif sys.platform.startswith("linux"):
                path = os.path.expanduser("~/.config/autostart/vpet.desktop")
                if on:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "w") as f:
                        f.write(f"[Desktop Entry]\nType=Application\nName=VPet\nExec={sys.executable} {os.path.abspath('main.py')}\nX-GNOME-Autostart-enabled=true\n")
                elif os.path.exists(path): os.remove(path)
        except Exception as e:
            QMessageBox.warning(None, "VPet", f"Could not change startup setting:\n{e}")

    def quit_all(self):
        self.save_all()
        for p in list(self.pets): p.close()
        QApplication.quit()


def main(argv=None):
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("VPet")
    app.setOrganizationName("VPet")
    mgr = PetManager(app)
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
        QMessageBox.information(None, "VPet",
            "Your pet is roaming the desktop!\n\nRight-click the pet to feed, play and customize it.\n"
            "Use the pet's menu → 'Add another pet…' to grow your zoo.")
    rc = app.exec()
    mgr.save_all()
    return rc


if __name__ == "__main__":
    sys.exit(main())
