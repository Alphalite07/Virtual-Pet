"""Classic hand-drawn cel character engine (Pass A).

Replaces the old "cut-out puppet" construction (separate body ellipse +
head circle + stick limbs) with a unified organic silhouette:

* The whole animal — head, neck, shoulder crest, arched spine, tucked
  waist, rump and chest — is ONE continuous morphing Bezier contour
  solved from a bending Line of Action (C/S spine spline), then inked
  with the tapered brush stroker in :mod:`vpet.ink`.
* Legs are true 3-joint animal legs: front shoulder->elbow->wrist->paw
  (the wrist visibly curls/flops back during the swing's passing phase),
  hind hip->knee->hock->paw (digitigrade), solved by 2-bone IK against
  gait foot targets (contact / down / passing / up keys).
* Heads are sculpted Disney constructions: brow ridge, stop, snout
  bridge, sculpted nose with nostril curve, muzzle pads, jowls/cheek
  ruffs, heavy expressive upper lids, asymmetric floating brows, warm
  iris with shadow under the lid — per archetype (big cats, reptiles,
  canines/felines, dragons).
* Timing honours the 12 Principles: anticipation coils before jumps /
  roars / chomps, overlapping action (head/ears/tail tip lag the spine
  by 2-3 frames), and optional "on twos" Classic Cel timing (poses held
  at 12 fps) vs Smooth.

Wired into renderer.draw_pet for quadruped / long / bigcat / mythical /
reptile / trex bodies; birds, penguins, round and aquatic pets keep
their legacy drawings.  Sprite packs and the pixel style still take
precedence (handled by the caller paths in renderer/pet_window).
"""
from __future__ import annotations
import math, random
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen

from . import ink
from .ink import INK

# --------------------------------------------------------------------------
# small math helpers (screen space: +x right/forward, +y down)
# --------------------------------------------------------------------------
def _cl(v, a, b):
    return a if v < a else b if v > b else v


def _lerp(a, b, u):
    return a + (b - a) * u


def _rot(x, y, deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (x * c - y * s, x * s + y * c)


def _add(p, q):
    return (p[0] + q[0], p[1] + q[1])


def _sub(p, q):
    return (p[0] - q[0], p[1] - q[1])


def _mul(p, k):
    return (p[0] * k, p[1] * k)


def _unit(p):
    ln = math.hypot(p[0], p[1]) or 1.0
    return (p[0] / ln, p[1] / ln)


def _ang(p):
    return math.degrees(math.atan2(p[1], p[0]))


def _fill(p, path, col):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(col))
    p.drawPath(path)


def _lerp_col(c1, c2, u):
    return QColor(int(_lerp(c1.red(), c2.red(), u)),
                  int(_lerp(c1.green(), c2.green(), u)),
                  int(_lerp(c1.blue(), c2.blue(), u)))


# --------------------------------------------------------------------------
# cel timing ("on twos")
# --------------------------------------------------------------------------
CLASSIC_CEL_DEFAULT = True


def cel_enabled(cfg):
    if cfg.get("classic") is False:
        return False
    if "cel_timing" in cfg:
        return bool(cfg["cel_timing"])
    return CLASSIC_CEL_DEFAULT


def cel_quantize(t, cfg):
    """Hold poses at 12 fps (classic 2s at 24fps) when cel timing is on."""
    if not cel_enabled(cfg):
        return t
    step = 1.0 / 12.0
    return math.floor(t / step) * step


# --------------------------------------------------------------------------
# archetype profiles
# --------------------------------------------------------------------------
def _profile(ctx):
    breed, fam = ctx["breed"], ctx["fam"]
    fid, bid = breed["family"], breed["id"]
    body = fam["body"]
    pr = {
        "kind": "quad" if body not in ("reptile", "trex") else body,
        "fid": fid, "bid": bid,
        "muzzle": 1.05, "head_h": 1.0, "ruff": 0.0, "brow": 0.45,
        "lid_base": 0.30, "muzzle_patch": 0.7, "whiskers": 0,
        "neck_len": 0.55, "cheek_pad": 0.6, "horn_kind": None,
        "eye_bump": 0.0, "jaw_hinge": (0.15, 0.34),
        "crest": 0.0, "spikes": 0.0, "bridge_scale": 1.0, "winged": bool(fam.get("winged")),
        "trunk": fid == "elephant", "beak": bid == "phoenix",
        "long_body": body == "long",
        "chameleon": bid == "chameleon", "bearded": bid == "bearded_dragon",
        "gator": body == "reptile" and bid in ("alligator", "crocodile"),
        "mane_col": None,
        "crest_spikes": 0, "tail_spade": False,
    }
    if body == "bigcat":
        pr.update(muzzle=0.92, ruff=1.0, brow=0.7, lid_base=0.48, bridge_scale=0.66,
                  muzzle_patch=0.55, whiskers=3, neck_len=0.5, crest=0.10)
        if bid == "cheetah":
            pr["tear"] = True
    elif fid in ("cat",):
        pr.update(muzzle=0.82, ruff=0.75, brow=0.4, lid_base=0.34, bridge_scale=0.62,
                  muzzle_patch=0.8, whiskers=3, neck_len=0.42)
    elif fid in ("dog", "wolf", "fox", "kitsune"):
        pr.update(muzzle=1.28, ruff=0.35, brow=0.42, lid_base=0.28,
                  muzzle_patch=0.75, whiskers=1, neck_len=0.55)
        if fid in ("fox", "kitsune"):
            pr.update(muzzle=1.2, ruff=0.8, whiskers=2, crest=0.04)
    elif fid == "deer":
        pr.update(muzzle=1.3, neck_len=0.85, brow=0.3, lid_base=0.26,
                  muzzle_patch=0.5, horn_kind="antler")
    elif fid == "horse":
        pr.update(muzzle=1.55, head_h=1.08, neck_len=0.95, brow=0.3,
                  lid_base=0.24, muzzle_patch=0.35, crest=0.05)
    elif fid in ("cow", "goat", "sheep"):
        pr.update(muzzle=1.1, neck_len=0.5, brow=0.35, lid_base=0.4,
                  muzzle_patch=1.0, horn_kind="horn")
    elif fid == "pig":
        pr.update(muzzle=0.95, neck_len=0.3, brow=0.3, lid_base=0.34,
                  muzzle_patch=0.9)
    elif fid == "rabbit":
        pr.update(muzzle=0.62, neck_len=0.32, brow=0.3, lid_base=0.3,
                  muzzle_patch=1.0, whiskers=2)
    elif fid == "monkey":
        pr.update(muzzle=0.78, neck_len=0.4, brow=0.5)
    elif fid == "squirrel":
        pr.update(muzzle=0.85, ruff=0.4, whiskers=2, neck_len=0.4)
    elif fid == "elephant":
        pr.update(muzzle=0.7, neck_len=0.35, brow=0.4, lid_base=0.42,
                  muzzle_patch=0.25, head_h=1.1)
    elif body == "mythical":
        if fid == "kitsune":
            pr.update(muzzle=1.18, ruff=0.9, brow=0.5, lid_base=0.36,
                      whiskers=2, neck_len=0.55, crest=0.05)
        else:  # dragons / phoenix
            pr.update(muzzle=1.22, neck_len=0.95, brow=0.75, lid_base=0.34, bridge_scale=0.8,
                      muzzle_patch=0.35, horn_kind="dragon", crest_spikes=5,
                      crest=0.06, tail_spade=True)
            pr["neck_len"] = 1.05
            if bid == "phoenix":
                pr.update(horn_kind="crest", beak=True, muzzle=0.95, ruff=0.5)
    elif body == "reptile":
        pr.update(muzzle=1.9, head_h=0.66, lid_base=0.42, brow=0.8,
                  muzzle_patch=0.0, neck_len=0.26, eye_bump=0.04,
                  jaw_hinge=(-0.25, 0.30))
        if pr["chameleon"]:
            pr.update(muzzle=1.05, head_h=0.95, eye_bump=0.1, neck_len=0.3)
        if pr["bearded"]:
            pr.update(muzzle=1.35, head_h=0.78)
    elif body == "trex":
        pr.update(muzzle=1.55, head_h=0.85, lid_base=0.3, brow=0.65,
                  muzzle_patch=0.25, neck_len=0.55, crest_spikes=3,
                  jaw_hinge=(0.0, 0.3))
    if ctx["ear_type"] == "mane":      # lion
        pr["mane"] = True
        pr["mane_col"] = ctx["fur"].darker(138)
        pr.update(ruff=0.0, muzzle=0.95, lid_base=0.5, brow=0.75)
    else:
        pr["mane"] = False
    return pr


# --------------------------------------------------------------------------
# spine / Line of Action
# --------------------------------------------------------------------------
_SPINE_X = (-0.47, -0.35, -0.11, 0.15, 0.35, 0.47)   # tailbase..neckbase fractions of body_w
# sculpted profile: shoulder crest peaks, waist tucks UP, haunch rounds deep,
# croup slopes down to the tail — never a uniform plank (multipliers of bh/2)
_RAD_TOP = (0.36, 0.60, 0.47, 0.53, 0.72, 0.56)
_RAD_BOT = (0.42, 0.84, 0.40, 0.74, 0.82, 0.58)


def _spine(ctx, pr, D, pose):
    """Return (samples, top_r(u), bot_r(u)) rear->front spine samples."""
    cx, gy, bw, bh = D["cx"], D["gy"], D["body_w"], D["body_h"]
    cy = pose["body_cy"]
    pts = []
    # baseline Line-of-Action shaping: withers crest raised, waist arched
    # up (tucked), croup sloping down — the C/S living spine even at rest
    _ss = bh / 74.0
    _sculpt_dy = tuple(v * _ss for v in (4.0, 1.5, -3.0, -1.0, -4.5, -2.0))
    if pr["kind"] == "reptile":
        _sculpt_dy = (1.5, 0.5, -1.0, -1.0, -0.5, 0.0)
    for i, fx in enumerate(_SPINE_X):
        x = cx + fx * bw
        y = cy + pose["dy"][i] + _sculpt_dy[i]
        pts.append((x, y))
    # pitch around the ribcage point
    piv = pts[3]
    if pose["pitch"]:
        pts = [_add(piv, _rot(_sub(p, piv)[0], _sub(p, piv)[1], pose["pitch"])) for p in pts]
    samples = ink.catmull(pts, closed=False, samples=5)
    top_r = list(_RAD_TOP)
    bot_r = list(_RAD_BOT)
    if pr["kind"] == "reptile":
        top_r = [0.30, 0.52, 0.58, 0.55, 0.48, 0.40]
        bot_r = [0.38, 0.58, 0.52, 0.62, 0.66, 0.50]
    if pr["crest"]:
        top_r[4] += pr["crest"]
    # barrel breeds tuck far less than athletic sighthounds/big cats
    _tuck = {"dog": 1.28, "wolf": 1.2, "fox": 1.2, "cow": 1.3, "pig": 1.45,
             "sheep": 1.45, "horse": 1.15, "deer": 1.15, "elephant": 1.3,
             "capybara": 1.35, "goat": 1.2}.get(pr["fid"], 1.0)
    bot_r[2] *= _tuck
    if pose.get("chest_out"):
        top_r[4] *= 1.18; bot_r[4] *= 1.15; top_r[5] *= 1.12
    if pose.get("tuck"):
        bot_r[2] *= pose["tuck"]
    h2 = bh / 2.0

    def radii(u):
        # u in 0..1 rear->front across control points (non-uniform x, so
        # map by control index rather than arc length); smoothstep blends
        # between control radii so waist/shoulder transitions curve, not kink
        f = _cl(u, 0.0, 1.0) * (len(top_r) - 1)
        i = min(int(f), len(top_r) - 2)
        s = f - i
        s = s * s * (3 - 2 * s)
        return (_lerp(top_r[i], top_r[i + 1], s) * h2 * pose["breathe"],
                _lerp(bot_r[i], bot_r[i + 1], s) * h2 * pose["breathe"])
    return samples, radii


def _outline_from_spine(samples, radii, head_pts, mouth_open):
    """Unified closed contour: nose->crown->neck->back->rump->belly->jaw->nose.

    head_pts: dict with world-transformed head outline segments:
      top: nose_front .. skull_back (over the crown)
      bot: throat -> jaw -> chin -> mouth_corner -> lip (under the jaw)
    """
    n = len(samples)
    top_line, bot_line = [], []
    for i, s in enumerate(samples):
        prev = samples[max(0, i - 1)]
        nxt = samples[min(n - 1, i + 1)]
        tan = _unit(_sub(nxt, prev))
        n_up = (tan[1], -tan[0])           # up-ish normal (front is +x)
        if n_up[1] > 0:
            n_up = (-n_up[0], -n_up[1])
        tr, br = radii(i / (n - 1))
        top_line.append(_add(s, _mul(n_up, tr)))   # n_up points up: + is the back line
        bot_line.append(_sub(s, _mul(n_up, br)))
    neck_top = top_line[-1]
    throat = bot_line[-1]
    pts = []
    pts.extend(head_pts["top"])            # nose -> crown -> skull back
    pts.append(_lerp_col_pt(head_pts["top"][-1], neck_top, 0.55))
    pts.extend(reversed(top_line))         # neck -> withers -> back -> rump
    # rounded rump arc (never a vertical cut edge at the rear)
    t0, b0 = top_line[0], bot_line[0]
    rear_len = math.hypot(b0[0] - t0[0], b0[1] - t0[1])
    for f in (0.25, 0.5, 0.75):
        p = _lerp_col_pt(t0, b0, f)
        pts.append((p[0] - rear_len * 0.30 * math.sin(math.pi * f) - 2, p[1]))
    pts.extend(bot_line)                   # rump underside -> belly -> chest
    # rounded chest front bulging forward into the throat
    hp0 = head_pts["bot"][0]
    chest_len = math.hypot(hp0[0] - throat[0], hp0[1] - throat[1])
    for f in (0.3, 0.62):
        p = _lerp_col_pt(throat, hp0, f)
        pts.append((p[0] + chest_len * 0.16 * math.sin(math.pi * f) + 2, p[1]))
    pts.extend(head_pts["bot"])            # throat -> jaw -> chin -> lip -> nose
    return pts, top_line, bot_line


