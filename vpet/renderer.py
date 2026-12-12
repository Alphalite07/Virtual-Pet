"""Procedural skeletal-style pet renderer (QPainter, no static images).

Every animal is drawn from articulated parts â€” body, head, ears/horns,
snout, legs, tail, wings â€” whose joint angles are driven by the current
animation state and a gait phase.  That gives smooth walking cycles,
tail wags, chewing, curled-up sleeping, head tilts, grooming paws,
species quirks (trunks, antlers, wool, spikes, beaks...) and accessories,
all parameterised by breed + user customisation.
"""
from __future__ import annotations
import math, random
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPixmap, QRadialGradient
from .data import FAMILIES
from .motion import jump_pose
from .rig import build_quad_rig, pose_for_state

CANVAS_W, CANVAS_H, GROUND_Y = 280, 220, 188
_LENGTHS = {"dachshund": 1.5, "corgi": 0.9, "ferret": 1.5, "otter": 1.4, "mouse": 1.45,
            "rat": 1.4, "capybara": 1.1, "elephant": 1.05, "whippet": 1.25}
def C(hexs, darker=100):
    c = QColor(hexs) if isinstance(hexs, str) else QColor(hexs)
    return c.darker(darker) if darker != 100 else c

def _spots(seed_name, n, rng_seed_extra=0):
    rnd = random.Random(sum(ord(c) * (i + 7) for i, c in enumerate(seed_name)) + rng_seed_extra)
    return [(rnd.uniform(-.82, .82), rnd.uniform(-.7, .55), rnd.uniform(.09, .24)) for _ in range(n)]

def _is_light(col: QColor):
    return (col.red() * 299 + col.green() * 587 + col.blue() * 114) / 1000 > 150

class _P:
    """Tiny painter helpers bound to one painter/colour context."""
    def __init__(self, p: QPainter, outline_w=2.0):
        self.p = p
        self.ow = outline_w

    def pen(self, col, w=None):
        pen = QPen(col, self.ow if w is None else w)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        self.p.setPen(pen)

    def fill_pen(self, fill, outline=None):
        self.p.setBrush(QBrush(fill))
        if outline is None:
            # Soft tinted outline: a shade of the fill itself, never pure
            # black and never the same harsh bite on dark fur as on pale fur.
            lum = (fill.red() * 299 + fill.green() * 587 + fill.blue() * 114) / 1000
            outline = fill.darker(124) if lum > 95 else fill.darker(108)
        self.pen(outline)

    def blob_path(self, cx, cy, rx, ry, plump=0.08):
        """Organic bezier silhouette: fuller cheeks/haunches, tapered top."""
        from PyQt6.QtGui import QPainterPath
        path = QPainterPath()
        path.moveTo(cx - rx, cy)
        path.cubicTo(cx - rx * .92, cy - ry * .82, cx - rx * .45, cy - ry, cx, cy - ry)
        path.cubicTo(cx + rx * .45, cy - ry, cx + rx * .92, cy - ry * .82, cx + rx, cy)
        path.cubicTo(cx + rx * (1 + plump), cy + ry * .30, cx + rx * .82, cy + ry * .82, cx, cy + ry)
        path.cubicTo(cx - rx * .82, cy + ry * .85, cx - rx * (1 + plump), cy + ry * .28, cx - rx, cy)
        return path

    def blob(self, cx, cy, rx, ry, fill, plump=0.08):
        self.fill_pen(fill)
        self.p.drawPath(self.blob_path(cx, cy, rx, ry, plump))

    def soft_ell(self, x, y, rx, ry, col, rot=0.0):
        """Filled ellipse with no stroke (shadows, highlights, blush)."""
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(QBrush(col))
        if rot:
            self.p.save(); self.p.translate(x, y); self.p.rotate(rot)
            self.p.drawEllipse(QPointF(0, 0), rx, ry); self.p.restore()
        else:
            self.p.drawEllipse(QPointF(x, y), rx, ry)

    def circ(self, x, y, r, fill):
        self.fill_pen(fill)
        self.p.drawEllipse(QPointF(x, y), r, r)

    def ell(self, x, y, rx, ry, fill, rot=0.0):
        self.fill_pen(fill)
        if rot:
            self.p.save(); self.p.translate(x, y); self.p.rotate(rot)
            self.p.drawEllipse(QPointF(0, 0), rx, ry); self.p.restore()
        else:
            self.p.drawEllipse(QPointF(x, y), rx, ry)

    def thick_line(self, pts, col, w):
        self.pen(col, w)
        prev = None
        for pt in pts:
            if prev is not None: self.p.drawLine(QPointF(*prev), QPointF(*pt))
            prev = pt

    def poly(self, pts, fill):
        self.fill_pen(fill)
        self.p.drawPolygon([QPointF(x, y) for x, y in pts])


