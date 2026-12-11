"""Spring-damper motion primitives + jump phase curves.

Springs use semi-implicit Euler with internal substepping (max 1/240 s)
so they stay stable for any frame dt.  Pure math — no Qt — so the
physics is unit-testable headlessly.
"""
from __future__ import annotations
import math

MAX_DT = 0.05


def clamp_dt(dt):
    try:
        d = float(dt)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(MAX_DT, d)) if math.isfinite(d) else 0.0


class Spring1D:
    """Damped harmonic oscillator: x'' = -k(x-target) - c x'."

    damping_ratio < 1 oscillates with overshoot; =1 critically damped.
    """

    def __init__(self, stiffness=120.0, damping_ratio=0.7, x=0.0, v=0.0):
        self.k = float(stiffness)
        self.zeta = float(damping_ratio)
        self.c = 2.0 * self.zeta * math.sqrt(self.k) if self.k > 0 else 0.0
        self.x = float(x)
        self.v = float(v)

    def step(self, dt, target=0.0):
        dt = clamp_dt(dt)
        if dt <= 0:
            return self.x
        steps = max(1, int(math.ceil(dt / (1 / 240))))
        h = dt / steps
        for _ in range(steps):
            a = -self.k * (self.x - target) - self.c * self.v
            self.v += a * h
            self.x += self.v * h
        return self.x

    def impulse(self, dv):
        self.v += float(dv)


class Spring2D:
    def __init__(self, stiffness=120.0, damping_ratio=0.7):
        self.x = Spring1D(stiffness, damping_ratio)
        self.y = Spring1D(stiffness, damping_ratio)

    def step(self, dt, tx=0.0, ty=0.0):
        return self.x.step(dt, tx), self.y.step(dt, ty)


def tilt_from_velocity(vx, vy=0.0, max_tilt=18.0):
    """Drag pendulum tilt (degrees) trailing horizontal drag velocity."""
    return max(-max_tilt, min(max_tilt, vx * 0.035 + vy * 0.006))


def jump_pose(u, duration=0.8):
    """Anticipation -> stretch -> apex tuck -> landing squash curve.

    u = seconds since the jump began.  Returns (height_px, sy) where
    sy is the vertical squash factor (volume-preserving sx=1/sqrt(sy)
    is applied by the renderer)."""
    if u < 0:
        u = 0.0
    anticipate_end = 0.18
    apex_end = 0.45
    land_start = 0.62
    if u < anticipate_end:                      # crouch down first
        k = u / anticipate_end
        return 0.0, 1.0 - 0.16 * k
    if u < apex_end:                            # explosive stretch upward
        k = (u - anticipate_end) / (apex_end - anticipate_end)
        height = 36.0 * math.sin(k * math.pi * 0.62)
        return height, 1.0 + 0.18 * math.sin(k * math.pi * 0.5)
    if u < land_start:                          # apex tuck, beginning descent
        k = (u - apex_end) / (land_start - apex_end)
        height = 36.0 * (1.0 - 0.35 * k)
        return height, 1.05 - 0.08 * k
    # landing: height back to 0 quickly, squash decays with a wobble
    k = u - land_start
    height = max(0.0, 36.0 * 0.65 * (1.0 - k / 0.16)) if k < 0.16 else 0.0
    sy = 1.0 - 0.14 * math.exp(-k * 7.0) * math.cos(k * 26.0)
    return height, sy
