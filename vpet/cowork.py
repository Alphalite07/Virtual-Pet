"""Co-Working Mode: privacy-safe activity pulse detection.

The platform reader collapses ALL character keys into one transient
"CHAR" token (plus CTRL/SHIFT tokens and an "S" token used only to
recognise Ctrl+S save pulses).  Never stored, never logged: the
detector keeps only timestamps of pulses, counts, and rates.
"""
from __future__ import annotations
import logging, sys, time
from collections import deque

logger = logging.getLogger(__name__)


class PulseDetector:
    """Turns raw down-key token sets into activity pulses.

    Tokens are ephemeral: CHAR (any letter/digit/space), CTRL, SHIFT,
    S (only to spot Ctrl+S), CLICK (mouse buttons).  Nothing about
    *what* was typed is retained — only pulse timestamps/counts.
    """

    def __init__(self, stretch_after_s=3000.0, work_minute_s=60.0):
        self._pulses = deque()          # timestamps only
        self._prev = set()
        self._save_pulses = 0
        self._active_since = None       # start of current continuous activity stretch
        self._last_active_t = None
        self._work_minutes = 0
        self._work_progress = 0.0
        self._stretch_fired_for = None  # active_since value already nagged for
        self.stretch_after_s = float(stretch_after_s)
        self.work_minute_s = float(work_minute_s)
        self.on_save = None             # callback()
        self.on_work_minute = None      # callback()
        self.on_stretch_reminder = None  # callback()

    # ------------------------------------------------------------ derived stats
    @property
    def save_count(self):
        return self._save_pulses

    @property
    def work_minutes(self):
        return self._work_minutes

    def rate(self, now=None, window=2.0):
        now = time.time() if now is None else now
        while self._pulses and now - self._pulses[0] > window:
            self._pulses.popleft()
        return len(self._pulses) / window if window else 0.0

    def active_seconds(self, now=None):
        now = time.time() if now is None else now
        if self._active_since is None:
            return 0.0
        return now - self._active_since

    def reset_stretch_clock(self):
        self._active_since = None
        self._last_active_t = None
        self._stretch_fired_for = None

    # ------------------------------------------------------------ ingestion
    def feed(self, down_tokens, now=None):
        """Feed one poll's down-token set.  Returns pulses counted now."""
        now = time.time() if now is None else now
        cur = set(down_tokens)
        rose = cur - self._prev
        pulses = 0
        if rose - {"CTRL", "SHIFT"}:
            pulses += len(rose - {"CTRL", "SHIFT"})
        # Ctrl+S save pulse: CTRL held and S freshly down
        if "CTRL" in cur and "S" in rose:
            self._save_pulses += 1
            if self.on_save:
                self.on_save()
        self._prev = cur
        for _ in range(pulses):
            self._pulses.append(now)
        if pulses:
            if self._active_since is None or (
                    self._last_active_t is not None and now - self._last_active_t > 30):
                self._active_since = now
                self._stretch_fired_for = None
                self._work_progress = 0.0
            self._last_active_t = now
            self._work_progress += pulses / 3.0  # ~3 pulses/sec of typing ≈ 1s credited
            while self._work_progress >= self.work_minute_s:
                self._work_progress -= self.work_minute_s
                self._work_minutes += 1
                if self.on_work_minute:
                    self.on_work_minute()
            if (self._active_since is not None
                    and now - self._active_since >= self.stretch_after_s
                    and self._stretch_fired_for != self._active_since):
                self._stretch_fired_for = self._active_since
                if self.on_stretch_reminder:
                    self.on_stretch_reminder()
        return pulses


def read_down_tokens():
    """Windows: collapse character keys to CHAR; modifiers/S token only.
    Other platforms: no polling (empty set)."""
    if not sys.platform.startswith("win"):
        return set()
    try:
        import ctypes
        u = ctypes.windll.user32
        def down(vk):
            return bool(u.GetAsyncKeyState(vk) & 0x8000)
        out = set()
        if down(0x11):
            out.add("CTRL")
        if down(0x10):
            out.add("SHIFT")
        if down(0x53):  # S — only so Ctrl+S can be recognised, never stored
            out.add("S")
        if down(0x20) or any(down(vk) for vk in range(0x30, 0x5B)):
            out.add("CHAR")
        if down(0x01) or down(0x02):
            out.add("CLICK")
        return out
    except Exception:
        logger.debug("cowork poll failed", exc_info=True)
        return set()


class CoworkService:
    """Owns the detector + optional poll timer.  Enabled = opt-in."""

    def __init__(self, on_save=None, on_work_minute=None, on_stretch=None,
                 stretch_after_s=3000.0):
        self.detector = PulseDetector(stretch_after_s=stretch_after_s)
        self.detector.on_save = on_save
        self.detector.on_work_minute = on_work_minute
        self.detector.on_stretch_reminder = on_stretch
        self.enabled = False
        self._timer = None

    def rate(self):
        return self.detector.rate() if self.enabled else 0.0

    def poll_once(self):
        if self.enabled:
            return self.detector.feed(read_down_tokens())
        return 0

    def start(self, qtimer_parent=None):
        self.enabled = True
        if self._timer is None and qtimer_parent is not None:
            from PyQt6.QtCore import QTimer
            self._timer = QTimer(qtimer_parent)
            self._timer.timeout.connect(self.poll_once)
            self._timer.setInterval(90)
        if self._timer is not None:
            self._timer.start()

    def stop(self):
        self.enabled = False
        if self._timer is not None:
            self._timer.stop()
        self.detector.reset_stretch_clock()
