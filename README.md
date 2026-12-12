# 🐾 VPet — a living desktop pet ecosystem

![VPet showcase](docs/showcase.png)

![Companion Hub](docs/hub_preview.png) · [Rig filmstrip](docs/rig_filmstrip.png)

![Exotic roster — big cats, reptiles, dragons, aquatic & mythical](docs/exotic_showcase.png)

![Exotic motion filmstrip](docs/exotic_filmstrip.png)

![Adopt gallery & Studio Customizer (light/dark)](docs/adopt_studio_preview.png)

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
screen. Hover a pet for its mini-HUD (stats + one-click actions), click
the tray icon to open the **Companion Hub** — chat with your pets
(*“feed Mochi”*, *“start 25m focus”*, *“summon a fox”*), manage pets,
focus sessions, journal and settings from one window. Everything
persists between runs (`%APPDATA%\VPet\VPet\pets.json` on Windows).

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
| Species signature move | Mini-HUD signature pill, right-click → **Species actions**, Hub chat (*“roar”*, *“chomp”*, *“prowl”*, *“breath fire”*) or the command palette — big cats prowl/roar, reptiles chomp/bask, dragons hover/breathe puffs, aquatic friends swim-spin |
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

Speech happens in dedicated springy **speech bubbles** that track the
pet and flip at screen edges, and notifications arrive as sleek corner
**toasts** — there are no modal popup dialogs anywhere.

## Companion Hub (Snow / Midnight design system)