def draw_pet(painter: QPainter, breed, cfg=None, *, state="idle", t=0.0, facing=1,
             look=(0.0, 0.0), blink=False, happy=False):
    """Draw one pet in a CANVAS_W x CANVAS_H box, ground at GROUND_Y.

    cfg overrides: fur, belly, eye, pattern, ear, tail, fluffy, accessory,
    acc_color, style (cartoon|kawaii|pixel|realistic), scale_mul, gender.
    """
    cfg = cfg or {}
    blink = 1.0 if blink is True else float(blink or 0.0)  # float eyelid closure 0..1
    fam = FAMILIES[breed["family"]]
    fur = C(cfg.get("fur", breed["fur"]))
    belly = C(cfg.get("belly", breed.get("belly", "#f5ead9")))
    eye_c = C(cfg.get("eye", breed.get("eye", "#3a2415")))
    pattern = cfg.get("pattern", breed.get("pattern", "none"))
    ear_type = cfg.get("ear", breed.get("ear", fam["ear"]))
    tail_type = cfg.get("tail", breed.get("tail", fam["tail"]))
    fluffy = cfg.get("fluffy", breed.get("fluffy", False))
    style = cfg.get("style", "cartoon")
    scale = breed.get("scale", 1.0) * cfg.get("scale_mul", 1.0)
    d = _P(painter, outline_w=1.2 if style == "realistic" else 2.0)
    dark = fur.darker(122); light = fur.lighter(112)
    pat_col = belly if _is_light(fur) and pattern in ("saddle", "points", "mask") else \
        (C("#e08a3c") if pattern == "calico" else (fur.darker(150) if _is_light(fur) else fur.lighter(135)))

    kawaii = style == "kawaii"
    realistic = style == "realistic"
    head_mul = (1.3 if kawaii else 0.92 if realistic else 1.0) * fam["head"]
    eye_mul = 1.5 if kawaii else 0.78 if realistic else 1.0

    # ---- pose parameters from animation state ----------------------------
    gait_f = 6.0 * fam["gait"] * (2.0 if state == "run" or state == "chase_toy" else 1.0)
    moving = state in ("walk", "run", "chase_toy", "chase_pet", "follow_cursor",
                       "perch_walk", "laser_chase", "zoomies")
    phase = t * gait_f
    bob = (abs(math.sin(phase)) * (5 if state in ("run", "chase_toy") else 2.2)) if moving else \
        (math.sin(t * 1.5) * 1.2 if state == "idle" else 0.0)
    breathe = 1.0 + 0.018 * math.sin(t * (2.2 if state != "sleep" else 1.1))
    y_off = -bob
    head_drop = 0.0; head_tilt = 0.0; leg_mode = "normal"; body_rot = 0.0
    ear_back = 0.0
    if state == "sleep": head_drop, leg_mode = 26, "tucked"
    elif state in ("eat", "drink"): head_drop, leg_mode = 20, "standing"
    elif state == "sniff": head_drop = 14
    elif state == "special" and breed["family"] in ("cow", "sheep", "goat", "deer"):
        head_drop = 22  # grazing
    elif state == "sit": leg_mode = "sit"; head_drop = -4
    elif state == "stretch": body_rot = -7; leg_mode = "stretch"
    elif state == "yawn_stretch":
        body_rot = -6; leg_mode = "stretch"; head_drop = -3
    elif state == "sneeze":
        st_t = cfg.get("_state_t", t)
        head_tilt = -11 * math.sin(min(1.0, st_t * 2.4) * math.pi)
        head_drop = 6 * math.sin(min(1.0, st_t * 2.4) * math.pi)
    elif state == "ruffle":
        body_rot = math.sin(t * 26) * 2.5
    elif state == "jump":
        if "_state_t" in cfg:
            y_off -= jump_pose(cfg["_state_t"])[0]
        else:
            y_off -= abs(math.sin(t * 5.5)) * 20
        # legs stay visible in the jump pose (FK front/back extension)
    elif state == "play" and breed["family"] == "rabbit":
        y_off -= abs(math.sin(t * 5.5)) * 20; leg_mode = "tucked"
    elif state == "play": y_off -= abs(math.sin(t * 4.2)) * 7
    elif state == "picked": leg_mode = "dangle"; body_rot = math.sin(t * 3) * 4
    elif state == "groom": head_tilt = math.sin(t * 5) * 7
    elif state == "petted": body_rot = math.sin(t * 9) * 2.5; head_tilt = math.sin(t * 7) * 5
    elif state == "annoyed": ear_back = 1.0
    elif state == "look_cursor": head_tilt = max(-8, min(8, look[1] * 6))
    elif state == "laser_crouch":
        # coiled spring about to pounce: low, wiggling, locked on target
        leg_mode = "sit"; head_drop = 10; body_rot = math.sin(t * 10) * 3
    elif state == "cowork_tap":
        leg_mode = "sit"; head_drop = 4
        y_off -= abs(math.sin(t * 9)) * 3
    elif state == "focus_buddy":
        leg_mode = "sit"; head_drop = 6
    elif state == "zoomies":
        y_off -= abs(math.sin(t * 7)) * 9
    elif state == "trick_backflip":
        y_off -= abs(math.sin(t * 3.4)) * 26; leg_mode = "tucked"
    elif state == "wall_climb":
        body_rot = -72; leg_mode = "wall"
    if "_head_tilt" in cfg and state in ("idle", "look_cursor", "focus_buddy", "sit"):
        head_tilt = cfg["_head_tilt"]  # spring-smoothed cursor tracking
    if cfg.get("_excited"): y_off -= abs(math.sin(t * 6)) * 4

    # ---- squash & stretch ---------------------------------------------------
    # Volume-preserving: sx = 1/sqrt(sy).  Jumps/binkies stretch while
    # airborne and squash on landing; a boop (petted) squashes briefly.
    sy = 1.0
    if state == "jump" and "_state_t" in cfg:
        sy = jump_pose(cfg["_state_t"])[1]  # anticipation/stretch/landing curve
    elif state == "jump" or (state == "play" and breed["family"] == "rabbit"):
        air = abs(math.sin(t * 5.5))
        sy = 1.0 + 0.13 * air - 0.11 * max(0.0, 1.0 - air * 3.0)
    elif state == "petted":
        sy = 1.0 - 0.08 * (0.5 + 0.5 * math.sin(t * 9))
    elif state == "play":
        sy = 1.0 + 0.05 * math.sin(t * 4.2)
    elif state == "picked":
        sy = 1.0 + 0.04 * math.sin(t * 6)
    sx = 1.0 / math.sqrt(sy) if sy > 0 else 1.0

    painter.save()
    painter.translate(CANVAS_W / 2, 0)
    painter.scale(facing, 1)
    painter.translate(-CANVAS_W / 2, 0)
    # Grounded contact shadow: shrinks and softens as the pet leaves the
    # ground (jump height, dragged aloft, or airborne from the window's
    # point of view via cfg["_airborne"]).  Drawn unrotated so it never
    # swings with body tilts.
    air = cfg.get("_airborne")
    if air is None:
        air = max(0.0, -y_off) / 22.0
    air = max(0.0, min(float(air), 1.5))
    sh_rx = 54 * (1.0 - 0.42 * air / 1.5)
    sh_alpha = int(74 * (1.0 - 0.55 * min(air, 1.0)))
    if sh_alpha > 4:
        d.soft_ell(140, GROUND_Y + 7, sh_rx, 7.5, QColor(62, 42, 22, sh_alpha))
    if body_rot:
        if state == "wall_climb":
            # rotate around the torso (not the ground pivot) so the vertical
            # climbing silhouette stays inside the canvas
            painter.translate(140, 120); painter.scale(0.82, 0.82); painter.rotate(body_rot)
            painter.translate(-140, -120)
        else:
            painter.translate(140, GROUND_Y); painter.rotate(body_rot); painter.translate(-140, -GROUND_Y)
    if sy != 1.0:
        # pivot at the ground contact point so feet stay planted while the
        # body volume redistributes
        painter.translate(140, GROUND_Y); painter.scale(sx, sy); painter.translate(-140, -GROUND_Y)
    # full-body trick rotations pivot around the torso centre
    if state == "trick_roll":
        painter.translate(140, 118); painter.scale(0.86, 0.86); painter.rotate((t * 170) % 360); painter.translate(-140, -118)
    elif state == "trick_backflip":
        painter.translate(140, 118); painter.scale(0.86, 0.86); painter.rotate(-((t * 215) % 360)); painter.translate(-140, -118)
    elif state == "chase_tail":
        painter.translate(140, 118); painter.scale(0.86, 0.86); painter.rotate((t * 150) % 360); painter.translate(-140, -118)
    # spring-driven drag pendulum tilt (set by PetWindow's drag spring)
    if cfg.get("_drag_tilt"):
        painter.translate(140, GROUND_Y - 30); painter.rotate(cfg["_drag_tilt"])
        painter.translate(-140, -(GROUND_Y - 30))
    # zoomies speed lines trailing behind the body
    if state == "zoomies":
        d.p.setPen(QPen(QColor(255, 255, 255, 150), 2.5))
        for i, yy in enumerate((GROUND_Y - 78, GROUND_Y - 58, GROUND_Y - 38)):
            off = (t * 320 + i * 47) % 34
            d.p.drawLine(QPointF(30 + off, yy), QPointF(64 + off, yy))

    body_kind = fam["body"]
    if body_kind == "bird":
        _draw_bird(d, breed, fam, fur, belly, dark, light, eye_c, state, t, phase,
                   head_mul, eye_mul, y_off, head_drop, blink, happy, cfg, pattern, fluffy)
    elif body_kind == "penguin":
        _draw_penguin(d, breed, fur, belly, dark, eye_c, state, t, phase, head_mul, eye_mul,
                      y_off, blink, cfg)
    elif body_kind == "round":
        _draw_round(d, breed, fam, fur, belly, dark, light, eye_c, pattern, pat_col,
                    state, t, phase, head_mul, eye_mul, y_off, head_drop, leg_mode,
                    blink, happy, cfg, fluffy, scale)
    else:
        _draw_quad(d, breed, fam, fur, belly, dark, light, eye_c, pattern, pat_col,
                   ear_type, tail_type, state, t, phase, moving, head_mul, eye_mul,
                   y_off, head_drop, head_tilt, leg_mode, blink, happy, cfg, fluffy,
                   scale if body_kind == "long" and breed["family"] in ("ferret", "mouse", "rat", "otter") else 1.0,
                   _LENGTHS.get(breed["id"], 1.0), ear_back, breathe)
    painter.restore()

    # Zzz for sleepers
    if state == "sleep":
        d.p.setFont(_font(13 + int(kawaii_margin(t))))
        for i in range(3):
            a = (t * 0.7 + i / 3.0) % 1.0
            d.pen(C("#7aa6d9"), 1.5); d.p.setBrush(Qt.BrushStyle.NoBrush)
            d.p.drawText(QPointF(140 + facing * (30 + a * 26), 78 - a * 42), "Z")


def kawaii_margin(t): return abs(math.sin(t * 2)) * 3


def _font(sz):
    from PyQt6.QtGui import QFont
    f = QFont("Segoe UI", sz); f.setBold(True); return f