# --------------------------------------------------------------------------
# head construction
# --------------------------------------------------------------------------
def _head_local(prof, jaw_open=0.0):
    """Head outline control points in head-local units (hr = 1).

    +x forward (snout), +y down.  Returns dict(top=[...], bot=[...],
    lip=[nose_front..mouth_corner], eye=(ex,ey), far_eye=(...), hinge=...).
    """
    ml = prof["muzzle"]
    mb = ml * prof.get("bridge_scale", 1.0)
    hh = prof["head_h"]
    ruff = prof["ruff"]
    # top route: nose front -> over crown -> skull back
    top = [
        (0.84 + 0.44 * ml, -0.04 * hh),                    # nose front
        (0.80 + 0.42 * mb, -0.20 * hh),                    # nose top
        (0.66 + 0.30 * mb, -0.30 * hh),                    # snout bridge
        (0.68, -0.30 * hh),                                # stop
        (0.64, -0.46 * hh),                                # brow ridge
        (0.44, -0.62 * hh),                                # forehead
        (0.02, -0.74 * hh),                                # crown
        (-0.42, -0.68 * hh),                               # poll
        (-0.72, -0.30 * hh),                               # skull back
    ]
    if prof["beak"]:
        top[0] = (0.95 + 0.30 * ml, 0.02)
        top[1] = (0.82 + 0.30 * ml, -0.16 * hh)
        top[2] = (0.70 + 0.18 * ml, -0.28 * hh)
    if prof["eye_bump"]:
        # gator: raised eye bumps interrupting the crown line
        top.insert(4, (0.30, -0.74 * hh - prof["eye_bump"]))
        top.insert(6, (-0.12, -0.76 * hh - prof["eye_bump"] * 0.8))
    # bottom route: throat -> jaw -> chin -> mouth corner -> lip underside
    jo = jaw_open
    chin_x = 0.74 + 0.36 * ml
    bot = [
        (-0.52, 0.52 * hh),                                # throatlatch
        (-0.30 + 0.2 * chin_x * 0.3, (0.60 + 0.30 * jo) * hh),   # jaw curve
        (0.30 + 0.18 * ml, (0.56 + 0.55 * jo) * hh),       # jaw front underside
        (chin_x, (0.36 + 0.62 * jo) * hh),                 # chin (drops when open)
        (0.60 + 0.26 * ml, (0.20 + 0.30 * jo) * hh),       # mouth corner (lip)
        (0.80 + 0.40 * ml, 0.14 * hh),                     # upper lip underside
        top[0],                                            # back to nose front
    ]
    if ruff > 0.15:
        # one gentle cheek point carved into the jaw route (hugs the cheek,
        # never a detached bowtie scribble at the neck)
        r = ruff
        bot.insert(1, (-0.60 * r - 0.10, 0.42 * hh))
        bot.insert(2, (-0.42, 0.26 * hh))
    return {
        "top": top, "bot": bot,
        "nose": top[0],
        "lip_line": [(0.80 + 0.40 * ml, 0.14 * hh), (0.60 + 0.26 * ml, (0.20 + 0.30 * jo) * hh)],
        "eye": (0.42, -0.14 * hh), "far_eye": (0.18, -0.32 * hh),
        "hinge": prof["jaw_hinge"],
        "chin": (chin_x, (0.36 + 0.62 * jo) * hh),
    }


def _head_world(local, HC, ang_deg, hr):
    def xf(pt):
        return _add(HC, _mul(_rot(pt[0] * hr, pt[1] * hr, ang_deg), 1.0))
    return {k: ([xf(p) for p in v] if isinstance(v, list) else xf(v))
            for k, v in local.items() if k in ("top", "bot", "nose", "lip_line", "chin")}


# --------------------------------------------------------------------------
# legs — 3-joint IK with gait foot targets
# --------------------------------------------------------------------------
def _ik(pivot, target, l1, l2, pole):
    d = _sub(target, pivot)
    dist = _cl(math.hypot(*d), abs(l1 - l2) + 0.01, l1 + l2 - 0.01)
    u = _unit(d)
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2 * dist)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    base = _add(pivot, _mul(u, a))
    perp = (-u[1], u[0])
    if perp[0] * pole[0] + perp[1] * pole[1] < 0:
        perp = (-perp[0], -perp[1])
    joint = _add(base, _mul(perp, h))
    end = _add(pivot, _mul(u, dist))
    return joint, end


def _foot_target(u, stride, lift):
    """Gait keys: 0..0.62 stance (contact->down->passing on ground),
    0.62..1 swing (lifted, curled passing, reach). Returns (dx, dy, curl, planted)."""
    if u < 0.62:
        s = u / 0.62
        return (stride * (0.5 - s), 0.0, 0.0, True)
    s = (u - 0.62) / 0.38
    se = s * s * (3 - 2 * s)                       # smoothstep reach
    curl = math.sin(math.pi * _cl(s, 0, 1)) ** 1.35
    return (stride * (-0.5 + se), -lift * math.sin(math.pi * se), curl, False)


def _leg_fill(p, joints, widths, col):
    pts = ink.catmull(joints, closed=False, samples=4)
    n = len(pts)
    ws = []
    for i in range(n):
        f = i / max(1, n - 1) * (len(widths) - 1)
        j = min(int(f), len(widths) - 2)
        ws.append(_lerp(widths[j], widths[j + 1], f - j) * 0.5)
    path = ink.ribbon_path(pts, ws)
    _fill(p, path, col)
    # ink edges: stroke along both ribbon edges
    nrms = ink._normals(pts)
    for sgn in (1, -1):
        edge = [(x + sgn * nx * w, y + sgn * ny * w)
                for (x, y), (nx, ny), w in zip(pts, nrms, ws)]
        ink.tapered_stroke(p, edge, 1.05, 0.8, color=INK, samples=2, smooth=False)


def _paw(p, toe, ang_deg, w, col, toes=3, curl=0.0):
    """Paw blob at `toe` pointing along ang_deg (0 = forward)."""
    d = (math.cos(math.radians(ang_deg)), math.sin(math.radians(ang_deg)))
    perp = (-d[1], d[0])
    L, W = w * 1.3, w * 0.62
    tip = _add(toe, _mul(d, L * 0.65))
    pts = [_add(toe, _mul(perp, -W)), _add(tip, _mul(perp, -W * 0.7)),
           _add(tip, _mul(d, W * 0.55)),
           _add(tip, _mul(perp, W * 0.7)), _add(toe, _mul(perp, W))]
    _fill(p, ink.smooth_path(pts, closed=True, samples=4), col)
    # ink only the front/side of the paw — a full ring would read as a
    # detached blob glued onto the leg
    ink.tapered_stroke(p, [pts[0], pts[1], pts[2], pts[3]], 1.5, 1.0, samples=3)
    # toe separations
    for i in range(1, toes):
        f = i / toes - 0.5
        a = _add(tip, _mul(perp, f * W * 1.5))
        b = _add(a, _mul(d, -W * 0.85))
        ink.tapered_stroke(p, [a, b], 1.1, 0.7, samples=1, smooth=False)


def _draw_front_leg(p, ctx, pr, D, pose, shoulder, foot, col, leg_w, near):
    """Shoulder -> elbow (pole back) -> wrist -> paw; wrist curls on swing."""
    fx, fy, curl, planted = foot
    paw_len = leg_w * 1.02
    wrist_t = (fx, fy - paw_len * (0.82 if planted else 0.55))
    # segment lengths span the REAL shoulder->ground distance in this pose
    # (leg_len alone under-spans high pivots on short-legged breeds)
    span = max(12.0, D["gy"] - shoulder[1])
    l1, l2 = span * 0.50, span * 0.43
    elbow, wrist = _ik(shoulder, wrist_t, l1, l2, (-1.0, 0.35))
    # Paw direction (0deg = forward, 90deg = straight down): planted paws
    # sit at ~68deg (down-forward); during the swing's passing phase the
    # wrist curls and the paw FLOPS BACK under the forearm (angle sweeps
    # up through down-back toward back-up), then extends to plant.
    paw_ang = 68 + curl * 98 if not planted else 68 + math.sin(pose["phase"]) * 4
    toe = (wrist[0] + math.cos(math.radians(paw_ang)) * paw_len,
           wrist[1] + math.sin(math.radians(paw_ang)) * paw_len)
    joints = [shoulder, elbow, wrist, toe]
    widths = [leg_w * 1.34, leg_w * 0.98, leg_w * 0.62, leg_w * 0.68]
    _leg_fill(p, joints, widths, col)
    _paw(p, _lerp_col_pt(wrist, toe, 0.30), _ang(_sub(toe, wrist)), leg_w * 0.88, col, toes=3, curl=curl)
    return elbow, wrist, toe


def _lerp_col_pt(a, b, u):
    return (_lerp(a[0], b[0], u), _lerp(a[1], b[1], u))


def _draw_hind_leg(p, ctx, pr, D, pose, hip, foot, col, leg_w, near):
    """Hip -> knee (forward) -> hock (back) -> metatarsus -> long paw."""
    fx, fy, curl, planted = foot
    span = max(12.0, D["gy"] - hip[1])
    met = span * 0.30
    hock_t = (fx - met * 0.52, fy - met * 0.95)
    l1, l2 = span * 0.44, span * 0.34
    knee, hock = _ik(hip, hock_t, l1, l2, (1.0, -0.15))
    # toes: planted reach forward; swing tucks back under the hock
    toe = (fx + (leg_w * 0.55 if planted else -leg_w * 0.25),
           fy - (1.5 if planted else curl * -3))
    joints = [hip, knee, hock, toe]
    widths = [leg_w * 1.78, leg_w * 1.10, leg_w * 0.66, leg_w * 0.74]
    _leg_fill(p, joints, widths, col)
    _paw(p, _lerp_col_pt(hock, toe, 0.30), _ang(_sub(toe, hock)), leg_w * 0.92, col, toes=3, curl=curl)
    return knee, hock, toe


def _draw_sprawl_leg(p, D, pivot, foot_xy, col, leg_w, splay=1.0):
    """Reptile sprawling bent leg with webbed splayed toes."""
    gy = D["gy"]
    fx, fy = foot_xy
    elbow, ankle = _ik(pivot, (fx, fy - leg_w * 0.5), leg_w * 2.1, leg_w * 1.9,
                       (-0.4 * splay, 1.0))
    _leg_fill(p, [pivot, elbow, ankle], [leg_w * 1.15, leg_w * 0.85, leg_w * 0.7], col)
    # splayed webbed toes: 4 tapered toes fanning forward-down
    for k, da in enumerate((-38, -12, 14, 40)):
        a = math.radians(da + 18)
        tip = (ankle[0] + math.cos(a) * leg_w * 0.85, ankle[1] + abs(math.sin(a)) * leg_w * 0.42 + leg_w * 0.28)
        ink.tapered_stroke(p, [ankle, _lerp_col_pt(ankle, tip, 0.55), tip],
                           leg_w * 0.42, leg_w * 0.20, color=col, samples=3)
    ink.tapered_stroke(p, [ankle, (fx + leg_w * 0.4, fy - 1)], 1.2, 0.8, samples=2, smooth=False)
    return elbow, ankle


# --------------------------------------------------------------------------
# tail
# --------------------------------------------------------------------------
def _tail_points(ctx, pr, D, pose, root):
    tt = ctx["tail_type"]
    tc = pose["tc"]
    if tt == "puff":
        return None
    if tt == "curly":
        pts = []
        cx0, cy0 = root[0] - 12, root[1] - 6
        for i in range(9):
            u = i / 8
            ang = math.radians(-30 + u * 300)
            rr = 11 * (1 - u * 0.55)
            pts.append((cx0 + math.cos(ang) * rr - u * 10, cy0 + math.sin(ang) * rr * 0.85))
        return pts
    wag_speed = {"wag": 10.0, "bushy": 2.4, "long": 1.7, "swish": 2.0,
                 "ringed": 2.2, "kitsune": 1.6, "fin": 2.0}.get(tt, 2.0)
    wag_amp = {"wag": 0.55, "bushy": 0.30, "long": 0.34, "swish": 0.5,
               "ringed": 0.36, "kitsune": 0.3, "fin": 0.3}.get(tt, 0.3)
    if ctx["state"] in ("happy", "petted", "play") or ctx["happy"]:
        wag_speed *= 1.9
    if ctx["state"] == "sleep":
        wag_amp *= 0.22
    if pr["kind"] == "reptile" and not pr["chameleon"]:
        wag_speed, wag_amp = 3.2, 0.22
    if pr["kind"] == "trex":
        wag_speed, wag_amp = 1.4, 0.16
    # base curve control offsets (relative root), per type
    if pr["kind"] == "reptile" and not pr["chameleon"]:
        base = [(0, 3), (-16, 9), (-32, 16), (-46, 24), (-56, 31)]
    elif pr["kind"] == "trex":
        base = [(0, 4), (-22, 14), (-42, 26), (-58, 36), (-68, 44)]
    elif tt == "wag":
        base = [(0, 0), (-13, -13), (-17, -27), (-15, -40), (-9, -52)]
    elif tt == "bushy":
        base = [(0, 2), (-18, 6), (-32, 12), (-40, 20), (-42, 30)]
    elif tt == "kitsune":
        base = [(0, 0), (-17, -7), (-31, -12), (-41, -15), (-47, -16)]
    elif tt == "swish":
        base = [(0, 2), (-7, 16), (-9, 31), (-8, 45), (-5, 57)]
    elif tt == "short":
        base = [(0, 0), (-8, -4), (-13, -3)]
    elif tt == "ringed":
        base = [(0, 1), (-16, 5), (-28, 10), (-36, 16), (-39, 24)]
    else:  # long flowing S: rises off the rump, tip curls (cat/dragon)
        base = [(0, 1), (-17, -5), (-29, -12), (-38, -17), (-43, -14)]
    pts = []
    phase = pose["phase"]
    for i, (dx, dy) in enumerate(base):
        lag = math.sin(tc * wag_speed - i * 0.85) * wag_amp * 7 * (i / max(1, len(base) - 1))
        bob = math.sin(phase - i * 0.5) * 1.4 * (i / 4.0) if pose["moving"] else 0.0
        pts.append((root[0] + dx, root[1] + dy + lag + bob * 0.4))
    return pts


def _tail_widths(tt, pr, n):
    base = {
        "wag": [0.95, 0.8, 0.62, 0.45, 0.3], "long": [0.85, 0.7, 0.55, 0.4, 0.28],
        "bushy": [1.1, 1.7, 1.75, 1.25, 0.55], "kitsune": [1.0, 1.55, 1.5, 1.1, 0.5],
        "swish": [0.55, 0.45, 0.38, 0.34, 0.3], "ringed": [0.9, 0.75, 0.6, 0.45, 0.3],
        "short": [0.8, 0.7, 0.5],
    }.get(tt, [0.85, 0.7, 0.55, 0.4, 0.28])
    if pr["kind"] == "reptile":
        base = [1.45, 1.25, 0.95, 0.65, 0.38]
        if pr["chameleon"]:
            base = [1.0, 0.85, 0.7, 0.55, 0.4]
    if pr["kind"] == "trex":
        base = [1.9, 1.6, 1.2, 0.8, 0.45]
    out = []
    for i in range(n):
        f = i / max(1, n - 1) * (len(base) - 1)
        j = min(int(f), len(base) - 2)
        out.append(_lerp(base[j], base[j + 1], f - j))
    return out


