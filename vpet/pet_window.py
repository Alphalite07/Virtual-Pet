"""Transparent always-on-top desktop pet windows + world items (food/toys).

Each pet is its own frameless, translucent, always-on-top window that
roams the union of all monitors (mostly along the bottom edge, like a
real desktop pet), can be dragged, petted, fed via dropped items, and
driven by the PetBrain state machine.
"""
from __future__ import annotations
import math, os, random, time
from PyQt6.QtCore import Qt, QTimer, QPoint, QPointF, QRectF
from PyQt6.QtGui import QBrush, QColor, QCursor, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from .data import BREED_BY_ID, FAMILIES, FOOD_ICONS, TOY_ICONS
from .behavior import PetBrain
from .renderer import CANVAS_W, CANVAS_H, GROUND_Y, draw_pet, render_pixmap

TICK_MS = 33


class ItemWindow(QWidget):
    """A piece of food / toy dropped on the desktop for a pet to find."""
    def __init__(self, kind, name, icon, pos, vel=(0, 0)):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.kind, self.name, self.icon = kind, name, icon
        self.setFixedSize(64, 64)
        self.xf, self.yf = float(pos[0]), float(pos[1])
        self.vx, self.vy = vel
        self.born = time.monotonic()
        self.settled = vel == (0, 0)
        self.consumed = False
        self._timer = QTimer(self); self._timer.timeout.connect(self._step); self._timer.start(TICK_MS)
        self._apply()

    def center(self): return QPointF(self.xf + 32, self.yf + 32)

    def _apply(self): self.move(int(self.xf), int(self.yf))

    def _step(self):
        age = time.monotonic() - self.born
        if self.consumed or age > 60:
            self.close(); self._timer.stop(); return
        if not self.settled:
            self.vy += 700 * (TICK_MS / 1000)
            self.xf += self.vx * (TICK_MS / 1000); self.yf += self.vy * (TICK_MS / 1000)
            scr = QApplication.screenAt(QPoint(int(self.xf + 32), int(self.yf + 32))) or QApplication.primaryScreen()
            geo = scr.availableGeometry()
            floor = geo.bottom() - height(self) + 1
            if self.yf >= floor:
                self.yf = floor
                if abs(self.vy) > 140: self.vy = -self.vy * 0.42; self.vx *= 0.7
                else: self.settled = True
            if not (geo.left() - 40 <= self.xf <= geo.right() + 40): self.vx *= -1
            self._apply()
        self.update()

    def bounce_happy(self):
        self.vx, self.vy = random.uniform(-60, 60), -260; self.settled = False

    def consume(self):
        self.consumed = True; self.close()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # shadow
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(QColor(0, 0, 0, 46)))
        p.drawEllipse(QPointF(32, 56), 20, 6)
        bob = 0 if self.settled else math.sin(time.monotonic() * 8) * 2
        p.setFont(QFont("Segoe UI Emoji", 30))
        p.setPen(QColor("#26221e"))
        if self.kind == "water":
            p.setFont(QFont("Segoe UI", 26)); p.drawText(QRectF(4, 14 + bob, 56, 36),
                                                         Qt.AlignmentFlag.AlignCenter, "🥣")
        else:
            p.drawText(QRectF(4, 12 + bob, 56, 38), Qt.AlignmentFlag.AlignCenter, self.icon)
        p.setFont(QFont("Segoe UI", 8)); p.setPen(QColor(80, 70, 60, 200))
        p.drawText(QRectF(0, 50, 64, 12), Qt.AlignmentFlag.AlignCenter, self.name)
        p.end()


def height(w): return w.height()