# ================================================================ quadrupeds
def _draw_quad(d, breed, fam, fur, belly, dark, light, eye_c, pattern, pat_col,
               ear_type, tail_type, state, t, phase, moving, head_mul, eye_mul,
               y_off, head_drop, head_tilt, leg_mode, blink, happy, cfg, fluffy, scale,
               length_mul, ear_back, breathe):
    p = d.p
    cx, gy = 138, GROUND_Y + y_off
    _short = {"dachshund": .55, "corgi": .62, "munchkin": .6, "pug": .7, "bulldog": .72, "pony": .8}
    leg_len = 142 * fam["leg"] * _short.get(breed["id"], 1.0) * (0.8 if scale != 1 else 1.0)
    body_h = 74 * (1.12 if cfg.get("style") == "kawaii" else 1.0)
    if breed["family"] in ("pig", "capybara"): body_h = 82
    if breed["family"] == "elephant": body_h = 92; leg_len = 58
    body_w = 122 * length_mul * (1.25 if breed["family"] == "cow" else 1.0)
    if breed["family"] == "horse": body_w = 132
    body_cy = gy - leg_len - body_h / 2 + (10 if leg_mode == "tucked" else 0)
    top, bot = body_cy - body_h / 2, body_cy + body_h / 2
    sleeping = state == "sleep"
    if sleeping: body_cy += 8; top += 8; bot += 8

    wag_speed = {"wag": 11, "bushy": 2.2, "long": 1.6, "swish": 1.8, "curly": 3.0}.get(tail_type, 2.0)
    wag_amp = {"wag": 16, "bushy": 8, "long": 12, "swish": 22, "curly": 6}.get(tail_type, 8)
    if happy or state in ("play", "petted"): wag_speed *= 1.8
    # Secondary motion: a lagged second harmonic so the tail tip trails
    # the root instead of moving as one rigid sine.  Sleeping tails settle.
    wag = math.sin(t * wag_speed) * wag_amp + math.sin(t * wag_speed - 1.15) * wag_amp * 0.35
    if sleeping: wag *= 0.25
    wag += cfg.get("_tail_spring", 0.0)
    rx, ry = cx - body_w / 2, body_cy - 4  # tail root

    leg_w = max(11.0, body_h * 0.19)
    # --- skeletal rig: FK pose drives legs + spline tail + head offsets ---
    _rig = build_quad_rig(body_w, body_h, leg_len, 34 * head_mul)
    _pose = cfg.get("_pose") or pose_for_state(state, t, phase, wag)
    _fk = _rig.fk(_pose); _fk0 = _rig.fk({})

    def _W(bone):
        x, y, _r = _fk[bone]
        return (cx + x, body_cy + y)

    def _Wend(bone):
        x, y = _rig.segment_end(bone, _pose)
        return (cx + x, body_cy + y)

    def _fk_leg(leg_bone, paw_bone, col, near_):
        sx, sy = _W(leg_bone); kx, ky = _W(paw_bone); fx, fy = _Wend(paw_bone)
        d.thick_line([(sx, sy - 7), (kx, ky)], col, leg_w)
        d.thick_line([(kx, ky), (fx, fy - 2)], col, leg_w * 0.72)
        d.ell(fx + 4, fy - 2, leg_w * 0.78, leg_w * 0.38, col)
        if near_ and (leg_mode in ("sit", "dangle", "wall") or state == "trick_roll"):
            d.soft_ell(fx + 7, fy - 3, 4.5, 3.2, C("#f2a3b8"))  # toe beans

    # far legs first
    if leg_mode not in ("tucked",):
        _fk_leg("leg_f_far", "paw_f_far", dark, False)
        _fk_leg("leg_b_far", "paw_b_far", dark, False)
    # tail: FK spline chain for flowing tails, legacy shapes for special tails
    if tail_type in ("wag", "long", "swish", "short"):
        _chain = [_W("tail_1"), _Wend("tail_1"), _Wend("tail_2"), _Wend("tail_3"), _Wend("tail_4")]
        _widths = [10, 8, 6.5, 5]
        for _i in range(4):
            d.thick_line([_chain[_i], _chain[_i + 1]], fur, _widths[_i] * body_h / 74.0)
        if breed["family"] == "axolotl":
            _mx = (_chain[2][0] + _chain[4][0]) / 2; _my = (_chain[2][1] + _chain[4][1]) / 2
            d.soft_ell(_mx, _my, 22, 8, QColor(242, 168, 192, 110), rot=-18)  # fin membrane
    else:
        _tail(d, breed, tail_type, rx, ry, wag, t, fur, belly, dark, pat_col, state)
    # body: sculpted bezier blob with cel shadow + belly + top-light, clipped
    d.blob(cx, body_cy, body_w / 2, body_h / 2 * breathe, fur, plump=0.07)
    p.save()
    clip = [QPointF(cx, body_cy)]
    from PyQt6.QtGui import QPainterPath
    path = d.blob_path(cx, body_cy, body_w / 2, body_h / 2 * breathe, 0.07)
    p.setClipPath(path)
    belly_draw = belly if _is_light(belly) else fur.lighter(118)
    d.ell(cx + 6, bot - body_h * 0.16, body_w * .33, body_h * .24, belly_draw)
    _pattern_on(d, breed, pattern, cx, body_cy, body_w, body_h, pat_col, fur, belly, t)
    _cel = fur.darker(116); _cel.setAlpha(52)
    d.soft_ell(cx - body_w * .20, bot - body_h * .06, body_w * .34, body_h * .20, _cel)  # cel shadow mass
    d.soft_ell(cx - body_w * .16, top + body_h * .20, body_w * .28, body_h * .15,
               QColor(255, 255, 255, 26))
    p.restore()
    # rim-light along the sunlit top edge of the body silhouette
    rim_pts = []
    for i in range(13):
        a = math.radians(195 + i * 12.5)
        rim_pts.append((cx + math.cos(a) * (body_w / 2 - 3), body_cy + math.sin(a) * (body_h / 2 * breathe - 3)))
    d.thick_line(rim_pts, QColor(255, 255, 255, 64), 3.0)
    if breed["family"] == "sheep" or fluffy:
        _fluff_edge(d, cx, body_cy, body_w, body_h, C(cfg.get("fur", breed["fur"])).lighter(108), sleeping)
    if breed["family"] == "hedgehog":
        _spikes(d, cx, top, body_w)
    if cfg.get("accessory") == "sweater":
        acc = C(cfg.get("acc_color", "#d95f5f"))
        p.save(); p.setClipPath(path)
        # torso band over the front half of the body (not a floating oval):
        # clipped by the body path, flat hem at the back edge, trim at neck.
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(acc))
        p.drawRect(QRectF(cx - body_w * .02, top - 4, body_w * .52, body_h + 8))
        p.setBrush(QBrush(acc.darker(118)))
        p.drawRect(QRectF(cx - body_w * .02, top - 4, 5, body_h + 8))  # hem shadow line
        p.setBrush(QBrush(acc.lighter(112)))
        p.drawRect(QRectF(cx + body_w * .44, top - 4, 6, body_h + 8))  # neck trim
        p.restore()

    # near legs over body bottom edge (FK two-segment legs)
    if leg_mode != "tucked":
        _fk_leg("leg_f_near", "paw_f_near", fur, True)
        _fk_leg("leg_b_near", "paw_b_near", fur, True)

    # ---- head --------------------------------------------------------------
    hx = cx + body_w / 2 - 4
    hy = top + 16 + head_drop + (2 if sleeping else 0)
    hr = 34 * head_mul
    # keep the whole head inside the canvas â€” kawaii heads on long-legged
    # breeds otherwise clip ears/antlers/muzzle at the widget edges.
    # Clearance needed above hy differs by ear type (antler tips and
    # long ears reach ~2 head-radii above the head centre).
    _ear_clear = {"antler": 2.02, "long": 1.97, "tuft": 1.78, "pointy": 1.55,
                  "round": 1.15, "big": 1.28, "crest": 1.4}.get(ear_type, 1.3)
    hy = max(hy, hr * _ear_clear + 8)
    hx = min(hx, CANVAS_W - 8 - hr * 1.45)
    # rig-driven head offset/tilt (FK delta from rest pose, damped)
    _hx_f, _hy_f, _hrot_f = _fk["head"]; _hx0, _hy0, _hrot0 = _fk0["head"]
    hx += (_hx_f - _hx0) * 0.55; hy += (_hy_f - _hy0) * 0.55
    head_tilt += (_hrot_f - _hrot0) * 0.6
    hlen = 1.18 if cfg.get("style") == "realistic" else 1.0
    if breed["family"] == "horse": hlen = 1.35
    # mane for horses/donkeys: dark triangles down the back of the neck
    if breed["family"] == "horse":
        for i in range(4):
            mx = hx - hr * .75 - i * 7
            my = hy - hr * .55 + i * hr * .42
            d.poly([(mx - 9, my - 8), (mx + 4, my + 6), (mx - 4, my + 18)], fur.darker(165))
    p.save(); p.translate(hx, hy); p.rotate(head_tilt)
    _ear(d, ear_type, hr, fur, belly, dark, pat_col, t, state, breed, far=True, ear_back=ear_back,
         lag_override=cfg.get("_ear_lag"))
    # fluffy breeds get a scalloped halo *behind* the head outline
    if fluffy or breed["family"] in ("persian", "samoyed", "pomeranian", "poodle"):
        for a_deg in range(-160, 140, 30):
            ang = math.radians(a_deg)
            d.circ(math.cos(ang) * hr * .98, math.sin(ang) * hr * .82, hr * .20, fur.lighter(104))
    # head shape: sculpted blob with wider cheeks
    d.blob(0, 0, hr * hlen, hr * .88, fur, plump=0.16)
    # soft top-light + cheek/head tufts for a sculpted (not plain-ellipse) read
    d.soft_ell(-hr * .28, -hr * .42, hr * .42, hr * .24, QColor(255, 255, 255, 30))
    if breed["family"] in ("cat", "dog", "fox", "wolf") or fluffy:
        d.poly([(-hr * .80, hr * .05), (-hr * 1.16, hr * .30), (-hr * .78, hr * .40)], fur)
        for tx in (-6, 0, 6):
            d.poly([(tx - 3, -hr * .82), (tx, -hr * 1.04), (tx + 3, -hr * .82)], fur.darker(108))
    _head_pattern(d, breed, pattern, pat_col, hr, belly)
    _ear(d, ear_type, hr, fur, belly, dark, pat_col, t, state, breed, far=False, ear_back=ear_back,
         lag_override=cfg.get("_ear_lag"))
    if breed["family"] == "monkey":
        d.ell(hr * .12, 2, hr * .62, hr * .55, C("#ecd3ac"))  # tan face
    _face(d, breed, fam, hr, hlen, eye_c, dark, belly, state, t, blink, happy,
          cfg, eye_mul, ear_back, fur)
    # Head accessories live INSIDE the head transform so collars, bows,
    # hats and glasses follow head drops/tilts (sleeping, eating, boops)
    # instead of floating where the head used to be.
    _accessory(d, cfg, 0, -hr * .78, hr, fur, t, state)
    p.restore()
    if cfg.get("_focus_prop"):
        _draw_focus_prop(d, cfg["_focus_prop"], hx, hy, hr, gy)
    if state == "groom":
        # paw raised to face (cats / rabbits / dogs)
        paw_y = hy + hr * .45 + math.sin(t * 6) * 4
        d.thick_line([(hx + hr * .3, hy + hr * .9), (hx + hr * .95, paw_y)], fur, 9)
        d.circ(hx + hr * 1.0, paw_y, 7, fur)
    if state == "scratch":
        d.circ(hx - hr * .4 + math.sin(t * 12) * 3, hy - hr * .5, 6, fur)