def _draw_tail(p, ctx, pr, D, pose, root, col, scale_w=9.0):
    tt = ctx["tail_type"]
    if tt == "puff":
        c = (root[0] - 6, root[1] + 2)
        _fill(p, ink.smooth_path([(c[0] - 10, c[1]), (c[0] - 4, c[1] - 9),
                                   (c[0] + 7, c[1] - 8), (c[0] + 10, c[1] + 3),
                                   (c[0] + 2, c[1] + 9)], closed=True, samples=4), col)
        ink.contour_stroke(p, [(c[0] - 10, c[1]), (c[0] - 4, c[1] - 9),
                               (c[0] + 7, c[1] - 8), (c[0] + 10, c[1] + 3),
                               (c[0] + 2, c[1] + 9)], w_base=1.6, samples=5)
        return
    if pr["chameleon"]:
        pts = []
        for i in range(16):
            u = i / 15
            ang = u * math.pi * 3.2
            rr = 13 * (1 - u * 0.72)
            pts.append((root[0] - 6 + math.cos(ang) * rr - u * 20,
                        root[1] + 4 + math.sin(ang) * rr * 0.8 + u * 6))
        ws = [max(1.2, 6.5 - i * 0.32) for i in range(len(pts))]
        _fill(p, ink.ribbon_path(pts, [w * 0.5 for w in ws]), col)
        return
    pts = _tail_points(ctx, pr, D, pose, root)
    if not pts:
        return
    pts = [(_cl(x, 10, 270), _cl(y, D.get("y_min", 4.0), 212)) for x, y in pts]
    if tt == "kitsune":
        for da in (-26, 0, 26):
            rpts = [_add(root, _rot(x - root[0], y - root[1], da)) for x, y in pts]
            _draw_tail_ribbon(p, ctx, pr, rpts, col, scale_w, tip_col=ctx["belly"])
        return
    _draw_tail_ribbon(p, ctx, pr, pts, col, scale_w)


def _draw_tail_ribbon(p, ctx, pr, pts, col, scale_w, tip_col=None):
    tt = ctx["tail_type"]
    ws = [w * scale_w for w in _tail_widths(tt, pr, len(pts))]
    sm = ink.catmull(pts, closed=False, samples=5)
    # resample widths onto smoothed points
    n = len(sm)
    ws2 = []
    for i in range(n):
        f = i / max(1, n - 1) * (len(ws) - 1)
        j = min(int(f), len(ws) - 2)
        ws2.append(_lerp(ws[j], ws[j + 1], f - j) * 0.5)
    _fill(p, ink.ribbon_path(sm, ws2), col)
    if tt == "ringed":
        for f in (0.45, 0.68, 0.88):
            i = int(f * (n - 1))
            tan = _unit(_sub(sm[min(n - 1, i + 2)], sm[max(0, i - 2)]))
            nr = (-tan[1], tan[0])
            a = _add(sm[i], _mul(nr, ws2[i] * 1.02))
            b = _sub(sm[i], _mul(nr, ws2[i] * 1.02))
            ink.tapered_stroke(p, [a, b], 3.2, 3.2, samples=1, smooth=False)
    # outline: stroke along both edges
    nrms = ink._normals(sm)
    for sgn in (1, -1):
        edge = [(x + sgn * nx * w, y + sgn * ny * w) for (x, y), (nx, ny), w in zip(sm, nrms, ws2)]
        ink.tapered_stroke(p, edge, 1.7, 1.0, samples=3)
    if tip_col is not None and len(sm) > 6:
        tip = sm[int(len(sm) * 0.78):]
        wts = ws2[int(len(sm) * 0.78):]
        _fill(p, ink.ribbon_path(tip, wts), tip_col)
    if tt == "swish":
        tip = sm[-1]
        _fill(p, ink.smooth_path([(tip[0] - 4, tip[1] - 2), (tip[0] - 1, tip[1] + 9),
                                   (tip[0] + 4, tip[1] + 11), (tip[0] + 6, tip[1] + 1)],
                                  closed=True, samples=3), col.darker(140))
    if pr["tail_spade"]:
        tip = sm[-1]
        tan = _unit(_sub(sm[-1], sm[-4]))
        side = (-tan[1], tan[0])
        a = _add(tip, _mul(side, 6)); b = _sub(tip, _mul(side, 6))
        c = _add(tip, _mul(tan, 11))
        _fill(p, ink.smooth_path([a, c, b], closed=True, samples=2), col.darker(128))
        ink.tapered_stroke(p, [a, c, b, a], 1.4, 1.4, samples=2)


# --------------------------------------------------------------------------
# wings (dragons / phoenix)
# --------------------------------------------------------------------------
def _draw_wing(p, ctx, pr, D, pose, origin, col_membrane, col_arm, far=False):
    """Bat wing interpolated folded<->open.  Folded it sweeps back along the
    top contour as a slim cape above the back line (never a flank blob);
    open (hover/jump) it raises and flaps with curved finger struts."""
    tc = pose["tc"]
    st = ctx["state"]
    if st in ("hover", "breath_puff"):
        open_amt = 0.85 + 0.15 * math.sin(tc * 13)
        flap = math.sin(tc * 13) * 26
    elif st == "jump":
        # wings stay folded through the anticipation coil, snap open at launch
        ju = ctx["cfg"].get("_state_t", 0.3)
        open_amt = _cl((ju - 0.15) / 0.22, 0.10, 1.0)
        flap = math.sin(tc * 9) * 18 - 10
    elif st in ("sleep", "perch_sleep"):
        open_amt, flap = 0.0, 0.0
    else:
        open_amt = 0.22 + 0.08 * math.sin(tc * 1.8)
        flap = math.sin(tc * 1.8) * 6
    if far:
        open_amt *= 0.85
        origin = (origin[0] - 7, origin[1] + 4)
    s = D["body_h"] / 74.0 * (0.88 if far else 1.0)
    o = _cl(open_amt, 0.0, 1.0)
    # joint targets: folded (low, swept back) -> open (raised fan)
    elbow = (origin[0] + _lerp(-34, -20, o) * s,
             origin[1] + _lerp(-10, -44, o) * s + flap * 0.35 * s)
    wrist = (origin[0] + _lerp(-62, -34, o) * s,
             origin[1] + _lerp(-2, -58, o) * s + flap * 0.6 * s)
    def tip(fx, fy):
        return (wrist[0] + fx * s, wrist[1] + fy * s + flap * 0.5 * s)
    tips = [tip(_lerp(-34, -26, o), _lerp(10, -24, o)),
            tip(_lerp(-22, -16, o), _lerp(20, -6, o)),
            tip(_lerp(-6, -4, o), _lerp(16, 14, o))]
    hip_anchor = (origin[0] + _lerp(-30, -18, o) * s, origin[1] + _lerp(8, 14, o) * s)
    pts = [origin, elbow, wrist] + tips + [hip_anchor]
    # never let a flapping wing leave the canvas (sy-aware during jumps)
    pts = [(_cl(x, 4, 276), _cl(y, D.get("y_min", 5.0), 215)) for x, y in pts]
    elbow, wrist = pts[1], pts[2]
    tips = pts[3:6]
    _fill(p, ink.smooth_path(pts, closed=True, samples=5), col_membrane)
    ink.contour_stroke(p, pts, w_base=2.0, samples=5)
    # membrane scallops between finger tips when open
    if o > 0.5:
        for a, b in zip(tips, tips[1:]):
            mid = _lerp_col_pt(a, b, 0.5)
            mid = (mid[0], mid[1] + 5 * s)
            ink.shadow_line(p, [a, mid, b])
    for tip_pt in tips:
        ink.tapered_stroke(p, [wrist, _lerp_col_pt(wrist, tip_pt, 0.55), tip_pt],
                           3.0, 1.2, color=col_arm, samples=3)
    ink.tapered_stroke(p, [origin, elbow, wrist], 4.2, 2.4, color=col_arm, samples=3)
    ink.tapered_stroke(p, [wrist, (wrist[0] + 6 * s, wrist[1] - 5 * s)], 2.0, 0.8, samples=1, smooth=False)


# --------------------------------------------------------------------------
# ears / horns / antlers (head space)
# --------------------------------------------------------------------------
def _ear_path(p, ctx, pr, hr, kind, far, rot_deg, col, inner_col, lag):
    ow = -0.32 if far else -0.02
    oy = -0.58
    # local origin near crown
    def L(x, y):
        return _add((ow * hr, oy * hr), _mul(_rot(x * hr, y * hr, rot_deg), 1.0))
    s = 0.82 if far else 1.0
    if kind in ("pointy", "tuft"):
        tip = L(0.04 * s, -0.74 * s)
        pts = [L(-0.23 * s, 0.10), L(-0.19 * s, -0.34 * s), tip,
               L(0.16 * s, -0.30 * s), L(0.23 * s, 0.08)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=4), col)
        ink.contour_stroke(p, pts, w_base=1.9, samples=4)
        ipts = [L(-0.11 * s, -0.02), L(-0.08 * s, -0.30 * s), L(0.03 * s, -0.50 * s),
                L(0.10 * s, -0.22 * s), L(0.12 * s, 0.0)]
        _fill(p, ink.smooth_path(ipts, closed=True, samples=3),
              inner_col.lighter(122) if _is_light(inner_col) else inner_col)
        if kind == "tuft" or pr["fid"] in ("cat",):
            ink.tapered_stroke(p, [tip, L(-0.02 * s, -0.88 * s)], 1.6, 0.6, color=col, samples=2, smooth=False)
    elif kind == "floppy":
        bend = math.sin(lag) * 0.16  # in head-radius units (L() scales by hr)
        pts = [L(-0.30 * s, 0.05), L(-0.44 * s, 0.55 * s), L(-0.30 * s + bend, 1.02 * s),
               L(0.05 * s + bend * 0.6, 1.08 * s), L(0.30 * s, 0.62 * s), L(0.30 * s, 0.05)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=5), col)
        ink.contour_stroke(p, pts, w_base=1.9, samples=5)
        ipts = [L(-0.20 * s, 0.14), L(-0.26 * s, 0.55 * s), L(-0.10 * s + bend * 0.6, 0.86 * s),
                L(0.12 * s, 0.66 * s), L(0.16 * s, 0.14)]
        _fill(p, ink.smooth_path(ipts, closed=True, samples=4), inner_col.darker(104))
    elif kind == "round":
        c = L(0.02, -0.38 * s)
        pts = []
        for i in range(9):
            a = math.radians(180 + i * 22.5)
            pts.append((c[0] + math.cos(a) * 0.40 * hr * s, c[1] + math.sin(a) * 0.40 * hr * s))
        _fill(p, ink.smooth_path(pts, closed=True, samples=3), col)
        ink.contour_stroke(p, pts, w_base=1.8, samples=3)
        ci = L(0.02, -0.38 * s)
        _fill(p, ink.smooth_path([(ci[0] + math.cos(math.radians(a)) * 0.22 * hr * s,
                                   ci[1] + math.sin(math.radians(a)) * 0.22 * hr * s)
                                  for a in range(180, 361, 30)], closed=True, samples=2), inner_col)
    elif kind == "long":
        bend = math.sin(lag) * 0.30  # head-radius units
        pts = [L(-0.20 * s, 0.05), L(-0.26 * s, -1.05 * s), L(-0.10 * s + bend * 0.4, -1.85 * s),
               L(0.12 * s + bend, -2.0 * s), L(0.24 * s + bend * 0.6, -1.1 * s), L(0.22 * s, 0.05)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=5), col)
        ink.contour_stroke(p, pts, w_base=1.9, samples=5)
        ipts = [L(-0.08 * s, -0.3 * s), L(-0.10 * s + bend * 0.4, -1.2 * s),
                L(0.10 * s + bend * 0.8, -1.65 * s), L(0.14 * s, -0.6 * s)]
        _fill(p, ink.smooth_path(ipts, closed=True, samples=4), inner_col)
    elif kind == "big":
        c = L(-0.05, 0.25)
        pts = []
        for i in range(11):
            a = math.radians(-90 + i * 36)
            pts.append((c[0] + math.cos(a) * 0.95 * hr * s, c[1] + math.sin(a) * 0.85 * hr * s))
        pts.append(L(-0.55 * s, 0.75 * s))
        _fill(p, ink.smooth_path(pts, closed=True, samples=4), col)
        ink.contour_stroke(p, pts, w_base=2.0, samples=4)
        ink.shadow_line(p, [L(-0.35 * s, -0.1), L(-0.45 * s, 0.45 * s), L(-0.2 * s, 0.8 * s)])
    elif kind == "horn":
        base = L(0.0, -0.05)
        if pr["horn_kind"] == "dragon":
            pts = [L(-0.12, 0.05), L(-0.55, -0.35), L(-1.05, -0.42 + lag * 0.02), L(-1.35, -0.30)]
            pts += [L(-1.05, -0.12), L(-0.55, -0.08), L(-0.10, 0.12)]
            _fill(p, ink.smooth_path(pts, closed=True, samples=4), col.darker(112))
            ink.contour_stroke(p, pts, w_base=1.8, samples=4)
            for f in (0.35, 0.55, 0.75):
                a = _lerp_col_pt(pts[0], pts[2], f)
                ink.tapered_stroke(p, [(a[0], a[1] - 3), (a[0] + 3, a[1] + 4)], 1.2, 0.8, samples=1, smooth=False)
            # small ear fin below horn
            fpts = [L(-0.15, 0.15), L(-0.55, 0.30), L(-0.62, 0.55), L(-0.20, 0.45)]
            _fill(p, ink.smooth_path(fpts, closed=True, samples=3), inner_col)
            ink.contour_stroke(p, fpts, w_base=1.4, samples=3)
        else:
            pts = [L(-0.10, 0.08), L(-0.42, -0.28), L(-0.62, -0.55), L(-0.58, -0.72),
                   L(-0.38, -0.62), L(-0.22, -0.30), L(-0.06, -0.02)]
            _fill(p, ink.smooth_path(pts, closed=True, samples=4), QColor("#D9C8A8"))
            ink.contour_stroke(p, pts, w_base=1.8, samples=4)
            # floppy side ear under the horn
            epts = [L(-0.4, 0.1), L(-0.62, 0.45), L(-0.4, 0.75), L(-0.12, 0.55), L(-0.1, 0.2)]
            _fill(p, ink.smooth_path(epts, closed=True, samples=4), col)
            ink.contour_stroke(p, epts, w_base=1.6, samples=4)
    elif kind == "antler":
        bone = QColor("#B99B6E") if not far else QColor("#8F7550")
        base = L(0.0, 0.0)
        beam = [base, L(-0.30, -0.55), L(-0.42, -1.05), L(-0.38, -1.45)]
        ink.tapered_stroke(p, beam, 5.2 * s, 2.0 * s, color=bone, samples=4)
        ink.tapered_stroke(p, [L(-0.30, -0.55), L(-0.05, -0.95), L(0.05, -1.25)], 3.4 * s, 1.2 * s, color=bone, samples=3)
        ink.tapered_stroke(p, [L(-0.42, -1.05), L(-0.62, -1.35)], 3.0 * s, 1.1 * s, color=bone, samples=2, smooth=False)
        # small ear
        epts = [L(-0.3, 0.05), L(-0.55, 0.3), L(-0.45, 0.62), L(-0.15, 0.5)]
        _fill(p, ink.smooth_path(epts, closed=True, samples=3), col)
        ink.contour_stroke(p, epts, w_base=1.5, samples=3)
    elif kind == "crest":  # phoenix feather crest
        for i, da in enumerate((-18, 2, 22)):
            a = _add(L(0, 0), _rot(0, -0.9 * hr * s, da + rot_deg * 0))
            tip = _add(L(-0.1, -0.3), (math.sin(math.radians(da)) * 0.7 * hr, -math.cos(math.radians(da)) * 0.85 * hr))
            ink.tapered_stroke(p, [L(-0.15 + i * 0.12, -0.35), tip], 5.0 * s, 1.0, color=col, samples=3)
    elif kind == "gills":
        for i, da in enumerate((-30, 0, 30)):
            tip = _add(L(-0.5, 0.1), (math.sin(math.radians(da)) * 0.5 * hr, math.cos(math.radians(da)) * 0.35 * hr - 0.1 * hr))
            ink.tapered_stroke(p, [L(-0.45, 0.05), tip], 4.5 * s, 1.4, color=inner_col, samples=3)
    elif kind == "ruff":  # bearded dragon ear/frill nub
        pts = [L(-0.3, 0.0), L(-0.55, 0.25), L(-0.5, 0.55), L(-0.15, 0.45)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=3), col.darker(115))
        ink.contour_stroke(p, pts, w_base=1.5, samples=3)


