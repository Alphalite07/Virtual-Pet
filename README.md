# 🐾 VPet — a living desktop pet ecosystem

![VPet showcase](docs/showcase.png)

Pick almost any animal, name it, customise it — then watch it roam your
desktop: eating, sleeping, playing, perching on your windows, chasing a
laser pointer, keeping you company during focus sessions, and growing
closer to you over time.

VPet is a Python + PyQt6 desktop app. Pets are frameless, transparent,
always-on-top windows that never steal keyboard focus. Every animal is
drawn procedurally from articulated parts (no static images), animated by
a needs-and-personality brain.

## Quick start

```bash
pip install -r requirements.txt
python main.py
```

On first run **Mochi the Corgi** spawns at the bottom-right of your
screen. Right-click any pet to interact; use the tray icon (bottom-right
of the taskbar) to manage all pets. Everything persists between runs
(`%APPDATA%\VPet\VPet\pets.json` on Windows).

## Controls

| Action | How |
| --- | --- |
| Pet / boop | Click the pet, or press-and-rub the mouse over it |
| Move pet | Drag it (drop height = landing squash; waking sleepers = annoyed) |
| Feed / water | Right-click → **Feed…** / **Give water** — a species-appropriate item drops in and the pet walks over to eat/drink it |
| Play | Right-click → **Play…** — toys arc and bounce with real physics; pets chase, catch and bat them |
| Laser pointer | Tray or pet menu → **Laser pointer** (Esc/right-click or the same toggle exits) |
| Brush / Bathe | Pet menu (cats hate baths) |
| Call by name | Pet menu or tray → pet → Call |
| Sleep / Wake | Pet menu |
| Tricks | Pet menu → **Tricks** (unlocked by bond level) |
| Photo | Pet menu → saves a PNG to `~/Pictures/VPet/` |
| Journal | Pet menu or tray → **Pet Journal** — portrait, bond progress, keepsakes, milestones |
| Customize | Pet menu → **Customize…** (or tray → Add a pet) |
| Click-through | Pet menu, or tray — the pet ignores mouse clicks entirely |
| Focus mode | Tray → **🍅 Focus companion** — timer + draggable pill; pets settle as calm buddies |
| Perching | On by default (Windows): pets climb onto open windows' top edges |
| Dark theme | Tray → **🌙 Dark cozy theme** |
| Volume/mute | Tray → Sounds + Volume slider |

Pets also live autonomously: hunger, thirst, energy, happiness,
affection, cleanliness and sleepiness decay over time, and each pet
decides what to do — search for food, nap (sometimes on a window),
groom, play, chase a companion, follow your cursor when curious…

## The Pet Creator

* **75 breeds / 33 families** — dogs, cats, farm, wild, small pets, birds.
* Name, personality (Playful, Lazy, Shy, Curious, Energetic, Affectionate,
  Mischievous, Calm, Clingy), optional gender.
* Fur/feather/skin, belly, eye and accessory colours; 12 patterns
  (spots, saddle, calico, merle, rosettes…); fluffy-coat toggle.
* Accessories: collar, bow, hat, flower, bandana, sweater, glasses —
  plus bond-unlocked **scarf, headphones, crown, wizard hat**.
* Size/speed sliders, randomize, cartoon/kawaii/pixel/realistic styles,
  live animated preview (idle/walk/eat/sleep/play/petted).
* **Custom requests**: type *"a fluffy white Samoyed puppy"* or
  *"a tiny orange kitten"* and the generator maps it to the closest breed
  with matching overrides. Unknown animals fall back gracefully.

## Bonding, tricks & journal

Pets earn Bond XP (Levels 1–5, anti-spam cooldowns) from petting,
feeding, playing, laser-chasing, grooming, perching, socializing and
focus sessions. Level-ups unlock tricks — **roll over, backflip,
zoomies, bring-you-a-gift** (keepsakes are collected!) — and the bonus
accessories above. Companions cuddle-nap, groom each other and play tag.
The Journal tracks portrait, bond progress, keepsakes and timestamped
milestones (adoption, first perch, friendships, level-ups, focus wins).

## Focus Companion

Tray → 🍅 Focus companion: 15/25/45-minute presets, custom minutes,
optional 5-minute break, and a draggable focus pill. During a session
pets settle calmly (`focus_buddy` — tiny glasses prop: steaming mug or
open book), sounds hush, and needs decay slowly. Completion brings a
soft chime, hearts, bond XP and a tray notification.

