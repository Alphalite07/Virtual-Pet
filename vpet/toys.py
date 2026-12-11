"""2D toy physics + laser pointer.

ToyBody is a pure circle-physics core (gravity, air drag, floor/wall/
ledge bounce with restitution, rolling friction + spin, sleep when
settled) driven by ItemWindow in pet_window.py.  LaserPointer is a
tiny click-through glowing dot that follows the cursor; pets react to
its position via the manager, and it exits cleanly on toggle/Esc/right
click (handled by the manager's app event filter).
"""
from __future__ import annotations
import logging, math, time
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

GRAVITY = 900.0


@dataclass
class ToyBody:
    x: float                      # centre
    y: float
    vx: float = 0.0
    vy: float = 0.0
    radius: float = 16.0
    restitution: float = 0.55     # bounce springiness
    gravity: float = GRAVITY
    air_drag: float = 0.12        # 1/s velocity damping in flight
    angle: float = 0.0            # degrees, for rolling spin rendering
    ang_vel: float = 0.0          # degrees/s
    asleep: bool = False
    on_surface: bool = False
    _rest_time: float = field(default=0.0, repr=False)

    @classmethod
    def at(cls, x, y, vx=0.0, vy=0.0, kind="toy"):
        b = cls(x=x, y=y, vx=vx, vy=vy)
        if kind == "toy":
            b.restitution = 0.62
        elif kind == "food":
            b.restitution = 0.32
        elif kind == "water":
            b.restitution = 0.15
        if vx == 0 and vy == 0:
            b.asleep = True
        return b

    @property
    def speed(self):
        return math.hypot(self.vx, self.vy)

    def kick(self, dvx, dvy):
        """Momentum transfer (e.g. a pet pounce/bat)."""
        self.vx += dvx
        self.vy += dvy
        self.ang_vel += dvx * 2.2
        self.asleep = False
        self._rest_time = 0.0

    def step(self, dt, floor_y=None, left=None, right=None, solids=()):
        """Advance dt seconds.  solids: iterable of (x, y, w, h) rects
        (window ledges etc).  floor_y/left/right: screen bounds."""
        if self.asleep or dt <= 0:
            return
        r = self.radius
        if not self.on_surface:
            self.vy += self.gravity * dt
            drag = math.exp(-self.air_drag * dt)
            self.vx *= drag
            self.vy *= drag ** 0.35
        else:
            # rolling friction on the surface
            self.vx *= math.exp(-2.4 * dt)
            self.vy = 0.0
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.on_surface = False

        # walls
        if left is not None and self.x - r < left:
            self.x = left + r
            self.vx = abs(self.vx) * self.restitution
        if right is not None and self.x + r > right:
            self.x = right - r
            self.vx = -abs(self.vx) * self.restitution

        # solid rects (circle vs AABB, resolve along the smallest axis)
        hit_ground = False
        for (sx, sy, sw, sh) in solids:
            cx = max(sx, min(sx + sw, self.x))
            cy = max(sy, min(sy + sh, self.y))
            dx, dy = self.x - cx, self.y - cy
            d2 = dx * dx + dy * dy
            if d2 >= (r + 1.0) * (r + 1.0):
                continue
            if d2 > 1e-9:
                d = math.sqrt(d2)
                nx, ny = dx / d, dy / d
                push = max(0.0, r - d)  # exact-touching counts as contact, no push
                self.x += nx * push
                self.y += ny * push
            else:  # centre inside rect: push up
                nx, ny = 0.0, -1.0
                self.y = sy - r
            vn = self.vx * nx + self.vy * ny
            if vn < 0:
                bounce = self.restitution if -vn > 55 else 0.0
                self.vx -= (1 + bounce) * vn * nx
                self.vy -= (1 + bounce) * vn * ny
                # tangential friction so balls grip and roll on bounce
                tx, ty = -ny, nx
                vt = self.vx * tx + self.vy * ty
                self.vx -= tx * vt * 0.18
                self.vy -= ty * vt * 0.18
            if ny < -0.6:  # landed on top of the rect
                hit_ground = True
                self.ang_vel = self.vx / max(r, 1) * 57.2958 * 0.8

        # screen floor
        if floor_y is not None and self.y + r >= floor_y:
            self.y = floor_y - r
            if self.vy > 55:
                self.vy = -self.vy * self.restitution
                self.vx *= 0.82
                self.ang_vel = self.vx / max(r, 1) * 57.2958 * 0.8
            else:
                self.vy = 0.0
            hit_ground = True

        self.on_surface = hit_ground
        # rolling spin follows ground speed; free spin decays in air
        if hit_ground:
            target_spin = self.vx / max(r, 1) * 57.2958
            self.ang_vel += (target_spin - self.ang_vel) * min(1.0, dt * 10)
        else:
            self.ang_vel *= math.exp(-0.6 * dt)
        self.angle = (self.angle + self.ang_vel * dt) % 360.0

        # settle: slow + grounded for a beat -> asleep (timers can stop)
        if hit_ground and self.speed < 26 and abs(self.vy) < 1:
            self._rest_time += dt
            self.vx *= math.exp(-6 * dt)
            if self._rest_time > 0.12:
                self.asleep = True
                self.vx = self.vy = self.ang_vel = 0.0
        else:
            self._rest_time = 0.0