# --------------------------------------------------------------------------
# face: eyes, brows, nose, mouth (head space, painter already transformed)
# --------------------------------------------------------------------------
def _eye(p, ctx, pr, ex, ey, r, lid, look, style, far=False):
    """Soulful Disney eye: heavy upper lid, warm iris, lid shadow, lashes."""
    if far:
        r *= 0.52
        lid += 0.08
    closed = _cl(lid + ctx["blink"] * 0.9, 0.0, 1.0)
    # almond shape: upper lid bulge shrinks as lid droops
    bulge = r * (0.78 - 0.62 * closed)
    top_pts = [(ex - r, ey + r * 0.08), (ex - r * 0.4, ey - bulge),
               (ex + r * 0.35, ey - bulge * 0.92), (ex + r, ey + r * 0.10)]
    if closed > 0.82:
        # contented closed curve
        pts = [(ex - r, ey), (ex - r * 0.3, ey + r * 0.42 * (1 if ctx["state"] in ("petted", "play") else -0.4)),
               (ex + r * 0.4, ey - bulge * 0.5), (ex + r, ey - r * 0.05)]
        ink.tapered_stroke(p, pts, r * 0.30, r * 0.22, samples=4)
        for i in range(2):
            ink.tapered_stroke(p, [(ex + r * 0.85, ey), (ex + r * 1.25, ey + r * (0.25 + i * 0.18))],
                               1.4, 0.6, samples=1, smooth=False)
        return
    # eye white sliver + iris clipped by almond
    almond = ink.smooth_path(top_pts + [(ex + r * 0.5, ey + r * 0.62), (ex - r * 0.5, ey + r * 0.66)],
                             closed=True, samples=4)
    _fill(p, almond, QColor("#FFF8EC"))
    p.save()
    p.setClipPath(almond)
    lx, ly = look
    icx, icy = ex + lx * r * 0.22, ey + r * 0.10 + ly * r * 0.12
    ir = r * (0.80 if style == "chibi_sparkle" else 0.66)
    _fill(p, ink.smooth_path([(icx - ir, icy), (icx, icy - ir), (icx + ir, icy), (icx, icy + ir)],
                             closed=True, samples=6), ctx["eye_c"])
    # warm radial depth: darker rim at iris edge + shadow under upper lid
    rim = ctx["eye_c"].darker(135); rim.setAlpha(120)
    _fill(p, ink.smooth_path([(icx - ir, icy - r * 0.1), (icx, icy - ir), (icx + ir, icy - r * 0.1),
                              (icx, icy - ir * 0.55)], closed=True, samples=5), rim)
    shd = QColor(43, 33, 28, 95)
    _fill(p, ink.smooth_path(top_pts + [(ex + r * 0.8, ey - bulge * 0.1), (ex - r * 0.8, ey - bulge * 0.25)],
                             closed=True, samples=4), shd)
    # pupil
    pup = QColor("#241A14")
    if style == "feline_slit":
        _fill(p, ink.smooth_path([(icx - ir * 0.13, icy - ir * 0.78), (icx + ir * 0.13, icy - ir * 0.78),
                                  (icx + ir * 0.10, icy + ir * 0.78), (icx - ir * 0.10, icy + ir * 0.78)],
                                 closed=True, samples=2), pup)
    else:
        pw, ph = ir * (0.46 if style == "round_glossy" else 0.40), ir * 0.52
        _fill(p, ink.smooth_path([(icx - pw, icy - ph * 0.4), (icx - pw * 0.5, icy - ph),
                                  (icx + pw, icy - ph * 0.5), (icx + pw * 0.8, icy + ph),
                                  (icx - pw * 0.6, icy + ph)], closed=True, samples=4), pup)
    # highlights
    _fill(p, ink.smooth_path([(icx - ir * 0.34, icy - ir * 0.42), (icx - ir * 0.05, icy - ir * 0.58),
                              (icx + ir * 0.08, icy - ir * 0.30), (icx - ir * 0.22, icy - ir * 0.22)],
                             closed=True, samples=3), QColor(255, 255, 255, 235))
    if style == "chibi_sparkle":
        _fill(p, ink.smooth_path([(icx + ir * 0.28, icy + ir * 0.30), (icx + ir * 0.48, icy + ir * 0.18),
                                  (icx + ir * 0.52, icy + ir * 0.42), (icx + ir * 0.34, icy + ir * 0.48)],
                                 closed=True, samples=3), QColor(255, 255, 255, 200))
    p.restore()
    # heavy upper lid ink line (the Disney money line) + lashes + lower lid
    ink.tapered_stroke(p, top_pts, r * 0.34, r * 0.26, samples=4)
    ink.tapered_stroke(p, [(ex - r * 0.7, ey + r * 0.60), (ex, ey + r * 0.72), (ex + r * 0.7, ey + r * 0.58)],
                       1.2, 1.0, color=ink.INK_SOFT, samples=3)
    for i, ll in enumerate((0.28, 0.44)):
        ink.tapered_stroke(p, [(ex + r * 0.82, ey - r * 0.02), (ex + r * 1.28, ey - r * ll)],
                           1.6, 0.6, samples=1, smooth=False)


def _brow(p, ex, ey, r, mood_raise, knit, short=1.0):
    """Floating expressive brow: tapered, asymmetric by mood."""
    y = ey - r * 0.72 - mood_raise * r * 0.5
    inner_y = y + knit * r * 0.38
    pts = [(ex - r * 0.70 * short, y + r * 0.06), (ex - r * 0.12, inner_y), (ex + r * 0.55 * short, y - r * 0.05)]
    ink.tapered_stroke(p, pts, r * 0.26, r * 0.13, samples=4)


def _nose(p, ctx, pr, nose_w, hr, beak=False):
    """Sculpted nose leather with nostril curve (local head space, nose at ~(0.84+0.44ml, -0.04))."""
    ml = pr["muzzle"]
    nx, ny = (0.84 + 0.44 * ml) * hr - 0.13 * hr, -0.04 * hr * pr["head_h"]
    if beak:
        tip = (nx + 0.34 * hr, ny + 0.16 * hr)
        pts = [(nx - 0.10 * hr, ny - 0.13 * hr), tip, (nx + 0.02 * hr, ny + 0.20 * hr),
               (nx - 0.14 * hr, ny + 0.10 * hr)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=3), QColor("#E8A23C"))
        ink.contour_stroke(p, pts, w_base=1.8, samples=3)
        ink.shadow_line(p, [(nx - 0.05 * hr, ny + 0.08 * hr), tip])
        return
    w, h = nose_w * hr, 0.30 * hr * pr["head_h"]
    if pr["kind"] == "reptile" and not pr["chameleon"]:
        # nostril bumps at the very tip of the long snout (inset on the snout)
        for sx in (-0.08, 0.12):
            _fill(p, ink.smooth_path([(nx + (sx - 0.13) * hr, ny - 0.10 * hr),
                                      (nx + sx * hr, ny - 0.20 * hr),
                                      (nx + (sx + 0.13) * hr, ny - 0.10 * hr),
                                      (nx + sx * hr, ny - 0.02 * hr)], closed=True, samples=3),
                  ctx["fur"].darker(118))
            _fill(p, ink.smooth_path([(nx + (sx - 0.05) * hr, ny - 0.13 * hr),
                                      (nx + (sx + 0.05) * hr, ny - 0.11 * hr),
                                      (nx + sx * hr, ny - 0.06 * hr)], closed=True, samples=2), INK)
        return
    pts = [(nx - w * 0.55, ny - h * 0.30), (nx - w * 0.15, ny - h * 0.62),
           (nx + w * 0.48, ny - h * 0.55), (nx + w * 0.60, ny + h * 0.05),
           (nx + w * 0.25, ny + h * 0.48), (nx - w * 0.05, ny + h * 0.55),
           (nx - w * 0.50, ny + h * 0.28)]
    _nose_col = QColor("#9A5A4E") if pr["fid"] in ("cat", "kitsune") or pr["kind"] == "quad" and ctx["fam"]["body"] == "bigcat" else QColor("#43302A")
    _fill(p, ink.smooth_path(pts, closed=True, samples=4), _nose_col)
    ink.contour_stroke(p, pts, w_base=1.7, samples=4)
    # nostril comma + wet highlight crescent
    ink.tapered_stroke(p, [(nx + w * 0.08, ny + h * 0.12), (nx + w * 0.34, ny + h * 0.20),
                           (nx + w * 0.40, ny - h * 0.05)], 1.5, 0.9,
                       color=QColor(20, 14, 10, 220), samples=3)
    ink.tapered_stroke(p, [(nx - w * 0.38, ny - h * 0.30), (nx - w * 0.05, ny - h * 0.48)],
                       2.0, 1.2, color=QColor(255, 240, 220, 150), samples=2, smooth=False)


# --------------------------------------------------------------------------
# patterns (clipped inside the unified silhouette by the caller)
# --------------------------------------------------------------------------
def _apply_patterns(p, ctx, pr, D, pose, head_local_pts, HR):
    breed, pat = ctx["breed"], ctx["pattern"]
    fur, belly, pat_col = ctx["fur"], ctx["belly"], ctx["pat_col"]
    cx, cy, bw, bh = D["cx"], pose["body_cy"], D["body_w"], D["body_h"]
    if pat in ("none", ""):
        pass
    elif pat in ("stripes_curved", "stripes"):
        bend = 16 if pat == "stripes_curved" else 4
        _srnd = random.Random(sum(ord(c) * (i + 5) for i, c in enumerate(breed["id"])) + 2)
        for i, u in enumerate((0.06, 0.20, 0.33, 0.47, 0.60, 0.74, 0.86, 0.95)):
            if i in (2, 6) and _srnd.random() < 0.5:
                continue  # broken, irregular tiger striping — never a barcode
            x = cx - bw * 0.42 + u * bw * 0.88 + _srnd.uniform(-3, 3)
            sw = bw * _srnd.uniform(0.034, 0.058)
            depth = bh * _srnd.uniform(-0.02, 0.20)
            top_y = cy - bh * 0.46
            pts = [(x - sw, top_y), (x - sw * 0.7 - bend * 0.4, cy - bh * 0.10),
                   (x - sw * 0.5 - bend * _srnd.uniform(0.7, 1.3), cy + depth)]
            ink.tapered_stroke(p, pts, sw * 2.2, sw * 1.5,
                               color=_alpha(pat_col, 238), samples=4, end_taper=0.25, swell=0.9)
    elif pat == "rosettes":
        rnd = random.Random(sum(ord(c) for c in breed["id"]) + 7)
        for _ in range(9):
            x = cx + rnd.uniform(-0.4, 0.42) * bw
            y = cy + rnd.uniform(-0.3, 0.18) * bh
            for k in range(5):
                a = math.radians(k * 72 + rnd.uniform(-8, 8))
                px, py = x + math.cos(a) * 6, y + math.sin(a) * 5
                _fill(p, ink.smooth_path([(px - 3, py), (px, py - 3.4), (px + 3, py), (px, py + 3.4)],
                                         closed=True, samples=3), _alpha(pat_col, 205))
    elif pat in ("spots", "patches", "merle", "koi_patches"):
        rnd = random.Random(sum(ord(c) for c in breed["id"]) + (3 if pat == "merle" else 0))
        n = {"spots": 10, "patches": 5, "merle": 16, "koi_patches": 6}[pat]
        for i in range(n):
            x = cx + rnd.uniform(-0.44, 0.44) * bw
            y = cy + rnd.uniform(-0.38, 0.3) * bh
            rx, ry = rnd.uniform(7, 17) * (1.4 if pat == "patches" else 1.0), rnd.uniform(5, 11)
            col = pat_col if pat != "koi_patches" else (
                i % 2 and _alpha(pat_col, 220) or _alpha(fur.darker(140), 200))
            if pat == "koi_patches" and i % 2 == 0:
                col = _alpha(QColor("#E8722A"), 225)
            _fill(p, ink.smooth_path([(x - rx, y), (x - rx * 0.4, y - ry), (x + rx * 0.7, y - ry * 0.8),
                                      (x + rx, y + ry * 0.3), (x + rx * 0.3, y + ry)],
                                     closed=True, samples=4), col)
    elif pat == "calico":
        rnd = random.Random(sum(ord(c) for c in breed["id"]) + 11)
        for i in range(7):
            x = cx + rnd.uniform(-0.42, 0.42) * bw
            y = cy + rnd.uniform(-0.36, 0.28) * bh
            col = QColor("#D97B36") if i % 2 else QColor("#3A3230")
            rx, ry = rnd.uniform(9, 16), rnd.uniform(6, 11)
            _fill(p, ink.smooth_path([(x - rx, y), (x - rx * 0.4, y - ry), (x + rx * 0.7, y - ry * 0.8),
                                      (x + rx, y + ry * 0.3), (x + rx * 0.3, y + ry)],
                                     closed=True, samples=4), _alpha(col, 225))
    elif pat == "saddle":
        _fill(p, ink.smooth_path([(cx - bw * 0.42, cy - bh * 0.5), (cx - bw * 0.1, cy - bh * 0.52),
                                  (cx + bw * 0.16, cy - bh * 0.44), (cx + bw * 0.24, cy - bh * 0.1),
                                  (cx - bw * 0.3, cy - bh * 0.12), (cx - bw * 0.44, cy - bh * 0.3)],
                                 closed=True, samples=5), _alpha(pat_col, 230))
    elif pat == "sheen":
        # panther sheen: two diagonal cool-warm cel bands across the flank
        for dx, col in ((-bw * 0.1, QColor(140, 170, 210, 60)), (bw * 0.12, QColor(255, 226, 170, 45))):
            _fill(p, ink.smooth_path([(cx + dx, cy - bh * 0.52), (cx + dx + bw * 0.16, cy - bh * 0.52),
                                      (cx + dx + bw * 0.30, cy + bh * 0.4), (cx + dx + bw * 0.14, cy + bh * 0.4)],
                                     closed=True, samples=3), col)
    elif pat == "plates":
        for fx in (-0.34, -0.18, -0.02, 0.14, 0.30, 0.44):
            x = cx + fx * bw
            ink.tapered_stroke(p, [(x, cy - bh * 0.06), (x - 3, cy + bh * 0.30)],
                               2.0, 1.6, color=_alpha(belly.darker(145), 170), samples=2, smooth=False)
    elif pat == "countershade":
        _fill(p, ink.smooth_path([(cx - bw * 0.46, cy - bh * 0.5), (cx + bw * 0.46, cy - bh * 0.5),
                                  (cx + bw * 0.40, cy - bh * 0.05), (cx - bw * 0.40, cy - bh * 0.05)],
                                 closed=True, samples=4), _alpha(fur.darker(128), 150))
    elif pat == "mood":
        u = 0.5 + 0.5 * math.sin(pose["tc"] * 0.7)
        band = _lerp_col(fur.darker(132), pat_col, u * 0.5)
        _fill(p, ink.smooth_path([(cx - bw * 0.44, cy - bh * 0.5), (cx + bw * 0.44, cy - bh * 0.5),
                                  (cx + bw * 0.42, cy + bh * 0.05), (cx - bw * 0.42, cy + bh * 0.05)],
                                 closed=True, samples=4), _alpha(band, 110))
    # (points/mask/tear/panda/penguin handled in face/leg/ear drawing)