def _legs(d, cx, body_w, gy, leg_len, base, light, phase, moving, leg_mode, t, state, fam, breed, near=False, leg_w=13.0):
    offs = [(-body_w * .36, 0.0), (body_w * .34, math.pi)]
    if near: offs = [(-body_w * .34, math.pi), (body_w * .36, 0.0)]
    col = base  # caller already shades far legs via `dark`; don't darken twice
    for ox, ph in offs:
        x = cx + ox
        hip_y = gy - leg_len
        if leg_mode == "sit" and ox < 0:
            # folded hind leg: thigh connects body-bottom to a ground haunch
            # (a lone ground blob looked detached from the body)
            d.thick_line([(x + 4, hip_y + 14), (x + 14, gy - leg_len * .34)], col, leg_w * .9)
            d.ell(x + 12, gy - leg_len * .30, 21, 13, col, rot=-14)
            d.ell(x + 24, gy - 3, 10, 5, col)
            continue
        if state == "scratch" and near and ox < 0:
            # hind leg kicks up behind the ear, happily rapid
            fy = hip_y - leg_len * .55 + math.sin(t * 13) * 5
            d.thick_line([(x, hip_y + 6), (x + 16, hip_y - leg_len * .2), (x + 30, fy)], col, leg_w * .85)
            d.ell(x + 32, fy, 8, 5, col)
            continue
        swing = math.sin(phase + ph) * (14 if state in ("run", "chase_toy") else 9) if moving else 0
        lift = max(0.0, math.sin(phase + ph)) * (10 if moving else 0)
        if state == "groom" and near and ox > 0:
            continue  # grooming paw drawn with head
        if leg_mode == "stretch" and ox > 0:
            d.thick_line([(x, hip_y - 6), (x + 26, gy - leg_len * .2), (x + 34, gy - 2)], col, leg_w)
            d.ell(x + 36, gy - 3, 9, 5, col); continue
        if leg_mode == "dangle":
            # dangling legs splay outward and paddle, clearly "picked up"
            swing = math.sin(t * 4 + ph) * 10 + (7 if ox > 0 else -7); lift = 0
            d.thick_line([(x, hip_y - 4), (x + swing, gy - leg_len * .42)], col, leg_w)
            d.ell(x + swing, gy - leg_len * .42 + 4, 8, 5, col); continue
        if leg_mode == "tucked":
            continue
        foot_x, foot_y = x + swing, gy - lift
        d.thick_line([(x, hip_y - 16), (foot_x, foot_y - 5)], col, leg_w)
        d.ell(foot_x + 4, foot_y - 3, 11, 5, col)  # paw/foot
        if near and (leg_mode in ("sit", "dangle") or state == "trick_roll"):
            d.soft_ell(foot_x + 7, foot_y - 4, 4.5, 3.2, C("#f2a3b8"))  # toe bean pad


def _tail(d, breed, tail_type, rx, ry, wag, t, fur, belly, dark, pat_col, state):
    if tail_type == "none": return
    fam_tail_col = pat_col if tail_type == "ringed" else fur
    if tail_type == "puff":
        d.circ(rx + 2, ry + 10, 10, fam_tail_col); return
    if tail_type == "curly":
        # spiral curl (pug / shiba / pig)
        pts = []
        for i in range(14):
            a = i / 13 * math.pi * 3.0
            rr = 13 - i * 0.6
            pts.append((rx - 4 - math.cos(a) * rr * .8, ry - 16 - math.sin(a) * rr * .6 + wag * .15))
        d.thick_line(pts, fur, 8); return
    if tail_type == "bushy":
        d.ell(rx - 13, ry + wag * .4 + 4, 26, 17, fur, rot=-24 + wag * .4)
        d.ell(rx - 6, ry + wag * .4 - 2, 16, 11, fur.lighter(112), rot=-24)
        if breed["family"] == "fox": d.circ(rx - 40, ry + wag * .4 + 12, 7, C("#ffffff"))
        return
    if tail_type == "ringed":
        for i in range(5):
            col = fur if i % 2 == 0 else dark
            d.thick_line([(rx - i * 9, ry + 10 - i * 4 + wag * i * .16),
                          (rx - i * 9 - 9, ry + 10 - i * 4 + wag * i * .16)], col, 11)
        return
    if tail_type == "feather":
        for i, a in enumerate((-38, -14, 10)):
            d.thick_line([(rx, ry + 8), (rx - 26, ry + 10 + a * .6 + wag * .2)], fur, 8)
        return
    # wag / long / swish / short
    reach = 34 if tail_type == "long" else 24
    tip_y = ry - (2 if tail_type != "long" else 6) + wag
    d.thick_line([(rx, ry), (rx - reach * .55, ry + 8 + wag * .5), (rx - reach, tip_y)], fur, 10 if tail_type != "short" else 8)
    if breed["family"] == "cat" and state == "sleep":
        # curls gently around the body (monotonic curve, no kink)
        d.thick_line([(rx - reach, tip_y), (rx - reach - 5, tip_y + 9),
                      (rx - reach - 10, tip_y + 18), (rx - reach - 12, tip_y + 27)], fur, 8)


def _pattern_on(d, breed, pattern, cx, cy, bw, bh, pat_col, fur, belly, t):
    if pattern == "none": return
    if pattern == "saddle":
        d.ell(cx - bw * .06, cy - bh * .40, bw * .34, bh * .22, pat_col)
    elif pattern == "spots":
        for (ux, uy, ur) in _spots(breed["id"], 9):
            d.ell(cx + ux * bw / 2, cy + uy * bh / 2, ur * bw / 2.6, ur * bh / 2.6, pat_col)
    elif pattern == "rosettes":
        for (ux, uy, ur) in _spots(breed["id"], 7):
            x, y = cx + ux * bw / 2, cy + uy * bh / 2
            d.ell(x, y, ur * bw / 3.2, ur * bh / 3.2, pat_col)
            d.ell(x, y, ur * bw / 5.5, ur * bh / 5.5, fur)
    elif pattern == "stripes":
        for i in range(5):
            x = cx - bw * .34 + i * bw * .17
            d.ell(x, cy - bh * .30, 5, bh * .22, pat_col, rot=12)
    elif pattern == "patches":
        for (ux, uy, ur) in _spots(breed["id"], 3):
            d.ell(cx + ux * bw / 2.4, cy + uy * bh / 2.6, ur * bw / 2.2, ur * bh / 2.2, pat_col)
    elif pattern == "calico":
        for (ux, uy, ur) in _spots(breed["id"], 2):
            d.ell(cx + ux * bw / 2.4, cy + uy * bh / 2.6, ur * bw / 2.2, ur * bh / 2.2, C("#e08a3c"))
        for (ux, uy, ur) in _spots(breed["id"], 2, 5):
            d.ell(cx + ux * bw / 2.4, cy + uy * bh / 2.6, ur * bw / 2.4, ur * bh / 2.6, C("#3d3833"))
    elif pattern == "merle":
        for (ux, uy, ur) in _spots(breed["id"], 10):
            d.ell(cx + ux * bw / 2, cy + uy * bh / 2, ur * bw / 3.4, ur * bh / 3.4, pat_col)
        for (ux, uy, ur) in _spots(breed["id"], 6, 9):
            d.ell(cx + ux * bw / 2, cy + uy * bh / 2, ur * bw / 4.2, ur * bh / 4.2, C("#f2f4f6"))
    elif pattern == "points":
        d.ell(cx + bw * .47, cy + bh * .36, 10, 8, pat_col)  # front paw darkened later legs overlay
    elif pattern == "panda":
        d.ell(cx - bw * .30, cy + bh * .1, bw * .13, bh * .24, pat_col, rot=18)
        d.ell(cx + bw * .40, cy + bh * .1, bw * .12, bh * .22, pat_col, rot=-14)


def _fluff_edge(d, cx, cy, bw, bh, col, sleeping):
    n = 9
    for i in range(n):
        ux = -bw/2 + (i + .5) * bw / n
        # un-outlined overlapping scallops merge into one fluffy silhouette
        d.soft_ell(cx + ux, cy - bh/2 + 5, bw / n * .42, bw / n * .38, col)


def _spikes(d, cx, top, bw):
    for i in range(9):
        x = cx - bw * .44 + i * bw * .11
        col = C("#6a5138") if i % 2 else C("#4d3a28")
        d.poly([(x - 8, top + 26), (x, top - 4), (x + 8, top + 26)], col)


