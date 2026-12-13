"""Transparent always-on-top desktop pet windows + world items (food/toys).

Each pet is its own frameless, translucent, always-on-top window that
roams the union of all monitors (mostly along the bottom edge, like a
real desktop pet), can be dragged, petted, fed via dropped items, and
driven by the PetBrain state machine.
"""
from __future__ import annotations
import logging, math, os, random, time
from PyQt6.QtCore import Qt, QRectF, QTimer, QPoint, QPointF
from PyQt6.QtGui import QBrush, QColor, QCursor, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

from .data import BREED_BY_ID, FAMILIES, FOOD_ICONS, TOY_ICONS, signature_actions
from .behavior import PetBrain
from .bubbles import SpeechBubbleWindow
from .ledges import is_occluded, nearest_ledge, rapid_move, usable_ledges
from .motion import Spring1D, clamp_dt, jump_pose, tilt_from_velocity
from .particles import ParticleSystem
from .pet_hud import PetHUD
from .progression import TRICKS, BondProgress
from .rig import PoseBlender, pose_for_state
from .renderer import CANVAS_W, CANVAS_H, draw_pet, render_pixmap
from .sprites import draw_sprite_frame
from .theme import menu_qss
from .toys import ToyBody

logger = logging.getLogger(__name__)

TICK_MS = 33


def pixel_dest(w, h):
    """Integer-grid dest for pixel-art style: render small, scale by an
    exact integer factor with nearest-neighbor — no uneven shimmering
    pixels from fractional scaling.  Returns (src_w, src_h, dst_w, dst_h)."""
    factor = max(2, int(round(w / 76)))
    sw = max(8, math.ceil(w / factor))
    sh = max(8, math.ceil(h / factor))
    return sw, sh, sw * factor, sh * factor


def _rect_bounds(geo):
    """(left, top, right, bottom) inclusive bounds for a QRect-like object."""
    return geo.left(), geo.top(), geo.right(), geo.bottom()


def clamp_center(cx, cy, bounds_list):
    """Pull a point inside the nearest rectangle (multi-monitor safe).

    ``bounds_list`` holds (left, top, right, bottom) inclusive tuples in
    global desktop coordinates — secondary monitors may legitimately be
    at negative X/Y.  Points already inside any rect are returned as-is;
    points in a dead-space notch (inside the layouts' bounding box but
    outside every real screen) snap to the nearest point of the nearest
    actual screen rect — never left floating in the gap.
    """
    rects = list(bounds_list)
    if not rects:
        return cx, cy
    for (l, t, r, b) in rects:
        if l <= cx <= r and t <= cy <= b:
            return cx, cy
    best, best_d = None, None
    for (l, t, r, b) in rects:
        px, py = max(l, min(r, cx)), max(t, min(b, cy))
        dist = (px - cx) ** 2 + (py - cy) ** 2
        if best_d is None or dist < best_d:
            best, best_d = (px, py), dist
    return best


def _valid_center_regions(w, h, bounds_list):
    """Centre ranges where a w×h window lies fully on real screen area.

    One shrunk region per screen, plus "seam corridors" where two
    edge-adjacent screens join: there the window may straddle the seam
    (both halves on actual glass) but only within the screens' overlap
    on the other axis — so an L-shaped layout's notch stays invalid.
    """
    hw, hh = w / 2, h / 2
    rects = list(bounds_list)
    regions = []
    for (l, t, r, b) in rects:
        if r - l + 1 >= w and b - t + 1 >= h:
            regions.append((l + hw, t + hh, r - hw, b - hh))
    for i, (l1, t1, r1, b1) in enumerate(rects):
        for (l2, t2, r2, b2) in rects[i + 1:]:
            if r1 + 1 == l2 or r2 + 1 == l1:  # side-by-side seam
                lo, hi = min(l1, l2), max(r1, r2)
                top, bot = max(t1, t2), min(b1, b2)
                if hi - lo + 1 >= w and bot - top + 1 >= h:
                    regions.append((lo + hw, top + hh, hi - hw, bot - hh))
            if b1 + 1 == t2 or b2 + 1 == t1:  # stacked seam
                lo, hi = min(t1, t2), max(b1, b2)
                left, right = max(l1, l2), min(r1, r2)
                if hi - lo + 1 >= h and right - left + 1 >= w:
                    regions.append((left + hw, lo + hh, right - hw, hi - hh))
    return regions


def clamp_window_center(cx, cy, w, h, bounds_list):
    """Pull a window centre so the whole window sits on real screen area.

    Falls back to :func:`clamp_center` when no screen (or seam) can hold
    the window (e.g. window larger than a tiny display).
    """
    regions = _valid_center_regions(w, h, bounds_list)
    if not regions:
        return clamp_center(cx, cy, bounds_list)
    for (l, t, r, b) in regions:
        if l <= cx <= r and t <= cy <= b:
            return cx, cy
    best, best_d = None, None
    for (l, t, r, b) in regions:
        px, py = max(l, min(r, cx)), max(t, min(b, cy))
        dist = (px - cx) ** 2 + (py - cy) ** 2
        if best_d is None or dist < best_d:
            best, best_d = (px, py), dist
    return best


def _all_screen_bounds():
    screens = QApplication.screens() or [QApplication.primaryScreen()]
    return [_rect_bounds(s.availableGeometry()) for s in screens if s is not None]


class ItemWindow(QWidget):
    """A piece of food / toy dropped on the desktop for a pet to find."""
    def __init__(self, kind, name, icon, pos, vel=(0, 0)):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.kind, self.name, self.icon = kind, name, icon
        self.setFixedSize(64, 64)
        self.xf, self.yf = float(pos[0]), float(pos[1])
        self.vx, self.vy = vel
        self.born = time.monotonic()
        self.consumed = False
        self.on_done = None          # manager callback: prune self from its registry
        self.ledges_provider = None  # callable -> list[Ledge] for bounce surfaces
        self._done_notified = False
        self.body = ToyBody.at(self.xf + 32, self.yf + 32, vel[0], vel[1], kind)
        self._last_step_t = None
        self._timer = QTimer(self); self._timer.timeout.connect(self._step)
        if not self.body.asleep:
            self._timer.start(TICK_MS)
        # toys fade out and despawn so old balls never pile up on the desktop
        self.fading = False
        self._fade_t0 = 0.0
        self._settled_t = None
        self.life_limit = 18.0 if kind == "toy" else 60.0
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(90)
        self._fade_timer.timeout.connect(self._fade_tick)
        if kind == "toy":
            self._fade_timer.start()
        self._apply()

    @property
    def settled(self):
        return self.body.asleep

    @property
    def angle(self):
        return self.body.angle

    def center(self): return QPointF(self.xf + 32, self.yf + 32)

    def _apply(self): self.move(int(self.xf), int(self.yf))

    def normalize_position(self):
        cx, cy = clamp_window_center(self.xf + 32, self.yf + 32,
                                     self.width(), self.height(), _all_screen_bounds())
        self.xf, self.yf = cx - 32, cy - 32
        self._apply()

    def _finish(self):
        self._timer.stop()
        if hasattr(self, "_fade_timer"):
            self._fade_timer.stop()
        self.close()
        self.deleteLater()

    def _fade_tick(self):
        """Smooth 0.6 s fade once settled (or after the play lifetime)."""
        if self.consumed or self._done_notified:
            self._fade_timer.stop()
            return
        now = time.monotonic()
        if not self.fading:
            settled = self._settled_t is not None and now - self._settled_t > 2.0
            if not settled and now - self.born < self.life_limit:
                return
            self.fading = True
            self._fade_t0 = now
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        op = max(0.0, 1.0 - (now - self._fade_t0) / 0.6)
        self.setWindowOpacity(op)
        if op <= 0.0:
            self._fade_timer.stop()
            self.consume()

    def closeEvent(self, e):
        self._timer.stop()
        if not self._done_notified:
            self._done_notified = True
            if self.on_done is not None:
                self.on_done(self)
        super().closeEvent(e)

    def _step(self):
        if time.monotonic() - self.born > 60 or self.consumed:
            self._finish(); return
        if self.body.asleep:
            self._timer.stop(); return
        scr = QApplication.screenAt(QPoint(int(self.body.x), int(self.body.y))) or QApplication.primaryScreen()
        geo = scr.availableGeometry()
        solids = []
        if self.ledges_provider is not None:
            solids = [lg.rect for lg in usable_ledges(self.ledges_provider(), _all_screen_bounds(), clearance=70)]
        if getattr(self, "furniture_provider", None) is not None:
            solids += list(self.furniture_provider())
        _now = time.monotonic()
        _dt = clamp_dt(_now - self._last_step_t) if self._last_step_t else TICK_MS / 1000
        self._last_step_t = _now
        if _dt < 0.008:  # manual/tight-loop stepping: use the nominal step
            _dt = TICK_MS / 1000
        self.body.step(_dt, floor_y=geo.bottom() + 1,
                       left=geo.left(), right=geo.right() + 1, solids=solids)
        self.xf, self.yf = self.body.x - 32, self.body.y - 32
        self.vx, self.vy = self.body.vx, self.body.vy
        self._apply()
        self.update()
        if self.body.asleep:
            self._timer.stop()  # a resting item costs zero CPU
            if self._settled_t is None:
                self._settled_t = time.monotonic()

    def bounce_happy(self):
        self.body.kick(random.uniform(-80, 80), -300)
        if not self._timer.isActive(): self._timer.start(TICK_MS)

    def consume(self):
        self.consumed = True; self._finish()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # shadow
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(QColor(0, 0, 0, 46)))
        p.drawEllipse(QPointF(32, 56), 20, 6)
        p.setPen(QColor("#26221e"))
        p.save(); p.translate(32, 32); p.rotate(self.body.angle)
        name = "drop" if self.kind == "water" else (self.icon or "ball")
        try:
            from .icons import icon_pixmap
            glyph = icon_pixmap(name, 34, "#4F7D45")
            p.drawPixmap(-17, -22, glyph)
        except Exception:
            pass
        p.restore()
        p.setFont(QFont("Segoe UI", 8)); p.setPen(QColor(80, 70, 60, 200))
        p.drawText(QRectF(0, 52, 64, 12), Qt.AlignmentFlag.AlignCenter, self.name)
        p.end()