def _alpha(col, a):
    c = QColor(col)
    c.setAlpha(a)
    return c


# --------------------------------------------------------------------------
# accessories (classic anchors)
# --------------------------------------------------------------------------
def _draw_accessories(p, ctx, pr, D, pose, head, HR):
    cfg = ctx["cfg"]
    acc = cfg.get("accessory") or "none"
    if acc in ("none", "", None):
        return
    acc_c = QColor(cfg.get("acc_color", "#d95f5f"))
    kind = acc
    # map display-label accessories to keys (combo stores data keys, legacy
    # stores raw text for some) — normalise on the first word lowercased
    key = str(kind).lower()
    if "collar" in key or "scarf" in key:
        # band across the neck: top sample -> throat, in body space
        top_neck = pose["_neck_top"]
        throat = pose["_throat"]
        mid = _lerp_col_pt(top_neck, throat, 0.5)
        direction = _unit(_sub(throat, top_neck))
        spread = 13 if "scarf" in key else 9
        pts = [_add(mid, _mul(direction, -spread)), mid, _add(mid, _mul(direction, spread))]
        ink.tapered_stroke(p, pts, spread * 1.7, spread * 1.7, color=acc_c, samples=2, smooth=False)
        ink.contour_stroke(p, [pts[0], pts[1], pts[2],
                               _add(pts[2], (4, 4)), _add(pts[0], (4, 4))], w_base=1.6, samples=3)
        if "collar" in key:  # little gold tag
            tag = _add(throat, (-4, 5))
            _fill(p, ink.smooth_path([(tag[0] - 4, tag[1]), (tag[0], tag[1] - 4),
                                      (tag[0] + 4, tag[1]), (tag[0], tag[1] + 5)], closed=True, samples=3),
                  QColor("#E8C25A"))
    if "bandana" in key:
        throat = pose["_throat"]
        pts = [(throat[0] - 13, throat[1] - 4), (throat[0] + 11, throat[1] - 6),
               (throat[0] + 2, throat[1] + 15)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=3), acc_c)
        ink.contour_stroke(p, pts, w_base=1.6, samples=3)


def _draw_head_accessories(p, ctx, pr, HR, head_local):
    cfg = ctx["cfg"]
    acc = str(cfg.get("accessory") or "none").lower()
    if acc in ("none", ""):
        return
    acc_c = QColor(cfg.get("acc_color", "#d95f5f"))
    # painter is in head space (translated/rotated by caller sections that need it)
    if "bow" in acc:
        bx, by = -0.25 * HR, -0.72 * HR
        for sgn in (-1, 1):
            pts = [(bx, by), (bx + sgn * 0.34 * HR, by - 0.14 * HR),
                   (bx + sgn * 0.38 * HR, by + 0.12 * HR), (bx, by + 0.05 * HR)]
            _fill(p, ink.smooth_path(pts, closed=True, samples=3), acc_c)
            ink.contour_stroke(p, pts, w_base=1.5, samples=3)
        _fill(p, ink.smooth_path([(bx - 5, by - 4), (bx + 5, by - 4), (bx + 5, by + 4), (bx - 5, by + 4)],
                                 closed=True, samples=2), acc_c.darker(120))
    elif "flower" in acc:
        bx, by = -0.30 * HR, -0.66 * HR
        for k in range(5):
            a = math.radians(k * 72)
            _fill(p, ink.smooth_path([(bx + math.cos(a) * 7 - 4, by + math.sin(a) * 7 - 3),
                                      (bx + math.cos(a) * 7, by + math.sin(a) * 7 - 6),
                                      (bx + math.cos(a) * 7 + 4, by + math.sin(a) * 7 - 3),
                                      (bx + math.cos(a) * 7, by + math.sin(a) * 7 + 4)],
                                     closed=True, samples=3), acc_c)
        _fill(p, ink.smooth_path([(bx - 3, by - 3), (bx + 3, by - 3), (bx + 3, by + 3), (bx - 3, by + 3)],
                                 closed=True, samples=2), QColor("#F2C14E"))
    elif "glasses" in acc:
        ex, ey = head_local["eye"]
        ex, ey = ex * HR, ey * HR
        r = 0.42 * HR
        p.setPen(QPen(INK, 2.0)); p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(ex, ey), r, r * 0.86)
        p.drawLine(QPointF(ex - r, ey - 4), QPointF(ex - r - 0.5 * HR, ey - 0.22 * HR))
        ink.tapered_stroke(p, [(ex - r, ey - r * 0.4), (ex - r - 0.35 * HR, ey - 0.45 * HR)], 2.0, 1.4, samples=1, smooth=False)
    elif "headphone" in acc:
        ink.tapered_stroke(p, [(-0.55 * HR, -0.15 * HR), (-0.25 * HR, -0.85 * HR), (0.35 * HR, -0.80 * HR)],
                           5.0, 4.0, color=acc_c.darker(112), samples=3)
        _fill(p, ink.smooth_path([(-0.62 * HR, -0.28 * HR), (-0.30 * HR, -0.34 * HR),
                                  (-0.30 * HR, 0.12 * HR), (-0.60 * HR, 0.16 * HR)], closed=True, samples=3), acc_c)
        ink.contour_stroke(p, [(-0.62 * HR, -0.28 * HR), (-0.30 * HR, -0.34 * HR),
                               (-0.30 * HR, 0.12 * HR), (-0.60 * HR, 0.16 * HR)], w_base=1.6, samples=3)
    elif "wizard" in acc:
        base_y = -0.68 * HR
        pts = [(-0.55 * HR, base_y), (0.45 * HR, base_y), (0.05 * HR, base_y - 1.15 * HR), (-0.15 * HR, base_y - 0.9 * HR)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=3), acc_c)
        ink.contour_stroke(p, pts, w_base=1.8, samples=3)
        ink.tapered_stroke(p, [(-0.72 * HR, base_y + 3), (0.62 * HR, base_y + 3)], 6.0, 6.0,
                           color=acc_c.darker(118), samples=1, smooth=False)
    elif "crown" in acc:
        base_y = -0.66 * HR
        pts = [(-0.42 * HR, base_y), (-0.42 * HR, base_y - 0.28 * HR), (-0.2 * HR, base_y - 0.10 * HR),
               (0.0, base_y - 0.38 * HR), (0.2 * HR, base_y - 0.10 * HR), (0.42 * HR, base_y - 0.28 * HR),
               (0.42 * HR, base_y)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=2), QColor("#E8C25A"))
        ink.contour_stroke(p, pts, w_base=1.7, samples=2)
    elif "hat" in acc:
        base_y = -0.66 * HR
        pts = [(-0.40 * HR, base_y), (-0.32 * HR, base_y - 0.30 * HR),
               (0.30 * HR, base_y - 0.34 * HR), (0.40 * HR, base_y)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=3), acc_c)
        ink.contour_stroke(p, pts, w_base=1.8, samples=3)
        ink.tapered_stroke(p, [(-0.62 * HR, base_y + 3), (0.58 * HR, base_y + 3)], 6.0, 6.0,
                           color=acc_c.darker(118), samples=1, smooth=False)