def _ear(d, ear_type, hr, fur, belly, dark, pat_col, t, state, breed, far=False, ear_back=0.0, lag_override=None):
    p = d.p
    ox = -hr * .28 if far else hr * .12
    ex, ey = ox, -hr * .78
    col = fur.darker(112) if far else fur
    # pink inner ears only where they belong; farm/wild round ears get a
    # fur-toned inner instead of a pink target-bullseye
    inner = C("#f2b8c6") if breed["family"] in ("cat", "dog", "mouse", "rat", "hamster", "rabbit") \
        else fur.lighter(118)
    droop = 14 if ear_back else 0
    # floppy-ear follow-through: ears lag the gait bob by a beat
    _moving = state in ("walk", "run", "chase_toy", "chase_pet", "follow_cursor", "jump", "play")
    ear_lag = math.sin(t * 6.0 - 1.0) * 6 if _moving else math.sin(t * 2.2 - 0.7) * 1.6
    if lag_override is not None:
        ear_lag = lag_override  # spring-driven value from PetWindow
    if breed["family"] == "elephant" and not far:
        d.ell(-hr * .32, hr * .22, hr * .58, hr * .72, fur.darker(108), rot=8 + math.sin(t*2)*3)
        d.ell(-hr * .26, hr * .24, hr * .36, hr * .48, C("#c9a9a4"), rot=8)
        return
    if ear_type in ("pointy", "tuft"):
        tw = math.sin(t * 1.3 + (2 if far else 0)) * (6 if state == "idle" else 2)
        tipx = ex + (8 if far else 4) + tw - droop * 1.6
        d.poly([(ex - hr * .34, ey + hr * .3), (tipx, ey - hr * .72), (ex + hr * .34, ey + hr * .26)], col)
        if not far:
            d.poly([(ex - hr * .16, ey + hr * .22), (tipx - 2, ey - hr * .42), (ex + hr * .17, ey + hr * .2)], inner)
        if ear_type == "tuft" and not far:
            for i in (-1, 0, 1):
                d.thick_line([(ex + i * 5, ey - hr * .55), (ex + i * 8, ey - hr * .95)], fur, 4)
    elif ear_type == "floppy":
        fx = ex - hr * .42  # hangs beside the cheek, not on the face
        d.ell(fx - (6 if far else 0), ey + hr * .55, hr * .30, hr * .66, col,
              rot=12 + droop + ear_lag)
        if not far: d.ell(fx + 3, ey + hr * .6, hr * .16, hr * .44, inner, rot=12 + ear_lag)
    elif ear_type == "fold":
        d.poly([(ex - hr * .3, ey + hr * .34), (ex + hr * .1, ey + hr * .02), (ex + hr * .3, ey + hr * .3)], col)
    elif ear_type in ("round", "big"):
        r = hr * (0.52 if ear_type == "big" else 0.36)
        d.circ(ex, ey + hr * .1, r, col)
        d.circ(ex, ey + hr * .1, r * .55, inner)
    elif ear_type == "long":
        d.ell(ex, ey - hr * .35, hr * .20, hr * .78, col, rot=(-4 if far else 7) + droop + ear_lag * .7)
        if not far: d.ell(ex + 2, ey - hr * .3, hr * .10, hr * .5, inner, rot=7 + ear_lag * .7)
    elif ear_type == "horn":
        if not far:
            # ears below horns
            d.ell(ex - hr * .55, ey + hr * .55, hr * .26, hr * .16, col, rot=-18)
            d.ell(ex + hr * .5, ey + hr * .5, hr * .26, hr * .16, col, rot=18)
            # horn sweeps from the skull, up and out â€” anchored at both
            # ends' base so it never floats as a detached hook
            arc_pts = []
            for i in range(9):
                u = i / 8
                arc_pts.append((-hr * .05 + u * hr * .85,
                                -hr * .42 - math.sin(u * math.pi * .62) * hr * .5 + u * hr * .18))
            d.thick_line(arc_pts, C("#e5d8bd"), 6)
            d.circ(arc_pts[-1][0], arc_pts[-1][1], 3.5, C("#e5d8bd"))
        else:
            d.ell(ex - hr * .3, ey + hr * .55, hr * .22, hr * .14, col, rot=-18)
    elif ear_type == "antler":
        if not far and breed["id"] != "fawn":
            base = (ex + hr * .25, ey + hr * .1)
            d.thick_line([base, (base[0] + 8, base[1] - hr * .8)], C("#a9805a"), 6)
            sc = hr / 34.0  # branch proportions scale with the head
            for bx, by, tx, ty in [(6,-14,20,-26), (2,-24,16,-40), (8,-30,26,-44)]:
                d.thick_line([(base[0]+bx*sc, base[1]+by*sc), (base[0]+tx*sc, base[1]+ty*sc)],
                             C("#a9805a"), 4)
            d.ell(ex - hr * .35, ey + hr * .5, hr * .24, hr * .15, col, rot=-16)
        elif not far:
            d.ell(ex - hr * .3, ey + hr * .45, hr * .3, hr * .18, col, rot=-14)
    elif ear_type == "gills":
        # axolotl external gill stalks fanning from the cheeks
        for i, dy in enumerate((-hr * .34, -hr * .08, hr * .18)):
            tipx = -hr * (1.08 if not far else 0.92)
            d.thick_line([(-hr * .55, dy), (tipx, dy - hr * .10 + i * 2)], C("#f28aa0"), 4.5)
            d.circ(tipx, dy - hr * .10 + i * 2, 3.2, C("#e58aa0"))
    elif ear_type == "crest":
        for i in range(4):
            d.thick_line([(ex + i * 7 - 10, ey + 4), (ex + i * 9 - 12, ey - 16 - (6 if i == 1 else 0))], fur, 5)


def _head_pattern(d, breed, pattern, pat_col, hr, belly):
    if pattern == "mask":
        d.ell(hr * .30, hr * .1, hr * .50, hr * .52, pat_col)
    elif pattern == "panda":
        d.ell(hr * .30, -hr * .08, hr * .34, hr * .46, pat_col, rot=24)
        d.ell(-hr * .85, -hr * .75, hr * .3, hr * .3, pat_col)
    elif pattern == "points":
        d.ell(hr * .62, hr * .42, hr * .30, hr * .22, pat_col)
    elif pattern == "stripes":
        for i in range(3):
            d.ell(-hr * .1 + i * hr * .28, -hr * .62, 4, hr * .2, pat_col, rot=14)
    elif pattern == "calico":
        d.ell(-hr * .45, -hr * .4, hr * .4, hr * .34, C("#e08a3c"))
        d.ell(hr * .65, -hr * .5, hr * .3, hr * .28, C("#3d3833"))


def _glossy_eye(d, ex, ey, er, eye_c, look=(0.0, 0.0)):
    """Layered iris (radial gradient) + pupil + double catchlights."""
    lx, ly = look
    grad = QRadialGradient(ex + lx * 2.4 - er * .3, ey + ly * 2.0 - er * .3, max(2.0, er * 1.15))
    grad.setColorAt(0.0, eye_c.lighter(155))
    grad.setColorAt(0.55, eye_c)
    grad.setColorAt(1.0, eye_c.darker(135))
    d.p.setBrush(QBrush(grad)); d.pen(eye_c.darker(140))
    d.p.drawEllipse(QPointF(ex, ey), er, er)
    d.circ(ex + lx * 2.4, ey + ly * 2.0, er * .55, C("#17110d"))
    d.circ(ex + lx * 2.4 + er * .34, ey + ly * 2.0 - er * .36, er * .28, C("#ffffff"))
    d.soft_ell(ex + lx * 2.4 - er * .32, ey + ly * 2.0 + er * .34, er * .16, er * .12,
               QColor(255, 255, 255, 150))


def _face(d, breed, fam, hr, hlen, eye_c, dark, belly, state, t, blink, happy, cfg, eye_mul, ear_back, fur=None):
    p = d.p
    ex, ey = hr * .42, -hr * .08
    er = 6.2 * eye_mul
    closed = blink > .85 or state == "sleep"
    happy_eyes = happy or state == "petted" or state == "yawn_stretch"
    surprised = state == "picked"
    if surprised: er *= 1.45
    if breed["family"] == "owl":
        # big facial discs with both eyes visible-ish on the side head
        d.ell(ex + hr * .1, ey, hr * .52, hr * .5, belly)
        for dx in (-hr * .18, hr * .34):
            _glossy_eye(d, ex + dx, ey, er * 1.5, eye_c)
    elif closed:
        d.thick_line([(ex - er, ey), (ex + er, ey + 1)], dark, 2.5)
    elif happy_eyes:
        d.thick_line([(ex - er, ey + 2), (ex, ey - er * .8), (ex + er, ey + 2)], dark, 2.5)
    else:
        lx, ly = cfg.get("_look", (0, 0))
        if surprised:  # wide sclera-ringed eye: "!!" while being carried
            d.circ(ex, ey, er * 1.18, C("#ffffff"))
        _glossy_eye(d, ex, ey, er, eye_c, (lx, ly))
        if cfg.get("gender") == "Female":
            d.thick_line([(ex + er * .5, ey - er * .7), (ex + er * 1.1, ey - er * 1.2)], dark, 1.8)
        if happy_eyes or surprised:
            # soft tinted brow arc above the eye
            brow = dark.lighter(135)
            d.thick_line([(ex - er * .95, ey - er * 1.35), (ex, ey - er * 1.75),
                          (ex + er * .95, ey - er * 1.30)], brow, 2.0)
        _lid = blink if blink > .12 else (0.95 if cfg.get("_sleepy") else 0.0)
        if _lid and fur is not None:
            # partial eyelid (blink in progress / drowsy half-lid)
            from PyQt6.QtGui import QPainterPath
            p.save()
            clip = QPainterPath(); clip.addEllipse(QRectF(ex - er, ey - er, er * 2, er * 2))
            p.setClipPath(clip)
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(fur))
            p.drawRect(QRectF(ex - er - 1, ey - er - 1, er * 2 + 2, er * (0.25 + _lid * 0.85)))
            p.restore()
            d.thick_line([(ex - er, ey - er + er * (0.25 + _lid * 0.85)), (ex + er, ey - er + er * (0.25 + _lid * 0.85))], dark, 1.6)
    if ear_back:  # annoyed brow
        d.thick_line([(ex - er - 2, ey - er - 7), (ex + er + 2, ey - er - 2)], dark, 2.2)
    _mouth(d, breed, fam, hr, hlen, state, t, happy)
    # blush AFTER the mouth/muzzle so it can't be painted over
    if cfg.get("style") == "kawaii" or happy:
        a = 235 if cfg.get("style") == "kawaii" else 200
        d.soft_ell(hr * .74, hr * .22, hr * .21, hr * .12, QColor(245, 163, 184, a))
    # whiskers
    if fam["snout"] in ("cat",) or breed["family"] in ("mouse", "rat", "hamster", "chinchilla"):
        for i, dy in enumerate((-4, 0, 4)):
            d.thick_line([(hr * .95, hr * .3 + dy), (hr * 1.40, hr * .18 + dy * 2)], dark, 1.2)