class PetWindow(QWidget):
    def __init__(self, manager, record):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.manager = manager
        self.record = record
        self.breed = BREED_BY_ID[record["breed_id"]]
        self.cfg = dict(record.get("cfg", {}))
        self.brain = PetBrain(self.breed, record.get("personality", "playful"), stats=record.get("stats"))
        if record.get("stats"):
            try: self.brain.apply_offline(max(0, time.time() - record.get("updated_at", time.time())))
            except Exception: pass
        self.rng = random.Random()
        self.name = record.get("name") or self.breed["name"]
        self.facing = 1
        self.particles = []          # (kind, x, y, born)
        self.bubble_text, self.bubble_until = "", 0
        self.target_item = None
        self.target_pet = None
        self.wander_target = None
        self.dragging = False; self._press = None; self._moved = False; self._last_pet_ts = 0
        self.click_through = False
        self.vy = 0.0; self.grounded = True
        self._last_sound = 0
        self._resize()
        # position
        scr = QApplication.primaryScreen(); geo = scr.availableGeometry()
        pos = record.get("pos")
        if pos:
            self._xf, self._yf = float(pos[0]), float(pos[1])
        else:
            self._xf = geo.right() - self.width() - 120 - self.rng.uniform(0, 200)
            self._yf = geo.bottom() - self.height() + 1
            self._yf = min(self._yf, geo.bottom() - self.height() + 1)
        self._apply_pos()
        self._timer = QTimer(self); self._timer.timeout.connect(self._tick); self._timer.start(TICK_MS)
        self._save_timer = QTimer(self); self._save_timer.timeout.connect(self._save); self._save_timer.start(15000)

    # ------------------------------------------------------------ geometry
    def _resize(self):
        fam = FAMILIES[self.breed["family"]]
        base = 168 * self.breed.get("scale", 1.0) * self.cfg.get("scale_mul", 1.0)
        base *= (1.25 if fam["body"] == "bird" else 1.0)
        base = max(54, min(base, 330))
        self.setFixedSize(int(base), int(base * CANVAS_H / CANVAS_W))

    def _apply_pos(self): self.move(int(self._xf), int(self._yf))

    def _screen_geo(self):
        c = QPoint(int(self._xf + self.width() / 2), int(self._yf + self.height() / 2))
        scr = QApplication.screenAt(c) or QApplication.primaryScreen()
        return scr.availableGeometry()

    def ground_y(self):
        return self._screen_geo().bottom() - self.height() + 1

    def center(self): return QPointF(self._xf + self.width() / 2, self._yf + self.height() / 2)

    def _save(self):
        if self.manager and hasattr(self.manager, "save_all"):
            self.manager.save_all()

    def to_record(self):
        r = dict(self.record)
        r.update(breed_id=self.breed["id"], name=self.name, personality=self.brain.personality,
                 cfg=self.cfg, stats=dict(self.brain.stats), pos=[int(self._xf), int(self._yf)],
                 updated_at=time.time())
        return r

    def apply_record(self, record):
        self.record = record
        self.breed = BREED_BY_ID[record["breed_id"]]
        self.cfg = dict(record.get("cfg", {}))
        self.name = record.get("name", self.name)
        self.brain = PetBrain(self.breed, record.get("personality", self.brain.personality),
                              stats=self.brain.stats)
        old_c = self.center()
        self._resize()
        self._xf, self._yf = old_c.x() - self.width() / 2, old_c.y() - self.height() / 2
        self._yf = min(self._yf, self.ground_y())
        self._apply_pos(); self.update()

    # ------------------------------------------------------------ effects
    def say(self, text, dur=2.2):
        self.bubble_text, self.bubble_until = text, time.monotonic() + dur

    def hearts(self, n=5):
        for _ in range(n):
            self.particles.append(("heart", self.rng.uniform(.3, .7), self.rng.uniform(.35, .55), time.monotonic()))

    def sparkles(self, n=6):
        for _ in range(n):
            self.particles.append(("sparkle", self.rng.uniform(.2, .8), self.rng.uniform(.25, .6), time.monotonic()))

    def bubbles(self, n=7):
        for _ in range(n):
            self.particles.append(("bubble", self.rng.uniform(.25, .75), self.rng.uniform(.3, .55), time.monotonic()))

    def play_sound(self, mood="happy"):
        now = time.monotonic()
        if now - self._last_sound < 0.8: return
        self._last_sound = now
        if self.manager and hasattr(self.manager, "play_sound"):
            self.manager.play_sound(self.breed["family"], mood)

    # ------------------------------------------------------------ behaviour
    def _others(self):
        if self.manager and hasattr(self.manager, "others_of"):
            return self.manager.others_of(self)
        return []

    def _nearest_other(self, maxd=420):
        best, bd = None, 1e9
        for o in self._others():
            d = (o.center() - self.center()).manhattanLength()
            if d < bd: best, bd = o, d
        return (best, bd) if bd <= maxd else (None, bd)

    def _ctx(self):
        other, od = self._nearest_other()
        cur = QCursor.pos()
        cdist = (QPointF(cur) - self.center()).manhattanLength()
        return dict(has_item=False, has_toy=False, has_other=other is not None,
                    cursor_dist=cdist, item_kind=None), other

    def _tick(self):
        dt = TICK_MS / 1000
        now = time.monotonic()
        ctx, other = self._ctx()
        was = self.brain.state
        # seeking an item overrides brain state with locomotion
        seeking = self.target_item is not None and not self.target_item.consumed and self.isVisible()
        if seeking and self.target_item is not None and time.monotonic() - self.target_item.born > 12:
            self.target_item = None; seeking = False
        if seeking:
            self.brain.state = "walk"
            self.brain.state_left = max(self.brain.state_left, 0.4)
            self.brain.tick_stats(dt)
            if self._arrived_at_item():
                self._reach_item()
        else:
            self.brain.advance(dt, ctx)
        if self.brain.state != was:
            self._on_enter_state(self.brain.state, other)
        if self.dragging:
            self.grounded = False
        else:
            self._move(dt, other)
        self.update()

    def _on_enter_state(self, state, other=None):
        fam = FAMILIES[self.breed["family"]]
        if state in ("walk", "run"):
            self.wander_target = self._pick_wander(state == "run")
        elif state == "follow_cursor":
            self.wander_target = None
        elif state == "chase_toy":
            self.wander_target = None  # targets last toy seen via target_item if set
            if self.target_item is None:
                self.brain.set_state("play")
        elif state == "chase_pet":
            self.target_pet = other or self._nearest_other()[0]
        elif state == "special":
            self.say(fam["sound"]); self.play_sound("happy")
        elif state == "sleep":
            self.say("💤", 1.5)
        elif state == "wake":
            self.say("…morning! ☀️", 1.8)
        elif state in ("jump", "play"):
            self.play_sound("excited")
        elif state == "eat":
            self.play_sound("eat")

    def _pick_wander(self, run=False):
        geo = self._screen_geo()
        margin = 30
        x = self.rng.uniform(geo.left() + margin, max(geo.left() + margin, geo.right() - self.width() - margin))
        fam = FAMILIES[self.breed["family"]]
        if fam.get("fly") and self.rng.random() < .45:
            y = self.rng.uniform(geo.top() + 60, geo.bottom() - self.height() - 160)
        else:
            y = geo.bottom() - self.height() + 1
        # bias towards nearby points so pets don't teleport across screens
        if abs(self._xf - x) > 900: x = self._xf + self.rng.uniform(-700, 700)
        x = max(geo.left(), min(x, geo.right() - self.width() + 1))
        return QPointF(x, y)

    def _desired_target(self, other):
        st = self.brain.state
        if st == "follow_cursor":
            c = QCursor.pos()
            off = 90 if self.facing > 0 else -90
            return QPointF(c.x() - off - self.width() / 2, self.ground_y())
        if st == "chase_pet" and self.target_pet is not None and not self.target_pet.isHidden():
            tc = self.target_pet.center()
            return QPointF(tc.x() - self.width() / 2 + (70 if tc.x() > self.center().x() else -70),
                           self.target_pet.ground_y())
        if self.target_item is not None and (st in ("chase_toy",) or self._seeking()):
            ic = self.target_item.center()
            return QPointF(ic.x() - self.width() / 2, ic.y() - self.height() / 2 + 6)
        if self.wander_target is not None and st in ("walk", "run"):
            return self.wander_target
        return None

    def _seeking(self):
        return self.target_item is not None and not self.target_item.consumed

    def _arrived_at_item(self):
        if not self.target_item: return False
        st = self.brain.state
        d = (self.center() - self.target_item.center()).manhattanLength()
        return d < 78

    def _reach_item(self):
        item = self.target_item
        self.target_item = None
        if item.kind == "water":
            self.brain.react_drank(); self.say("💧 glug glug", 1.6)
        elif item.kind == "toy":
            self.brain.set_state("play"); self.brain.stats["happiness"] = min(100, self.brain.stats["happiness"] + 12)
            self.brain.stats["energy"] = max(0, self.brain.stats["energy"] - 5)
            self.say("🎾 got it!", 1.6); self.hearts(3); self.play_sound("excited")
            item.consume(); return
        else:
            self.brain.react_fed(item.name); self.say(f"{item.name} — yum! 😋", 1.8)
        self.hearts(4); self.play_sound("eat")
        item.consume()

    def _move(self, dt, other):
        st = self.brain.state
        geo = self._screen_geo()
        ground = self.ground_y()
        speed_cfg = self.cfg.get("speed_mul", 1.0) * (self.manager.settings.get("global_speed", 1.0) if self.manager and hasattr(self.manager, "settings") else 1.0)
        base = 55 * FAMILIES[self.breed["family"]]["gait"] * speed_cfg
        if st in ("run", "chase_toy"): base *= 2.6
        elif st == "walk" or self._seeking(): base *= 1.35
        target = self._desired_target(other)
        if target is not None and st not in ("sleep", "sit", "eat", "drink", "picked"):
            dx, dy = target.x() - self._xf, target.y() - self._yf
            dist = math.hypot(dx, dy)
            if dist > 4:
                step = min(dist, base * dt)
                self._xf += dx / dist * step
                self._yf += dy / dist * step
                if dx > 4: self.facing = 1
                elif dx < -4: self.facing = -1
                self.grounded = abs(self._yf - ground) < 3
            else:
                if st in ("walk", "run"): self.brain.state_left = min(self.brain.state_left, 0.05)
                if st == "chase_pet":
                    self.brain.set_state("play"); self.hearts(2)
                    if self.target_pet: self.target_pet.brain.set_state("play"); self.target_pet.hearts(2)
                self.wander_target = None
        # gravity / ground settle (non-flying pets sink back to the floor)
        fam = FAMILIES[self.breed["family"]]
        if not fam.get("fly"):
            if self._yf < ground - 1 and st not in ("jump",):
                # gentle drift down except when flying target selected
                if target is None or abs(target.y() - ground) < 2:
                    self.vy += 900 * dt
                    self._yf += self.vy * dt
                    if self._yf >= ground:
                        self._yf = ground; self.vy = 0
                        if st == "picked": self.brain.set_state("idle", short=True)
            else:
                self.vy = 0
                if st == "jump":
                    self._yf = ground
        # facing idle pets look at nearby cursor
        if target is None and st in ("idle", "sit", "look_cursor", "petted", "groom"):
            cur = QCursor.pos()
            if abs(cur.x() - self.center().x()) < 360:
                self.facing = 1 if cur.x() >= self.center().x() else -1
        # clamp inside current screen (multi-monitor aware)
        self._xf = max(geo.left() - 20, min(self._xf, geo.right() - self.width() + 20))
        self._yf = max(geo.top() - 10, min(self._yf, geo.bottom() - self.height() + 10))
        self._apply_pos()

    # ------------------------------------------------------------ painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        # soft shadow under pet (shrinks when pet is high / jumping)
        gy = h - 8
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(0, 0, 0, 34)))
        p.drawEllipse(QPointF(w / 2, gy), w * .26, 7)
        st = self.brain.state
        if self.dragging: st = "picked"
        cur = QCursor.pos()
        look = (max(-1, min(1, (cur.x() - self.center().x()) / 130)),
                max(-1, min(1, (cur.y() - self.center().y()) / 160)))
        blink = (time.monotonic() % 3.9) < 0.13
        happy = self.brain.stats["happiness"] > 72 or st == "petted"
        cfg = dict(self.cfg); cfg["_look"] = look
        t = time.monotonic()
        if cfg.get("style") == "pixel":
            small = render_pixmap(self.breed, cfg, state=st, t=t, facing=self.facing,
                                  w=72, h=56, look=look, blink=blink, happy=happy)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawPixmap(QRectF(0, 0, w, h), small, QRectF(small.rect()))
        else:
            p.save()
            s = w / CANVAS_W
            p.scale(s, s)
            draw_pet(p, self.breed, cfg, state=st, t=t, facing=self.facing,
                     look=look, blink=blink, happy=happy)
            p.restore()
        self._draw_particles(p, t)
        self._draw_bubble(p, t)
        p.end()

    def _draw_particles(self, p, t):
        now = t
        alive = []
        for kind, nx, ny, born in self.particles:
            age = now - born
            if age > 1.5: continue
            alive.append((kind, nx, ny, born))
            x, y = nx * self.width(), ny * self.height() - age * 26
            alpha = max(0, int(235 * (1 - age / 1.5)))
            if kind == "heart":
                p.setFont(QFont("Segoe UI", 13)); p.setPen(QColor(232, 84, 120, alpha))
                p.drawText(QPointF(x, y), "♥")
            elif kind == "sparkle":
                p.setFont(QFont("Segoe UI", 12)); p.setPen(QColor(245, 197, 66, alpha))
                p.drawText(QPointF(x, y), "✦")
            elif kind == "bubble":
                p.setPen(QPen(QColor(140, 190, 235, alpha), 1.4))
                p.setBrush(QBrush(QColor(190, 225, 250, alpha // 3)))
                r = 4 + age * 6
                p.drawEllipse(QPointF(x, y - age * 10), r, r)
        self.particles = alive

    def _draw_bubble(self, p, t):
        if t > self.bubble_until or not self.bubble_text: return
        p.setFont(QFont("Segoe UI", 10))
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(self.bubble_text) + 18
        bw, bh = tw, 26
        x = max(2, min(self.width() - bw - 2, self.width() / 2 - bw / 2))
        y = 4
        p.setPen(QPen(QColor(90, 80, 70), 1.2))
        p.setBrush(QBrush(QColor(255, 253, 248, 235)))
        p.drawRoundedRect(QRectF(x, y, bw, bh), 9, 9)
        p.setPen(QColor(60, 50, 40))
        p.drawText(QRectF(x, y + 3, bw, bh - 4), Qt.AlignmentFlag.AlignCenter, self.bubble_text)

    # ------------------------------------------------------------ mouse
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._moved = False
        e.accept()

    def mouseMoveEvent(self, e):
        if self._press is not None and e.buttons() & Qt.MouseButton.LeftButton:
            cur = e.globalPosition().toPoint()
            delta = cur - self._press
            if not self.dragging and delta.manhattanLength() > 8:
                self.dragging = True; self._moved = True
                self.brain.set_state("picked")
                self.say("😮!", 0.9)
            if self.dragging:
                self._xf += delta.x(); self._yf += delta.y()
                self._press = cur; self._apply_pos()
            else:
                # petting stroke without dragging off
                now = time.monotonic()
                if now - self._last_pet_ts > 0.45 and self.brain.state != "sleep":
                    self._last_pet_ts = now
                    self.brain.react_petted(); self.hearts(3); self.play_sound("happy")
        e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if self.dragging:
                self.dragging = False; self.vy = 0
                if self.brain.state == "picked": self.brain.set_state("jump", short=True)
                self.say("wheee~", 1.0)
            elif not self._moved:
                # plain click = pet / poke
                if self.brain.state == "sleep":
                    self.brain.react_petted(); self.say("😾 …five more minutes…", 1.8) if self.brain.state == "annoyed" else None
                else:
                    self.brain.react_petted(); self.hearts(4); self.play_sound("happy")
                    self.say(self.rng.choice(["♥", "hehe~", "purr…", "♥ ♥"]), 1.2)
            self._press = None
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self.brain.set_state("play"); self.hearts(4); self.play_sound("excited")
        e.accept()

    def set_click_through(self, on):
        self.click_through = on
        flags = self.windowFlags()
        want = Qt.WindowType.WindowTransparentForInput
        if on and not (flags & want): flags |= want
        elif not on: flags &= ~want
        self.setWindowFlags(flags); self.show(); self.update()

    # ------------------------------------------------------------ actions
    def call_pet(self):
        if self.brain.state == "sleep":
            self.brain.set_state("wake"); return
        self.brain.react_called(); self.say(f"{self.name}! ♥", 1.6); self.play_sound("happy")
        self.brain.set_state("follow_cursor")

    def toggle_sleep(self):
        if self.brain.state == "sleep":
            self.brain.set_state("wake"); self.say("☀️ awake!", 1.4)
        else:
            self.brain.set_state("sleep"); self.say("💤 good night…", 1.8)

    def brush(self):
        self.brain.react_brushed(); self.sparkles(7); self.say("✨ so shiny!", 1.6); self.play_sound("happy")

    def bathe(self):
        r = self.brain.react_bathed(); self.bubbles(9)
        self.say("🫧 splish splash!" if r == "bathed" else "😾 I hate baths!", 1.8)
        self.play_sound("happy" if r == "bathed" else "annoyed")

    def take_photo(self):
        out_dir = os.path.join(os.path.expanduser("~/Pictures"), "VPet")
        os.makedirs(out_dir, exist_ok=True)
        cfg = dict(self.cfg)
        pm = render_pixmap(self.breed, cfg, state=self.brain.state, t=time.monotonic(),
                           facing=self.facing, w=640, h=500)
        # composite over a soft sky background
        from PyQt6.QtGui import QPainter as _QP
        bg = QPixmap(640, 500); bg.fill(QColor("#bfe3f7"))
        pp = _QP(bg); pp.drawPixmap(0, 0, pm); pp.end()
        path = os.path.join(out_dir, f"{self.name}_{int(time.time())}.png")
        bg.save(path)
        self.say(f"📸 saved!\n{os.path.basename(path)}", 2.4); self.play_sound("excited")

    # ------------------------------------------------------------ menu
    def contextMenuEvent(self, e):
        fam = FAMILIES[self.breed["family"]]
        m = QMenu(self)
        m.addAction(f"♥ Pet {self.name}", lambda: (self.brain.react_petted(), self.hearts(5)))
        feed = m.addMenu("🍽 Feed…")
        for f in fam["foods"]:
            feed.addAction(f, lambda _f=f: self._feed(_f, "food"))
        m.addAction("💧 Give water", lambda: self._feed("Water bowl", "water"))
        toy = m.addMenu("🧸 Play…")
        for tn in fam["toys"]:
            toy.addAction(tn, lambda _t=tn: self._throw_toy(_t))
        m.addSeparator()
        m.addAction("🖐 Brush fur", self.brush)
        m.addAction("🫧 Bathe", self.bathe)
        m.addAction(f"📣 Call {self.name}", self.call_pet)
        m.addAction("💤 Sleep / Wake", self.toggle_sleep)
        m.addAction("📸 Take photo", self.take_photo)
        m.addSeparator()
        m.addAction("🎨 Customize…", lambda: self.manager.open_creator(self) if self.manager else None)
        act_ct = m.addAction("👆 Click-through (ignore mouse)")
        act_ct.setCheckable(True); act_ct.setChecked(self.click_through)
        act_ct.triggered.connect(lambda on: self.set_click_through(on))
        m.addSeparator()
        m.addAction(f"➕ Add another pet…", lambda: self.manager.open_creator(None) if self.manager else None)
        m.addAction(f"🗑 Remove {self.name}", lambda: self.manager.remove_pet(self) if self.manager else self.close())
        # stats footer (disabled item)
        s = self.brain.stats
        info = m.addAction(f"{self.name} the {self.breed['name']} · {self.brain.personality} · "
                           f"🍗{s['hunger']:.0f} 💧{s['thirst']:.0f} ♥{s['happiness']:.0f} ⚡{s['energy']:.0f}")
        info.setEnabled(False)
        m.exec(e.globalPos())

    def _feed(self, name, kind):
        icon = FOOD_ICONS.get(name, "🥣") if kind != "water" else "🥣"
        if self.manager and hasattr(self.manager, "spawn_item_for"):
            self.manager.spawn_item_for(self, kind, name, icon)
        self.say(f"{name}!", 1.2)

    def _throw_toy(self, name):
        icon = TOY_ICONS.get(name, "🎾")
        if self.manager and hasattr(self.manager, "spawn_item_for"):
            self.manager.spawn_item_for(self, "toy", name, icon, thrown=True)
        self.brain.set_state("chase_toy")