# --------------------------------------------------------------------------
# main entry
# --------------------------------------------------------------------------
def draw_classic(p, ctx):
    breed, fam, cfg = ctx["breed"], ctx["fam"], ctx["cfg"]
    pr = _profile(ctx)
    tc = cel_quantize(ctx["t"], cfg)
    state = ctx["state"]
    gy = ctx["gy"]
    cx = ctx["cx"]
    D = {"cx": cx, "gy": gy, "body_w": ctx["body_w"], "body_h": ctx["body_h"],
         "leg_len": ctx["leg_len"]}
    bw, bh, leg_len = D["body_w"], D["body_h"], D["leg_len"]
    fur, belly, dark = ctx["fur"], ctx["belly"], ctx["dark"]
    if pr["chameleon"]:
        u = 0.5 + 0.5 * math.sin(tc * 0.3)
        fur = _lerp_col(fur, QColor("#7A5FB8"), u * 0.45)
        dark = fur.darker(122)
        ctx = dict(ctx, fur=fur, dark=dark)
    gait_f = 6.0 * fam["gait"] * (2.0 if state in ("run", "chase_toy", "zoomies", "chase_pet") else 1.0)
    if state == "stalk":
        gait_f *= 0.62
    phase = tc * gait_f
    moving = state in ("walk", "run", "chase_toy", "chase_pet", "follow_cursor",
                       "perch_walk", "laser_chase", "zoomies")
    breathe = 1.0 + 0.022 * math.sin(tc * (1.2 if state == "sleep" else 2.2))

    # ---- pose parameters from state (Line of Action shaping) -------------
    body_cy = gy - leg_len - bh * 0.5
    dy = [0.0] * 6
    pitch = 0.0
    head_pitch_add = 0.0
    mouth_open = 0.0
    jaw_open = float(cfg.get("jaw_open", 0.0))
    lid = pr["lid_base"]
    brow_raise, brow_knit = 0.15, 0.0
    ear_extra_back = ctx["ear_back"] * 30.0
    tail_lift = 0.0
    leg_mode = ctx["leg_mode"]
    gait_mode = "walk" if moving else "stand"
    foot_lift = leg_len * 0.24
    stride = leg_len * 0.62
    if state == "stalk":
        body_cy += leg_len * 0.16
        head_pitch_add += 17
        lid = 0.42
        dy = [1.5, 1.0, 0.5, -0.5, 1.0, 3.5]
    elif state in ("run", "zoomies", "chase_toy", "chase_pet", "laser_chase"):
        gait_mode = "bound"
        stride = leg_len * 0.95
        foot_lift = leg_len * 0.34
        gp = phase
        gather = 0.5 + 0.5 * math.sin(gp)
        dy = [gather * 7, gather * 5, gather * 8 - 3, gather * 8 - 3, gather * 4, gather * 2]
        pitch = math.sin(gp) * 5.0
        body_cy -= abs(math.sin(gp * 0.5)) * 4.0
        ear_extra_back += 22
        mouth_open = 0.35
        lid = 0.18
    elif state == "walk" or moving:
        bob1 = math.sin(phase) * 1.7
        bob2 = math.sin(phase + math.pi) * 1.7
        dy = [bob2, bob1 * 0.6, -abs(math.sin(phase)) * 1.6, -abs(math.sin(phase)) * 1.6, bob1, bob1 * 0.5]
        pitch = math.sin(phase) * 1.1
    elif state == "eat" or state == "drink":
        head_pitch_add += 34
        lid = 0.55
        mouth_open = 0.18 + 0.14 * abs(math.sin(tc * 7))
        dy = [0, 0, 0.5, 1.0, 2.5, 5.0]
    elif state == "sniff":
        head_pitch_add += 28
        dy = [0, 0, 0.5, 1, 2, 4]
    elif state == "special" and fam["body"] == "quadruped" and breed["family"] in ("cow", "sheep", "goat", "deer"):
        head_pitch_add += 36  # grazing
        dy = [0, 0, 0.5, 1, 2, 4]
        mouth_open = 0.12 + 0.08 * math.sin(tc * 3)
    elif state == "sit" or state in ("focus_buddy", "cowork_tap"):
        leg_mode = "sit"
        head_pitch_add -= 14
        dy = [8, 6, 3, -2, -5, -7]
        pitch = -13
        lid = 0.42 if state != "focus_buddy" else 0.58
    elif state == "laser_crouch":
        body_cy += leg_len * 0.30
        head_pitch_add += 10
        dy = [2, 3, 5, 6, 4, 2]
        pitch = math.sin(tc * 10) * 2.0
        lid = 0.30
    elif state == "sleep" or state == "perch_sleep":
        leg_mode = "sleep"
        lid = 1.0
        brow_raise = -0.3
        mouth_open = 0.03
    elif state == "stretch" or state == "yawn_stretch":
        leg_mode = "stretch"
        dy = [-2, -1.5, 1, 4, 7, 9]
        pitch = 5
        head_pitch_add += 22
        mouth_open = 0.85 if state == "yawn_stretch" else 0.3
        lid = 0.85
    elif state == "play":
        # play bow: front down, rump up, tail flagged
        bnc = abs(math.sin(tc * 4.2)) * 3
        dy = [-4 - bnc, -3 - bnc, 1, 5 + bnc, 8 + bnc, 10 + bnc]
        pitch = 7
        head_pitch_add += 8
        tail_lift = 14
        lid = 0.30
        mouth_open = 0.45
    elif state == "petted":
        head_pitch_add -= 7
        lid = 0.92
        brow_raise = 0.35
        mouth_open = 0.25
        dy = [0, math.sin(tc * 9) * 1.2, 0, 0, -1, -1]
        ear_extra_back = -8
    elif state == "annoyed":
        lid = 0.22
        brow_knit = 0.8
        brow_raise = -0.15
        ear_extra_back = 42
        mouth_open = 0.08
    elif state == "mini_roar":
        # anticipation coil -> explosive roar (state_t or 2s cycle)
        st_t = cfg.get("_state_t")
        cyc = (st_t % 2.0) / 2.0 if st_t is not None else (tc % 2.0) / 2.0
        if cyc < 0.22:
            k = cyc / 0.22                      # coil down/back
            body_cy += 5 * k
            dy = [2 * k, 3 * k, 4 * k, 5 * k, 6 * k, 8 * k]
            head_pitch_add += 20 * k
            mouth_open = 0.05
            lid = 0.5
        else:
            k = min(1.0, (cyc - 0.22) / 0.18)   # snap up + chest out
            body_cy -= 4 * k
            dy = [-2 * k, -2 * k, -1 * k, 0, -3 * k, -8 * k]
            head_pitch_add += 20 - 42 * k
            mouth_open = 0.95 * k
            lid = 0.30 - 0.18 * k
            brow_knit = k
            ear_extra_back = 38 * k
            pose_chest = k
        if cyc >= 0.22:
            pass
    elif state == "breath_puff":
        head_pitch_add -= 6
        mouth_open = 0.38
        lid = 0.4
    elif state == "hover":
        gait_mode = "stand"
        mouth_open = 0.3
        lid = 0.3
    elif state in ("bask",):
        lid = 0.8
        ear_extra_back = 10
    elif state == "jaw_chomp":
        # slow open, snap shut (state_t or 1.4s cycle)
        st_t = cfg.get("_state_t")
        cyc = (st_t % 1.6) if st_t is not None else (tc % 1.6)
        if cyc < 1.15:
            jaw_open = (cyc / 1.15) * 0.85
        else:
            jaw_open = 0.85 * max(0.0, 1 - (cyc - 1.15) / 0.12)
        mouth_open = jaw_open * 0.3
        # anticipation: head dips before the snap
        if cyc < 0.3:
            head_pitch_add += 6
    elif state == "eat" and pr["kind"] == "reptile":
        mouth_open = 0.2 + 0.15 * abs(math.sin(tc * 6))
    elif state == "yawn_stretch" and pr["kind"] == "reptile":
        jaw_open = max(jaw_open, 0.8)
    if ctx["happy"]:
        lid = min(1.0, lid + 0.25)
    # reptile defaults: body rides LOW, belly nearly on the ground
    if pr["kind"] == "reptile":
        body_cy = gy - bh * 0.40
        if state == "bask":
            body_cy = gy - bh * 0.32
        if gait_mode == "walk":
            stride = 26.0
            foot_lift = 5.0
    if pr["kind"] == "trex":
        body_cy = gy - leg_len - bh * 0.34
        pitch = -9 + (math.sin(phase) * 1.5 if moving else 0)
        dy = [3, 2, 0, -1, -2, -2]
        if state == "mini_roar":
            pass
    if pr["winged"] and pr["fid"] == "mythical":
        # sinuous raised dragon neck (S-curve up from the shoulders)
        dy[4] -= bh * 0.04
        dy[5] -= bh * 0.06
        head_pitch_add -= 4
    pose = {"tc": tc, "phase": phase, "moving": moving, "body_cy": body_cy,
            "dy": dy, "pitch": pitch, "breathe": breathe, "chest_out": False}
    # jump squash factor (renderer applies sy about the ground pivot):
    # local-space points are stretched up by sy, so canvas-edge clamps in
    # wings/tails/spikes must use the sy-aware minimum y
    if state == "jump":
        if "_state_t" in cfg:
            from .motion import jump_pose as _jp
            pose["_sy"] = _jp(cfg["_state_t"])[1]
        else:
            pose["_sy"] = 1.13
    else:
        pose["_sy"] = 1.0
    D["y_min"] = (188 - 182.0 / pose["_sy"]) if pose["_sy"] > 1.0 else 4.0
    if state == "mini_roar":
        st_t = cfg.get("_state_t")
        cyc = (st_t % 2.0) / 2.0 if st_t is not None else (tc % 2.0) / 2.0
        if cyc >= 0.22:
            pose["chest_out"] = min(1.0, (cyc - 0.22) / 0.18) * 0.9 + 0.05
    if leg_mode == "sit":
        pose["pitch"] = pitch - 16

    # anticipation->leap->land for jump (spine-level; the global squash in
    # renderer.draw_pet still applies on top for landing volume)
    jump_u = None
    if state == "jump":
        if "_state_t" in cfg:
            jump_u = _cl(cfg["_state_t"] / 0.62, 0.0, 1.0)
        else:
            jump_u = (tc * 0.9) % 1.0
        if jump_u < 0.28:      # anticipation coil
            k = jump_u / 0.28
            dy = [a + b * k for a, b in zip(dy, [3, 5, 7, 8, 6, 2])]
            pitch += -4 * k
            head_pitch_add += 12 * k
            gait_mode = "stand"
        elif jump_u < 0.68:    # stretched airborne C
            k = (jump_u - 0.28) / 0.4
            dy = [a + b * k for a, b in zip(dy, [-4, -6, -8, -6, -3, 0])]
            pitch += math.sin(k * math.pi) * -5
            head_pitch_add -= 8
            gait_mode = "air"
            lid = 0.18
            mouth_open = 0.5
            ear_extra_back += 26
        else:                  # landing squash absorb
            k = (jump_u - 0.68) / 0.32
            s = math.sin(min(1.0, k * 1.4) * math.pi)
            dy = [a + b * s for a, b in zip(dy, [2, 4, 6, 7, 5, 3])]
            gait_mode = "stand"
            lid = 0.45
    pose["dy"] = dy
    pose["pitch"] = pitch
    if state == "jump":
        # keep the whole back line inside the canvas through the apex
        # stretch (sy scales about the ground pivot, lifting the back;
        # pitch rotation lifts the front further — budget for both)
        _need_cy = D["y_min"] + bh * 0.42 + 6 + bw * 0.10
        if pose["body_cy"] < _need_cy:
            pose["body_cy"] = _need_cy

    HR = 34 * ctx["head_mul"] * (ctx["eye_mul"] ** 0.25)
    samples, radii = _spine(ctx, pr, D, pose)
    spine_front = samples[-1]
    spine_tan = _unit(_sub(samples[-1], samples[-4]))
    tan_ang = _ang(spine_tan)
    # head placement: neck length + lagged bob (overlapping action)
    head_bob = math.sin(phase - 0.7) * 2.0 if moving else math.sin(tc * 1.7 - 0.6) * 1.2
    if leg_mode == "sleep":
        # curled sleep: spine arc re-curved, head resting on front paws
        _sleep_spine(ctx, pr, D, pose)
        samples, radii = _spine(ctx, pr, D, pose)
        spine_front = samples[-1]
        spine_tan = _unit(_sub(samples[-1], samples[-4]))
        tan_ang = _ang(spine_tan)
    head_ang = tan_ang * 0.45 + head_pitch_add + ctx["head_tilt"] * 0.6
    if pr["winged"] and pr["fid"] == "mythical" and state not in ("eat", "drink", "sleep", "perch_sleep"):
        head_ang = -7 + ctx["head_tilt"] * 0.6 + head_pitch_add * 0.25
    if state in ("stalk", "laser_crouch"):
        head_ang += 6
    if leg_mode == "sleep":
        head_ang = 128 + math.sin(tc * 1.1) * 2
    neck_len = HR * pr["neck_len"] * (1.25 if pr["kind"] == "trex" else 1.0)
    if pr["kind"] == "reptile":
        neck_len = HR * 0.34
    head_fwd = (math.cos(math.radians(head_ang)), math.sin(math.radians(head_ang)))
    HC = _add(spine_front, _mul(head_fwd, neck_len * 0.72))
    HC = (HC[0], HC[1] - HR * 0.26 + ctx["head_drop"] * 0.55 + head_bob * 0.4)
    if leg_mode == "sleep":
        HC = (cx + bw * 0.30, gy - HR * 0.95 - bh * 0.10)
    # keep the head inside the canvas for big/kawaii heads; clearance
    # accounts for ear/antler/mane/accessory reach above the head centre
    # clearances = actual ear/hat reach above head centre + ~0.35HR headroom
    # for the renderer's jump squash-stretch scale about the ground pivot
    _ear_clear = {"pointy": 1.67, "long": 2.93, "horn": 1.65, "antler": 2.38,
                  "tuft": 1.81, "mane": 1.97, "crest": 2.05, "big": 1.53,
                  "round": 1.71, "floppy": 1.15, "gills": 1.5, "ruff": 1.3}.get(ctx["ear_type"], 1.45)
    if pr["mane"]:
        _ear_clear = max(_ear_clear, 1.97)
    _acc_s = str(cfg.get("accessory") or "").lower()
    if "wizard" in _acc_s:
        _ear_clear = max(_ear_clear, 2.18)
    elif "crown" in _acc_s:
        _ear_clear = max(_ear_clear, 1.45)
    elif "hat" in _acc_s:
        _ear_clear = max(_ear_clear, 1.4)
    _nose_reach = 1.55 + pr["muzzle"] * 0.35 + (0.55 if pr["whiskers"] else 0.0)
    # jump squash-stretch (sy about the ground pivot) lifts ear tips by
    # (GROUND_Y - tip_y) * (sy-1): demand the stretched tip stays >=6px in
    HC = (min(max(HC[0], 30), 280 - HR * _nose_reach),
          max(HC[1], HR * _ear_clear + 6))
    if state == "jump":
        _sy = pose.get("_sy", 1.0)
        _reach = max(0.8, _ear_clear - 0.35)
        _min_y = (188 - 182.0 / max(1.0, _sy)) + _reach * HR
        HC = (HC[0], max(HC[1], _min_y))
    if leg_mode == "sleep":
        # rotated ~128deg: horns/hats sweep sideways — pull the head left
        HC = (min(HC[0], 280 - HR * 2.3), HC[1])
    if head_ang > 20:
        # nose-down poses (eat/graze/sniff): keep the snout tip in canvas
        _tip_dy = math.sin(math.radians(head_ang)) * (0.84 + 0.44 * pr["muzzle"]) * HR
        HC = (HC[0], min(HC[1], 214 - _tip_dy))

    hl = _head_local(pr, jaw_open=(jaw_open if pr["kind"] == "reptile" else mouth_open * 0.55))
    hw = _head_world(hl, HC, head_ang, HR)
    scl, top_line, bot_line = _outline_from_spine(samples, radii, hw, mouth_open)
    # smooth the unified outline for fill + ink
    outline_pts = ink.catmull(scl, closed=True, samples=4)
    body_path = ink.smooth_path(scl, closed=True, samples=5)

    tail_root = samples[0]
    far_col = fur.darker(130)
    belly_col = belly if _is_light(belly) else fur.lighter(116)
    leg_w = max(10.0, bh * 0.17)

    # ---- layer 1: far wing / far ear / mane / tail / far legs -------------
    if pr["winged"] and not pr["mane"]:
        _wo = top_line[int(len(top_line) * 0.80)]
        _draw_wing(p, ctx, pr, D, pose, (_wo[0], _wo[1] + 2),
                   belly_col.darker(112), fur.darker(128), far=True)
    if pr["mane"]:
        _draw_mane(p, ctx, pr, HC, head_ang, HR, pr["mane_col"] or far_col)
    _pink_inner = _lerp_col(belly_col, QColor("#E89A9A"), 0.55)
    _draw_ear_layer(p, ctx, pr, HC, head_ang, HR, far=True, pose=pose,
                    ear_back=ear_extra_back, col=far_col, inner=_pink_inner.darker(112))
    _draw_tail(p, ctx, pr, D, pose, tail_root, fur if pr["kind"] != "reptile" else fur, scale_w=leg_w * 0.85)
    if pr["kind"] == "reptile":
        _draw_reptile_legs(p, ctx, pr, D, pose, samples, phase, stride, layer="far")
    else:
        _draw_legs(p, ctx, pr, D, pose, samples, radii, gait_mode, phase, stride,
                   foot_lift, leg_mode, state, mouth_open)

    # neck crest spikes (dragons) behind the fill, tips above the outline
    if pr["crest_spikes"]:
        _draw_crest_spikes(p, ctx, pr, D, samples, top_line)

    # ---- layer 2: unified body fill ---------------------------------------
    _fill(p, body_path, fur)

    # ---- layer 3: clipped cel shade / belly / pattern / fur texture -------
    p.save()
    p.setClipPath(body_path)
    # belly light field (front-weighted)
    _fill(p, ink.smooth_path([(cx - bw * 0.30, pose["body_cy"] + bh * 0.52),
                              (cx + bw * 0.30, pose["body_cy"] + bh * 0.55),
                              (cx + bw * 0.32, pose["body_cy"] + bh * 0.31),
                              (cx - bw * 0.22, pose["body_cy"] + bh * 0.21)],
                             closed=True, samples=5), _alpha(belly_col, 235))
    if ctx["pattern"] == "plates" and pr["kind"] == "reptile":
        pass  # handled below with the shadow band
    _apply_patterns(p, ctx, pr, D, pose, hl, HR)
    # warm sepia shadow band along the underside
    band_top = [(x, y - bh * 0.30) for x, y in bot_line]
    band = list(reversed(bot_line)) + band_top
    sh_col = fur.darker(122); sh_col.setAlpha(78)
    _fill(p, ink.smooth_path(band, closed=True, samples=4), sh_col)
    if ctx["pattern"] == "plates" and pr["kind"] == "reptile":
        for fx in (-0.36, -0.2, -0.04, 0.12, 0.28, 0.42):
            x = cx + fx * bw
            ink.tapered_stroke(p, [(x, pose["body_cy"] - bh * 0.05), (x - 3, pose["body_cy"] + bh * 0.34)],
                               2.2, 1.8, color=_alpha(belly.darker(150), 180), samples=2, smooth=False)
    # sweater torso band (accessory, clipped like legacy)
    if str(cfg.get("accessory") or "").lower() == "sweater":
        acc_c = QColor(cfg.get("acc_color", "#d95f5f"))
        _fill(p, ink.smooth_path([(cx - bw * 0.02, pose["body_cy"] - bh * 0.6),
                                  (cx + bw * 0.46, pose["body_cy"] - bh * 0.6),
                                  (cx + bw * 0.46, pose["body_cy"] + bh * 0.6),
                                  (cx - bw * 0.02, pose["body_cy"] + bh * 0.6)],
                                 closed=True, samples=3), acc_c)
    # dry-brush fur strokes inside the silhouette (deterministic per breed)
    rnd = random.Random(sum(ord(c) * (i + 3) for i, c in enumerate(breed["id"])))
    for _i in range(7):
        u = rnd.uniform(0.05, 0.9)
        sx = cx - bw * 0.44 + u * bw * 0.9
        sy = pose["body_cy"] + rnd.uniform(-0.28, 0.3) * bh
        ln = rnd.uniform(9, 20)
        ink.drybrush(p, (sx, sy), (sx + ln * 0.92, sy + ln * 0.18),
                     _alpha(fur.darker(128), 55), width=1.1)
    for _i in range(4):
        u = rnd.uniform(0.1, 0.85)
        sx = cx - bw * 0.4 + u * bw * 0.85
        sy = pose["body_cy"] - bh * rnd.uniform(0.22, 0.4)
        ln = rnd.uniform(8, 16)
        ink.drybrush(p, (sx, sy), (sx + ln * 0.95, sy + ln * 0.1),
                     _alpha(QColor(255, 242, 214), 60), width=1.0)
    p.restore()

    # reptile near sprawl legs read in front of the belly edge
    if pr["kind"] == "reptile":
        _draw_reptile_legs(p, ctx, pr, D, pose, samples, phase, stride, layer="near")

    # near wing (over the back line, under near ear/head details)
    if pr["winged"]:
        _wo = top_line[int(len(top_line) * 0.82)]
        _draw_wing(p, ctx, pr, D, pose, (_wo[0], _wo[1] + 2),
                   belly_col, fur.darker(114), far=False)

    # ---- layer 4: head details in head space -------------------------------
    p.save()
    p.translate(HC[0], HC[1]); p.rotate(head_ang)
    _draw_ear_layer(p, ctx, pr, (0, 0), 0.0, HR, far=False, pose=pose,
                    ear_back=ear_extra_back, col=fur, inner=_pink_inner, in_head_space=True)
    if pr["trunk"]:
        _draw_trunk(p, ctx, pose, HR)
    _draw_face(p, ctx, pr, hl, HR, lid, brow_raise, brow_knit, mouth_open, jaw_open, ear_extra_back)
    _draw_head_accessories(p, ctx, pr, HR, hl)
    p.restore()

    # ---- layer 5: tapered ink contour over the unified silhouette ---------
    ink.contour_stroke(p, scl, w_base=2.7 if pr["kind"] != "reptile" else 2.2, samples=4)
    # rim light crescent on the lit top edge
    top_seg = top_line[int(len(top_line) * 0.30):int(len(top_line) * 0.92)]
    if len(top_seg) > 4:
        ink.rim_light(p, list(reversed(top_seg)), width=2.4)
    # gator scute ticks along the top contour
    if pr["kind"] == "reptile" and not pr["chameleon"]:
        for i in range(2, len(top_line) - 2, 3):
            x, y = top_line[i]
            ink.tapered_stroke(p, [(x - 3, y + 2), (x, y - 4), (x + 3, y + 2)],
                               1.6, 1.2, color=fur.darker(135), samples=2, smooth=False)
        # tail scutes
        if ctx["tail_type"] == "long":
            for i in range(3):
                pass
    if pr["bearded"]:
        # beard spikes under the jaw (world space along jaw line)
        jaw = hw["bot"][1:5]
        for pt in jaw:
            _fill(p, ink.smooth_path([(pt[0] - 3, pt[1] - 2), (pt[0] + 1, pt[1] + 8), (pt[0] + 5, pt[1] - 2)],
                                     closed=True, samples=2), fur.darker(125))

    # ---- layer 6: neck-band accessories over the contour -------------------
    pose["_neck_top"] = top_line[-2]
    pose["_throat"] = bot_line[-2]
    _draw_accessories(p, ctx, pr, D, pose, hw, HR)
    if cfg.get("_focus_prop"):
        from .renderer import _draw_focus_prop
        _draw_focus_prop(_PShim(p), cfg["_focus_prop"], HC[0], HC[1], HR, gy)
    # grooming paw to face / hind scratch (classic echoes of legacy states)
    if state == "groom":
        paw_y = HC[1] + HR * 0.5 + math.sin(tc * 6) * 4
        ink.tapered_stroke(p, [(HC[0] + HR * 0.2, HC[1] + HR * 0.9), (HC[0] + HR * 0.95, paw_y)],
                           8.0, 5.0, color=fur, samples=2, smooth=False)
        _fill(p, ink.smooth_path([(HC[0] + HR * 0.95 - 5, paw_y), (HC[0] + HR * 0.95 + 6, paw_y - 2),
                                  (HC[0] + HR * 0.95 + 5, paw_y + 6), (HC[0] + HR * 0.95 - 4, paw_y + 5)],
                                 closed=True, samples=3), fur)
    return


