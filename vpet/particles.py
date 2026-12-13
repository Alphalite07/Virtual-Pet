"""Per-pet particle system: hearts, notes, Zzz, dust, crumbs, bubbles,
confetti, pops and speed lines — capped, allocation-light, dt-driven.

Coordinates are pet-local fractions (0..1 across the pet window) so the
system survives window resizing; velocities are fractions/second.
"""
from __future__ import annotations
import math, random, time
from dataclasses import dataclass, field

try:
    from PyQt6.QtCore import QRectF, Qt, QPointF
    from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen
except Exception:  # pragma: no cover
    Qt = None  # type: ignore

CONFETTI_COLORS = ["#6DA34D", "#E8A33D", "#E8735A", "#5BA3D9", "#B48AE0", "#F5D54D"]
CAP = 120


@dataclass
class Particle:
    kind: str
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    age: float = 0.0
    life: float = 1.2
    size: float = 10.0
    color: str = "#ffffff"
    text: str = ""
    rot: float = 0.0
    vr: float = 0.0
    seed: float = 0.0


class ParticleSystem:
    def __init__(self, rng=None):
        self.particles = []
        self.rng = rng or random.Random()

    def __len__(self):
        return len(self.particles)

    # ------------------------------------------------------------ spawning
    def spawn(self, kind, x, y, vx=0.0, vy=0.0, life=1.2, size=10.0,
              color="#ffffff", text="", vr=0.0):
        if len(self.particles) >= CAP:
            del self.particles[0]  # drop oldest — never unbounded
        self.particles.append(Particle(kind, float(x), float(y), float(vx), float(vy),
                                       0.0, float(life), float(size), color, text,
                                       self.rng.uniform(0, 6.28), float(vr),
                                       self.rng.uniform(0, 6.28)))
        return self.particles[-1]

    def hearts(self, n=4, x=0.5, y=0.42):
        for _ in range(n):
            self.spawn("heart", x + self.rng.uniform(-.18, .18), y + self.rng.uniform(-.08, .08),
                       vx=self.rng.uniform(-.03, .03), vy=self.rng.uniform(-.16, -.1),
                       life=self.rng.uniform(1.0, 1.5), size=self.rng.uniform(12, 17))

    def notes(self, n=2, x=0.62, y=0.3):
        for _ in range(n):
            self.spawn("note", x + self.rng.uniform(-.1, .1), y,
                       vx=self.rng.uniform(-.02, .05), vy=self.rng.uniform(-.14, -.09),
                       life=self.rng.uniform(1.2, 1.8), size=self.rng.uniform(12, 16),
                                               text="", vr=self.rng.uniform(-30, 30))

    def sparkles(self, n=5, x=0.5, y=0.4):
        for _ in range(n):
            self.spawn("sparkle", x + self.rng.uniform(-.3, .3), y + self.rng.uniform(-.15, .15),
                       vx=0, vy=self.rng.uniform(-.05, -.02),
                       life=self.rng.uniform(.6, 1.1), size=self.rng.uniform(9, 15), vr=20)

    def bubbles(self, n=6, x=0.5, y=0.45):
        for _ in range(n):
            self.spawn("bubble", x + self.rng.uniform(-.22, .22), y + self.rng.uniform(-.1, .05),
                       vx=self.rng.uniform(-.02, .02), vy=self.rng.uniform(-.1, -.05),
                       life=self.rng.uniform(1.0, 1.6), size=self.rng.uniform(5, 11))

    def sweat(self, n=2, x=0.68, y=0.28):
        for _ in range(n):
            self.spawn("sweat", x + self.rng.uniform(-.06, .1), y,
                       vx=self.rng.uniform(.03, .09), vy=self.rng.uniform(-.05, .02),
                       life=0.9, size=7)

    def dust(self, n=5, x=0.5, y=0.94):
        for _ in range(n):
            self.spawn("dust", x + self.rng.uniform(-.14, .14), y + self.rng.uniform(-.02, .01),
                       vx=self.rng.uniform(-.12, .12), vy=self.rng.uniform(-.09, -.03),
                       life=self.rng.uniform(.4, .8), size=self.rng.uniform(8, 15))

    def crumbs(self, n=3, x=0.74, y=0.66):
        for _ in range(n):
            self.spawn("crumb", x, y, vx=self.rng.uniform(-.08, .14),
                       vy=self.rng.uniform(-.04, .06), life=self.rng.uniform(.5, .9),
                       size=self.rng.uniform(3, 5), vr=self.rng.uniform(-160, 160))

    def zzz(self, x=0.66, y=0.18):
        self.spawn("z", x, y, vx=self.rng.uniform(.01, .04), vy=-.07,
                   life=2.4, size=11, text="z")

    def dream_bubble(self, x=0.78, y=0.42):
        self.spawn("dream", x, y, vx=0.01, vy=-.015, life=3.2, size=13)

    def confetti(self, n=16, x=0.5, y=0.25):
        for _ in range(n):
            self.spawn("confetti", x + self.rng.uniform(-.3, .3), y + self.rng.uniform(-.1, .1),
                       vx=self.rng.uniform(-.12, .12), vy=self.rng.uniform(-.22, -.08),
                       life=self.rng.uniform(1.2, 2.0), size=self.rng.uniform(5, 9),
                       color=self.rng.choice(CONFETTI_COLORS), vr=self.rng.uniform(-220, 220))

    def pop(self, text="!", x=0.72, y=0.16):
        self.spawn("pop", x, y, vx=0, vy=-.03, life=0.9, size=22, text=text)

    def speedline(self, x=0.1, y=0.5):
        self.spawn("speed", x, y, vx=-.9, vy=0, life=0.28, size=self.rng.uniform(26, 44))

    def ring(self, x=0.72, y=0.4, color="#7FB3D9"):
        self.spawn("ring", x, y, vx=0, vy=-0.01, life=0.9, size=8, color=color)

    def puff(self, x=0.8, y=0.58, color="#FFB37A", n=6):
        for _ in range(n):
            self.spawn("puff", x + self.rng.uniform(-.03, .03), y + self.rng.uniform(-.03, .03),
                       vx=self.rng.uniform(.05, .22), vy=self.rng.uniform(-.08, -.01),
                       life=self.rng.uniform(.6, 1.1), size=self.rng.uniform(5, 11),
                       color=color, vr=self.rng.uniform(-40, 40))

    # ------------------------------------------------------------ simulation
    def update(self, dt):
        if dt <= 0:
            return
        alive = []
        for p in self.particles:
            p.age += dt
            if p.age >= p.life:
                continue
            if p.kind == "sweat":
                p.vy += 0.55 * dt
            elif p.kind in ("snow", "petal", "leaf"):
                p.vy = min(p.vy + 0.06 * dt, 0.055)
                p.x += math.sin(p.seed + p.age * 2.0) * 0.03 * dt
            elif p.kind == "crumb":
                p.vy += 0.5 * dt
            elif p.kind == "confetti":
                p.vy = min(p.vy + 0.25 * dt, 0.16)
                p.x += math.sin(p.seed + p.age * 6) * 0.05 * dt
            elif p.kind == "heart":
                p.vx *= math.exp(-1.5 * dt)
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.rot += p.vr * dt
            alive.append(p)
        self.particles = alive

    # ------------------------------------------------------------ drawing
    def draw(self, painter, w, h):
        if Qt is None:
            return
        for p in self.particles:
            u = p.age / p.life if p.life > 0 else 1.0
            alpha = int(235 * min(1.0, u * 6) * max(0.0, 1.0 - u))
            if alpha <= 2:
                continue
            x, y = p.x * w, p.y * h
            if p.kind == "heart":
                s = max(3.0, float(p.size) * 0.34)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(232, 84, 120, alpha)))
                painter.drawEllipse(QPointF(x - s * 0.45, y - s * 0.35), s * 0.62, s * 0.62)
                painter.drawEllipse(QPointF(x + s * 0.45, y - s * 0.35), s * 0.62, s * 0.62)
                painter.drawPolygon([QPointF(x - s, y - s * 0.1),
                                     QPointF(x + s, y - s * 0.1),
                                     QPointF(x, y + s * 1.2)])
            elif p.kind == "note":
                painter.save(); painter.translate(x, y)
                painter.rotate(math.sin(p.age * 3 + p.seed) * 14)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(110, 140, 200, alpha)))
                r = max(2.5, float(p.size) * 0.20)
                painter.drawEllipse(QPointF(-r, 0.0), r, r * 0.82)
                pen = painter.pen(); pen.setColor(QColor(110, 140, 200, alpha))
                pen.setWidthF(1.6); painter.setPen(pen)
                painter.drawLine(QPointF(0.0, 0.0), QPointF(0.0, -r * 3.4))
                painter.drawLine(QPointF(0.0, -r * 3.4), QPointF(r * 1.9, -r * 2.6))
                painter.restore()
            elif p.kind == "sparkle":
                s = max(3.0, float(p.size) * 0.30)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(245, 197, 66, alpha)))
                painter.drawPolygon([QPointF(x, y - s), QPointF(x + s * 0.28, y - s * 0.28),
                                     QPointF(x + s, y), QPointF(x + s * 0.28, y + s * 0.28),
                                     QPointF(x, y + s), QPointF(x - s * 0.28, y + s * 0.28),
                                     QPointF(x - s, y), QPointF(x - s * 0.28, y - s * 0.28)])
            elif p.kind == "z":
                sz = int(p.size * (0.8 + u * 0.9))
                painter.setFont(QFont("Segoe UI", max(8, sz), QFont.Weight.Bold))
                painter.setPen(QColor(122, 166, 217, alpha))
                sway = math.sin(p.age * 2.2 + p.seed) * 5
                painter.drawText(QPointF(x + sway, y), "z")
            elif p.kind == "sweat":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(110, 180, 240, alpha)))
                painter.drawPolygon([QPointF(x, y - 7), QPointF(x - 4, y + 1), QPointF(x + 4, y + 1)])
                painter.drawEllipse(QPointF(x, y + 2), 4.2, 3.8)
            elif p.kind == "dust":
                r = p.size * (0.6 + u * 1.5)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(214, 196, 170, int(alpha * 0.5))))
                painter.drawEllipse(QPointF(x, y), r, r * 0.62)
            elif p.kind == "crumb":
                painter.save(); painter.translate(x, y); painter.rotate(p.rot)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(176, 138, 90, alpha)))
                painter.drawRect(QRectF(-p.size / 2, -p.size / 2, p.size, p.size * 0.8))
                painter.restore()
            elif p.kind == "bubble":
                r = p.size * (0.7 + u * 0.5)
                painter.setPen(QPen(QColor(140, 190, 235, alpha), 1.3))
                painter.setBrush(QBrush(QColor(190, 225, 250, alpha // 3)))
                painter.drawEllipse(QPointF(x, y - p.age * 8), r, r)
            elif p.kind == "dream":
                r = p.size * (1.0 + u * 1.8)
                wob = math.sin(p.age * 2.4 + p.seed) * 2
                painter.setPen(QPen(QColor(170, 205, 240, int(alpha * 0.8)), 1.4))
                painter.setBrush(QBrush(QColor(210, 232, 252, int(alpha * 0.28))))
                painter.drawEllipse(QPointF(x + wob, y), r, r * 0.85)
            elif p.kind == "confetti":
                painter.save(); painter.translate(x, y); painter.rotate(p.rot % 360)
                c = QColor(p.color); c.setAlpha(alpha)
                painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QBrush(c))
                painter.drawRect(QRectF(-p.size / 2, -p.size / 4, p.size, p.size / 2))
                painter.restore()
            elif p.kind == "pop":
                grow = 1.0 + 0.5 * math.exp(-p.age * 7)
                painter.setFont(QFont("Segoe UI", int(p.size * grow), QFont.Weight.Bold))
                painter.setPen(QColor(232, 84, 60, alpha))
                painter.drawText(QPointF(x, y), p.text or "!")
            elif p.kind == "speed":
                painter.setPen(QPen(QColor(255, 255, 255, alpha), 2.0))
                painter.drawLine(QPointF(x - p.size, y), QPointF(x, y))
            elif p.kind == "ring":
                r = p.size + u * 30
                painter.setPen(QPen(QColor(p.color), 2.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(x, y), r, r * 0.72)
            elif p.kind == "puff":
                c = QColor(p.color); c.setAlpha(int(alpha * 0.75))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(c))
                r = p.size * (0.7 + u * 0.9)
                painter.drawEllipse(QPointF(x, y), r, r * 0.8)
            elif p.kind == "snow":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(255, 255, 255, alpha)))
                painter.drawEllipse(QPointF(x, y), p.size * 0.32, p.size * 0.32)
            elif p.kind in ("petal", "leaf"):
                painter.save(); painter.translate(x, y); painter.rotate(p.rot % 360)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(QColor(245, 183, 205, alpha) if p.kind == "petal"
                                        else QColor(232, 163, 61, alpha)))
                painter.drawEllipse(QPointF(0, 0), p.size * 0.55, p.size * 0.3)
                painter.restore()

    def seasonal(self, kind, x=0.5, y=0.05):
        colors = {"snow": "#FFFFFF", "petal": "#F5B7CD", "leaf": "#E8A33D", "sparkle": "#F5C542"}
        self.spawn(kind, x, self.rng.uniform(0.0, 0.2),
                   vx=self.rng.uniform(-0.02, 0.02), vy=self.rng.uniform(0.03, 0.05),
                   life=self.rng.uniform(4.0, 7.0), size=self.rng.uniform(6, 11),
                   color=colors.get(kind, "#FFFFFF"), vr=self.rng.uniform(-60, 60))