class PetWindow(QWidget):
    def __init__(self, manager, record):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Desktop pets must never steal keyboard focus or activation from
        # the app the user is actually working in.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAcceptDrops(True)  # drop GIF/APNG/Shimeji art onto a pet to import it
        self.manager = manager
        self.record = record
        self.breed = BREED_BY_ID[record["breed_id"]]
        self.cfg = dict(record.get("cfg", {})) if isinstance(record.get("cfg"), dict) else {}
        self.brain = PetBrain(self.breed, record.get("personality", "playful"), stats=record.get("stats"))
        if record.get("stats"):
            updated = record.get("updated_at")
            if isinstance(updated, (int, float)):
                # updated_at is epoch seconds (timezone-safe); the brain
                # clamps negative/huge deltas itself.
                self.brain.apply_offline(time.time() - updated)
            else:
                logger.warning("%s: save has no usable updated_at; skipping offline decay", record.get("name"))
        self.rng = random.Random()
        self.particles = ParticleSystem(self.rng)
        self._springs = {
            "head": Spring1D(90, 0.65), "ear": Spring1D(70, 0.5),
            "tail": Spring1D(60, 0.45), "acc": Spring1D(80, 0.4),
            "tilt": Spring1D(110, 0.35),
        }
        self._blender = PoseBlender()
        self._blender.snap(pose_for_state("idle", 0.0, 0.0, 0.0))
        self._slow_blink_until = 0.0
        self._drag_vx = 0.0; self._drag_vy = 0.0; self._last_move_t = 0.0
        self._state_since = time.monotonic()
        self._state_tracked = None
        self._tick_prev_t = None
        self._sneeze_puffed = False
        self._zzz_at = 0.0; self._dream_at = 0.0; self._dust_at = 0.0; self._crumb_at = 0.0
        self.name = record.get("name") or self.breed["name"]
        self.bond = BondProgress(record.get("bond"))
        if not self.bond.milestones:
            self.bond.add_milestone(f"Adopted {self.name}!", "")
        self._social_mode = None
        self._last_social = 0.0
        self._bed_target = None
        self._bowl_target = None
        self._toy_target = None
        self._last_bowl = 0.0
        self._tod_greeted = None
        self._season_at = 0.0
        self.facing = 1
        self._bubble = None          # SpeechBubbleWindow (bubbles.py), created lazily
        self._hud = None             # PetHUD (pet_hud.py), created lazily
        self._hud_hover_since = None
        self._hud_leave_at = None
        self.target_item = None
        self.target_pet = None
        self.wander_target = None
        self.dragging = False; self._press = None; self._moved = False; self._last_pet_ts = 0
        self.click_through = False
        self.vy = 0.0; self.grounded = True
        self._last_sound = 0
        # perching state (see ledges.py; driven by _perch_update)
        self._perch_hwnd = None
        self._perched = False
        self._perch_rect = None
        self._perch_rect_t = 0.0
        self._perch_target_x = None
        self._falling = False
        # laser-pointer state
        self._laser_anchor = None
        # ball + laser "confused" beat
        self._confused_seen = False
        self._confused_until = 0.0
        self._confused_next_glance = 0.0
        self._confused_side = 1
        self._resize()
        # position (normalised against every connected screen, so a save
        # from a since-removed/moved monitor can't strand the pet)
        scr = QApplication.primaryScreen(); geo = scr.availableGeometry()
        pos = record.get("pos")
        valid_pos = isinstance(pos, (list, tuple)) and len(pos) == 2 \
            and all(isinstance(v, (int, float)) for v in pos)
        if valid_pos:
            self._xf, self._yf = float(pos[0]), float(pos[1])
        else:
            self._xf = geo.right() - self.width() - 120 - self.rng.uniform(0, 200)
            self._yf = geo.bottom() - self.height() + 1
        self.normalize_position()
        self._timer = QTimer(self); self._timer.timeout.connect(self._tick); self._timer.start(16)
        self._closed = False

    # ------------------------------------------------------------ geometry
    def _resize(self):
        fam = FAMILIES[self.breed["family"]]
        if self.cfg.get("sprite_pack") not in (None, "", "none"):
            # HD cel art earns a bigger stage: ~150-185px tall at scale 1.0
            # so hand-inked detail stays crisp on 1080p/1440p desktops
            # (floored so small breeds like corgi still get the full stage)
            base = max(248 * self.breed.get("scale", 1.0), 218.0) * self.cfg.get("scale_mul", 1.0)
        else:
            base = 168 * self.breed.get("scale", 1.0) * self.cfg.get("scale_mul", 1.0)
        base *= (1.25 if fam["body"] == "bird" else 1.0)
        base = max(54, min(base, 330))
        self.setFixedSize(int(base), int(base * CANVAS_H / CANVAS_W))

    def _apply_pos(self): self.move(int(self._xf), int(self._yf))

    def normalize_position(self):
        """Pull the pet fully onto real screen area (handles removed
        monitors, resolution changes, negative-coordinate displays and
        L-shaped layouts whose notch is invisible dead space)."""
        cx, cy = clamp_window_center(self._xf + self.width() / 2, self._yf + self.height() / 2,
                                     self.width(), self.height(), _all_screen_bounds())
        self._xf, self._yf = cx - self.width() / 2, cy - self.height() / 2

    def set_paused(self, on):
        if on:
            self._timer.stop()
        elif not self._closed and not self._timer.isActive():
            self._timer.start(TICK_MS)

    def closeEvent(self, e):
        self._closed = True
        self._timer.stop()
        for overlay in (self._bubble, self._hud):
            if overlay is not None:
                overlay.hide_now() if hasattr(overlay, "hide_now") else overlay.hide()
                overlay.close(); overlay.deleteLater()
        super().closeEvent(e)

    def _screen_geo(self):
        c = QPoint(int(self._xf + self.width() / 2), int(self._yf + self.height() / 2))
        scr = QApplication.screenAt(c) or QApplication.primaryScreen()
        return scr.availableGeometry()

    def ground_y(self):
        return self._screen_geo().bottom() - self.height() + 1

    def center(self): return QPointF(self._xf + self.width() / 2, self._yf + self.height() / 2)

    def to_record(self):
        r = dict(self.record)
        r.update(breed_id=self.breed["id"], name=self.name, personality=self.brain.personality,
                 cfg=self.cfg, stats=dict(self.brain.stats), bond=self.bond.to_dict(),
                 pos=[int(self._xf), int(self._yf)],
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
        self.normalize_position()
        self._apply_pos(); self.update()

    # ------------------------------------------------------------ bond/tricks/journal
    def _bond_gain(self, source):
        gained, up, unlocks = self.bond.gain(source)
        if up:
            self.hearts(6)
            self.particles.confetti(16)
            self.say(f" Bond Lv {self.bond.level}! " +
                     ("Unlocked: " + ", ".join(unlocks) if unlocks else ""), 2.6)
            self.play_sound("excited")
            if self.manager is not None and getattr(self.manager, "audio", None) is not None:
                self.manager.audio.play("chime")
        return gained

    _TRICK_STATES = {"roll_over": "trick_roll", "backflip": "trick_backflip",
                     "zoomies": "zoomies", "gift_bring": "gift_bring"}

    def perform_trick(self, key):
        if not self.bond.trick_unlocked(key):
            req = TRICKS[key][1]
            self.say(f" {TRICKS[key][0]} needs Bond Lv {req}", 1.8)
            return False
        self.brain.set_state(self._TRICK_STATES[key])
        self._bond_gain("trick")
        if key == "gift_bring":
            self.say(" I brought you something!", 2.0)
        self.play_sound("excited")
        return True

    def journal_snapshot(self):
        portrait = None
        pack = None
        if self.cfg.get("sprite_pack") and self.manager is not None and hasattr(self.manager, "get_sprite_pack"):
            pack = self.manager.get_sprite_pack(self.cfg["sprite_pack"])
        if pack is not None:
            portrait = pack.frame("idle", 0.0, 1)
        if portrait is None:
            portrait = render_pixmap(self.breed, self.cfg, state="idle", w=240, h=188)
        return {"name": self.name, "breed_name": self.breed["name"],
                "personality": self.brain.personality, "cfg": dict(self.cfg),
                "bond": self.bond.to_dict(), "stats": dict(self.brain.stats),
                "portrait": portrait}

    def open_journal(self):
        if self.manager is not None and hasattr(self.manager, "open_journal"):
            self.manager.open_journal(self)
            return
        from .progression import build_journal_dialog
        build_journal_dialog(self.journal_snapshot(), self).exec()

    # ------------------------------------------------------------ effects
    def head_global_rect(self):
        from PyQt6.QtCore import QRectF
        cx = self.center().x() + self.facing * self.width() * .18
        return QRectF(cx - 36, self._yf + self.height() * .10, 72, 54)

    def say(self, text, dur=2.2):
        """Speech via the dedicated tracking bubble window (never clipped,
        never stuck — its own timer drives expiry even while paused)."""
        if SpeechBubbleWindow is None:
            return
        if self._bubble is None:
            self._bubble = SpeechBubbleWindow()
        dark = bool(self.manager.settings.get("theme_dark", False)) \
            if self.manager is not None and hasattr(self.manager, "settings") else False
        self._bubble.show_message(str(text), self.head_global_rect,
                                  duration=dur, dark=dark,
                                  bounds_provider=_all_screen_bounds)

    # ------------------------------------------------------------ mini HUD
    def perform_species_action(self, state):
        self.brain.set_state(state)
        self._on_enter_state(state, None)
        return True

    def _ensure_hud(self):
        if self._hud is None:
            self._hud = PetHUD()
            self._hud.on_action = self._hud_action
            self._hud.on_chat = self.quick_chat
            sig = signature_actions(self.breed)
            if sig:
                self._signature_state = sig[0][0]
                self._hud.set_signature_action(sig[0][1], sig[0][2])
        return self._hud

    def _mood_emoji(self):
        """Mood key for the HUD (rendered as a quiet status dot, no emoji)."""
        s = self.brain.stats
        st = self.brain.state
        if st in ("sleep", "perch_sleep") or s["sleepiness"] > 75:
            return "sleepy"
        if s["hunger"] < 25:
            return "hungry"
        if s["happiness"] > 75:
            return "happy"
        if s["energy"] < 20:
            return "tired"
        return "content"

    def _show_hud(self, reveal_chat=False):
        hud = self._ensure_hud()
        dark = bool(self.manager.settings.get("theme_dark", False)) \
            if self.manager is not None and hasattr(self.manager, "settings") else False
        laser_on = bool(self._laser_pos() is not None)
        hud.refresh(self.name, self._mood_emoji(), self.bond.level,
                    self.brain.stats, dark=dark, laser_on=laser_on)
        if reveal_chat:
            hud.reveal_chat()
        a = self.head_global_rect()
        hud.place_above((a.x() - 30, a.y() - 80, a.width() + 60, a.height() + 90),
                        _all_screen_bounds())
        if not hud.visible_now:
            hud.show_animated()
        self._hud_leave_at = None

    def _hide_hud(self):
        if self._hud is not None and self._hud.visible_now:
            self._hud.hide_animated()
        self._hud_leave_at = None

    def _hud_action(self, key):
        fam = FAMILIES[self.breed["family"]]
        if key == "hub":
            if self.manager is not None and hasattr(self.manager, "open_hub"):
                self.manager.open_hub(self)
        elif key == "feed":
            self._feed(fam["foods"][0], "food")
        elif key == "play":
            self._throw_toy(fam["toys"][0])
        elif key == "laser":
            if self.manager is not None and hasattr(self.manager, "toggle_laser"):
                self.manager.toggle_laser(self._laser_pos() is None)
        elif key == "tricks":
            unlocked = sorted(self.bond.unlocked_tricks())
            if unlocked:
                self.perform_trick(self.rng.choice(unlocked))
            else:
                self.say(" tricks unlock as our bond grows!", 2.0)
        elif key == "talk":
            if self.manager is not None and hasattr(self.manager, "open_hub"):
                self.manager.open_hub(self, focus_chat=True)
            else:
                self.say(f"{FAMILIES[self.breed['family']]['sound']} ", 1.6)
        elif key == "journal":
            self.open_journal()
        elif key == "signature":
            st = getattr(self, "_signature_state", None)
            if st:
                self.perform_species_action(st)
        elif key == "gif":
            self.capture_gif()
        elif key == "customize":
            if self.manager is not None and hasattr(self.manager, "open_creator"):
                self.manager.open_creator(self)

    def enterEvent(self, e):
        self._hud_hover_since = time.monotonic()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hud_hover_since = None
        if self._hud is not None and self._hud.visible_now and self._hud_leave_at is None:
            self._hud_leave_at = time.monotonic()
        super().leaveEvent(e)

    def _hud_cursor_over(self):
        cur = QCursor.pos()
        px, py = self._xf, self._yf
        if px - 18 <= cur.x() <= px + self.width() + 18 and py - 18 <= cur.y() <= py + self.height() + 18:
            return True  # anti-annoyance grace zone around the pet
        if self._hud is not None and self._hud.visible_now:
            g = self._hud.geometry()
            if g.x() - 4 <= cur.x() <= g.x() + g.width() + 4 and \
                    g.y() - 4 <= cur.y() <= g.y() + g.height() + 4:
                return True
        return False

    def _hud_tick(self):
        now = time.monotonic()
        if self._hud is None or not self._hud.visible_now:
            if self._hud_hover_since is not None and now - self._hud_hover_since >= 0.25 \
                    and self._hud_cursor_over():
                self._show_hud()
            return
        # visible: refresh stats; hide after cursor leaves both pet & HUD
        self._hud.refresh(self.name, self._mood_emoji(), self.bond.level,
                          self.brain.stats,
                          dark=bool(self.manager.settings.get("theme_dark", False))
                          if self.manager is not None and hasattr(self.manager, "settings") else False,
                          laser_on=self._laser_pos() is not None)
        if self._hud.chat_open and self._hud.chat_input.hasFocus():
            # never hide the pill while the user is typing in it
            self._hud_leave_at = None
            return
        if self._hud_cursor_over():
            self._hud_leave_at = None
        elif self._hud_leave_at is None:
            self._hud_leave_at = now
        elif now - self._hud_leave_at > 0.35:
            self._hide_hud()

    # ------------------------------------------------------------ quick chat
    def quick_chat(self, text):
        """Run one line typed in the HUD pill; reply in the speech bubble."""
        text = str(text or "").strip()
        if not text:
            return ""
        from .hub import offline_reply, parse_command
        cmd = parse_command(text, [self], self)
        cmd["pet"] = self
        try:
            reply = self._run_quick_command(cmd)
        except Exception:
            logger.exception("quick chat failed: %r", text)
            reply = "…that one slipped away. Try again?"
        if reply:
            self.say(reply, 2.8)
        return reply

    def _run_quick_command(self, cmd):
        """Minimal offline executor for HUD chat (same actions as the Hub)."""
        from .hub import offline_reply
        kind = cmd.get("kind")
        mgr = self.manager
        fam = FAMILIES[self.breed["family"]]
        if kind == "feed":
            self._feed(fam["foods"][0], "food")
            return f"{fam['foods'][0]} — yum!"
        if kind == "play":
            self._throw_toy(fam["toys"][0])
            return f"{fam['toys'][0]}! Go get it!"
        if kind in ("laser", "laser_on"):
            if mgr is not None and hasattr(mgr, "toggle_laser"):
                mgr.toggle_laser(True)
            return "Red dot! Watch me!"
        if kind == "laser_off":
            if mgr is not None and hasattr(mgr, "toggle_laser"):
                mgr.toggle_laser(False)
            return "Aww… where did it go?"
        if kind == "sleep":
            if self.brain.state != "sleep":
                self.toggle_sleep()
            return "Good night…"
        if kind == "wake":
            if self.brain.state == "sleep":
                self.toggle_sleep()
            return "Awake and ready!"
        if kind == "groom":
            self.brush(); return "All brushed and shiny."
        if kind == "bathe":
            self.bathe(); return "Splish splash."
        if kind == "trick":
            key = cmd.get("arg")
            if key in TRICKS and self.perform_trick(key):
                return f"{TRICKS[key][0]}!"
            return "That trick needs a stronger bond."
        if kind in ("signature", "tricks"):
            sig = signature_actions(self.breed)
            if sig:
                self.perform_species_action(sig[0][0])
                return sig[0][1] + "!"
            return "No signature move for this species."
        if kind == "species_action" and cmd.get("arg"):
            self.perform_species_action(cmd["arg"])
            return {"mini_roar": "ROAR!", "stalk": "prowling…",
                    "jaw_chomp": "chomp!", "bask": "basking in the warm spot",
                    "hover": "hovering!", "breath_puff": "a warm puff of ember",
                    "swim": "swim spin!"}.get(cmd["arg"], "…")
        if kind == "focus_start":
            if mgr is not None and hasattr(mgr, "start_focus"):
                mgr.start_focus(cmd.get("minutes") or 25)
            return f"Focus for {cmd.get('minutes') or 25} minutes — I'll sit with you."
        if kind == "focus_pause":
            if mgr is not None and hasattr(mgr, "toggle_focus_pause"):
                mgr.toggle_focus_pause()
            return "Focus paused."
        if kind == "focus_stop":
            if mgr is not None and hasattr(mgr, "stop_focus"):
                mgr.stop_focus()
            return "Focus stopped."
        if kind == "perch":
            self.brain.set_state("perch_walk")
            return "Climbing up…"
        if kind == "pet":
            self.brain.react_petted(); self.hearts(4); self._bond_gain("pet")
            return "hehe~"
        if kind == "status":
            return offline_reply({**cmd, "kind": "status"}, self)
        if kind == "help":
            return offline_reply({**cmd, "kind": "help"}, self)
        if kind in ("greet", "chat"):
            return offline_reply({**cmd, "kind": "greet" if kind == "greet" else "chat"}, self)
        return offline_reply(cmd, self)

    def hearts(self, n=5):
        self.particles.hearts(n)

    def sparkles(self, n=6):
        self.particles.sparkles(n)

    def bubbles(self, n=7):
        self.particles.bubbles(n)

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

    # ------------------------------------------------------------ perching/laser (manager services, duck-typed)
    def _ledges(self):
        if self.manager is None or not hasattr(self.manager, "get_ledges"):
            return []
        if hasattr(self.manager, "settings") and not self.manager.settings.get("perch", True):
            return []
        return usable_ledges(self.manager.get_ledges(), _all_screen_bounds(),
                             clearance=self.height() + 4)

    def _ledge_by_hwnd(self, hwnd):
        if self.manager is not None and hasattr(self.manager, "ledge_by_hwnd"):
            return self.manager.ledge_by_hwnd(hwnd)
        return None

    def _laser_pos(self):
        if self.manager is not None and hasattr(self.manager, "laser_position"):
            return self.manager.laser_position()
        return None

    def drop_perch(self, surprise=False):
        self._perched = False
        self._perch_hwnd = None
        self._perch_rect = None
        self._perch_target_x = None
        self._falling = True
        self.vy = 0.0
        if surprise:
            self.brain.set_state("picked", short=True)
            self.sweat(2)
            self.particles.pop("!")
            self.say("!", 1.2)
            self.play_sound("excited")

    def on_laser_gone(self):
        self._laser_anchor = None
        if self.brain.state in ("laser_chase", "laser_crouch"):
            self.brain.set_state("look_cursor", short=True)
            self.particles.pop("?")
            self.say("…? where did it go?", 1.6)
            self.sweat(1)

    def _furniture_nearest(self, kind, maxd=900):
        if self.manager is not None and hasattr(self.manager, "nearest_furniture"):
            return self.manager.nearest_furniture(kind, self.center(), maxd)
        return None

    def capture_gif(self):
        if self.manager is not None and hasattr(self.manager, "start_gif_capture"):
            return self.manager.start_gif_capture(self)
        return None

    def _ctx(self):
        other, od = self._nearest_other()
        cur = QCursor.pos()
        cdist = (QPointF(cur) - self.center()).manhattanLength()
        c = self.center()
        near_ledge = nearest_ledge(self._ledges(), c.x(), c.y()) if not self._perched else \
            self._ledge_by_hwnd(self._perch_hwnd)
        laser = self._laser_pos()
        laser_dist = None
        if laser is not None:
            laser_dist = math.hypot(laser[0] - c.x(), laser[1] - c.y())
        focus_on = bool(self.manager.focus_active()) if self.manager is not None and hasattr(self.manager, "focus_active") else False
        cowork_rate = float(self.manager.cowork_rate()) if self.manager is not None and hasattr(self.manager, "cowork_rate") else 0.0
        return dict(has_item=False, has_toy=False, has_other=other is not None,
                    cursor_dist=cdist, item_kind=None,
                    has_ledge=near_ledge is not None,
                    laser_active=laser is not None, laser_dist=laser_dist,
                    focus_active=focus_on, cowork_rate=cowork_rate,
                    tricks=[self._TRICK_STATES[k] for k in self.bond.unlocked_tricks()]), other

    def _physics_tick(self, dt):
        """60 FPS-class motion layer: springs, micro-behavior particles,
        adaptive frame throttle (60 FPS active / ~24 FPS peaceful)."""
        now = time.monotonic()
        if self.brain.state != self._state_tracked:
            self._state_tracked = self.brain.state
            self._state_since = now
            self._sneeze_puffed = False
        state_t = now - self._state_since
        self.particles.update(dt)
        st = self.brain.state
        moving = st in ("walk", "run", "chase_toy", "chase_pet", "follow_cursor",
                        "perch_walk", "laser_chase", "zoomies", "gift_bring")
        # head tilt spring: curious 12-18° tilt toward a nearby cursor
        cur = QCursor.pos()
        c = self.center()
        cdx, cdy = cur.x() - c.x(), cur.y() - c.y()
        dist = math.hypot(cdx, cdy)
        if dist < 280 and st in ("idle", "look_cursor", "sit", "focus_buddy"):
            tilt_target = max(-18.0, min(18.0, (14.0 if cdx > 0 else -14.0) * (1 - dist / 280) + cdy * 0.02))
        else:
            tilt_target = max(-8.0, min(8.0, cdy * 0.03))
        self._springs["head"].step(dt, tilt_target)
        self._springs["ear"].step(dt, math.sin(now * 6.0) * 6 if moving else 0.6 * math.sin(now * 2.2))
        self._springs["tail"].step(dt, math.sin(now * 3.1) * 6 if moving or st == "petted" else 0.0)
        self._springs["acc"].step(dt, math.sin(now * 7.0 - 1.0) * 4 if moving else 0.0)
        tilt_target = tilt_from_velocity(self._drag_vx, self._drag_vy) if self.dragging else 0.0
        self._springs["tilt"].step(dt, tilt_target)
        # skeletal pose blending toward the current state's target pose
        _fam = FAMILIES[self.breed["family"]]
        _gait_f = 6.0 * _fam["gait"] * (2.0 if st in ("run", "chase_toy") else 1.0)
        _pose_state = {"perch_sleep": "sleep", "perch_walk": "walk",
                       "laser_chase": "laser_chase"}.get(st, st)
        _target_pose = pose_for_state(_pose_state, now, now * _gait_f,
                                      wag=self._springs["tail"].x * 0.4)
        self._blender.step(dt, _target_pose)
        # micro-behavior particle beats
        if st == "sneeze" and state_t > 0.45 and not self._sneeze_puffed:
            self._sneeze_puffed = True
            self.particles.dust(3, x=0.78 * self.facing + 0.5 - 0.39, y=0.6)
            self.say("achoo!", 0.9)
        if st == "sleep":
            if now >= self._zzz_at:
                self.particles.zzz(); self._zzz_at = now + 2.6
            if now >= self._dream_at:
                self.particles.dream_bubble(); self._dream_at = now + 6.0
        if moving and abs(self._yf - self.ground_y()) < 4 and now >= self._dust_at:
            self.particles.dust(1 if st != "zoomies" else 2,
                                x=0.5 - self.facing * 0.18, y=0.96)
            self._dust_at = now + (0.1 if st == "zoomies" else 0.32)
        if st == "eat" and now >= self._crumb_at:
            self.particles.crumbs(2); self._crumb_at = now + 0.35
        if st == "petted" and self.rng.random() < dt * 0.7:
            self.particles.notes(1)
        if FAMILIES[self.breed["family"]].get("body") == "aquatic" \
                and st in ("swim", "walk", "idle") and self.rng.random() < dt * 1.1:
            self.particles.bubbles(1, x=0.84, y=0.5)
        # seasonal ambient particles (toggleable in Settings)
        seasonal_on = True
        if self.manager is not None and hasattr(self.manager, "settings"):
            seasonal_on = bool(self.manager.settings.get("seasonal", True))
        if seasonal_on and st in ("idle", "sleep", "sit", "focus_buddy") and now >= self._season_at:
            from .recorder import seasonal_kind_for_month
            self.particles.seasonal(seasonal_kind_for_month(time.localtime(now).tm_mon),
                                    x=self.rng.uniform(0.08, 0.92))
            self._season_at = now + 0.85
        # time-of-day greeting (once per phase per day)
        _lt = time.localtime(now)
        _phase = "morning" if 5 <= _lt.tm_hour < 9 else "night" if (_lt.tm_hour >= 22 or _lt.tm_hour < 5) else ""
        if _phase:
            _key = f"{_lt.tm_mon}-{_lt.tm_mday}:{_phase}"
            if self._tod_greeted != _key:
                self._tod_greeted = _key
                _bubble_busy = self._bubble is not None and self._bubble.active
                if not _bubble_busy:
                    if _phase == "morning":
                        self.say(" Morning!", 2.0); self.hearts(2)
                    elif st != "sleep":
                        self.say(" sleepy…", 1.8)
        # adaptive throttle: 60 FPS active, ~24 FPS when peacefully idle
        ambient_only = all(p.kind in ("z", "dream", "snow", "petal", "leaf", "sparkle", "heart", "note")
                           for p in self.particles.particles)
        calm = st in ("idle", "sit", "sleep", "perch_sleep", "focus_buddy", "groom") \
            and ambient_only and not self.dragging \
            and not (self._hud is not None and self._hud.visible_now)
        target_ms = 42 if calm else 16
        if self._timer.interval() != target_ms:
            self._timer.setInterval(target_ms)

    def _tick(self):
        _now = time.monotonic()
        dt = clamp_dt(_now - self._tick_prev_t) if self._tick_prev_t else 1 / 60
        self._tick_prev_t = _now
        if dt < 0.004:  # tight-loop/manual stepping: use nominal frame dt
            dt = 1 / 60
        if self.manager is not None and hasattr(self.manager, "mark_dirty"):
            self.manager.mark_dirty()
        ctx, other = self._ctx()
        was = self.brain.state
        # seeking an item overrides brain state with locomotion
        seeking = (self.target_item is not None and not self.target_item.consumed
                   and not getattr(self.target_item, "fading", False) and self.isVisible())
        if seeking and self.target_item is not None and time.monotonic() - self.target_item.born > 12:
            self.target_item = None; seeking = False
        laser = self._laser_pos()
        ball = (self.manager.active_ball()
                if self.manager is not None and hasattr(self.manager, "active_ball") else None)
        both = ball is not None and laser is not None and not self.dragging
        if not both:
            self._confused_seen = False
        laser_into = (laser is not None and self.brain.wants_laser() and not seeking
                      and not self.dragging
                      and self.brain.state not in ("sleep", "perch_sleep", "eat", "drink",
                                                   "picked", "confused"))
        focus_on = bool(ctx.get("focus_active"))
        dt_eff = dt * 0.35 if focus_on else dt  # cozy: needs decay slowly during focus
        if self.brain.state == "confused":
            # stand still, glance between the ball and the red dot, then pounce
            now_c = time.monotonic()
            self.brain.tick_stats(dt_eff)
            if both and now_c >= self._confused_next_glance:
                goal_x = ball.center().x() if self._confused_side > 0 else laser[0]
                self.facing = 1 if goal_x >= self.center().x() else -1
                self._confused_next_glance = now_c + 0.34
                self._confused_side *= -1
            if now_c >= self._confused_until or not both:
                self._confused_seen = True
                self.target_item = None
                self._laser_anchor = None
                if laser is not None:
                    self.brain.set_state("laser_chase")  # the laser wins
                else:
                    self.brain.set_state("look_cursor", short=True)
                self._on_enter_state(self.brain.state, other)
            self._physics_tick(dt)
            self._hud_tick()
            self.update()
            return
        if both and not self._confused_seen and self.brain.state not in (
                "sleep", "perch_sleep", "eat", "drink", "picked"):
            self._confused_seen = True
            self.brain.set_state("confused")
            self._confused_until = time.monotonic() + self.rng.uniform(1.3, 1.6)
            self._confused_next_glance = 0.0
            self._confused_side = 1
            self.particles.pop("?")
            self.say(self.rng.choice(["Ball?! Red dot?! Wait…", "???"]), 1.8)
            self.brain.tick_stats(dt_eff)
            self._physics_tick(dt)
            self._hud_tick()
            self.update()
            return
        if seeking:
            self.brain.state = "walk"
            self.brain.state_left = max(self.brain.state_left, 0.4)
            self.brain.tick_stats(dt_eff)
            if self._arrived_at_item():
                self._reach_item()
        elif laser_into:
            self.brain.tick_stats(dt_eff)
            c = self.center()
            dist = math.hypot(laser[0] - c.x(), laser[1] - c.y())
            if dist < 120:
                if self.brain.state != "laser_crouch":
                    self.brain.set_state("laser_crouch", short=True)
                    self._laser_anchor = laser
                self.brain.state_left = max(self.brain.state_left, 0.4)
            else:
                if self.brain.state == "laser_crouch" and self._laser_anchor is not None and \
                        math.hypot(laser[0] - self._laser_anchor[0],
                                   laser[1] - self._laser_anchor[1]) > 170:
                    # it darted away — pounce!
                    self.brain.set_state("jump", short=True)
                    self.hearts(2)
                    self._bond_gain("laser")
                    self._laser_anchor = None
                elif self.brain.state != "laser_chase":
                    self.brain.set_state("laser_chase")
        elif ctx.get("cowork_rate", 0) >= 3 and not seeking and not self.dragging \
                and self.brain.state not in ("sleep", "perch_sleep", "eat", "drink", "picked", "cowork_tap"):
            self.brain.tick_stats(dt_eff)
            self.brain.set_state("cowork_tap")
        else:
            self.brain.advance(dt_eff, ctx)
        if focus_on and not seeking and not laser_into and self.brain.state not in (
                "sleep", "perch_sleep", "eat", "drink", "picked", "focus_buddy",
                "trick_roll", "trick_backflip", "zoomies", "gift_bring",
                "laser_chase", "laser_crouch", "play", "jump", "run", "chase_toy", "chase_pet",
                "cowork_tap"):
            # only settle pets out of calm states — never stomp tricks/chases
            self.brain.set_state("focus_buddy")
        if self.brain.state != was:
            self._on_enter_state(self.brain.state, other)
        # occasional social life with nearby companions
        now_s = time.monotonic()
        if now_s - self._last_social > 6 and other is not None \
                and self.brain.state in ("idle", "sit", "groom", "look_cursor", "focus_buddy") \
                and self.rng.random() < dt * 0.05:
            self._last_social = now_s
            self._try_social(other)
        if not self.dragging:
            self._perch_update()
        if self.dragging:
            self.grounded = False
        else:
            self._move(dt, other)
        self._hud_tick()
        self._physics_tick(dt)
        self.update()

    def _try_social(self, other=None, action=None):
        """Cuddle-nap / groom / tag with a nearby companion.  Returns the
        action name or None.  First-time pairs log a friendship milestone."""
        if other is None:
            other, dist = self._nearest_other(maxd=230)
            if other is None:
                return None
        action = action or self.rng.choice(["cuddle", "groom", "tag"])
        my_id = self.record.get("id")
        other_id = other.record.get("id") if hasattr(other, "record") else None
        if hasattr(other, "bond"):
            self.bond.record_friend(other_id, getattr(other, "name", "friend"))
            other.bond.record_friend(my_id, self.name)
        if action == "cuddle":
            self._social_mode = "cuddle"
            self.target_pet = other
            self.brain.set_state("chase_pet")
        elif action == "groom":
            self._social_mode = "groom"
            self.brain.set_state("groom")
            other.hearts(3)
            self._bond_gain("social")
            self.say(" grooming time", 1.4)
        elif action == "tag":
            self._social_mode = "tag"
            self.target_pet = other
            self.brain.set_state("chase_pet")
            if hasattr(other, "brain"):
                other.brain.set_state("run")
                dx = other.center().x() - self.center().x()
                direction = 1 if dx >= 0 else -1
                other.wander_target = QPointF(other.center().x() + direction * 280,
                                              other.ground_y())
                other.facing = direction
        return action

    def _perch_update(self):
        """Ride/drop logic, evaluated against the manager's ~5 Hz ledge
        snapshot: slow window drags carry the pet along; disappearance,
        occlusion, or a rapid jump of the window drops it (surprised)."""
        if self._perch_hwnd is None:
            return
        if self.brain.state not in ("perch_walk", "perch_sleep", "wall_climb") and not self.dragging \
                and not (self.brain.state == "focus_buddy" and self._perched):
            # brain decided to leave: hop off gracefully (no surprise)
            self._perched = False
            self._perch_hwnd = None
            self._perch_rect = None
            self._falling = True
            return
        ledge = self._ledge_by_hwnd(self._perch_hwnd)
        if ledge is None:
            self.drop_perch(surprise=True)
            return
        now = time.monotonic()
        prev = self._perch_rect
        if prev is not None and (ledge.x, ledge.y) != (prev.x, prev.y):
            # dt is floored at the poll cadence: a window grabbed and dragged
            # in the same instant we mounted it shouldn't read as a teleport
            if rapid_move(prev, ledge, max(now - self._perch_rect_t, 0.2)):
                self.drop_perch(surprise=True)
                return
            if self._perched:
                # ride along with the slowly-dragged window
                self._xf += ledge.x - prev.x
                self._yf = ledge.y - self.height() + 1
                lo, hi = ledge.x, max(ledge.x, ledge.right - self.width() + 1)
                self._xf = max(lo, min(hi, self._xf))
                if self._perch_target_x is not None:
                    self._perch_target_x += ledge.x - prev.x
            self._perch_rect = ledge
            self._perch_rect_t = now
        elif prev is None:
            self._perch_rect = ledge
            self._perch_rect_t = now
        # occluded by a higher-z window covering our perch point?
        cx = self._xf + self.width() / 2
        if is_occluded(ledge, self._ledges(), cx, ledge.y + 2):
            self.drop_perch(surprise=True)

    def _pick_perch_target(self, ledge):
        lo = ledge.x + 6
        hi = max(lo, ledge.right - self.width() - 5)
        self._perch_target_x = self.rng.uniform(lo, hi) if hi > lo else lo

    def _on_enter_state(self, state, other=None):
        fam = FAMILIES[self.breed["family"]]
        if state in ("walk", "run", "swim"):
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
            self._bed_target = self._furniture_nearest("bed")
            if self._bed_target is not None:
                self._bed_target.lower()
            self.say("", 1.5)
        elif state == "sniff":
            if self.brain.stats["hunger"] < 55:
                self._bowl_target = self._furniture_nearest("bowls")
        elif state == "play":
            if self.rng.random() < .45:
                self._toy_target = self._furniture_nearest(
                    self.rng.choice(["basket", "post"]))
        elif state == "wake":
            self.say("…morning! ", 1.8)
        elif state in ("jump", "play"):
            self.play_sound("excited")
        elif state == "eat":
            self.play_sound("eat")
        elif state in ("annoyed", "picked"):
            self.sweat(2)
        elif state == "mini_roar":
            self.particles.ring(0.74, 0.38, color="#E8A33D")
            self.particles.ring(0.8, 0.34, color="#E8735A")
            self.play_sound("roar")
        elif state == "jaw_chomp":
            self.play_sound("snap")
        elif state == "breath_puff":
            _elem = {"ice_dragon": "#BFE8FF", "baby_dragon": "#FF9E5E",
                     "phoenix": "#FFC46B", "kitsune": "#F5B7CD"}.get(self.breed["id"], "#FFB37A")
            self.particles.puff(0.82, 0.58, color=_elem, n=7)
            self.play_sound("excited")
        elif state == "hover":
            self.sparkles(2)
        elif state == "wall_climb":
            c = self.center()
            ledge = nearest_ledge(self._ledges(), c.x(), c.y())
            if ledge is None:
                self.brain.set_state("idle", short=True)
            else:
                self._perch_hwnd = ledge.hwnd
                self._perch_rect = ledge
                self._perch_rect_t = time.monotonic()
                self._perched = False
        elif state in ("perch_walk", "perch_sleep"):
            if self._perched and self._perch_hwnd is not None:
                pass  # already up here (e.g. walked then decided to nap)
            else:
                c = self.center()
                ledge = nearest_ledge(self._ledges(), c.x(), c.y())
                if ledge is None:
                    self.brain.set_state("sleep" if state == "perch_sleep" else "idle", short=True)
                else:
                    self._perch_hwnd = ledge.hwnd
                    self._perch_rect = ledge
                    self._perch_rect_t = time.monotonic()
                    self._perched = False
                    self._pick_perch_target(ledge)

    def _pick_wander(self, run=False, geo=None):
        # Choose a target screen: usually the current one, sometimes a
        # neighbouring monitor (pets can cross between displays).
        if geo is not None:
            bounds = [_rect_bounds(geo)]
        else:
            cur = _rect_bounds(self._screen_geo())
            bounds = [cur]
            for b in _all_screen_bounds():
                if b == cur:
                    continue
                bcx, bcy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                ccx, ccy = self._xf + self.width() / 2, self._yf + self.height() / 2
                if abs(bcx - ccx) < 2200 and abs(bcy - ccy) < 1400:
                    bounds.append(b)
        chosen = bounds[0] if len(bounds) == 1 or self.rng.random() < .65 \
            else self.rng.choice(bounds[1:])
        l, t, r, b = chosen
        w, h = self.width(), self.height()
        lo_x, hi_x = l, max(l, r - w + 1)
        x = self.rng.uniform(lo_x, hi_x)
        # bias towards nearby points so pets don't teleport across screens
        if abs(self._xf - x) > 900:
            x = max(lo_x, min(hi_x, self._xf + self.rng.uniform(-700, 700)))
        fam = FAMILIES[self.breed["family"]]
        ground = b - h + 1
        if fam.get("fly") and self.rng.random() < .45:
            lo_y, hi_y = t, ground
            y = self.rng.uniform(lo_y, hi_y) if hi_y > lo_y else lo_y
            y = max(lo_y, min(hi_y, y))
        else:
            y = ground
        return QPointF(x, y)

    def _desired_target(self, other):
        st = self.brain.state
        if st == "wall_climb" and self._perch_hwnd is not None:
            ledge = self._ledge_by_hwnd(self._perch_hwnd) or self._perch_rect
            if ledge is not None:
                # hang/climb on the window's left edge, just below its top
                return QPointF(ledge.x - self.width() * 0.72, ledge.y + 24)
        if st in ("perch_walk", "perch_sleep") and self._perch_hwnd is not None and not self._perched:
            ledge = self._ledge_by_hwnd(self._perch_hwnd) or self._perch_rect
            if ledge is not None:
                mount_x = max(ledge.x, min(max(ledge.x, ledge.right - self.width() + 1), self._xf))
                return QPointF(mount_x, ledge.y - self.height() + 1)
        if st == "stalk":
            c = QCursor.pos()
            return QPointF(c.x() - self.width() / 2, self.ground_y())
        if st == "laser_chase":
            laser = self._laser_pos()
            if laser is not None:
                return QPointF(laser[0] - self.width() / 2, laser[1] - self.height() / 2 + 6)
        if st == "focus_buddy":
            if self._perched:
                return None  # already settled up high — stay put
            geo = self._screen_geo()
            return QPointF(geo.right() - self.width() - 14, geo.bottom() - self.height() + 1)
        if st == "sleep" and self._bed_target is not None:
            a = self._bed_target.anchor_point()
            return QPointF(a.x() - self.width() / 2, a.y() - self.height() * 0.55)
        if st == "sniff" and self._bowl_target is not None:
            a = self._bowl_target.anchor_point()
            return QPointF(a.x() - self.width() / 2, a.y() - self.height() + 4)
        if st in ("play", "groom") and self._toy_target is not None:
            a = self._toy_target.anchor_point()
            return QPointF(a.x() - self.width() / 2, a.y() - self.height() + 4)
        if st == "gift_bring":
            c = QCursor.pos()
            return QPointF(c.x() - self.width() / 2, self.ground_y())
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
        if self.wander_target is not None and st in ("walk", "run", "swim", "stalk"):
            return self.wander_target
        return None

    def _seeking(self):
        return (self.target_item is not None and not self.target_item.consumed
                and not getattr(self.target_item, "fading", False))

    def _arrived_at_item(self):
        if not self.target_item: return False
        d = (self.center() - self.target_item.center()).manhattanLength()
        return d < 78

    def _deliver_gift(self):
        gift_name, gift_icon = self.rng.choice(
            [(" Flower", ""), (" Shiny pebble", ""), (" Paper star", ""),
             (" Clover", "")])
        self.brain.set_state("idle", short=True)
        if self.manager is not None and hasattr(self.manager, "spawn_item_for"):
            self.manager.spawn_item_for(self, "keepsake", gift_name, gift_icon)
        self.particles.confetti(8)
        self.say(" for you!", 1.8)

    def _reach_item(self):
        item = self.target_item
        self.target_item = None
        if item.kind == "keepsake":
            self.bond.add_keepsake("keepsake", item.name)
            self.brain.set_state("play", short=True)
            self.say(f"{item.name} — thank you! ", 2.2)
            self.hearts(5); self.play_sound("excited")
            item.consume(); return
        if item.kind == "water":
            self.brain.react_drank(); self.say(" glug glug", 1.6); self._bond_gain("drink")
        elif item.kind == "toy":
            self.brain.set_state("play"); self.brain.stats["happiness"] = min(100, self.brain.stats["happiness"] + 12)
            self.brain.stats["energy"] = max(0, self.brain.stats["energy"] - 5)
            self.say(" got it!", 1.6); self.hearts(3); self.play_sound("excited"); self._bond_gain("play")
            item.consume(); return
        else:
            self.brain.react_fed(item.name); self.say(f"{item.name} — yum! ", 1.8); self._bond_gain("feed")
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
        if st == "stalk": base *= 0.55  # low predatory prowl
        if st in ("perch_walk", "perch_sleep") and not self._perched:
            base *= 2.3  # purposeful climb toward the ledge
            self.brain.state_left = max(self.brain.state_left, 1.2)
        # mount arrival tolerance: bottom lands within a few px of the top edge
        if st in ("perch_walk", "perch_sleep") and not self._perched and self._perch_hwnd is not None:
            lg = self._ledge_by_hwnd(self._perch_hwnd) or self._perch_rect
            if lg is not None:
                cxm = self._xf + self.width() / 2
                if abs((self._yf + self.height() - 1) - lg.y) <= 8 and lg.x <= cxm <= lg.right:
                    self._perched = True
                    self._pick_perch_target(lg)
                    if self.bond.counters.get("perch", 0) == 0:
                        self.bond.add_milestone("First window perch! ", "")
                    self._bond_gain("perch")
        target = self._desired_target(other)
        # perched pets walk the ledge top itself (no gravity, no floor target)
        if self._perched and st in ("perch_walk", "perch_sleep"):
            ledge = self._ledge_by_hwnd(self._perch_hwnd) or self._perch_rect
            if ledge is not None:
                self._yf = ledge.y - self.height() + 1
                self.vy = 0.0
                if st == "perch_walk":
                    if self._perch_target_x is None:
                        self._pick_perch_target(ledge)
                    dx = self._perch_target_x - self._xf
                    if abs(dx) > 4:
                        step = min(abs(dx), base * dt)
                        self._xf += step if dx > 0 else -step
                        self.facing = 1 if dx > 0 else -1
                    else:
                        self._pick_perch_target(ledge)
                        self.brain.state_left = max(self.brain.state_left, 2.5)
                target = None
        _motion_ok = st not in ("sleep", "sit", "eat", "drink", "picked") or \
            (st == "sleep" and self._bed_target is not None)
        if target is not None and _motion_ok:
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
                if st in ("walk", "run", "swim"): self.brain.state_left = min(self.brain.state_left, 0.05)
                if st in ("perch_walk", "perch_sleep") and not self._perched:
                    self._perched = True
                    ledge = self._ledge_by_hwnd(self._perch_hwnd) or self._perch_rect
                    if ledge is not None:
                        self._pick_perch_target(ledge)
                    if self.bond.counters.get("perch", 0) == 0:
                        self.bond.add_milestone("First window perch! ", "")
                    self._bond_gain("perch")
                    self.say(" perch!", 1.0) if self.rng.random() < .4 else None
                if st == "sniff" and self._bowl_target is not None:
                    if time.monotonic() - self._last_bowl > 45:
                        self._last_bowl = time.monotonic()
                        self.brain.stats["hunger"] = min(100, self.brain.stats["hunger"] + 20)
                        self.brain.set_state("eat", short=True)
                        self.particles.crumbs(3)
                        self.say(" snack time!", 1.4)
                    self._bowl_target = None
                if st == "play" and self._toy_target is not None:
                    self.hearts(3); self._bond_gain("play"); self._toy_target = None
                if st == "groom" and self._toy_target is not None:
                    self.sparkles(4); self._toy_target = None
                if st == "gift_bring":
                    self._deliver_gift()
                if st == "focus_buddy":
                    self.brain.state_left = max(self.brain.state_left, 2.0)
                if st == "laser_chase":
                    self.brain.set_state("laser_crouch", short=True)
                    self._laser_anchor = self._laser_pos()
                if st == "chase_pet":
                    if self._social_mode == "cuddle":
                        self.brain.set_state("sit"); self.hearts(3)
                        self._bond_gain("social")
                        if self.target_pet:
                            self.target_pet.brain.set_state("sit"); self.target_pet.hearts(3)
                    else:
                        self.brain.set_state("play"); self.hearts(2)
                        if self._social_mode == "tag":
                            self._bond_gain("social")
                        if self.target_pet: self.target_pet.brain.set_state("play"); self.target_pet.hearts(2)
                    self._social_mode = None
                self.wander_target = None
        # gravity / ground settle (non-flying pets sink back to the floor)
        fam = FAMILIES[self.breed["family"]]
        if not fam.get("fly") and not self._perched:
            if self._yf < ground - 1 and st not in ("jump",):
                # gentle drift down except when flying target selected
                if target is None or abs(target.y() - ground) < 2:
                    self.vy += 900 * dt
                    self._yf += self.vy * dt
                    if self._yf >= ground:
                        self._yf = ground; self.vy = 0
                        was_falling = self._falling
                        self._falling = False
                        if was_falling or st == "picked":
                            # landing squash (renderer jump pose) after a drop
                            self.brain.set_state("jump", short=True)
                            self.particles.dust(6, x=0.5, y=0.96)
            else:
                self.vy = 0
                if st == "jump":
                    self._yf = ground
        # facing idle pets look at nearby cursor
        if target is None and st in ("idle", "sit", "look_cursor", "petted", "groom"):
            cur = QCursor.pos()
            if abs(cur.x() - self.center().x()) < 360:
                self.facing = 1 if cur.x() >= self.center().x() else -1
        # clamp inside the union of all screens (negative coords included)
        self.normalize_position()
        self._apply_pos()

    def sweat(self, n=2):
        self.particles.sweat(n)

    # ------------------------------------------------------------ painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        st = self.brain.state
        if self.dragging: st = "picked"
        st = {"perch_walk": "walk", "perch_sleep": "sleep",
              "laser_chase": "run"}.get(st, st)
        cur = QCursor.pos()
        look = (max(-1, min(1, (cur.x() - self.center().x()) / 130)),
                max(-1, min(1, (cur.y() - self.center().y()) / 160)))
        _bt = time.monotonic()
        blink = 1.0 if (_bt % 3.9) < 0.12 else 0.0
        if _bt < self._slow_blink_until:  # affectionate slow blink (double-click)
            _u = max(0.0, min(1.0, 1.0 - (_bt - (self._slow_blink_until - 0.9)) / 0.9))
            blink = max(blink, math.sin(math.pi * _u))
        happy = self.brain.stats["happiness"] > 72 or st == "petted"
        cfg = dict(self.cfg); cfg["_look"] = look
        cfg["_state_t"] = time.monotonic() - self._state_since
        cfg["_head_tilt"] = self._springs["head"].x
        cfg["_ear_lag"] = self._springs["ear"].x
        cfg["_tail_spring"] = self._springs["tail"].x
        cfg["_acc_bounce"] = self._springs["acc"].x
        cfg["_drag_tilt"] = self._springs["tilt"].x
        cfg["_pose"] = dict(self._blender.current)
        if self.brain.state == "focus_buddy":
            cfg["_focus_prop"] = "mug" if len(self.name) % 2 == 0 else "book"
        # How far the window floats above its screen's floor (0 grounded,
        # ~1.5 dragged high) — drives the contact-shadow shrink in draw_pet
        # and the drowsy half-lids when sleepiness runs high.
        gap = self.ground_y() - self._yf
        cfg["_airborne"] = 0.0 if (gap <= 3 or self._perched) else min(1.5, gap / 220.0)
        cfg["_sleepy"] = self.brain.stats["sleepiness"] > 72 and st != "sleep"
        t = time.monotonic()
        drawn_sprite = False
        if cfg.get("sprite_pack") and self.manager is not None and hasattr(self.manager, "get_sprite_pack"):
            pack = self.manager.get_sprite_pack(cfg["sprite_pack"])
            if pack is not None:
                # Tasteful motion polish on real frames (never distorting
                # the artwork): grounded contact shadow that shrinks when
                # airborne, <=12% squash-and-stretch, slight drag lean.
                _air = float(cfg.get("_airborne", 0.0) or 0.0)
                _gy = h * (188 / 220)
                _sh_rx = w * 0.30 * (1.0 - 0.42 * min(_air, 1.5) / 1.5)
                _sh_a = int(74 * (1.0 - 0.55 * min(_air, 1.0)))
                if _sh_a > 4 and not self._perched:
                    p.save()
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(QColor(62, 42, 22, _sh_a)))
                    p.drawEllipse(QRectF(w / 2 - _sh_rx, _gy - h * 0.012,
                                         _sh_rx * 2, h * 0.045))
                    p.restore()
                _sy = 1.0
                if st == "jump" and "_state_t" in cfg:
                    _sy = max(0.90, min(1.10, jump_pose(cfg["_state_t"])[1]))
                elif st == "petted":
                    _sy = 1.0 - 0.08 * (0.5 + 0.5 * math.sin(t * 9))
                elif st == "sleep":
                    _sy = 1.0 + 0.025 * math.sin(t * 1.4)  # gentle breathing pulse
                _tilt = float(cfg.get("_drag_tilt", 0.0) or 0.0)
                p.save()
                p.translate(w / 2, _gy)
                if _tilt:
                    p.rotate(_tilt)
                if _sy != 1.0:
                    p.scale(1.0 / math.sqrt(_sy), _sy)
                p.translate(-w / 2, -_gy)
                drawn_sprite = draw_sprite_frame(
                    p, pack, st, t, self.facing, w, h,
                    smooth=(not getattr(pack, "pixel_art", False)
                            and cfg.get("style") != "pixel"))
                p.restore()
        if drawn_sprite:
            pass
        elif cfg.get("style") == "pixel":
            sw, sh, dw, dh = pixel_dest(w, h)
            small = render_pixmap(self.breed, cfg, state=st, t=t, facing=self.facing,
                                  w=sw, h=sh, look=look, blink=blink, happy=happy)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawPixmap(QRectF((w - dw) / 2, (h - dh) / 2, dw, dh), small, QRectF(small.rect()))
        else:
            p.save()
            s = w / CANVAS_W
            p.scale(s, s)
            draw_pet(p, self.breed, cfg, state=st, t=t, facing=self.facing,
                     look=look, blink=blink, happy=happy)
            p.restore()
        self._draw_particles(p, t)
        p.end()

    def _draw_particles(self, p, t):
        self.particles.draw(p, self.width(), self.height())

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths and self.manager is not None and hasattr(self.manager, "import_media"):
            self.manager.import_media(paths)
            e.acceptProposedAction()
        else:
            e.ignore()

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
                self.sweat(2)
                self.say("!", 0.9)
            if self.dragging:
                _tmove = time.monotonic()
                _mdt = max(0.008, _tmove - self._last_move_t)
                self._drag_vx = 0.65 * self._drag_vx + 0.35 * (delta.x() / _mdt)
                self._drag_vy = 0.65 * self._drag_vy + 0.35 * (delta.y() / _mdt)
                self._last_move_t = _tmove
                self._xf += delta.x(); self._yf += delta.y()
                self.normalize_position()  # can't be dragged into the void between monitors
                self._press = cur; self._apply_pos()
            else:
                # petting stroke without dragging off
                now = time.monotonic()
                if now - self._last_pet_ts > 0.45 and self.brain.state != "sleep":
                    self._last_pet_ts = now
                    self.brain.react_petted(); self.hearts(3); self.play_sound("happy"); self._bond_gain("pet")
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
                    self.brain.react_petted(); self.say(" …five more minutes…", 1.8) if self.brain.state == "annoyed" else None
                else:
                    self.brain.react_petted(); self.hearts(4); self.play_sound("happy"); self._bond_gain("pet")
                    self.say(self.rng.choice(["", "hehe~", "purr…", " "]), 1.2)
                    self._show_hud(reveal_chat=True)
            self._press = None
        e.accept()

    def mouseDoubleClickEvent(self, e):
        self.brain.set_state("play"); self.hearts(4); self.play_sound("excited")
        self._slow_blink_until = time.monotonic() + 0.9  # affectionate slow blink
        # double-click = open the quick-chat pill with the keyboard ready
        self._show_hud()
        if self._hud is not None:
            self._hud.reveal_chat(focus=True)
            a = self.head_global_rect()
            self._hud.place_above((a.x() - 30, a.y() - 80, a.width() + 60, a.height() + 90),
                                  _all_screen_bounds())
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
        self.brain.react_called(); self.say(f"{self.name}! ", 1.6); self.play_sound("happy")
        self.brain.set_state("follow_cursor")

    def toggle_sleep(self):
        if self.brain.state == "sleep":
            self.brain.set_state("wake"); self.say(" awake!", 1.4)
        else:
            self.brain.set_state("sleep"); self.say(" good night…", 1.8)

    def brush(self):
        self.brain.react_brushed(); self.sparkles(7); self.say(" so shiny!", 1.6); self.play_sound("happy"); self._bond_gain("groom")

    def bathe(self):
        r = self.brain.react_bathed(); self.bubbles(9); self._bond_gain("bathe")
        self.say(" splish splash!" if r == "bathed" else " I hate baths!", 1.8)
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
        if bg.save(path):
            self.say(f" saved!\n{os.path.basename(path)}", 2.4); self.play_sound("excited")
        else:
            logger.error("photo could not be written to %s", path)
            self.say(" photo failed to save", 2.0)

    # ------------------------------------------------------------ menu
    def contextMenuEvent(self, e):
        fam = FAMILIES[self.breed["family"]]
        m = QMenu(self)
        dark = bool(self.manager.settings.get("theme_dark", False)) if self.manager and hasattr(self.manager, "settings") else False
        m.setStyleSheet(menu_qss(dark))
        m.addAction(f" Pet {self.name}", lambda: (self.brain.react_petted(), self.hearts(5)))
        feed = m.addMenu(" Feed…")
        for f in fam["foods"]:
            feed.addAction(f, lambda _f=f: self._feed(_f, "food"))
        m.addAction(" Give water", lambda: self._feed("Water bowl", "water"))
        toy = m.addMenu(" Play…")
        for tn in fam["toys"]:
            toy.addAction(tn, lambda _t=tn: self._throw_toy(_t))
        act_laser = m.addAction(" Laser pointer")
        act_laser.setCheckable(True)
        act_laser.setChecked(bool(self.manager.laser_active()) if self.manager and hasattr(self.manager, "laser_active") else False)
        act_laser.triggered.connect(lambda on: self.manager.toggle_laser(on) if self.manager and hasattr(self.manager, "toggle_laser") else None)
        m.addSeparator()
        m.addAction(" Brush fur", self.brush)
        m.addAction(" Bathe", self.bathe)
        m.addAction(f" Call {self.name}", self.call_pet)
        m.addAction(" Sleep / Wake", self.toggle_sleep)
        m.addAction(" Take photo", self.take_photo)
        tricks_menu = m.addMenu(" Tricks")
        for key, (label, req, emoji) in TRICKS.items():
            unlocked = self.bond.trick_unlocked(key)
            act = tricks_menu.addAction(f"{emoji} {label}" + ("" if unlocked else f"Bond Lv {req}"))
            act.setEnabled(unlocked)
            act.triggered.connect(lambda _=False, k=key: self.perform_trick(k))
        sig_actions = signature_actions(self.breed)
        if sig_actions:
            sig_menu = m.addMenu(" Species actions")
            for _st, _label, _ic in sig_actions:
                sig_menu.addAction(_label, lambda _=False, s=_st: self.perform_species_action(s))
        m.addAction(" Pet Journal", self.open_journal)
        m.addSeparator()
        m.addAction(" Customize…", lambda: self.manager.open_creator(self) if self.manager else None)
        act_ct = m.addAction(" Click-through (ignore mouse)")
        act_ct.setCheckable(True); act_ct.setChecked(self.click_through)
        act_ct.triggered.connect(lambda on: self.set_click_through(on))
        m.addSeparator()
        m.addAction(f" Add another pet…", lambda: self.manager.open_creator(None) if self.manager else None)
        m.addAction(" Dismiss pet (put away)",
                    lambda: self.manager.remove_pet(self) if self.manager else self.close())
        # stats footer (disabled item)
        s = self.brain.stats
        info = m.addAction(f"{self.name} the {self.breed['name']} · {self.brain.personality} · "
                           f"{s['hunger']:.0f} {s['thirst']:.0f} {s['happiness']:.0f} {s['energy']:.0f}")
        info.setEnabled(False)
        m.exec(e.globalPos())

    def _feed(self, name, kind):
        icon = FOOD_ICONS.get(name, "bowl") if kind != "water" else "drop"
        if self.manager and hasattr(self.manager, "spawn_item_for"):
            self.manager.spawn_item_for(self, kind, name, icon)
        self.say(f"{name}!", 1.2)

    def _throw_toy(self, name):
        icon = TOY_ICONS.get(name, "ball")
        if self.manager and hasattr(self.manager, "spawn_item_for"):
            self.manager.spawn_item_for(self, "toy", name, icon, thrown=True)
        self.brain.set_state("chase_toy")