class _PShim:
    """Minimal adapter so renderer's _draw_focus_prop(d,...) can run on our painter."""
    def __init__(self, p):
        self.p = p
        self.ow = 2.0
    def pen(self, col, w=None):
        self.p.setPen(QPen(col, self.ow if w is None else w))
    def fill_pen(self, fill, outline=None):
        self.p.setBrush(QBrush(fill))
        self.pen(outline or fill.darker(124))
    def soft_ell(self, x, y, rx, ry, col, rot=0.0):
        self.p.setPen(Qt.PenStyle.NoPen); self.p.setBrush(QBrush(col))
        self.p.drawEllipse(QPointF(x, y), rx, ry)
    def circ(self, x, y, r, fill):
        self.fill_pen(fill); self.p.drawEllipse(QPointF(x, y), r, r)
    def ell(self, x, y, rx, ry, fill, rot=0.0):
        self.fill_pen(fill); self.p.drawEllipse(QPointF(x, y), rx, ry)
    def thick_line(self, pts, col, w):
        self.pen(col, w)
        prev = None
        for pt in pts:
            if prev is not None:
                self.p.drawLine(QPointF(*prev), QPointF(*pt))
            prev = pt
    def poly(self, pts, fill):
        self.fill_pen(fill)
        self.p.drawPolygon([QPointF(x, y) for x, y in pts])


def _is_light(col):
    return (col.red() * 299 + col.green() * 587 + col.blue() * 114) / 1000 > 150


def _sleep_spine(ctx, pr, D, pose):
    """Curl the spine into a sleeping C (overrides pose dy/pitch for _spine)."""
    gy, bw, bh = D["gy"], D["body_w"], D["body_h"]
    # express the curl through dy offsets + pitch: rear drops to ground,
    # front stays tucked low; radii unchanged, bottom clamped by outline.
    pose["dy"] = [bh * 0.16, bh * 0.05, -bh * 0.02, bh * 0.10, bh * 0.24, bh * 0.34]
    pose["pitch"] = 10
    pose["body_cy"] = gy - bh * 0.62


def _draw_mane(p, ctx, pr, HC, head_ang, HR, col):
    pts = []
    n = 14
    for i in range(n):
        a = math.radians(-160 + i * (300 / (n - 1)))
        r_out = HR * (1.62 if i % 2 == 0 else 1.30)
        pts.append((HC[0] + math.cos(a) * -(-r_out) * 0.0 + math.cos(a) * r_out * 0.92,
                    HC[1] + math.sin(a) * r_out * 0.92))
    # mane ring centred on the head, opened toward the front-bottom (face/neck)
    _fill(p, ink.smooth_path(pts, closed=True, samples=3), col)
    ink.contour_stroke(p, pts, w_base=2.0, samples=3)


