"""Soft synthesized pet sounds: pure-Python WAV synth + QtMultimedia player.

No bundled assets and no OS beep() calls: every profile is generated
with math/struct/wave (sine glides with a soft harmonic, exp-decay
envelopes, gentle pitch bends, smoothed noise for munching), peak-
normalised so nothing clips, cached as tiny .wav files on first use,
and played through QSoundEffect.  If there is no audio device (CI,
headless), the player quietly disables itself and play() returns False.
"""
from __future__ import annotations
import io, logging, math, os, random, struct, wave

logger = logging.getLogger(__name__)

RATE = 22050
_PEAK = 0.82  # hard ceiling well below int16 full scale

# note = (f_start, f_end, dur_s, gap_after_s, kind)
_PROFILES = {
    "meow":     [(620, 470, .26, .05, "warm"), (520, 430, .18, 0, "warm")],
    "bark":     [(320, 170, .09, .04, "pop"), (300, 160, .10, 0, "pop")],
    "yip":      [(900, 620, .07, .03, "pop"), (980, 680, .08, 0, "pop")],
    "chirp":    [(2400, 3200, .07, .03, "warm"), (2600, 3400, .07, .03, "warm"),
                 (2300, 3000, .09, 0, "warm")],
    "squawk":   [(800, 520, .12, .04, "pop"), (760, 500, .14, 0, "pop")],
    "squeak":   [(950, 1350, .07, .02, "warm"), (1000, 1400, .07, 0, "warm")],
    "purr":     [(58, 58, .55, 0, "purr")],
    "trill":    [(880, 1180, .05, .02, "warm")] * 4 + [(990, 1320, .12, 0, "warm")],
    "munch":    [(0, 0, .09, .05, "noise"), (0, 0, .09, .05, "noise"), (0, 0, .13, 0, "noise")],
    "slurp":    [(380, 920, .18, 0, "warm")],
    "pop":      [(520, 210, .07, 0, "pop")],
    "chime":    [(880, 880, .45, 0, "chime"), (1318, 1318, .35, 0, "chime")],
    "annoyed":  [(215, 155, .20, 0, "warm")],
    "honk":     [(520, 480, .16, .04, "warm")],
    "oink":     [(240, 150, .09, .03, "pop"), (260, 170, .10, 0, "pop")],
    "moo":      [(150, 105, .38, 0, "warm")],
    "bleat":    [(460, 380, .16, .03, "trillnote"), (480, 390, .18, 0, "trillnote")],
    "neigh":    [(330, 250, .14, .03, "pop"), (350, 270, .16, 0, "pop")],
    "howl":     [(392, 392, .35, .05, "warm"), (330, 300, .45, 0, "warm")],
    "cluck":    [(750, 950, .06, .03, "pop"), (700, 900, .06, .03, "pop"), (760, 980, .09, 0, "pop")],
    "quack":    [(300, 220, .13, 0, "pop")],
    "chuff":    [(0, 0, .16, .06, "noise"), (0, 0, .20, 0, "noise")],
    "roar":     [(190, 95, .42, .05, "warm")],
    "rumble":   [(58, 52, .5, 0, "purr")],
    "snap":     [(900, 300, .05, .04, "pop"), (0, 0, .05, 0, "noise")],
    "bloop":    [(320, 720, .12, .05, "warm"), (380, 760, .14, 0, "warm")],
}

FAMILY_SOUNDS = {
    "dog": "bark", "cat": "meow", "cow": "moo", "goat": "bleat", "sheep": "bleat",
    "horse": "neigh", "pig": "oink", "chicken": "cluck", "duck": "quack",
    "rabbit": "squeak", "fox": "yip", "wolf": "howl", "deer": "bleat",
    "panda": "pop", "redpanda": "squeak", "bear": "moo", "raccoon": "yip",
    "otter": "squeak", "penguin": "honk", "elephant": "moo", "capybara": "purr",
    "monkey": "squeak", "hamster": "squeak", "guineapig": "squeak", "ferret": "trill",
    "hedgehog": "squeak", "chinchilla": "chirp", "squirrel": "chirp",
    "mouse": "squeak", "rat": "squeak", "parrot": "squawk", "owl": "honk", "crow": "squawk",
    "bigcat": "chuff", "reptile": "rumble", "trex": "roar", "mythical": "purr",
    "kitsune": "yip", "aquatic": "bloop", "frog": "pop",
}
MOOD_SOUNDS = {"eat": "munch", "drink": "slurp", "annoyed": "annoyed", "excited": "trill",
               "roar": "roar", "snap": "snap"}


