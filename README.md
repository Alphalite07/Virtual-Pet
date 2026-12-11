# 🐾 VPet — a living desktop pet ecosystem

A fully functional virtual-pet application. Choose from **70+ animals**
(dogs, cats, farm animals, wild animals, small pets and birds), customise
them, and watch them roam your desktop — eating, sleeping, playing,
following your cursor and interacting with each other, each with its own
needs, personality and species-specific animations.

Built with **Python + PyQt6** (transparent, frameless, always-on-top
windows). No static pet images: every animal is drawn procedurally from
articulated parts (body, head, ears, legs, tail, wings…) driven by a gait
phase, so walking cycles, tail wags, chewing, grooming, curled-up sleep
and species quirks (trunks, antlers, wool, spikes, beaks…) are all real
animation, not a sliding picture.

## Run it

```bash
pip install PyQt6
python main.py
```

On first run, **Mochi the Corgi** spawns on your desktop. Right-click any
pet to interact, and use the system-tray icon (bottom-right) to manage
all your pets. Everything (pets, names, colours, stats) persists between
runs in `%APPDATA%\VPet\VPet\pets.json` (Windows) /
`~/.local/share/VPet/...` (Linux).

## Interactions

| Action | How |
| --- | --- |
| Pet / scratch | Click the pet, or press-and-rub the mouse over it (hearts!) |
| Drag & drop | Drag the pet anywhere; it may object if woken from a nap |
| Feed / water | Right-click → **Feed…** / **Give water** — a species-appropriate item drops on the desktop and the pet walks over to eat/drink it |
| Play | Right-click → **Play…** — a toy arcs through the air; the pet chases and pounces on it |
| Brush / Bathe | Right-click menu (cats *hate* baths — try it) |
| Call by name | Right-click menu, or tray → pet → Call |
| Sleep / Wake | Right-click menu |
| Photo | Right-click → **Take photo** (saved to `~/Pictures/VPet/`) |
| Customize | Right-click → **Customize…** |
| Click-through | Pet menu or tray — the pet stops intercepting mouse clicks |
| Add more pets | Pet menu → **Add another pet…**, or tray → **Add a pet…** |

Pets also live autonomously: hunger/thirst/energy/happiness/affection/
cleanliness/sleepiness decay over time and the brain picks what to do —
search for food when hungry, nap when exhausted, play when happy,
approach you when lonely, groom when dirty, chase a nearby companion,
sleep beside a friend, follow-spy your cursor when curious…

## The Pet Creator

* **70+ breeds** across 6 categories — Golden Retrievers to Highlands
  cows, Munchkins to monkeys, Sphynxes to penguins.
* Name, personality (Playful, Lazy, Shy, Curious, Energetic,
  Affectionate, Mischievous, Calm, Clingy), optional gender.
* Fur/feather/skin, belly, eye and accessory colours (colour picker).
* Patterns & markings: spots, stripes, saddle, patches, points,
  rosettes, calico, mask, merle…
* Accessories & outfits: collar, bow, hat, flower, bandana, sweater,
  glasses.
* Body size and movement-speed sliders; fluffy-coat toggle via breeds.
* Art styles: **cartoon, kawaii, pixel-art, realistic**.
* Live animated preview with walk / eat / sleep / play / petted states.
* 🎲 **Randomize** button for surprise pets.

### ✨ Custom animal requests

Type a free-text request in the Creator — *"a fluffy white Samoyed
puppy"*, *"a tiny orange kitten"*, *"a blue budgie"*, *"a black Highland
cow"* — and the generator maps it to the closest breed with matching
colour / size / fluff / pattern overrides. Unknown animals fall back to
the nearest family instead of being rejected, and you can then tweak
everything by hand.

## Architecture (modular — add animals without touching the engine)

```
main.py               entry point
vpet/
  data.py             33 body-plan families + 70+ breed rows, foods, toys,
                      personalities, custom-request parser
  behavior.py         needs/personality brain (pure Python, unit-tested)
  renderer.py         procedural articulated pet painter (all animation)
  pet_window.py       transparent desktop windows, dragging/petting,
                      item physics, particles, speech bubbles, menus
  creator.py          Pet Creator dialog with live preview
  app.py              manager: tray, multi-pet spawning, sounds,
                      launch-at-startup, persistence
  storage.py          JSON save/load
tests/test_vpet.py    library completeness, brain, parser, rendering tests
```

**Adding a breed** = one row in `BREEDS` in `vpet/data.py`.
**Adding a species with a new body plan** = one entry in `FAMILIES`
(plus renderer support in `vpet/renderer.py` if it needs new parts).

## Notes & honest limitations

* Sounds are tiny synthesised chirps (Windows `winsound`); on Linux/macOS
  pets still *"say"* things in speech bubbles but stay silent.
* Birds can flutter-hop/fly short distances across the current screen;
  ground pets wander the bottom of whichever monitor they're on
  (multi-monitor aware via `QScreen` geometry).
* The custom-animal generator is a local rule-based mapper, not a cloud
  AI — it never needs network access and never rejects a request.
* Stats decay while the app is closed is capped (offline time counts at
  25%, max 2 h) so pets never starve just because you rebooted.

## Tests

```bash
python -m pytest tests -q
```
