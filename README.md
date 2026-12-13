<div align="center">

<img src="docs/logo.png" width="116" alt="VPet logo">

# VPet

**A calm desktop companion studio.**

Fourteen HD Classic Cel pets that live on your Windows desktop, keep you
company while you focus, and never get in your way.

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
It bounces on window ledges and furniture. The laser dot is click-through and
stops on Esc or right-click.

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
and migration, physics, focus and soundscape, and the UI rules (no emoji, no
`QMessageBox`, no raw checkboxes in Settings).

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
