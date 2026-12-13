<div align="center">

<img src="docs/logo.png" width="116" alt="VPet logo">

# VPet

**A calm desktop companion studio.**

Fourteen HD Classic Cel pets that live on your Windows desktop, keep you
company while you focus, and never get in your way.

### [Open the Live Interactive Demo →](https://alphalite07.github.io/Virtual-Pet/)

Play with all fourteen pets in your browser: pet them, drag them, throw a
ball, chase the laser, and type a quick command. No install needed.

</div>

![VPet HD Classic Cel pets](docs/showcase.png)

## Two moods, one quiet studio

| Alabaster Light | Obsidian Dark |
| --- | --- |
| <img src="docs/hub_light.png" alt="VPet Companion Hub in Alabaster Light"> | <img src="docs/hub_dark.png" alt="VPet Companion Hub in Obsidian Dark"> |

The Hub has four views: **Home**, **Pets**, **Focus** and **Settings**.
The Moon/Sun button in the title bar, the Dark Mode switch in Settings and
the tray menu all change the theme instantly, everywhere, and remember it.

![Pets museum gallery](docs/pets_gallery.png)

## What is inside

**14 bundled HD Classic Cel pets** — white tiger, baby dragon, alligator,
black panther, snow leopard, corgi, calico cat, axolotl, Bengal tiger, lion
cub, red fox, kitsune, baby T-Rex and golden retriever. Each one is real
hand-drawn cel artwork with idle, walk, sleep and happy frames. The `Pets`
gallery shows only this HD set plus any sheet you import.

**Auto-keying Cel Sheet Importer** — drop a sprite sheet, GIF, WebP or a
folder of PNGs. VPet keys out white, cream or green backgrounds, detects the
4×3 cel grid or the pose islands, previews the animation live and saves the
pack for adoption.

**Win32 window perching** — pets climb onto the top edge of open windows,
ride along when you move them, and fall safely when a window closes or hides.
Turn it off in Settings.

**Physics toys and a laser pointer** — throw a ball, a rope toy or a stick.
It bounces on window ledges and furniture, then fades out and despawns so old
balls never pile up. The laser dot is click-through and stops on Esc or
right-click. If a ball and the laser are on screen together, your pet freezes
for a short, confused beat ("Ball?! Red dot?!") before the laser wins.

**Quick-Chat on the pet** — click a pet and its slim HUD opens with a chat
pill. Type `feed`, `roar`, `start 25m focus` or `how are you?`, press Enter,
and the answer appears in the pet's speech bubble. Double-click the pet to
put the cursor straight into the pill. Hover never steals focus from the app
you are typing in.

**Focus Studio** — a hair-thin 15, 25 or 45 minute timer with a quiet floating
pill. Pet needs decay more slowly while you focus. Four ambient loops (rain,
fireplace, brown noise, chimes) use seamless, click-free WAV cycles with
per-layer volume sliders.

**To-Do list** — check an item and your companion celebrates, earns bond XP
and brings you a treat.

**Privacy-safe Co-Working Mode** — VPet watches only your typing *rhythm* and
keeps pulse timestamps. It never records keys, text, window titles or files,
and it never sends anything anywhere.

**Placeable desktop furniture** — a pet bed, food and water bowls, a toy
basket and a scratching post. Drag, lock against accidental moves, or delete
them; pets walk over and use them on their own.

**3-second GIF capture** — records the live pet and saves a real looping GIF
to `Pictures/VPet`.

**Bond progression and journal** — XP, levels, tricks, bonus accessories,
keepsakes and milestones, all saved in `pets.json`.

**Quick-Command Palette** — press `Ctrl+Shift+Space` anywhere for fuzzy
commands: feed, play, laser, focus, tricks, summon, journal.

**Calm chrome everywhere** — custom vector icons replace OS emoji, labels are
transparent, and overlays (speech bubble, toast, HUD, palette, focus pill)
follow the current theme. No `QMessageBox` dialogs.

## The website in `docs/`

`docs/index.html` is one self-contained page: a 60 FPS canvas sandbox that
renders the real HD cel sheets, a pet picker for up to three companions,
ball, laser, signature actions, sleep and quick chat. It needs no build step.

The page loads sprite sheets from `docs/web_pets/`. To regenerate them after
a cel import, run:

```bash
python scripts/export_web.py
```

You can also open `docs/index.html` straight from the file manager, with no
local server. The manifest loads from `docs/web_pets/pets.js`, so `file://`
works.

To serve the page locally:

```bash
cd docs && python -m http.server 8000
```

For GitHub Pages, set **Settings → Pages → Deploy from a branch → `main` →
`/docs`**. No workflow file is needed. The empty `docs/.nojekyll` file stops
Jekyll from filtering `web_pets/`.

## Run from source

```bash
python -m pip install -r requirements.txt
python main.py
```

Windows 10/11 is the primary target. Linux and macOS run the core app, but
window perching, the global hotkey poll and launch-at-startup are Windows
features.

Pets, settings, imported packs and the crash log live in
`%APPDATA%\VPet\` (`pets.json`, `packs/`, `crash.log`).

## Build the .exe

```bash
python -m pip install -r requirements-dev.txt
python scripts/build_exe.py
```

This renders the brand icon to `asset/vpet.ico` and `docs/logo.png`, then
builds a one-file windowed `dist/VPet.exe` with all 14 cel packs bundled.

## Tests

```bash
python -m pytest
```

The suite covers the crash audit (full GUI lifecycle, theme switching, HD
gallery, HUD, furniture, GIF capture, cel import, pet removal), persistence
and migration, physics, focus and soundscape, the island cel slicer (zero
bleeding claws on all 14 packs), HUD quick chat, the ball-and-laser confused
beat, ball fade-out, and the UI rules (no emoji, no `QMessageBox`, no raw
checkboxes in Settings). It also checks that every asset path in
`docs/index.html` and `README.md` exists.

## Diagnostics

`vpet/crashlog.py` is installed before the UI starts. It captures
`faulthandler` native faults, unhandled Python and thread exceptions, and Qt
warnings/criticals with UTC timestamps into `%APPDATA%\VPet\crash.log`,
rotated at 512 KB. A windowed build therefore never fails silently.

## Optional AI chat

Offline chat with your pet works out of the box. You can point Settings at any
OpenAI-compatible endpoint (for example a local Ollama server) for free-form
replies. Commands like "feed" or "start 25m focus" always run locally.

## License

MIT — see [LICENSE](LICENSE).