def _mouth(d, breed, fam, hr, hlen, state, t, happy):
    p = d.p
    mx, my = hr * .95 * hlen, hr * .32
    sn = fam["snout"]
    eating = state == "eat"
    chewing = math.sin(t * 9) * (2.2 if eating else 0)
    if sn == "trunk":
        # trunk handled by elephant special below (drawn in face coord)
        pts = [(mx, my - hr * .1), (mx + hr * .35, my + hr * .5 + math.sin(t*2)*3),
               (mx + hr * .28, my + hr * .95), (mx - hr * .1, my + hr * 1.05)]
        d.thick_line(pts, C(breed["fur"]).darker(108), 13)
        d.circ(mx - hr * .1, my + hr * 1.05, 4, C("#8d9299"))
        if state == "special":
            d.thick_line(pts[1:], C(breed["fur"]).darker(108), 13)
        return
    if sn == "pig":
        d.ell(mx, my, hr * .3, hr * .22, C("#e58aa0"))
        d.circ(mx - 4, my, 2.4, C("#a34a62")); d.circ(mx + 5, my, 2.4, C("#a34a62")); return
    if sn in ("cow", "sheep", "goat"):
        d.ell(mx, my + 2, hr * .42, hr * .26, C("#d9a7a0") if sn == "cow" else C("#cbb49a"))
        d.circ(mx - 6, my, 2.4, dark_nose()); d.circ(mx + 7, my, 2.4, dark_nose())
        if state == "special" or sn == "cow":
            jaw = math.sin(t * 3.5) * 3
            d.thick_line([(mx - 8, my + 8 + jaw), (mx + 10, my + 8 - jaw)], C("#7a4a3a"), 2)
        return
    # generic muzzle + nose
    mz = min(hr * .95 * hlen, hr * 1.05)
    nose_col = C("#e58aa0") if sn in ("cat", "round") else C("#2e2320")
    if sn == "cat":
        d.poly([(mz - 4, my - 5), (mz + 5, my - 2), (mz - 3, my + 3)], nose_col)
        if state == "yawn_stretch":
            d.ell(mz - 2, my + 10, 6, 8, C("#7a2e35"))
            d.ell(mz - 2, my + 13, 4, 3, C("#f28aa0"))
        elif happy and state != "picked":
            p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            p.setPen(QColor(dark_nose()))
            p.drawText(QPointF(mz - 8, my + 13), ":3")
        elif state == "picked":
            d.ell(mz - 2, my + 9, 4.5, 5.5, C("#7a2e35"))  # small surprised "o"
        else:
            d.thick_line([(mz - 3, my + 3), (mz - 3, my + 7), (mz - 10, my + 9)], dark_nose(), 1.8)
            d.thick_line([(mz - 3, my + 7), (mz + 4, my + 9)], dark_nose(), 1.8)
        if breed["family"] == "rabbit":
            d.circ(mz, my - 2, 2.4 + abs(math.sin(t * 10)) * 1.1, C("#f2a3b8"))
        return
    d.ell(mz, my - 2, hr * .26, hr * .17, belly_col(breed))
    d.ell(mz + hr * .12, my - 4, 6, 4.5, nose_col)
    if state == "yawn_stretch":
        d.ell(mz, my + 9, 9, 11, C("#7a2e35"))   # wide yawn
        d.ell(mz, my + 14, 6, 4, C("#f28aa0"))
    elif state == "picked":
        d.ell(mz, my + 9, 5, 6.5, C("#7a2e35"))  # surprised little "o"
    elif eating:
        open_ = (math.sin(t * 8) * .5 + .5) * 6
        d.ell(mz, my + 6 + chewing, 7, 3 + open_, C("#7a2e35"))
        d.ell(mz - 1, my + 7 + chewing, 4, 2.4, C("#f28aa0"))  # tongue stays inside the mouth
    elif state == "drink":
        d.ell(mz, my + 8, 4.5, 6, C("#f28aa0"))
    elif happy or state == "petted":
        p.setBrush(QBrush(C("#7a2e35"))); d.pen(C("#7a2e35"))
        p.drawPie(QRectF(mz - 8, my + 2, 16, 13), 0, 180 * 16)
        d.ell(mz, my + 10, 4, 3, C("#f28aa0"))  # tongue tip
    elif state == "special" and breed["family"] == "dog":
        d.thick_line([(mz - 2, my + 10), (mz + 2, my + 10)], C("#f28aa0"), 5)  # panting tongue
    elif state == "annoyed":
        d.thick_line([(mz - 8, my + 9), (mz - 3, my + 6), (mz + 2, my + 9), (mz + 7, my + 6)], dark_nose(), 1.8)
    else:
        d.thick_line([(mz - 7, my + 7 + chewing * .4), (mz + 8, my + 7 - chewing * .4)], dark_nose(), 1.8)
    if breed["family"] == "rabbit":
        d.circ(mz - hr * .2, my - 3, 2.4 + abs(math.sin(t * 10)) * 1.1, C("#f2a3b8"))
    if breed["family"] == "goat" and state == "special":
        d.ell(mz, my + 8, 6, 5 + abs(math.sin(t * 6)) * 3, C("#7a2e35"))  # bleat


def _draw_focus_prop(d, kind, hx, hy, hr, gy):
    """Tiny steaming mug or open book for focus_buddy, anchored at the
    front paws (quadruped caller) â€” stays inside canvas bounds."""
    p = d.p
    if kind == "mug":
        x, y = hx + hr * .55, gy - 16
        p.save(); p.translate(x, y); p.rotate(math.sin(0.0) * 0)
        # steam wisps (drawn first, behind mug rim)
        for dx in (-5, 4):
            pts = [(dx, -14), (dx - 3, -20), (dx + 3, -26)]
            d.thick_line(pts, QColor(200, 215, 225, 190), 2.2)
        d.ell(0, 0, 11, 9, C("#e58aa0"))            # mug body
        d.ell(0, -7, 10, 3.5, C("#8a5a3a"))         # cocoa surface
        p.setBrush(Qt.BrushStyle.NoBrush); d.pen(C("#e58aa0").darker(115), 2.5)
        p.drawEllipse(QPointF(11, 0), 5, 6)         # handle
        p.restore()
    else:  # open book resting at the chest/paws, sized to the head
        x, y = hx - hr * .2, hy + hr * 1.25
        hw, hh = hr * .58, hr * .34
        p.save(); p.translate(x, y); p.rotate(-4)
        d.poly([(-hw, -hh * .8), (0, -hh * .3), (0, hh), (-hw, hh * .5)], C("#fdf6e9"))
        d.poly([(hw, -hh * .8), (0, -hh * .3), (0, hh), (hw, hh * .5)], C("#f7ecd4"))
        d.thick_line([(0, -hh * .3), (0, hh)], C("#b08a5f"), 2)
        for i, dy in enumerate((-hh * .2, 0.0, hh * .2)):
            d.thick_line([(-hw * .8, dy - 2), (-hw * .18, dy)], C("#9a8d7a"), 1.4)
            d.thick_line([(hw * .18, dy), (hw * .8, dy - 2)], C("#9a8d7a"), 1.4)
        p.restore()


def dark_nose(): return C("#4a3430")
def belly_col(breed): return C(breed.get("belly", "#f5ead9"))


