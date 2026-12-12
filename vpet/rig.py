"""Hierarchical 2D bone rig (pure math, unit-testable).

Hierarchy: root -> hips -> spine -> chest -> neck -> head
           (-> ear_l, ear_r, face, hat_anchor)
           chest/hips -> leg bones (upper -> paw, two segments)
           hips -> tail_1 -> tail_2 -> tail_3 -> tail_4 (spline chain)

A pose is a dict bone_name -> (rot_deg, dx, dy) deltas from rest.
Forward kinematics resolves world positions for drawing; PoseBlender
crossfades poses over ~180 ms so state changes never snap.
"""
from __future__ import annotations
import math


def _rot(x, y, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return (x * c - y * s, x * s + y * c)


class Bone:
    __slots__ = ("name", "parent", "pos", "rot", "length", "children")

    def __init__(self, name, parent, pos, rot=0.0, length=0.0):
        self.name = name
        self.parent = parent
        self.pos = pos          # local offset from parent (rest)
        self.rot = rot          # rest rotation degrees
        self.length = length    # segment length (legs/tail), for FK endpoints
        self.children = []


class Rig:
    def __init__(self, bones, params):
        self.bones = bones      # name -> Bone
        self.params = params

    def fk(self, pose=None):
        """Resolve world transforms.  Returns {name: (x, y, world_rot_deg)}.
        Pose deltas are added per-bone (rotation) and positions are
        rotated by the parent's world rotation."""
        pose = pose or {}
        world = {}

        def resolve(bone):
            if bone.name in world:
                return world[bone.name]
            drot, dx, dy = pose.get(bone.name, (0.0, 0.0, 0.0))
            if bone.parent is None:
                x, y = bone.pos[0] + dx, bone.pos[1] + dy
                rot = bone.rot + drot
            else:
                px, py, prot = resolve(self.bones[bone.parent])
                lx, ly = bone.pos[0] + dx, bone.pos[1] + dy
                rx, ry = _rot(lx, ly, prot)
                x, y = px + rx, py + ry
                rot = prot + bone.rot + drot
            world[bone.name] = (x, y, rot)
            return world[bone.name]

        for b in self.bones.values():
            resolve(b)
        return world

    def point(self, bone_name, pose=None):
        return self.fk(pose)[bone_name]

    def segment_end(self, bone_name, pose=None):
        x, y, rot = self.fk(pose)[bone_name]
        length = self.bones[bone_name].length
        dx, dy = _rot(0.0, length, rot)
        return (x + dx, y + dy)


def build_quad_rig(body_w=122.0, body_h=74.0, leg_len=48.0, head_r=34.0):
    """Rest rig in body-local coords: origin at body centre, +x front,
    +y down (screen coords).  Shoulders/hips sit at body bottom."""
    bones = {}

    def add(name, parent, pos, rot=0.0, length=0.0):
        b = Bone(name, parent, pos, rot, length)
        bones[name] = b
        if parent is not None:
            bones[parent].children.append(b)
        return b

    add("root", None, (0.0, 0.0))
    add("hips", "root", (-body_w * 0.18, body_h * 0.18))
    add("spine", "hips", (body_w * 0.20, -body_h * 0.10))
    add("chest", "spine", (body_w * 0.20, -body_h * 0.10))
    add("neck", "chest", (body_w * 0.10, -body_h * 0.14))
    add("head", "neck", (head_r * 0.35, -head_r * 0.25))
    add("ear_l", "head", (-head_r * 0.28, -head_r * 0.78))
    add("ear_r", "head", (head_r * 0.12, -head_r * 0.78))
    add("face", "head", (head_r * 0.42, -head_r * 0.08))
    add("hat_anchor", "head", (-head_r * 0.05, -head_r * 0.85))
    upper = leg_len * 0.55
    paw_len = leg_len * 0.45
    # front legs hang from chest (near = viewer side), back legs from hips
    add("leg_f_near", "chest", (body_w * 0.06, body_h * 0.52), 0.0, upper)
    add("paw_f_near", "leg_f_near", (0.0, upper), 0.0, paw_len)
    add("leg_f_far", "chest", (body_w * 0.02, body_h * 0.52), 0.0, upper)
    add("paw_f_far", "leg_f_far", (0.0, upper), 0.0, paw_len)
    add("leg_b_near", "hips", (-body_w * 0.05, body_h * 0.32), 0.0, upper)
    add("paw_b_near", "leg_b_near", (0.0, upper), 0.0, paw_len)
    add("leg_b_far", "hips", (-body_w * 0.09, body_h * 0.32), 0.0, upper)
    add("paw_b_far", "leg_b_far", (0.0, upper), 0.0, paw_len)
    # 4-segment tail chain trailing back/up from the hips
    add("tail_1", "hips", (-body_w * 0.30, -body_h * 0.18), 128.0, 16.0)
    add("tail_2", "tail_1", (0.0, 16.0), 18.0, 14.0)
    add("tail_3", "tail_2", (0.0, 14.0), 16.0, 12.0)
    add("tail_4", "tail_3", (0.0, 12.0), 14.0, 10.0)
    params = dict(body_w=body_w, body_h=body_h, leg_len=leg_len, head_r=head_r)
    return Rig(bones, params)


def _leg_swing(phase, amp=16.0):
    return math.sin(phase) * amp


def pose_for_state(state, t=0.0, phase=0.0, wag=0.0):
    """Target pose (bone deltas) for an animation state.

    Leg bones rotate about the shoulder/hip (front legs bend one way at
    the paw, hind legs the other — a simple two-segment gait)."""
    pose = {}
    moving = state in ("walk", "run", "chase_toy", "chase_pet", "follow_cursor",
                       "perch_walk", "laser_chase", "zoomies", "gift_bring")
    if moving:
        amp = 34.0 if state in ("run", "zoomies", "laser_chase") else 22.0
        pose["leg_f_near"] = (_leg_swing(phase, amp), 0, 0)
        pose["leg_b_near"] = (_leg_swing(phase + math.pi, amp), 0, 0)
        pose["leg_f_far"] = (_leg_swing(phase + math.pi, amp * 0.9), 0, 0)
        pose["leg_b_far"] = (_leg_swing(phase, amp * 0.9), 0, 0)
        # paw bend: lifts through the swing-forward half of the cycle
        pose["paw_f_near"] = (-max(0.0, math.sin(phase + math.pi)) * 26, 0, 0)
        pose["paw_b_near"] = (max(0.0, math.sin(phase)) * 26, 0, 0)
        pose["paw_f_far"] = (-max(0.0, math.sin(phase)) * 24, 0, 0)
        pose["paw_b_far"] = (max(0.0, math.sin(phase + math.pi)) * 24, 0, 0)
        pose["hips"] = (0, -abs(math.sin(phase)) * 2.0, 0)
        pose["head"] = (math.sin(phase * 2) * 2.0, 0, abs(math.sin(phase)) * 1.5)
    elif state == "sit":
        pose["leg_b_near"] = (62, 0, 0); pose["leg_b_far"] = (62, 0, 0)
        pose["paw_b_near"] = (-58, 0, 0); pose["paw_b_far"] = (-58, 0, 0)
        pose["hips"] = (0, 0, 5)
    elif state == "sleep":
        pose["leg_f_near"] = (78, 0, 0); pose["leg_f_far"] = (78, 0, 0)
        pose["paw_f_near"] = (-70, 0, 0); pose["paw_f_far"] = (-70, 0, 0)
        pose["leg_b_near"] = (70, 0, 0); pose["leg_b_far"] = (70, 0, 0)
        pose["paw_b_near"] = (-62, 0, 0); pose["paw_b_far"] = (-62, 0, 0)
        pose["head"] = (6, 0, 7)
        pose["neck"] = (4, 0, 3)
    elif state == "jump":
        pose["leg_f_near"] = (-24, 0, 0); pose["leg_f_far"] = (-20, 0, 0)
        pose["leg_b_near"] = (30, 0, 0); pose["leg_b_far"] = (26, 0, 0)
    elif state == "picked":
        pose["leg_f_near"] = (-12, 0, 0); pose["leg_f_far"] = (-12, 0, 0)
        pose["leg_b_near"] = (14, 0, 0); pose["leg_b_far"] = (14, 0, 0)
    elif state in ("eat", "drink"):
        pose["neck"] = (14, 0, 4); pose["head"] = (12, 0, 5)
    elif state == "groom":
        pose["head"] = (math.sin(t * 5) * 7, 0, 2)
        pose["leg_f_near"] = (-38 + math.sin(t * 6) * 8, 0, 0)
    elif state == "scratch":
        pose["head"] = (10, 0, 2)
        pose["leg_b_near"] = (-52 + math.sin(t * 13) * 10, 0, 0)
    elif state == "yawn_stretch":
        pose["hips"] = (0, -3, 0); pose["head"] = (-6, 0, -2)
        pose["leg_f_near"] = (-30, 0, 4); pose["leg_f_far"] = (-30, 0, 4)
    elif state == "focus_buddy":
        pose["leg_b_near"] = (62, 0, 0); pose["leg_b_far"] = (62, 0, 0)
        pose["paw_b_near"] = (-58, 0, 0); pose["paw_b_far"] = (-58, 0, 0)
        pose["head"] = (4, 0, 2)
    elif state == "cowork_tap":
        # bongo paws: alternating front taps in typing rhythm
        pose["leg_f_near"] = (-34 + math.sin(t * 9.0) * 13, 0, 0)
        pose["leg_f_far"] = (-34 + math.sin(t * 9.0 + math.pi) * 13, 0, 0)
        pose["paw_f_near"] = (-18 - abs(math.sin(t * 9.0)) * 10, 0, 0)
        pose["paw_f_far"] = (-18 - abs(math.sin(t * 9.0 + math.pi)) * 10, 0, 0)
        pose["head"] = (math.sin(t * 9.0) * 2.5, 0, 1)
    elif state == "stalk":
        # predatory crouch: head low, front paws bent, hind coiled
        pose["neck"] = (13, 0, 5); pose["head"] = (10, 0, 4)
        pose["leg_f_near"] = (-16, 0, 0); pose["leg_f_far"] = (-16, 0, 0)
        pose["paw_f_near"] = (22, 0, 0); pose["paw_f_far"] = (22, 0, 0)
        pose["leg_b_near"] = (14, 0, 0); pose["leg_b_far"] = (14, 0, 0)
        pose["hips"] = (0, 3, 0)
    elif state == "mini_roar":
        pose["neck"] = (-9, 0, -3); pose["head"] = (-8, 0, -3)
        pose["leg_f_near"] = (-8, 0, 0); pose["leg_f_far"] = (-8, 0, 0)
    elif state == "hover":
        pose["leg_f_near"] = (18, 0, 0); pose["leg_f_far"] = (18, 0, 0)
        pose["leg_b_near"] = (-20, 0, 0); pose["leg_b_far"] = (-20, 0, 0)
        pose["head"] = (-4, 0, -2)
    elif state == "wall_climb":
        pose["leg_f_near"] = (-48, 0, 0); pose["leg_f_far"] = (-30, 0, 0)
        pose["leg_b_near"] = (44, 0, 0); pose["leg_b_far"] = (28, 0, 0)
        pose["head"] = (-8, 0, -2)
        pose["hips"] = (0, 0, -4)
    # tail chain: lagged follow-through per segment (springy wave)
    pose["tail_1"] = (wag * 1.0, 0, 0)
    pose["tail_2"] = (wag * 0.72, 0, 0)
    pose["tail_3"] = (wag * 0.5, 0, 0)
    pose["tail_4"] = (wag * 0.34, 0, 0)
    pose["ear_r"] = (math.sin(t * 6.0 - 1.0) * 4 if moving else math.sin(t * 2.2) * 1.5, 0, 0)
    return pose


def blend_poses(a, b, u):
    """Interpolate two poses (u=0 -> a, u=1 -> b) with shortest-angle wrap."""
    u = max(0.0, min(1.0, u))
    out = {}
    for k in set(a) | set(b):
        ra, xa, ya = a.get(k, (0.0, 0.0, 0.0))
        rb, xb, yb = b.get(k, (0.0, 0.0, 0.0))
        dr = ((rb - ra + 180) % 360) - 180
        out[k] = (ra + dr * u, xa + (xb - xa) * u, ya + (yb - ya) * u)
    return out


class PoseBlender:
    """Exponential pose crossfader (~180 ms to converge)."""

    def __init__(self, tau=0.06, initial=None):
        self.tau = max(0.005, tau)
        self.current = dict(initial or {})

    def step(self, dt, target):
        if dt <= 0:
            return self.current
        u = 1.0 - math.exp(-dt / self.tau)
        self.current = blend_poses(self.current, target, u)
        return self.current

    def snap(self, pose):
        self.current = dict(pose)
        return self.current