def _envelope(i, n, kind):
    u = i / max(1, n - 1)
    attack = min(1.0, u / 0.08) if kind != "pop" else min(1.0, u / 0.03)
    if kind == "purr":
        return (0.35 + 0.65 * abs(math.sin(math.pi * 24 * u))) * min(1.0, u / 0.15) * (1 - u * 0.35)
    return attack * (1.0 - u) ** (1.6 if kind in ("pop", "chime") else 1.1)


def synthesize_samples(profile):
    """Return (list[int] int16 samples, rate) for a profile name."""
    notes = _PROFILES[profile]
    rng = random.Random(1234)
    out = []
    phase = 0.0
    noise_state = 0.0
    for (f0, f1, dur, gap, kind) in notes:
        n = max(1, int(dur * RATE))
        for i in range(n):
            u = i / n
            f = f0 + (f1 - f0) * u
            if kind == "noise":
                noise_state = noise_state * 0.72 + rng.uniform(-1, 1) * 0.28
                v = noise_state * 1.6
            elif kind == "purr":
                v = math.sin(2 * math.pi * f * (i / RATE)) * 0.8 + \
                    math.sin(2 * math.pi * f * 2 * (i / RATE)) * 0.25
            else:
                phase += 2 * math.pi * f / RATE
                v = math.sin(phase)
                if kind == "warm":
                    v += 0.35 * math.sin(phase * 2) + 0.12 * math.sin(phase * 3)
                    v *= 0.68
                elif kind == "trillnote":
                    v *= 0.75 + 0.25 * math.sin(2 * math.pi * 13 * (i / RATE))
                    v = v * 0.8 + 0.2 * math.sin(phase * 2)
                elif kind == "chime":
                    v = math.sin(phase) * 0.7 + math.sin(phase * 2.76) * 0.3
                else:  # pop
                    v = math.sin(phase) * 0.85 + math.sin(phase * 2) * 0.15
            out.append(v * _envelope(i, n, kind))
        out.extend(0.0 for _ in range(int(gap * RATE)))
    peak = max(1e-6, max(abs(v) for v in out) if out else 0)
    scale = min(1.0, _PEAK / peak)
    samples = [int(max(-32767, min(32767, round(v * scale * 32767)))) for v in out]
    return samples, RATE


def wav_bytes(profile):
    samples, rate = synthesize_samples(profile)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(rate)
        wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


def ensure_cache(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    paths = {}
    for name in _PROFILES:
        path = os.path.join(cache_dir, f"{name}.wav")
        if not os.path.exists(path):
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(wav_bytes(name))
            os.replace(tmp, path)
        paths[name] = path
    return paths


def clamp01(v, fallback=0.8):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(f):
        return fallback
    return max(0.0, min(1.0, f))


class SoundPlayer:
    """QSoundEffect-backed player; silently disabled without a device."""

    def __init__(self, cache_dir=None, volume=0.8, muted=False):
        self.volume = clamp01(volume)
        self.muted = bool(muted)
        self.enabled = False
        self._effects = {}
        self._paths = {}
        if cache_dir is None:
            return
        try:
            from PyQt6.QtGui import QGuiApplication
            if QGuiApplication.instance() is None:
                logger.info("audio: no QGuiApplication yet, sounds disabled")
                return
            from PyQt6.QtMultimedia import QSoundEffect
            self._paths = ensure_cache(cache_dir)
            for name, path in self._paths.items():
                fx = QSoundEffect()
                fx.setSource(_file_url(path))
                fx.setVolume(self.volume)
                self._effects[name] = fx
            self.enabled = True
        except Exception as e:  # no audio backend: pets stay expressive but silent
            logger.warning("audio unavailable (%s); running silent", e)
            self._effects = {}
            self.enabled = False

    def set_volume(self, v):
        self.volume = clamp01(v, self.volume)
        for fx in self._effects.values():
            fx.setVolume(self.volume)

    def set_muted(self, on):
        self.muted = bool(on)

    def play(self, profile):
        if self.muted or not self.enabled or profile not in self._effects:
            return False
        try:
            fx = self._effects[profile]
            if fx.isPlaying():
                fx.stop()
            fx.play()
            return True
        except Exception as e:
            logger.warning("sound playback failed (%s)", e)
            return False

    def play_family(self, family_id, mood="happy"):
        if mood in MOOD_SOUNDS and mood != "excited":
            return self.play(MOOD_SOUNDS[mood])
        if mood == "excited":
            return self.play(MOOD_SOUNDS["excited"])
        return self.play(FAMILY_SOUNDS.get(family_id, "pop"))

    def close(self):
        for fx in self._effects.values():
            try:
                fx.stop()
            except Exception:
                logger.debug("error stopping sound effect", exc_info=True)
        self._effects.clear()
        self.enabled = False


def _file_url(path):
    from PyQt6.QtCore import QUrl
    return QUrl.fromLocalFile(os.path.abspath(path))