def _accessory(d, cfg, hx, topy, hr, fur, t=0.0, state="idle"):
    """Anchored accessories.  Quadrupeds call this inside the head
    transform (hx=0, topy=-0.78hr); round/bird/penguin callers pass the
    head's absolute top.  Hats/bows/flower get a lagged tilt so they
    trail motion instead of moving rigidly with the skull."""
    acc = cfg.get("accessory", "none")
    if acc == "none": return
    col = C(cfg.get("acc_color", "#d95f5f"))
    lazy = state in ("walk", "run", "chase_toy", "jump", "play", "picked", "petted")
    lag = math.sin(t * 7.0 - 1.0) * 5 if lazy else math.sin(t * 2.2 - 0.8) * 1.5
    lag += cfg.get("_acc_bounce", 0.0)  # spring-driven accessory bounce
    if acc == "collar":
        # band hugging the bottom of the head/neck, tag at the throat
        d.thick_line([(hx - hr * .52, topy + hr * 1.58), (hx - hr * .1, topy + hr * 1.78),
                      (hx + hr * .38, topy + hr * 1.70)], col, 7)
        d.circ(hx + hr * .02, topy + hr * 1.88, 5, C("#f2c14e"))
    elif acc == "bow":
        x, y = hx - hr * .2, topy + hr * .18
        d.p.save(); d.p.translate(x, y); d.p.rotate(lag); d.p.translate(-x, -y)
        d.poly([(x, y), (x - 13, y - 8), (x - 13, y + 8)], col)
        d.poly([(x, y), (x + 13, y - 8), (x + 13, y + 8)], col)
        d.circ(x, y, 4.5, col.darker(118))
        d.p.restore()
    elif acc == "hat":
        # dome sitting at the ear bases (pointy ears peek out behind it)
        # with a forward brim, tilted by lagged secondary motion
        x, y = hx - hr * .12, topy + hr * .34
        d.p.save(); d.p.translate(x, y); d.p.rotate(lag - 6); d.p.translate(-x, -y)
        d.ell(x, y - hr * .16, hr * .52, hr * .34, col)
        d.ell(x + hr * .3, y + hr * .02, hr * .44, hr * .13, col.darker(112))
        d.p.restore()
    elif acc == "flower":
        x, y = hx - hr * .58, topy + hr * .38  # behind the near ear, never over the eye
        d.p.save(); d.p.translate(x, y); d.p.rotate(lag * .6); d.p.translate(-x, -y)
        for i in range(5):
            a = i / 5 * math.tau
            d.circ(x + math.cos(a) * 7, y + math.sin(a) * 7, 5, col)
        d.circ(x, y, 4, C("#f2c14e"))
        d.p.restore()
    elif acc == "bandana":
        x, y = hx - hr * .08, topy + hr * 1.66
        tip = 12 if state in ("sleep", "perch_sleep") else 25  # short tail when head is down low
        d.poly([(x - 17, y), (x + 19, y + 3), (x + 3, y + tip)], col)
        d.circ(x + 3, y + tip, 3, col.darker(115))
    elif acc == "crown":
        x, y = hx - hr * .05, topy + hr * .30
        d.poly([(x - hr * .48, y), (x - hr * .48, y - hr * .34), (x - hr * .24, y - hr * .12),
                (x, y - hr * .42), (x + hr * .24, y - hr * .12), (x + hr * .48, y - hr * .34),
                (x + hr * .48, y)], col if cfg.get("acc_color") else C("#f2c14e"))
        d.circ(x, y - hr * .10, hr * .09, C("#e5484d"))
        d.circ(x - hr * .48, y - hr * .38, hr * .07, col.lighter(115))
        d.circ(x + hr * .48, y - hr * .38, hr * .07, col.lighter(115))
    elif acc == "wizard_hat":
        x, y = hx - hr * .05, topy + hr * .32
        d.poly([(x - hr * .42, y), (x - hr * .10, y - hr * .78), (x + hr * .22, y - hr * .70),
                (x + hr * .38, y)], col)
        d.ell(x, y + hr * .02, hr * .66, hr * .15, col.darker(112))
        for (sx, sy) in ((-0.16, -0.34), (0.10, -0.52), (0.22, -0.22)):
            d.circ(x + hr * sx, y + hr * sy, hr * .06, C("#ffe9a8"))
    elif acc == "scarf":
        d.thick_line([(hx - hr * .55, topy + hr * 1.55), (hx - hr * .05, topy + hr * 1.78),
                      (hx + hr * .42, topy + hr * 1.68)], col, 11)
        tx, ty = hx + hr * .30, topy + hr * 1.72
        d.poly([(tx - hr * .14, ty), (tx + hr * .14, ty + 2), (tx + hr * .20, ty + hr * .72),
                (tx - hr * .08, ty + hr * .72)], col)
        d.thick_line([(tx - hr * .02, ty + hr * .52), (tx + hr * .17, ty + hr * .54)],
                     col.lighter(125), 4)
    elif acc == "headphones":
        pts = []
        for i in range(9):
            a = math.pi * (i / 8)
            pts.append((hx - hr * .62 + math.cos(a) * hr * .62, topy + hr * .30 - math.sin(a) * hr * .78))
        d.thick_line(pts, col.darker(112), 6)
        d.ell(hx - hr * .58, topy + hr * .42, hr * .20, hr * .30, col)   # far cup
        d.ell(hx + hr * .28, topy + hr * .42, hr * .24, hr * .34, col)   # near cup over the ear
        d.ell(hx + hr * .28, topy + hr * .42, hr * .13, hr * .20, col.darker(118))
    elif acc == "glasses":
        # side view = ONE lens over the visible eye, temple arm running
        # back toward the ear (no phantom second ring floating by the nose)
        ex, ey = hx + hr * .42, topy + hr * .72
        r = hr * .34
        d.p.setBrush(Qt.BrushStyle.NoBrush); d.pen(C("#3a3330"), 2.4)
        d.p.drawEllipse(QPointF(ex, ey), r, r)
        d.thick_line([(ex - r, ey - hr * .06), (hx - hr * .62, ey - hr * .20)], C("#3a3330"), 2.2)
        d.thick_line([(ex + r * .85, ey + hr * .02), (ex + r * 1.25, ey + hr * .10)], C("#3a3330"), 2.0)


# ================================================================ round pets
def _draw_round(d, breed, fam, fur, belly, dark, light, eye_c, pattern, pat_col,
                state, t, phase, head_mul, eye_mul, y_off, head_drop, leg_mode,
                blink, happy, cfg, fluffy, scale):
    cx, gy = 140, GROUND_Y + y_off
    sleeping = state == "sleep"
    r = 46 * (1.15 if breed["family"] == "panda" else 1.0)
    cy = gy - r + (10 if sleeping else 0)
    moving = state in ("walk", "run", "chase_toy", "follow_cursor")
    # feet scurry
    if leg_mode != "tucked":
        for i, ox in enumerate((-24, 22)):
            sw = math.sin(phase + i * math.pi) * 8 if moving else 0
            col = fur.darker(112) if i == 0 else fur
            d.ell(cx + ox + sw, gy - 3, 11, 5, col)
    if breed["family"] in ("panda", "redpanda"):
        d.thick_line([(cx - r * .8, cy + 6), (cx - r * 1.15, cy + 22)], fur, 10)
    d.ell(cx, cy, r * 1.12, r * .9, fur)
    d.ell(cx + 8, cy + r * .32, r * .62, r * .42, belly)
    if pattern == "patches" or breed["family"] == "guineapig":
        for (ux, uy, ur) in _spots(breed["id"], 3):
            d.ell(cx + ux * r * .7, cy + uy * r * .6, ur * r * .7, ur * r * .7, pat_col)
    if breed["family"] == "hedgehog":
        _spikes(d, cx, cy - r * .8, r * 1.7)
    if fluffy or breed["family"] == "chinchilla":
        _fluff_edge(d, cx, cy, r * 2.1, r * 1.7, fur.lighter(107), sleeping)
    hx, hy = cx + r * .62, cy - r * .28 + head_drop * .5
    hr = r * .62 * head_mul
    # ears/head-pattern are drawn in head-local coords â€” translate first
    # (previously they were drawn at the canvas origin: round pets had a
    # stray ear-blob in the top-left corner and no ears on their heads)
    d.p.save(); d.p.translate(hx, hy)
    _ear(d, "round" if breed["family"] != "chinchilla" else "big", hr, fur, belly, dark,
         pat_col, t, state, breed, far=True, lag_override=cfg.get("_ear_lag"))
    if breed["family"] == "panda":
        d.circ(-hr * .7, -hr * .72, hr * .34, C("#35302c"))
    d.ell(0, 0, hr, hr * .9, fur)
    if breed["family"] == "frog":
        d.circ(-hr * .35, -hr * .78, hr * .36, fur)   # eye bumps
        d.circ(hr * .42, -hr * .78, hr * .36, fur)
    _head_pattern(d, breed, pattern, pat_col, hr, belly)
    _ear(d, "round" if breed["family"] != "chinchilla" else "big", hr, fur, belly, dark,
         pat_col, t, state, breed, lag_override=cfg.get("_ear_lag"))
    d.p.restore()
    if breed["family"] == "hamster" and state == "eat":
        bulge = 6 + abs(math.sin(t * 7)) * 4
        d.ell(hx + hr * .55, hy + hr * .42, bulge + 7, bulge * .7, fur.lighter(105))
    p = d.p
    ex, ey = hx + hr * .35, hy - hr * .08
    if breed["family"] == "frog":
        ex, ey = hx + hr * .42, hy - hr * .76
    er = 5.5 * eye_mul
    cfg2 = dict(cfg)
    if blink > .85 or sleeping:
        d.thick_line([(ex - er, ey), (ex + er, ey)], dark, 2.4)
    elif happy or state == "petted":
        d.thick_line([(ex - er, ey + 2), (ex, ey - er * .8), (ex + er, ey + 2)], dark, 2.4)
    else:
        _glossy_eye(d, ex, ey, er * (1.35 if state == "picked" else 1.0), eye_c,
                    cfg.get("_look", (0, 0)))
    mz = hx + hr * .85
    eating = state == "eat"
    d.ell(mz, hy + hr * .28, hr * .24, hr * .15, belly)
    if breed["family"] == "frog":
        # signature wide smile across the muzzle
        d.thick_line([(hx - hr * .1, hy + hr * .34), (hx + hr * .45, hy + hr * .48),
                      (mz + hr * .1, hy + hr * .36)], dark, 2.2)
    if breed["family"] == "rabbit":
        d.circ(mz, hy + hr * .2, 3 + abs(math.sin(t * 10)) * 1.5, C("#f2a3b8"))
    else:
        d.ell(mz + 3, hy + hr * .24, 4.5, 3.2, C("#e58aa0") if breed["family"] != "panda" else C("#2e2320"))
    if eating:
        d.ell(mz, hy + hr * .48, 7, 3 + abs(math.sin(t * 8)) * 3.5, C("#7a2e35"))
    elif happy:
        d.thick_line([(mz - 7, hy + hr * .45), (mz + 7, hy + hr * .45)], dark, 1.8)
    if fam["snout"] == "cat" or breed["family"] in ("mouse", "rat"):
        for dy in (-3, 0, 3):
            d.thick_line([(mz + 4, hy + hr * .3 + dy), (mz + 20, hy + hr * .22 + dy * 2)], dark, 1.1)
    if happy or state == "petted":
        d.soft_ell(hx + hr * .55, hy + hr * .22, hr * .2, hr * .11, QColor(245, 163, 184, 190))
    if cfg.get("_focus_prop"):
        _draw_focus_prop(d, cfg["_focus_prop"], hx, hy, hr, gy)
    _accessory(d, cfg, hx, hy - hr * .8, hr, fur, t, state)