def _read_exit_keys():
    """Currently-down exit keys (Esc/VK_RBUTTON) via Win32 async poll.
    Empty set off-Windows (tray/menu toggles still work there)."""
    import sys
    if not sys.platform.startswith("win"):
        return set()
    try:
        import ctypes
        user32 = ctypes.windll.user32
        return {vk for vk in (0x1B, 0x02) if user32.GetAsyncKeyState(vk) & 0x8000}
    except Exception:
        logger.debug("laser exit poll failed", exc_info=True)
        return set()


def _rising_exit(prev, cur):
    """Rising-edge detection: only a key/button that went down AFTER the
    baseline counts — a still-held right-click from the context menu used
    to toggle the laser on must not cancel it on frame 1."""
    return bool(cur - prev)


def _global_exit_pressed(prev=None):
    return _rising_exit(prev or set(), _read_exit_keys())


# ================================================================ laser pointer
try:
    from PyQt6.QtCore import Qt, QTimer, QPoint
    from PyQt6.QtGui import QBrush, QColor, QCursor, QPainter, QRadialGradient
    from PyQt6.QtWidgets import QWidget

    class LaserPointer(QWidget):
        """Tiny glowing red dot tracking the cursor.  Click-through,
        focus-less, always-on-top; stop() tears down its timer+window."""

        def __init__(self):
            super().__init__(None, Qt.WindowType.FramelessWindowHint
                             | Qt.WindowType.WindowStaysOnTopHint
                             | Qt.WindowType.Tool
                             | Qt.WindowType.WindowTransparentForInput
                             | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.setFixedSize(30, 30)
            self.active = False
            self._exit_prev = set()
            self.on_exit = None  # manager callback when Esc/right-click ends the show
            self._t0 = time.monotonic()
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._follow)

        @property
        def pos(self):
            c = QCursor.pos()
            return (float(c.x()), float(c.y()))

        def start(self):
            if self.active:
                return
            self.active = True
            self._t0 = time.monotonic()
            self._exit_prev = _read_exit_keys()  # baseline: held buttons don't count
            self._follow()
            self.show()
            self._timer.start(33)  # cursor-chase cadence matches pet ticks

        def stop(self):
            self.active = False
            self._timer.stop()
            self.hide()

        def _follow(self):
            if not self.active:
                return
            cur = _read_exit_keys()
            if _rising_exit(self._exit_prev, cur):
                cb = getattr(self, "on_exit", None)
                self.stop()
                if cb is not None:
                    cb()
                return
            self._exit_prev = cur
            c = QCursor.pos()
            self.move(c.x() - 15, c.y() - 15)
            self.update()

        def paintEvent(self, _):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pulse = 0.82 + 0.18 * math.sin((time.monotonic() - self._t0) * 9)
            grad = QRadialGradient(15, 15, 13)
            grad.setColorAt(0.0, QColor(255, 90, 70, int(230 * pulse)))
            grad.setColorAt(0.35, QColor(255, 30, 20, int(150 * pulse)))
            grad.setColorAt(1.0, QColor(255, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(grad))
            p.drawEllipse(15, 15, 13, 13)
            p.setBrush(QBrush(QColor(255, 235, 225)))
            p.drawEllipse(QPoint(15, 15), 2, 2)
            p.end()
except Exception:  # QtMultimedia/widgets unavailable in exotic envs: no laser
    LaserPointer = None  # type: ignore