def _draw_crest_spikes(p, ctx, pr, D, samples, top_line):
    belly_d = ctx["belly"].darker(112)
    n = len(top_line)
    for i in range(max(2, n // 4), n - 2, 3):
        x, y = top_line[i]
        h = pr["crest_spikes"] * 1.6
        _ym = D.get("y_min", 4.0)
        pts = [(_cl(x - 5, 4, 276), _cl(y + 3, _ym, 216)), (_cl(x - 1, 4, 276), _cl(y - h, _ym, 216)),
               (_cl(x + 5, 4, 276), _cl(y + 3, _ym, 216))]
        _fill(p, ink.smooth_path(pts, closed=True, samples=2), belly_d)
        ink.contour_stroke(p, pts, w_base=1.3, samples=2)


def _draw_trunk(p, ctx, pose, HR):
    tc = pose["tc"]
    sway = math.sin(tc * 2.2) * 4
    base = (0.80 * HR, 0.05 * HR)
    pts = [base, (1.25 * HR, 0.45 * HR), (1.30 * HR + sway, 0.95 * HR),
           (1.12 * HR + sway * 1.6, 1.45 * HR), (0.92 * HR + sway * 2.0, 1.72 * HR)]
    sm = ink.catmull(pts, closed=False, samples=6)
    ws = []
    for i in range(len(sm)):
        u = i / max(1, len(sm) - 1)
        ws.append((0.30 - 0.16 * u) * HR * 0.5)
    _fill(p, ink.ribbon_path(sm, ws), ctx["fur"].darker(106))
    nrms = ink._normals(sm)
    for sgn in (1, -1):
        edge = [(x + sgn * nx * w, y + sgn * ny * w) for (x, y), (nx, ny), w in zip(sm, nrms, ws)]
        ink.tapered_stroke(p, edge, 1.8, 1.2, samples=3)
    # trunk tip curl + nostril
    tip = sm[-1]
    ink.tapered_stroke(p, [tip, (tip[0] + 7, tip[1] + 3)], 2.0, 1.0, samples=1, smooth=False)


def _draw_ear_layer(p, ctx, pr, HC, head_ang, HR, far, pose, ear_back, col, inner, in_head_space=False):
    tc = pose["tc"]
    kind = ctx["ear_type"]
    if kind in ("none", "gills") and pr["kind"] == "reptile":
        return
    if kind == "mane":
        return
    # lag: ears trail head/spine momentum by ~2 frames (0.16s at 12fps = 2 cel frames)
    lag_t = tc - 0.16
    gait_lag = math.sin(pose["phase"] - 0.9) * (5.0 if pose["moving"] else 0.0)
    rot = -6 + gait_lag + math.sin(lag_t * 3.1) * 3.5 + ear_back * (0.7 if far else 1.0)
    if ctx["state"] == "sleep":
        rot += 38
        if kind == "long":
            rot += 55
    if ctx["state"] in ("play", "petted"):
        rot -= 10
    if kind == "long" and ctx["state"] not in ("sleep",):
        rot -= 14 + math.sin(lag_t * 2.0) * 6   # rabbit ears up with flop lag
    if in_head_space:
        _ear_path(p, ctx, pr, HR, kind, far, rot, col if not far else col, inner, lag_t * 2.0)
    else:
        p.save()
        p.translate(HC[0], HC[1]); p.rotate(head_ang)
        _ear_path(p, ctx, pr, HR, kind, far, rot, col, inner, lag_t * 2.0)
        p.restore()


def _draw_legs(p, ctx, pr, D, pose, samples, radii, gait_mode, phase, stride,
               foot_lift, leg_mode, state, mouth_open):
    cx, gy, bw, bh = D["cx"], D["gy"], D["body_w"], D["body_h"]
    leg_len = D["leg_len"]
    fur, dark = ctx["fur"], ctx["dark"]
    leg_w = max(10.0, bh * 0.17)
    n = len(samples)
    # pivots inside the silhouette (tops hidden under the body fill)
    def spine_at(u):
        return samples[_cl(int(u * (n - 1)), 0, n - 1)]
    def radii_at(u):
        return radii(_cl(u, 0, 1))
    sh_f = spine_at(0.86); _, brf = radii_at(0.86)
    sh_b = spine_at(0.16); _, brb = radii_at(0.16)
    # pivots sit HIGH inside the silhouette so thighs/upper arms are body
    # mass (covered by the fill) and only cannon+paw read below the line
    shoulder = (sh_f[0] - bw * 0.03, sh_f[1] + brf * 0.45)
    hip = (sh_b[0] + bw * 0.02, sh_b[1] + brb * 0.38)
    if pr["kind"] == "reptile":
        _draw_reptile_legs(p, ctx, pr, D, pose, samples, phase, stride)
        return
    if leg_mode == "sleep":
        # front paws folded forward under the tucked head; hind paw peeking
        _draw_front_leg(p, ctx, pr, D, pose, shoulder,
                        (shoulder[0] + leg_w * 2.1, gy - 2, 0.0, True),
                        dark, leg_w * 0.9, False)
        _draw_front_leg(p, ctx, pr, D, pose, (shoulder[0] + 6, shoulder[1] + 5),
                        (shoulder[0] + leg_w * 2.9, gy - 1, 0.0, True),
                        fur, leg_w * 0.95, True)
        _draw_hind_leg(p, ctx, pr, D, pose, hip,
                       (hip[0] + leg_w * 1.4, gy - 1, 0.0, True),
                       fur, leg_w * 0.95, True)
        return
    if leg_mode == "sit":
        _draw_front_leg(p, ctx, pr, D, pose, shoulder,
                        (shoulder[0] + leg_w * 0.5, gy, 0.0, True), dark, leg_w * 0.92, False)
        _draw_front_leg(p, ctx, pr, D, pose, (shoulder[0] + 7, shoulder[1] + 3),
                        (shoulder[0] + leg_w * 0.9, gy, 0.0, True), fur, leg_w, True)
        # folded hind legs: knee forward, hock back, paw forward on ground
        for (hx0, col, wmul) in ((hip[0] - 5, dark, 0.92), (hip[0] + 5, fur, 1.0)):
            knee = (hx0 + leg_len * 0.52, gy - leg_len * 0.30)
            hock = (hx0 - leg_len * 0.10, gy - 3)
            toe = (hx0 + leg_len * 0.62, gy - 1)
            _leg_fill(p, [(hx0, hip[1]), knee, hock, _lerp_col_pt(hock, toe, 0.5)],
                      [leg_w * 1.6 * wmul, leg_w * 1.05 * wmul, leg_w * 0.72 * wmul, leg_w * 0.8 * wmul], col)
            _paw(p, toe, 8, leg_w * 0.85 * wmul, col)
        return
    # gait offsets
    if gait_mode == "bound":
        offs = {"f_near": 0.0, "b_near": 0.5, "f_far": 0.0, "b_far": 0.5}
    elif gait_mode == "air":
        offs = {"f_near": 0.0, "b_near": 0.5, "f_far": 0.06, "b_far": 0.56}
    else:
        # lateral-sequence walk: LF, LH, RF, RH quarters
        offs = {"f_near": 0.0, "b_near": 0.25, "f_far": 0.5, "b_far": 0.75}
    if pr["kind"] == "trex":
        offs = {"b_near": 0.0, "b_far": 0.5}
    chest_bot = sh_f[1] + brf
    rump_bot = sh_b[1] + brb
    specs = []
    if pr["kind"] != "trex":
        specs = [("f_far", shoulder, dark, leg_w * 0.9),
                 ("f_near", (shoulder[0] + 7, shoulder[1] + 4), fur, leg_w)]
    specs += [("b_far", (hip[0] - 6, hip[1] + 3), dark, leg_w * 0.92),
              ("b_near", hip, fur, leg_w * 1.02)]
    order = ["f_far", "b_far", "f_near", "b_near"] if pr["kind"] != "trex" else ["b_far", "b_near"]
    spec_map = {s[0]: s for s in specs}
    for name in order:
        if name not in spec_map:
            continue
        _, piv, col, lw = spec_map[name]
        u = (phase / (2 * math.pi) + offs.get(name, 0.0)) % 1.0 if gait_mode != "stand" else 0.0
        if gait_mode == "stand":
            fx = piv[0] + (leg_w * 0.55 if name.startswith("f") else -leg_w * 0.35)
            fy = gy
            if leg_mode == "stretch" and name.startswith("f"):
                fx = piv[0] + leg_len * 0.95
            if leg_mode == "stretch" and name.startswith("b"):
                fx = piv[0] - leg_len * 0.30
            foot = (fx, fy, 0.0, True)
            if state == "groom" and name == "f_near":
                foot = (piv[0] + leg_w * 2.4, piv[1] + leg_len * 0.35, 0.0, False)
            if state == "scratch" and name == "b_near":
                foot = (piv[0] + leg_w * 3.2 + math.sin(pose["tc"] * 12) * 3, piv[1] - leg_len * 0.1, 0.0, False)
            if leg_mode == "dangle":
                foot = (piv[0] + lw * 0.4 + math.sin(pose["tc"] * 3 - 1) * 4, piv[1] + D["leg_len"] * 0.95, 0.3, False)
        elif gait_mode == "air":
            ext = math.sin(u * 2 * math.pi)
            if name.startswith("f"):
                fx = piv[0] + leg_len * (0.45 + 0.35 * ext)
                fy = chest_bot + leg_len * 0.28
            else:
                fx = piv[0] - leg_len * (0.40 + 0.35 * (1 - ext))
                fy = rump_bot + leg_len * 0.34
            foot = (fx, fy, 0.25, False)
        else:
            dx, dy, curl, planted = _foot_target(u, stride, foot_lift)
            base_x = piv[0] + (leg_w * 0.55 if name.startswith("f") else -leg_w * 0.30)
            foot = (base_x + dx, gy + dy, curl, planted)
            if gait_mode == "bound":
                # suspension: tucked when gathered (dy up), extended when stretched
                if not planted:
                    foot = (foot[0], foot[1] - leg_len * 0.10, curl, False)
        if name.startswith("f") and pr["kind"] != "trex":
            _draw_front_leg(p, ctx, pr, D, pose, piv, foot, col, lw, name.endswith("near"))
        elif name.startswith("b"):
            _draw_hind_leg(p, ctx, pr, D, pose, piv, foot, col, lw, name.endswith("near"))
    if pr["kind"] == "trex":
        # tiny waving arms at the chest
        ax, ay = cx + bw * 0.34, pose["body_cy"] + bh * 0.18
        wave = math.sin(pose["tc"] * (14 if ctx["happy"] else 3)) * 3
        for sgn, col in ((1, fur), (-1, dark)):
            ink.tapered_stroke(p, [(ax - sgn * 3, ay + (0 if sgn > 0 else 5)),
                                   (ax + 8, ay + 12),
                                   (ax + 6 + wave * 0.4, ay + 3 - (0 if sgn > 0 else 4))],
                               5.5, 3.5, color=col, samples=2, smooth=False)


def _draw_reptile_legs(p, ctx, pr, D, pose, samples, phase, stride, layer=None):
    """Sprawling legs.  layer='far' draws before the body fill (tops tucked
    under the silhouette); layer='near' draws AFTER the fill so the near
    pair reads in front of the belly edge, as in legacy cel layering."""
    cx, gy, bw, bh = D["cx"], D["gy"], D["body_w"], D["body_h"]
    fur, dark = ctx["fur"], ctx["dark"]
    by = pose["body_cy"]
    moving = pose["moving"]
    ph = phase if moving else 0.0
    lift_f = max(0.0, math.sin(ph)) * 8 if moving else 0
    lift_b = max(0.0, math.sin(ph + math.pi)) * 8 if moving else 0
    bask = ctx["state"] in ("bask", "sleep")
    gy2 = gy + (4 if bask else 0)
    wave = math.sin(ph * 1.0) * 5 if moving else 0
    if layer in (None, "far"):
        _draw_sprawl_leg(p, D, (cx + bw * 0.30, by + 8), (cx + bw * 0.42 + wave, gy2 - 2 - lift_b), dark, 10.5)
        _draw_sprawl_leg(p, D, (cx - bw * 0.28, by + 10), (cx - bw * 0.40 - wave, gy2 - 2 - lift_f), dark, 10.5)
    if layer in (None, "near"):
        _draw_sprawl_leg(p, D, (cx + bw * 0.26, by + 12), (cx + bw * 0.38 - wave, gy2 - 1 - lift_f), fur, 11.5)
        _draw_sprawl_leg(p, D, (cx - bw * 0.24, by + 14), (cx - bw * 0.36 + wave, gy2 - 1 - lift_b), fur, 11.5)


def _draw_face(p, ctx, pr, hl, HR, lid, brow_raise, brow_knit, mouth_open, jaw_open, ear_back):
    st = ctx["state"]
    eye_c = ctx["eye_c"]
    eye_style = ctx["cfg"].get("eyes") or ctx["breed"].get("eyes") or ctx["fam"].get("eyes", "round_glossy")
    look = ctx["cfg"].get("_look", (0.0, 0.0))
    ml = pr["muzzle"]
    # muzzle pad (cream) around the snout, clipped look via soft shape under features
    if pr["muzzle_patch"] > 0 and not pr["beak"]:
        nx = (0.84 + 0.44 * ml) * HR
        pts = [(0.52 * HR, 0.02 * HR), (0.66 * HR, -0.10 * HR), (nx - 4, -0.02 * HR),
               (nx - 2, 0.22 * HR), (0.68 * HR, 0.34 * HR), (0.54 * HR, 0.28 * HR)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=4), _alpha(ctx["belly"], int(150 * pr["muzzle_patch"])))
    if st in ("sleep", "perch_sleep"):
        lid = 1.0
    elif st == "bask":
        lid = max(lid, 0.78)
    # brows first (behind lid tops if raised)
    ex, ey = hl["eye"][0] * HR, hl["eye"][1] * HR
    fex, fey = hl["far_eye"][0] * HR, hl["far_eye"][1] * HR
    brow_mood = brow_raise + (0.35 if st in ("look_cursor",) else 0.0) - (0.3 if st == "sleep" else 0.0)
    _brow(p, ex, ey, HR * 0.30, brow_mood, brow_knit)
    _brow(p, fex, fey, HR * 0.24, brow_mood * 0.8 + 0.12, brow_knit * 0.7, short=0.55)
    # reptile brow shelf (heavy ridge over the eye)
    if eye_style == "reptile_ridge" or pr["kind"] in ("reptile", "trex", "mythical"):
        pts = [(ex - HR * 0.34, ey - HR * 0.30), (ex - HR * 0.05, ey - HR * 0.44),
               (ex + HR * 0.30, ey - HR * 0.34), (ex + HR * 0.34, ey - HR * 0.16),
               (ex - HR * 0.30, ey - HR * 0.14)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=4), ctx["fur"].darker(116))
        ink.tapered_stroke(p, [(ex - HR * 0.34, ey - HR * 0.30), (ex - HR * 0.05, ey - HR * 0.44),
                               (ex + HR * 0.30, ey - HR * 0.34)], 2.4, 1.8, samples=3)
    if pr["chameleon"]:
        # turret eye: concentric dome
        _fill(p, ink.smooth_path([(ex - HR * 0.34, ey), (ex, ey - HR * 0.36), (ex + HR * 0.34, ey),
                                  (ex + HR * 0.2, ey + HR * 0.30), (ex - HR * 0.2, ey + HR * 0.30)],
                                 closed=True, samples=5), ctx["fur"].lighter(108))
        ink.contour_stroke(p, [(ex - HR * 0.34, ey), (ex, ey - HR * 0.36), (ex + HR * 0.34, ey),
                               (ex + HR * 0.2, ey + HR * 0.30), (ex - HR * 0.2, ey + HR * 0.30)],
                           w_base=1.8, samples=5)
        _fill(p, ink.smooth_path([(ex - HR * 0.13 + look[0] * 3, ey - HR * 0.13),
                                  (ex + HR * 0.13 + look[0] * 3, ey - HR * 0.13),
                                  (ex + HR * 0.10 + look[0] * 3, ey + HR * 0.14),
                                  (ex - HR * 0.10 + look[0] * 3, ey + HR * 0.14)], closed=True, samples=3), INK)
    else:
        _eye(p, dict(ctx, blink=ctx["blink"]), pr, ex, ey, HR * 0.30, lid, look, eye_style)
        _eye(p, dict(ctx, blink=ctx["blink"]), pr, fex, fey, HR * 0.30, lid + 0.06, look, eye_style, far=True)
    _nose(p, ctx, pr, 0.27, HR, beak=pr["beak"])
    # mouth: line, smile/frown, open interior + tongue + teeth
    mx0 = (0.80 + 0.40 * ml) * HR
    corner = (hl["lip_line"][1][0] * HR, hl["lip_line"][1][1] * HR)
    smile = 0.16
    if st in ("sleep", "focus_buddy"):
        smile = 0.02
    elif st in ("play", "petted") or ctx["happy"]:
        smile = 0.34
    elif st == "annoyed":
        smile = -0.18
    elif st == "bask":
        smile = 0.22
    open_amt = mouth_open if pr["kind"] != "reptile" else jaw_open
    if open_amt > 0.12 and not pr["beak"]:
        # open mouth interior between lip line and dropped jaw
        top_edge = [(mx0 - 2, 0.14 * HR * pr["head_h"]), corner]
        chin = (hl["chin"][0] * HR, hl["chin"][1] * HR)
        jaw_mid = (0.30 * HR + 0.18 * ml * HR, (0.56 + 0.55 * (jaw_open if pr["kind"] == "reptile" else mouth_open * 0.55)) * HR * pr["head_h"])
        pts = top_edge + [chin, jaw_mid, (corner[0] - 0.18 * HR, corner[1] + 0.10 * HR)]
        _fill(p, ink.smooth_path(pts, closed=True, samples=4), QColor("#7A3038"))
        # tongue
        tx0 = corner[0] - 0.06 * HR
        _fill(p, ink.smooth_path([(chin[0] - 0.34 * HR, chin[1] - 2), (chin[0] - 0.05 * HR, chin[1] + 2),
                                  (chin[0] + 0.10 * HR, chin[1] - 5), (chin[0] - 0.20 * HR, chin[1] - 8)],
                                 closed=True, samples=3), QColor("#E87A8A"))
        # fangs/teeth peeking from the upper lip
        _draw_teeth(p, ctx, pr, HR, mx0, corner, big=(st == "mini_roar" or pr["kind"] == "trex"))
        ink.tapered_stroke(p, [top_edge[0], corner], 2.2, 1.6, samples=2, smooth=False)
    else:
        my = (0.14 + 0.06 * smile) * HR * pr["head_h"]
        pts = [(mx0 - 2, my), (corner[0] - 0.10 * HR, corner[1] + (-smile * 0.10 * HR)),
               corner]
        ink.tapered_stroke(p, pts, 2.4, 1.7, samples=3)
        # centre philtrum from nose to lip
        ink.tapered_stroke(p, [(mx0 - 0.10 * HR, 0.06 * HR), (mx0 - 0.06 * HR, my)],
                           1.4, 1.1, color=INK, samples=1, smooth=False)
        if pr["kind"] == "reptile" or pr["kind"] == "trex" or pr["bid"] == "baby_dragon":
            _draw_teeth(p, ctx, pr, HR, mx0, corner, big=False)
        if ctx["happy"] and pr["fid"] in ("dog", "wolf", "fox") and st in ("play", "petted", "walk", "idle"):
            # lolling tongue tip
            _fill(p, ink.smooth_path([(corner[0] - 0.16 * HR, corner[1] + 1),
                                      (corner[0] - 0.02 * HR, corner[1] + 0.16 * HR),
                                      (corner[0] + 0.10 * HR, corner[1] + 0.05 * HR),
                                      (corner[0] - 0.04 * HR, corner[1] - 2)],
                                     closed=True, samples=3), QColor("#E87A8A"))
    # whiskers
    if pr["whiskers"]:
        wx = (0.74 + 0.34 * ml) * HR
        wy = 0.16 * HR * pr["head_h"]
        for i, da in enumerate((-14, 0, 14)[:pr["whiskers"]]):
            a = math.radians(da)
            tip = (wx + math.cos(a) * HR * 0.55, wy + math.sin(a) * HR * 0.5 + i * 2)
            ink.tapered_stroke(p, [(wx, wy + (i - 1) * 3), tip], 1.1, 0.5,
                               color=QColor(43, 33, 28, 150), samples=2, smooth=False)
    # tiger forehead/cheek stripes (iconic broken markings)
    if ctx["pattern"] in ("stripes_curved", "stripes"):
        scol = _alpha(ctx["pat_col"], 210)
        for fx, fy, tx, ty in ((-0.05, -0.62, -0.22, -0.30), (0.22, -0.58, 0.10, -0.28),
                               (0.45, -0.50, 0.38, -0.24)):
            ink.tapered_stroke(p, [(fx * HR, fy * HR), (tx * HR, ty * HR)], 3.0, 1.6, color=scol, samples=2, smooth=False)
        ink.tapered_stroke(p, [(-0.35 * HR, 0.12 * HR), (-0.62 * HR, 0.30 * HR)], 2.6, 1.4, color=scol, samples=2, smooth=False)
    # cheetah tear marks
    if pr.get("tear"):
        ink.tapered_stroke(p, [(ex + HR * 0.16, ey + HR * 0.18), (ex + HR * 0.30, ey + HR * 0.42),
                               (corner[0] - 0.1 * HR, corner[1] - 2)], 2.0, 1.2,
                           color=ctx["fur"].darker(150), samples=3)
    # (cheek ruff is carried by the silhouette points; no interior scribble)


def _draw_teeth(p, ctx, pr, HR, mx0, corner, big=False):
    white = QColor("#FFFDF2")
    if pr["kind"] == "reptile":
        n = 7
        for i in range(n):
            f = i / (n - 1)
            x = _lerp(corner[0] + 0.06 * HR, mx0 - 2, f)
            y = _lerp(corner[1], 0.14 * HR * pr["head_h"], f)
            s = HR * (0.16 if i in (1, n - 2) else 0.11)
            _fill(p, ink.smooth_path([(x - s * 0.4, y - 2), (x + s * 0.4, y - 2), (x, y + s)],
                                     closed=True, samples=2), white)
            ink.tapered_stroke(p, [(x - s * 0.4, y - 2), (x, y + s)], 0.9, 0.6, samples=1, smooth=False)
        return
    # big cats / dragon grin: 2 upper fangs + small teeth
    for f, s in ((0.92, 0.30 if big else 0.14), (0.55, 0.20 if big else 0.10), (0.25, 0.16 if big else 0.09)):
        x = _lerp(corner[0], mx0 - 2, f)
        y = _lerp(corner[1], 0.14 * HR * pr["head_h"], f)
        _fill(p, ink.smooth_path([(x - s * HR * 0.4, y - 2), (x + s * HR * 0.4, y - 2), (x, y + s * HR)],
                                 closed=True, samples=2), white)
        ink.tapered_stroke(p, [(x - s * HR * 0.4, y - 2), (x, y + s * HR)], 1.0, 0.6, samples=1, smooth=False)