# ================================================================ birds
def _draw_bird(d, breed, fam, fur, belly, dark, light, eye_c, state, t, phase,
               head_mul, eye_mul, y_off, head_drop, blink, happy, cfg, pattern, fluffy):
    cx, gy = 140, GROUND_Y + y_off
    flying = state in ("jump", "play") and fam.get("fly")
    hop = abs(math.sin(phase)) * 4 if state in ("walk", "run") else 0
    chirp = state == "special" or state == "play"
    flap = math.sin(t * (16 if chirp else 6)) * (18 if chirp or flying else 4)
    # tail feathers
    for i, a in enumerate((-30, -8, 14)):
        d.thick_line([(cx - 22, gy - 26), (cx - 48, gy - 10 + a * .7 + math.sin(t*3+i)*2)], fur.darker(108), 9)
    # feet
    stepping = state in ("walk", "run", "chase_toy")
    for i, ox in enumerate((-8, 10)):
        lift = max(0, math.sin(phase + i * math.pi)) * 7 if stepping else 0
        d.thick_line([(cx + ox, gy - 14), (cx + ox, gy - 2 - lift)], C("#d9963c"), 3.5)
        d.thick_line([(cx + ox - 6, gy - 2 - lift), (cx + ox + 8, gy - 2 - lift)], C("#d9963c"), 3)
    # body egg
    by = gy - 48 + hop * .4 + head_drop * .3
    d.ell(cx, by, 36, 44, fur, rot=-8)
    d.ell(cx + 10, by + 10, 22, 30, belly, rot=-8)
    if pattern == "stripes":
        for i in range(3):
            d.ell(cx - 16 + i * 12, by - 22, 4, 12, belly.darker(120) if _is_light(belly) else belly, rot=18)
    # wing
    d.p.save(); d.p.translate(cx - 6, by - 8); d.p.rotate(-18 + flap)
    d.ell(0, 10, 15, 27, fur.darker(114))
    d.ell(0, 16, 9, 17, fur.darker(126))
    d.p.restore()
    # head
    hx, hy = cx + 22, by - 48 + head_drop
    hr = 24 * head_mul
    if breed["family"] == "owl":
        d.ell(hx, hy, hr * .95, hr * .9, fur)
        d.ell(hx + 2, hy + 2, hr * .72, hr * .62, belly)
        for dx in (-hr * .3, hr * .34):
            _glossy_eye(d, hx + dx, hy - 2, 7 * eye_mul, eye_c)
        d.poly([(hx - 4, hy + 6), (hx + 6, hy + 6), (hx + 1, hy + 13)], C("#d9963c"))
    else:
        d.ell(hx, hy, hr, hr * .92, fur)
        ex, ey = hx + hr * .3, hy - hr * .12
        er = 5 * eye_mul
        if blink > .85 or state == "sleep":
            d.thick_line([(ex - er, ey), (ex + er, ey)], dark, 2.2)
        elif happy or state == "petted":
            d.thick_line([(ex - er, ey + 2), (ex, ey - er * .8), (ex + er, ey + 2)], dark, 2.2)
        else:
            _glossy_eye(d, ex, ey, er, eye_c, cfg.get("_look", (0, 0)))
        _beak(d, breed, hx + hr * .8, hy + hr * .18, hr, chirp, t, state)
        if cfg.get("style") == "kawaii" or happy:
            d.soft_ell(hx + hr * .62, hy + hr * .32, hr * .2, hr * .11, QColor(245, 163, 184, 200))
    if breed["id"] == "cockatiel":
        for i, dx in enumerate((-4, 3, 10)):
            d.thick_line([(hx + dx - 6, hy - hr * .8), (hx + dx - 9, hy - hr * 1.45)], fur.darker(112), 5)
        d.circ(hx + hr * .55, hy + hr * .25, 6, C("#f2873d"))
    elif breed["family"] == "parrot" and breed["id"] == "parrot":
        d.ell(hx - hr * .2, hy - hr * .75, 12, 8, belly, rot=-20)
    if cfg.get("_focus_prop"):
        _draw_focus_prop(d, cfg["_focus_prop"], hx - hr * .5, hy + hr * 1.1, hr, gy)
    _accessory(d, cfg, hx, hy - hr * .7, hr, fur, t, state)


def _beak(d, breed, x, y, hr, chirp, t, state):
    open_amt = (5 + abs(math.sin(t * 7)) * 5) if (chirp or state == "eat") else 0
    if breed["family"] == "duck":
        d.ell(x + 6, y, 13, 6 + open_amt * .4, C("#f2a03d"))
        d.thick_line([(x - 4, y + 1), (x + 16, y + 1)], C("#c47a24"), 2)
        return
    if breed["family"] == "parrot":
        d.poly([(x - 3, y - 6), (x + 13, y - 2), (x + 2, y + 9 + open_amt)], C("#f0dfc8"))
        d.poly([(x - 2, y + 6), (x + 8, y + 7), (x, y + 12 + open_amt)], C("#d9c4a3"))
        return
    d.poly([(x - 3, y - 5), (x + 11, y), (x - 2, y + 4 + open_amt)], C("#f2a03d"))


def _draw_penguin(d, breed, fur, belly, dark, eye_c, state, t, phase, head_mul, eye_mul, y_off, blink, cfg):
    cx, gy = 140, GROUND_Y + y_off
    sleeping = state == "sleep"
    waddle = math.sin(phase) * (7 if state in ("walk", "run") else 2)
    by = gy - 52 + (13 if sleeping else 0)  # asleep penguins slump, they don't stand at attention
    d.p.save(); d.p.translate(cx, gy); d.p.rotate(waddle); d.p.translate(-cx, -gy)
    d.ell(cx, by, 34, 50, fur)
    d.ell(cx + 8, by + 14, 22, 34, belly)
    # flippers
    fl = math.sin(t * (7 if state == "play" else 2)) * (14 if state in ("play", "special") else 4)
    d.p.save(); d.p.translate(cx - 26, by - 10); d.p.rotate(24 + fl)
    d.ell(0, 16, 8, 24, fur.darker(112)); d.p.restore()
    d.p.save(); d.p.translate(cx + 28, by - 10); d.p.rotate(-24 - fl)
    d.ell(0, 16, 8, 24, fur.darker(112)); d.p.restore()
    # feet
    for ox in (-12, 12):
        lift = max(0, math.sin(phase + (0 if ox < 0 else math.pi))) * 5 if state in ("walk", "run") else 0
        d.ell(cx + ox, gy - 2 - lift, 11, 5, C("#f2a03d"))
    hx, hy = cx + 12, by - 46 + (9 if sleeping else 0)
    hr = 24 * head_mul
    d.ell(hx, hy, hr, hr * .92, fur)
    ex, ey = hx + hr * .28, hy - hr * .1
    if blink > .85 or state == "sleep":
        d.thick_line([(ex-5, ey), (ex+5, ey)], dark, 2.2)
    elif state == "petted":
        d.thick_line([(ex-5, ey+2), (ex, ey-4), (ex+5, ey+2)], dark, 2.2)
    else:
        _glossy_eye(d, ex, ey, 5 * eye_mul, eye_c, cfg.get("_look", (0, 0)))
    _beak(d, breed, hx + hr * .75, hy + hr * .25, hr, state == "special", t, state)
    _accessory(d, cfg, hx, hy - hr * .7, hr, fur, t, state)
    d.p.restore()


def render_pixmap(breed, cfg, state="idle", t=0.0, facing=1, w=CANVAS_W, h=CANVAS_H, look=(0,0), blink=False, happy=False):
    """Render the full pet scaled into a wÃ—h pixmap (device pixels).

    The painter is scaled to the requested size â€” without this, small
    pixmaps (tray icon, pixel style, thumbnails) showed a cropped zoom
    of the canvas corner instead of the whole animal."""
    pm = QPixmap(w, h); pm.fill(Qt.GlobalColor.transparent); pm.setDevicePixelRatio(1.0)
    p = QPainter(pm); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    cfg2 = dict(cfg); cfg2["_look"] = look
    p.scale(w / CANVAS_W, h / CANVAS_H)
    draw_pet(p, breed, cfg2, state=state, t=t, facing=facing, blink=blink, happy=happy)
    p.end(); return pm
