"""Procedural ambient soundscape layers (seamless loops, no MP3s).

Each layer synthesizes a fixed-length loop (default 8 s) with wrapped
crossfades so loop points are click-free.  Layers play through
individual QSoundEffect loops with per-layer volume + master gain.
Headless-safe: without QtMultimedia/a device the player disables.
"""
from __future__ import annotations
import logging, math, os, random

logger = logging.getLogger(__name__)

RATE = 22050
LAYERS = ("rain", "fire", "brown", "crickets", "chimes")
LOOP_S = 8.0


def _seamless(samples, fade_s=0.6):
    """Crossfade tail into head so the loop point is click-free."""
    n = len(samples)
    f = int(fade_s * RATE)
    if f <= 0 or n <= 2 * f:
        return samples
    out = list(samples)
    # wrap crossfade: head blended with the tail segment
    for i in range(f):
        u = i / f
        out[i] = samples[i] * u + samples[n - f + i] * (1 - u)
    return out


def _normalize(samples, peak=0.8):
    m = max(1e-9, max(abs(s) for s in samples) if samples else 0)
    scale = min(1.0, peak / m)
    return [s * scale for s in samples]


def _pinkish_noise(rng, n, brown=False):
    out = []
    state = 0.0
    for _ in range(n):
        white = rng.uniform(-1, 1)
        if brown:
            state = (state + 0.02 * white) / 1.02
            out.append(state * 3.2)
        else:
            state = state * 0.72 + white * 0.28
            out.append(state * 1.5)
    return out


def rain_samples(seconds=LOOP_S):
    rng = random.Random(11)
    n = int(seconds * RATE)
    base = _pinkish_noise(rng, n)
    out = []
    for i, v in enumerate(base):
        # patter: sparse short droplet ticks
        patter = 0.0
        idx = i % 733
        if idx in (0, 211, 407, 590):
            patter = 0.35 * math.sin(2 * math.pi * 1400 * (idx / RATE)) * math.exp(-idx / 90.0)
        out.append(v * 0.55 + patter)
    return _normalize(_seamless(out))


def fire_samples(seconds=LOOP_S):
    rng = random.Random(23)
    n = int(seconds * RATE)
    base = _pinkish_noise(rng, n, brown=True)
    out = [v * 0.5 for v in base]
    # crackles: random decaying pops
    t = 0
    while t < n:
        t += rng.randrange(int(0.05 * RATE), int(0.5 * RATE))
        if t >= n:
            break
        amp = rng.uniform(0.25, 0.8)
        decay = rng.randrange(30, 220)
        for j in range(decay):
            if t + j < n:
                out[t + j] += amp * rng.uniform(-1, 1) * math.exp(-j / decay * 3)
            # (pop added)
    return _normalize(_seamless(out))


def brown_samples(seconds=LOOP_S):
    rng = random.Random(37)
    n = int(seconds * RATE)
    return _normalize(_seamless(_pinkish_noise(rng, n, brown=True)))


def crickets_samples(seconds=LOOP_S):
    rng = random.Random(41)
    n = int(seconds * RATE)
    out = [0.0] * n
    freq = 4200.0
    # chirp trains with gaps, phase-continuous inside each train
    t = 0
    while t < n:
        train_len = int(rng.uniform(0.15, 0.4) * RATE)
        gap = int(rng.uniform(0.1, 0.5) * RATE)
        for j in range(train_len):
            if t + j >= n:
                break
            env = math.sin(math.pi * j / max(1, train_len))
            am = 0.55 + 0.45 * math.sin(2 * math.pi * 22 * (j / RATE))
            out[t + j] += 0.16 * env * am * math.sin(2 * math.pi * freq * (j / RATE))
        t += train_len + gap
    return _normalize(_seamless(out))


def chimes_samples(seconds=LOOP_S):
    rng = random.Random(53)
    n = int(seconds * RATE)
    out = [0.0] * n
    scale = [523.25, 587.33, 659.25, 783.99, 880.0, 1046.5]
    t = int(0.2 * RATE)
    while t < n:
        f = rng.choice(scale)
        dur = int(rng.uniform(0.8, 1.8) * RATE)
        for j in range(dur):
            if t + j >= n:
                break
            u = j / RATE
            env = math.exp(-u * 2.2)
            out[t + j] += 0.22 * env * (math.sin(2 * math.pi * f * u) +
                                        0.4 * math.sin(2 * math.pi * f * 2.76 * u))
        t += int(rng.uniform(0.4, 1.4) * RATE)
    return _normalize(_seamless(out))


_SYNTH = {"rain": rain_samples, "fire": fire_samples, "brown": brown_samples,
          "crickets": crickets_samples, "chimes": chimes_samples}


def layer_samples(name, seconds=LOOP_S):
    return _SYNTH[name](seconds)


def wav_file_bytes(samples):
    import io, struct, wave
    buf = io.BytesIO()
    ints = [int(max(-32767, min(32767, round(s * 32767)))) for s in samples]
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(RATE)
        wf.writeframes(struct.pack(f"<{len(ints)}h", *ints))
    return buf.getvalue()


def ensure_soundscape_cache(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    paths = {}
    for name in LAYERS:
        path = os.path.join(cache_dir, f"amb_{name}.wav")
        if not os.path.exists(path):
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(wav_file_bytes(layer_samples(name)))
            os.replace(tmp, path)
        paths[name] = path
    return paths


class SoundscapePlayer:
    """Per-layer looping QSoundEffects with master + layer gains."""

    def __init__(self, cache_dir=None, master_enabled=False, volumes=None):
        self.enabled = False
        self.master = bool(master_enabled)
        self.volumes = {k: 0.5 for k in LAYERS}
        if volumes:
            for k, v in volumes.items():
                if k in self.volumes:
                    self.volumes[k] = max(0.0, min(1.0, float(v)))
        self._effects = {}
        if cache_dir is None:
            return
        try:
            from PyQt6.QtGui import QGuiApplication
            if QGuiApplication.instance() is None:
                return
            from PyQt6.QtMultimedia import QSoundEffect
            from PyQt6.QtCore import QUrl
            paths = ensure_soundscape_cache(cache_dir)
            for name, path in paths.items():
                fx = QSoundEffect()
                fx.setSource(QUrl.fromLocalFile(os.path.abspath(path)))
                fx.setLoopCount(-1)  # infinite loop
                self._effects[name] = fx
            self.enabled = True
            self._apply()
        except Exception as e:
            logger.warning("soundscape unavailable (%s); running silent", e)
            self._effects = {}
            self.enabled = False

    def _apply(self):
        for name, fx in self._effects.items():
            fx.setVolume(self.volumes[name] * (0.9 if self.master else 0.0))

    def set_master(self, on):
        self.master = bool(on)
        self._apply()
        if self.master:
            for fx in self._effects.values():
                if not fx.isPlaying():
                    fx.play()
        else:
            for fx in self._effects.values():
                fx.stop()

    def set_volume(self, layer, v):
        if layer not in self.volumes:
            return
        self.volumes[layer] = max(0.0, min(1.0, float(v)))
        if layer in self._effects:
            self._effects[layer].setVolume(self.volumes[layer] * (0.9 if self.master else 0.0))

    def close(self):
        for fx in self._effects.values():
            try:
                fx.stop()
            except Exception:
                logger.debug("soundscape stop failed", exc_info=True)
        self._effects.clear()
        self.enabled = False
