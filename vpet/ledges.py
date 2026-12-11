"""Window ledge detection for perching (Shimeji-style).

Pure filtering/geometry helpers operate on plain candidate dicts so the
logic is unit-testable anywhere.  The Win32 provider (EnumWindows +
DwmGetWindowAttribute EXTENDED_FRAME_BOUNDS/CLOAKED) is the only
platform-specific part; on Linux/macOS it reports unavailable and every
pet simply stays on the floor (clean no-op fallback).
"""
from __future__ import annotations
import logging, math, os, sys
from dataclasses import dataclass

logger = logging.getLogger(__name__)

_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                  "DVFound", "Windows.UI.Core.CoreWindow"}


@dataclass(frozen=True)
class Ledge:
    hwnd: int
    x: int
    y: int            # top edge (the surface pets stand on)
    w: int
    h: int
    z: int = 0        # 0 = topmost in z-order
    title: str = ""

    @property
    def right(self): return self.x + self.w - 1

    @property
    def bottom(self): return self.y + self.h - 1

    @property
    def rect(self): return (self.x, self.y, self.w, self.h)

    def contains(self, px, py):
        return self.x <= px <= self.right and self.y <= py <= self.bottom

    def moved_distance(self, other):
        return math.hypot(self.x - other.x, self.y - other.y) if other else 99999.0


def _intersects_screen(rect, bounds_list):
    x, y, w, h = rect
    for (l, t, r, b) in bounds_list:
        if x <= r and x + w - 1 >= l and y <= b and y + h - 1 >= t:
            return True
    return False


def filter_candidates(cands, own_pid, bounds_list, min_w=180, min_h=90):
    """Turn raw window candidates into usable top-edge ledges.

    Excludes: our own process, invisible/cloaked/minimized windows, tool
    windows, shell/desktop classes, tiny popups, and windows that don't
    intersect any real screen.  Z-order from EnumWindows is preserved.
    """
    out = []
    for i, c in enumerate(cands):
        if c.get("pid") == own_pid:
            continue
        if not c.get("visible") or c.get("cloaked") or c.get("minimized") or c.get("tool"):
            continue
        if c.get("cls") in _SHELL_CLASSES:
            continue
        rect = c.get("rect")
        if not rect:
            continue
        x, y, w, h = rect
        if w < min_w or h < min_h:
            continue
        if bounds_list and not _intersects_screen(rect, bounds_list):
            continue
        out.append(Ledge(int(c.get("hwnd", 0)), int(x), int(y), int(w), int(h),
                         z=i, title=str(c.get("title", ""))))
    return out


def is_occluded(ledge, ledges, px, py):
    """True if a higher-z window covers this point of `ledge`."""
    for other in ledges:
        if other.hwnd != ledge.hwnd and other.z < ledge.z and other.contains(px, py):
            return True
    return False


def nearest_ledge(ledges, cx, cy, max_dx=560, max_dy_below=460, max_dy_above=1400):
    """Closest ledge whose top edge is near (cx, cy).  Window tops are
    typically most of a screen height above a floor-standing pet, so the
    upward reach is generous; downward (diving to a lower ledge) is not."""
    best, best_score = None, None
    for lg in ledges:
        dx = 0 if lg.x <= cx <= lg.right else min(abs(cx - lg.x), abs(cx - lg.right))
        dy = lg.y - cy
        if dx > max_dx or dy < -max_dy_above or dy > max_dy_below:
            continue
        score = dx + abs(dy) * 0.35 + (60 if dy < -80 else 0)
        if best_score is None or score < best_score:
            best, best_score = lg, score
    return best


def usable_ledges(ledges, bounds_list, clearance=110):
    """Ledges with enough headroom above the top edge (a maximized
    window's top edge sits at the screen top — nothing can stand there).
    The ledge's top edge must overlap some screen's x-range (wide windows
    spanning monitors count even if their centre is off-glass)."""
    out = []
    for lg in ledges:
        for (l, t, r, b) in bounds_list:
            if lg.x <= r and lg.right >= l and lg.y >= t + clearance and lg.y <= b:
                out.append(lg)
                break
    return out


def ledge_by_hwnd(ledges, hwnd):
    for lg in ledges:
        if lg.hwnd == hwnd:
            return lg
    return None


def rapid_move(old, new, dt_s, max_speed=700.0):
    """True if a window teleported/jumped implausibly fast between polls."""
    if old is None or new is None:
        return True
    if dt_s <= 0:
        return new.moved_distance(old) > 1
    return new.moved_distance(old) / dt_s > max_speed


# ================================================================ Win32
class Win32LedgeProvider:
    """EnumWindows + DWM frame bounds on Windows; no-op elsewhere."""

    def __init__(self):
        self.available = sys.platform.startswith("win")
        self._user32 = None
        self._dwmapi = None
        if self.available:
            try:
                import ctypes
                self._user32 = ctypes.windll.user32
                self._dwmapi = ctypes.windll.dwmapi
            except Exception as e:
                logger.warning("ledge provider unavailable: %s", e)
                self.available = False

    def snapshot(self, bounds_list):
        if not self.available:
            return []
        try:
            cands = self._enumerate()
        except Exception:
            logger.exception("window enumeration failed")
            return []
        return filter_candidates(cands, os.getpid(), bounds_list)

    def _enumerate(self):
        import ctypes
        from ctypes import wintypes

        class RECT(ctypes.Structure):
            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                        ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

        user32, dwmapi = self._user32, self._dwmapi
        results = []
        ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                if user32.IsIconic(hwnd):
                    return True
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == os.getpid():
                    return True
                exstyle = user32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
                if exstyle & 0x80:  # WS_EX_TOOLWINDOW
                    return True
                # cloaked (UWP/background suspended surfaces)
                cloaked = wintypes.DWORD(0)
                dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
                if cloaked.value:
                    return True
                frame = RECT()
                hr = dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(frame),  # EXTENDED_FRAME_BOUNDS
                                                  ctypes.sizeof(frame))
                if hr == 0:
                    rect = (frame.left, frame.top, frame.right - frame.left, frame.bottom - frame.top)
                else:
                    r2 = RECT()
                    if not user32.GetWindowRect(hwnd, ctypes.byref(r2)):
                        return True
                    rect = (r2.left, r2.top, r2.right - r2.left, r2.bottom - r2.top)
                buf = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, buf, 256)
                results.append(dict(hwnd=int(hwnd), pid=int(pid.value), rect=rect,
                                    visible=True, cloaked=False, minimized=False,
                                    tool=False, cls=buf.value, title=""))
            except Exception:
                logger.debug("skipping window in enumeration", exc_info=True)
            return True

        user32.EnumWindows(ENUMPROC(cb), 0)
        return results


def make_provider():
    return Win32LedgeProvider()