Click the tray icon (or a pet's HUD **Talk** button) for the unified
**Companion Hub**, styled in the Snow Cozy (light) / Midnight Studio
(dark) design system — `#F9FAF9`/`#111315` canvases, charcoal text,
hairline borders, sage-green accents:

1. **💬 Companion** — live animated preview of your active pet, mood &
   bond status, quick-action cards, and a chat/command bar. Type
   natural commands offline: *“feed Mochi”*, *“start 25m focus”*,
   *“do a backflip”*, *“nap on my window”*, *“turn on laser”*,
   *“how are you?”*, *“summon a fox”*. Free-form chat can optionally
   use your own OpenAI-compatible/Ollama endpoint (Settings, off by
   default; commands always run locally).
2. **🐾 My Pets & Adopt** — the Adopt & Species Gallery: a **Featured
   Companions** spotlight row (White Tiger, Alligator, Baby Dragon, Mini
   Shark, Kitsune), filter pills with custom SVG icons — *All · Featured ·
   Big Cats · Reptiles & Dinos · Mythical · Aquatic · Dogs · Cats ·
   Wild & Farm · Sprite Packs* — and instant fuzzy search (*“white tiger”*,
   *“gator”*, *“dragon”*, *“shark”*, *“kitsune”*). Cards carry archetype
   badges (Big Cat, Reptile, Mythical, Aquatic…), top trait tags, portraits
   that animate on hover (zero idle CPU cost), and one-click **Adopt** /
   **Customize**. Your own companions get Edit/Call/Journal/Release cards.
3. **🍅 Focus Studio** — presets, custom timer, pause/stop, session
   streaks (see below).
4. **📖 Journal & Wardrobe** — bond progress, unlocked tricks &
   keepsakes, bonus accessories, milestone timeline.
5. **🎨 Packs & Settings** — sprite-pack gallery with previews, volume
   slider, perching/theme/startup toggles, AI endpoint settings.

Hovering (250 ms) or clicking a pet reveals its **mini-HUD**: name +
mood badge + Bond pill, Hunger/Energy/Happiness/Affection bars, and
one-click Feed · Play · Laser · Tricks · Talk · Journal · Edit actions.

## Animation, springs & particles

Pets run on a real-dt 60 FPS-class tick (relaxing to ~24 FPS when
peacefully idle/asleep) driven by damped-harmonic springs: drag
pendulum tilt with trailing ears/tail/accessories, anticipation →
stretch → tuck → landing-squash jumps, and spring-smoothed curious
cursor head-tilts (12–18°). Micro-behaviors include big yawns, ear
scratches, sneezes with dust puffs, zoomies with speed lines and
footstep dust, deep-sleep breathing with drifting Zzz/dream bubbles,
cats kneading, dogs chasing their tails, and birds ruffling. A capped
particle layer adds hearts/notes, crumbs, soap bubbles, confetti on
level-ups, and `!`/`?` pops when startled.

**Sprite-first rendering:** real sprite packs are the primary
experience — HD cel art scales smooth, pixel-art packs scale crisp
nearest-neighbor (per-pack `"pixel_art"` flag), with a grounded
contact shadow, gentle jump/landing squash (≤12%), drag lean, and
particles layered on top without distorting the art. The procedural
painter remains only as a fallback for pets without a pack. Turn any
sheet into a pack with the Hub's **Import Sprite Sheet / Cel Art**
wizard (background auto-keyed, poses auto-aligned) or the batch CLI
`python scripts/import_sheet.py`.

## The Pet Creator (Studio Customizer)

* **99 breeds / 41 families** — dogs, cats, farm, wild, small pets, birds,
  plus the exotic roster: big cats (tigers, lion, panther, cheetah),
  reptiles & a mini T. rex, mythical dragons/phoenix/kitsune, and aquatic
  shark/axolotl/koi/sea otter.
* Name, personality (Playful, Lazy, Shy, Curious, Energetic, Affectionate,
  Mischievous, Calm, Clingy), optional gender.
* Fur/feather/skin, belly, eye and accessory colours with one-click palette
  presets (**White Tiger Frost**, **Bengal Flame**, **Obsidian Panther**,
  **Emerald Gator**, **Crimson Dragon**, **Glacier Ice**,
  **Sakura Axolotl**, **Golden Lion**) above the manual pickers; 19
  patterns/markings — including clipped cel-shaded `stripes_curved`,
  `rosettes`, `plates` (scutes & belly plates), `mask` (bandit mask),
  `sheen` (panther sheen) and `koi_patches` — plus an **Eye Style** picker
  (Auto species, Round Glossy, Feline Slit, Reptile Ridge, Chibi Sparkle)
  and a fluffy-coat toggle. Eye style & pattern persist with your pet.
* Accessories: collar, bow, hat, flower, bandana, sweater, glasses —
  plus bond-unlocked **scarf, headphones, crown, wizard hat**.
* Size/speed sliders, randomize, cartoon/kawaii/pixel/realistic styles.
* A large preview stage with a soft time-of-day backdrop synced to your
  clock and a grounded shadow; always-available **Idle / Walk / Sleep /
  Happy** previews plus species-exclusive buttons (**Prowl/Roar** for big
  cats, **Chomp/Bask** for reptiles, **Hover/Breath Puff** for mythical
  dragons, **Swim** for aquatic friends).
* **Import GIF / APNG / PNG / Shimeji sprite packs** — button or just
  drag image files onto the window; the pack is added and selected
  (see Custom sprite packs below).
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

## Focus Companion, soundscape & to-dos

Tray → 🍅 Focus companion (or the Hub's Focus Studio): 15/25/45-minute
presets, custom minutes, optional 5-minute break, and a draggable
focus pill with a live progress ring. During a session pets settle
calmly (`focus_buddy` — steaming mug or open book), sounds hush, and
needs decay slowly. Completion brings a soft chime, hearts/confetti,
bond XP and a corner toast.

Focus Studio also hosts a **procedural soundscape mixer** (rain,
fireplace, brown noise, crickets, wind chimes — seamless synthesized
loops, per-layer sliders) and a **daily to-do list**: checking off a
task makes your buddy celebrate with confetti, bond XP and a treat drop.

## Co-Working Mode (privacy-safe)

Opt-in tray toggle. Windows polling collapses every key into a single
transient activity token — **what you type is never stored or logged**,
only pulse counts/rates. While you type, pets bounce along in a bongo
`cowork_tap`; Ctrl+S gets a cheer; sustained work earns bond XP, and
after 50 minutes of nonstop activity a pet trots over to suggest a
stretch break.

## Desktop furniture

Tray → **Place furniture**: Cozy Pet Bed, Food & Water Bowls, Toy
Basket, Scratching Post. Drag them anywhere (right-click to lock,
click-through, recolor or pack away); positions persist. Sleepy pets
curl up in the bed, hungry pets snack at the bowls, playful pets bat
the basket and groom at the post — all autonomously.

## Capture a 3-second GIF

Mini-HUD **GIF** button, Hub quick actions, or tray → pet → **Capture
3s GIF**: records the pet's live animation to a real animated GIF in
`~/Pictures/VPet/` (pure-Python GIF encoder, no external tools).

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

Four curated packs ship in `asset/packs/` — **chibi_corgi**,
**chibi_calico**, **chibi_fox** (48×36, 8 states incl. picked/focus)
and **pixel_slime** (32×32 bounce/blink/sleep/happy/eat) — showcased
front-and-center in the Hub's **Packs** gallery (the first-launch pet
Mochi wears chibi_corgi). Set `"pixel_art": true` in a pack's manifest
for crisp nearest-neighbor scaling; leave it false/absent for smooth
HD cel scaling. Missing states fall back
(walk/run → walk frames, others → idle, finally to the procedural
renderer); malformed packs are skipped with a logged warning.

**Importing real artwork:** Hub → **Packs → Import sprite sheet / cel
art** keys out solid white/cream/green backgrounds (corner flood-fill
preserves interior whites like eyes and white fur; chroma-key +
despill for green/magenta sheets), slices grids or auto-detected
poses, foot-baseline-aligns every frame, and spawns your pet — all in
one click. Batch version for generated sheets:
`python scripts/import_sheet.py` converts everything in
`asset/raw_sheets/` into `asset/packs/`.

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
  data.py             41 families + 99 breeds, foods, toys, personalities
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
  theme.py            Snow/Midnight design system (QSS)
  hub.py              Companion Hub window + offline chat command parser
  bubbles.py          tracking speech bubbles + toast notifications
  pet_hud.py          floating mini-HUD (stats + quick actions)
  motion.py           spring-damper physics + jump-phase curves
  particles.py        capped per-pet particle/VFX system
  rig.py              hierarchical bone rig (FK) + pose blending
  cel_importer.py     auto-keying sprite-sheet importer (flood-fill/chroma, slicing, alignment)
  cowork.py           privacy-safe typing-pulse detector + service
  soundscape.py       procedural ambient loop synthesizer + player
  furniture.py        placeable desktop props (bed/bowls/basket/post)
  recorder.py         pure-Python GIF89a encoder + seasonal helpers
  icons.py            custom SVG icon system (24px stroke set)
  palette.py          floating quick-command palette (Ctrl+Shift+Space)
scripts/build_exe.py  icon generator + PyInstaller driver
asset/packs/          4 bundled sprite packs (chibi_corgi/calico/fox, pixel_slime)
tests/                132 tests across all phases, passes, milestones & exotic stages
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
  stop their timers, one shared autosave timer. Measured (3 pets,
  offscreen): ~7% of one core idle/asleep, ~9% active with soundscape,
  co-working, furniture and focus all running; ~71 MB RSS.
* Saves are schema-versioned, written atomically (temp file + rename),
  and corrupt saves are backed up before falling back to defaults.
  Offline stat decay is capped so pets never starve while you're away.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```

132 tests cover the breed library, brain determinism, persistence &
migration, multi-monitor clamping, ledge filtering/occlusion, toy
physics, laser rising-edge, audio WAV validity, focus lifecycle, bond
cooldowns/unlocks, sprite packs (incl. animated GIF/Shimeji import),
frozen-path resolution, speech-bubble placement/toasts, mini-HUD
behaviour, Companion Hub chat parsing, spring convergence, particle
caps, micro-state bounds, rig FK/pose blending, SVG icons, frameless
Hub chrome, diorama phases, progress rings, command palette, cowork
privacy invariants, soundscape loop seamlessness, to-dos, furniture
navigation, cross-feature integration scenarios, exotic rigs/patterns/
eye styles, Adopt-gallery filtering & fuzzy search, Studio Customizer
presets/preview buttons, and signature actions via HUD, chat & palette.