## Window perching & laser (Windows)

On Windows, pets detect real open-window top edges (Win32 + DWM frame
bounds; cloaked/minimized/tool/our-own windows excluded), climb up,
walk along title bars and nap there — riding along when you drag the
window slowly, and dropping with a startled *“😮!”* if it vanishes or
jumps. Toggle in the tray (**Perch on open windows**, on by default).

The laser pointer follows your cursor as a glowing click-through dot;
playful/curious pets crouch, wiggle, sprint and pounce. Esc or a fresh
right-click exits.

## Custom sprite packs

Drop-in art without touching code. Create `asset/packs/<id>/pack.json`
(repo) or `<AppData>/packs/<id>/pack.json` (per-user):

```json
{
  "id": "pixel_slime", "name": "Pixel Slime",
  "frame_w": 32, "frame_h": 32, "fps": 6,
  "anchor": [0.5, 0.95], "flip_horizontal": false,
  "states": {
    "idle":  {"file": "slime.png", "col": 0, "row": 0, "frames": 1},
    "walk":  {"file": "slime.png", "col": 1, "row": 0, "frames": 2},
    "sleep": {"file": "slime.png", "col": 3, "row": 0, "frames": 1},
    "happy": {"file": "slime.png", "col": 4, "row": 0, "frames": 1}
  }
}
```

See `asset/packs/pixel_slime/` for a working example. Pick the pack in
the Pet Creator under **Custom Sprite Pack**. Missing states fall back
(walk/run → walk frames, others → idle, finally to the procedural
renderer); malformed packs are skipped with a logged warning.

## Building the .exe (Windows)

```bash
pip install -r requirements-dev.txt
python scripts/build_exe.py
```

This regenerates `asset/vpet.ico` from the renderer (multi-size,
corgi-powered) and builds a one-file windowed `dist/VPet.exe` via
`vpet.spec`. PyInstaller is a dev-only dependency; the runtime needs
just `requirements.txt`.

## Architecture

```
main.py               entry point
vpet/
  data.py             33 families + 75 breeds, foods, toys, personalities
  behavior.py         needs/personality brain (pure Python, unit-tested)
  renderer.py         procedural articulated pet painter (all animation)
  pet_window.py       transparent pet windows: perching, laser, focus,
                      bond/tricks/social wiring, particles, menus
  creator.py          Pet Creator dialog with live preview
  app.py              manager: tray, spawning, focus service, startup,
                      single-instance lock, persistence
  storage.py          JSON save/load (schema v2, atomic, migrated)
  ledges.py           Win32 window-top detection + perch geometry
  toys.py             2D toy physics core + laser pointer widget
  audio.py            procedural WAV synth + QSoundEffect player
  focus.py            Pomodoro timer core + Focus Pill HUD
  progression.py      bond XP/unlocks/milestones + Pet Journal dialog
  sprites.py          custom sprite-pack loader/renderer
  theme.py            cozy light/dark QSS theme
scripts/build_exe.py  icon generator + PyInstaller driver
asset/packs/          bundled custom sprite pack (pixel_slime)
tests/                64 tests across all phases
```

**Adding a breed** = one row in `BREEDS`. **Adding a species** = one
`FAMILIES` entry (+ renderer parts if the body plan is new).

## Platform notes (honest)

* **Windows** gets everything: perching (Win32/DWM), global laser exit
  (Esc/right-click poll), synthesized sounds, launch-at-startup.
* **Linux/macOS**: perching and global laser-exit are unavailable (pets
  stay on the floor; use the tray/menu toggles); sounds play via
  QtMultimedia where a device exists. GUI behaviour is otherwise shared.
* Everything runs at low idle CPU: one 5 Hz ledge poll, settled toys
  stop their timers, one shared autosave timer.
* Saves are schema-versioned, written atomically (temp file + rename),
  and corrupt saves are backed up before falling back to defaults.
  Offline stat decay is capped so pets never starve while you're away.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```

64 tests cover the breed library, brain determinism, persistence &
migration, multi-monitor clamping, ledge filtering/occlusion, toy
physics, laser rising-edge, audio WAV validity, focus lifecycle, bond
cooldowns/unlocks, sprite packs, frozen-path resolution, and a
cross-feature integration scenario.
