"""Needs + personality brain (pure Python, unit-testable without Qt).

Stats are 0..100 where hunger/thirst/energy/happiness/affection/
cleanliness are 'amount of good' and sleepiness is 'amount of need'.
The brain decays stats over time, then picks the next animation state
by utility scoring: urgent needs first, then personality- and
breed-trait-weighted idle/play/social behaviours.
"""
from __future__ import annotations
import math, random
from .data import PERSONALITIES, breed_traits, family_of

STATES = ["idle", "walk", "run", "sit", "sleep", "wake", "stretch", "jump",
          "groom", "scratch", "eat", "drink", "sniff", "play", "chase_toy",
          "chase_pet", "follow_cursor", "look_cursor", "petted", "annoyed",
          "special", "picked", "brushed", "bathed",
          "perch_walk", "perch_sleep", "laser_chase", "laser_crouch",
          "focus_buddy", "trick_roll", "trick_backflip", "zoomies", "gift_bring",
          "yawn_stretch", "sneeze", "chase_tail", "ruffle", "wall_climb", "cowork_tap",
          "stalk", "mini_roar", "jaw_chomp", "bask", "hover", "breath_puff", "swim",
          "confused"]

_DUR = {"idle": (3, 7), "walk": (2.5, 6), "run": (2, 4), "sit": (3, 6),
        "sleep": (14, 26), "stretch": (1.6, 2.2), "jump": (0.7, 1.1),
        "groom": (2.5, 5), "scratch": (1.8, 3), "eat": (3.5, 6), "drink": (2.5, 4),
        "sniff": (1.5, 3), "play": (2.5, 5), "special": (2.5, 5),
        "petted": (1.2, 2.2), "annoyed": (1.2, 2), "look_cursor": (2, 4),
        "follow_cursor": (3, 6), "chase_toy": (3, 6), "chase_pet": (3, 6),
        "brushed": (2.5, 4), "bathed": (3, 5), "picked": (0.5, 1.5), "wake": (1.2, 2),
        "perch_walk": (4, 9), "perch_sleep": (10, 20),
        "laser_chase": (2, 4), "laser_crouch": (1.0, 1.8),
        "focus_buddy": (30, 60), "trick_roll": (1.6, 2.2), "trick_backflip": (1.2, 1.8),
        "zoomies": (2.5, 4), "gift_bring": (4, 7),
        "yawn_stretch": (2.2, 3.2), "sneeze": (0.9, 1.2),
        "chase_tail": (2.0, 3.0), "ruffle": (1.4, 2.0), "wall_climb": (3, 5), "cowork_tap": (2, 4),
        "stalk": (3, 5), "mini_roar": (1.6, 2.4), "jaw_chomp": (1.4, 2.2), "bask": (8, 14),
        "hover": (2.5, 4), "breath_puff": (1.6, 2.4), "swim": (3, 6),
        "confused": (1.3, 1.6)}

class PetBrain:
    def __init__(self, breed, personality="playful", rng=None, stats=None):
        self.breed = breed
        self.family = family_of(breed)
        self.personality = personality if personality in PERSONALITIES else "playful"
        self.pers = PERSONALITIES[self.personality]
        self.traits = breed_traits(breed)
        self.rng = rng or random.Random()
        self.stats = dict(hunger=78, thirst=82, happiness=76, energy=82,
                          affection=55, cleanliness=80, sleepiness=18)
        if stats:
            for k, v in stats.items():
                if k in self.stats:
                    try:
                        f = float(v)
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(f):  # NaN/inf in a hand-edited save keep the sane default
                        self.stats[k] = max(0.0, min(100.0, f))
        self.state = "idle"
        self.state_left = 3.0
        self.hunger_rate = 0.055 * self.family.get("metabolism", 1.0)  # per second

    # -- effective trait = breed trait * personality multiplier ------------
    def eff(self, key):
        return self.traits.get(key, .7) * self.pers.get(key, 1.0)

    # -- time ----------------------------------------------------------------
    def wants_laser(self):
        """Playful/curious pets chase the laser; lazy/shy ones ignore it."""
        return self.eff("play") >= 0.55 or self.eff("curious") >= 0.8

    def tick_stats(self, dt):
        if not math.isfinite(dt) or dt <= 0:
            return
        s, m = self.stats, self.family.get("metabolism", 1.0)
        if self.state in ("sleep", "perch_sleep", "bask"):
            s["energy"] = min(100, s["energy"] + dt * 3.2 / max(self.pers.get("lazy", 1), .4))
            s["sleepiness"] = max(0, s["sleepiness"] - dt * 3.2)
            s["hunger"] = max(0, s["hunger"] - dt * self.hunger_rate * 0.4)
            s["thirst"] = max(0, s["thirst"] - dt * 0.03)
        else:
            s["hunger"] = max(0, s["hunger"] - dt * self.hunger_rate)
            s["thirst"] = max(0, s["thirst"] - dt * 0.04 * m)
            drain = dt * 0.05 * m * (1.35 if self.state in ("run", "chase_toy", "play", "jump", "zoomies", "laser_chase") else 1.0)
            s["energy"] = max(0, s["energy"] - drain)
            s["sleepiness"] = min(100, s["sleepiness"] + dt * 0.055 * m)
            s["cleanliness"] = max(0, s["cleanliness"] - dt * 0.012)
        # happiness gravitates toward how well the need-stats are doing
        target = 0.28*s["hunger"] + 0.22*s["energy"] + 0.2*s["happiness"] + 0.15*s["cleanliness"] + 0.15*s["affection"]
        s["happiness"] = max(0, min(100, s["happiness"] + (target - s["happiness"]) * min(1, dt*0.05)))
        s["affection"] = max(0, min(100, s["affection"] - dt*0.008))

    def apply_offline(self, seconds):
        """Cap offline decay so pets don't starve while the app is closed.

        Elapsed time is clamped to [0, 7200] *before* scaling, so a clock
        that jumped backwards can never run stats in reverse."""
        if not math.isfinite(seconds):
            return
        self.tick_stats(max(0.0, min(seconds, 7200.0)) * 0.25)

    # -- reactions (called by PetWindow interactions) -----------------------
    def react_petted(self):
        like = self.eff("friend") * (1.2 if self.pers.get("friend",1) > 1 else 1.0)
        if self.state == "sleep":
            self.set_state("annoyed"); self.stats["happiness"] = max(0, self.stats["happiness"]-6)
            return "annoyed"
        self.stats["affection"] = min(100, self.stats["affection"] + 7*like)
        self.stats["happiness"] = min(100, self.stats["happiness"] + 8*like)
        self.set_state("petted", short=True)
        return "happy"

    def react_fed(self, food=""):
        self.stats["hunger"] = min(100, self.stats["hunger"] + 32)
        self.stats["happiness"] = min(100, self.stats["happiness"] + 8)
        self.set_state("eat")
        return "ate"

    def react_drank(self):
        self.stats["thirst"] = min(100, self.stats["thirst"] + 40)
        self.set_state("drink")

    def react_brushed(self):
        self.stats["cleanliness"] = min(100, self.stats["cleanliness"] + 35)
        self.stats["happiness"] = min(100, self.stats["happiness"] + 6)
        self.set_state("brushed")

    def react_bathed(self):
        self.stats["cleanliness"] = 100
        if self.family["label"] == "Cat":
            self.stats["happiness"] = max(0, self.stats["happiness"] - 5)
            self.set_state("annoyed"); return "annoyed"
        self.stats["happiness"] = min(100, self.stats["happiness"] + 6)
        self.set_state("bathed"); return "bathed"

    def react_called(self):
        self.stats["affection"] = min(100, self.stats["affection"] + 5)
        self.set_state("jump" if self.eff("play") > .7 else "look_cursor", short=True)

    def set_state(self, state, short=False):
        if state not in STATES: state = "idle"
        self.state = state
        lo, hi = _DUR.get(state, (2, 4))
        d = self.rng.uniform(lo, hi)
        self.state_left = d * (0.55 if short else 1.0)

    # -- autonomous decision --------------------------------------------------
    def decide(self, ctx=None):
        """ctx keys: has_item, has_toy, near_cursor(bool/dist), other_pets(n near),
        disturbed(bool).  Returns chosen state string."""
        ctx = ctx or {}
        s = self.stats
        r = self.rng
        if ctx.get("disturbed") and self.state == "sleep" and r.random() < .75:
            self.set_state("annoyed", short=True); return self.state
        if self.state == "sleep":
            if s["energy"] > 96 or s["hunger"] < 8 or s["sleepiness"] < 5:
                self.set_state("wake"); return self.state
            self.set_state("sleep"); return self.state
        if self.state == "perch_sleep":
            if s["energy"] > 96 or s["hunger"] < 8 or s["sleepiness"] < 5:
                self.set_state("wake"); return self.state
            self.set_state("perch_sleep"); return self.state
        if ctx.get("has_item"):
            self.set_state("eat" if ctx.get("item_kind") != "water" else "drink"); return self.state
        if ctx.get("has_toy"):
            self.set_state("chase_toy"); return self.state
        if ctx.get("laser_active") and self.wants_laser():
            dist = ctx.get("laser_dist", 9999)
            self.set_state("laser_crouch" if dist is not None and dist < 120 else "laser_chase",
                           short=(dist is not None and dist < 120))
            return self.state
        if ctx.get("focus_active"):
            self.set_state("focus_buddy")
            return self.state
        if ctx.get("cowork_rate", 0) >= 3:
            self.set_state("cowork_tap")
            return self.state
        # urgent needs
        if s["energy"] < 16 or s["sleepiness"] > 88:
            self.set_state("sleep" if s["energy"] < 10 else "idle"); return self.state
        if s["hunger"] < 18:
            self.set_state("sniff"); return self.state
        if s["thirst"] < 18:
            self.set_state("sniff"); return self.state
        # weighted pool
        w = {
            "idle": 3.0 * (1.15 if self.pers.get("lazy",1) > 1.2 else 1.0),
            "walk": 3.2 * (0.6 + self.eff("energy")),
            "run": 1.1 * self.eff("energy") * (1.4 if s["happiness"] > 70 else 0.7),
            "sit": 1.4,
            "stretch": 0.9,
            "jump": 0.8 * self.eff("play"),
            "groom": 1.0 + (1.2 if s["cleanliness"] < 45 else 0.0),
            "scratch": 0.55,
            "yawn_stretch": 1.3 if s["sleepiness"] > 35 else 0.3,
            "sneeze": 0.3,
            "special": 1.5 * (0.6 + self.eff("play")),
            "play": 1.6 * self.eff("play") * (1.3 if s["happiness"] > 65 else 0.8),
        }
        if ctx.get("has_other"):
            w["chase_pet"] = 1.8 * self.eff("social")
            w["walk"] += 0.8
            if self.stats["energy"] < 30: w["sit"] += 1.2
        dist = ctx.get("cursor_dist")
        if dist is not None and dist < 320:
            if self.pers.get("friend",1) > 1.25 or self.personality in ("clingy","affectionate"):
                w["follow_cursor"] = 2.2
            elif self.eff("curious") > .8:
                w["look_cursor"] = 1.8
            else:
                w["look_cursor"] = 0.8
        if s["sleepiness"] > 65:
            w["sleep"] = 2.2 * self.pers.get("lazy",1); w["walk"] *= .5; w["run"] *= .3
        if s["hunger"] < 38:
            w["sniff"] = 1.6; w["walk"] += 1.0
        if s["cleanliness"] < 35:
            w["groom"] = 2.4
        if ctx.get("has_ledge"):
            # climbers (curious/playful breeds & personalities) hop up to
            # window ledges; sleepy ones may nap up there
            w["perch_walk"] = 1.35 * (0.45 + self.eff("curious") + self.eff("play")) / 2
            w["wall_climb"] = 0.7 * self.eff("curious")
        # species-rig exclusive beats
        _body = self.family.get("body")
        if _body == "bigcat":
            w["stalk"] = 1.5 if (ctx.get("has_other") or (ctx.get("cursor_dist") or 9999) < 340) else 0.5
            if s["happiness"] > 68:
                w["mini_roar"] = 0.55
        elif _body == "reptile":
            w["jaw_chomp"] = 0.85
            if s["sleepiness"] > 45 or s["energy"] < 35:
                w["bask"] = 1.4
        elif _body in ("mythical", "trex"):
            if self.family.get("winged"):
                w["hover"] = 0.9
            w["breath_puff"] = 0.55
        elif _body == "aquatic":
            w["swim"] = 2.4
            w["walk"] *= 0.35
            if s["sleepiness"] > 55 or s["energy"] < 30:
                w["perch_sleep"] = 1.6 * self.pers.get("lazy", 1) * (0.5 + self.eff("curious"))
        tricks = [t for t in ctx.get("tricks", []) if t in STATES]
        if tricks and s["happiness"] > 82 and r.random() < 0.14:
            self.set_state(r.choice(tricks))
            return self.state
        choices = list(w.keys()); weights = [max(w[c], .01) for c in choices]
        nxt = r.choices(choices, weights=weights)[0]
        if nxt == "special":
            # species flair takes over some "special" beats
            if self.family["label"] == "Dog" and r.random() < .5:
                nxt = "chase_tail"
            elif self.family.get("fly") and r.random() < .5:
                nxt = "ruffle"
        self.set_state(nxt)
        return self.state

    def advance(self, dt, ctx=None):
        """Tick timers; returns True when a fresh decision was made."""
        self.tick_stats(dt)
        self.state_left -= dt
        if self.state_left > 0:
            return False
        if self.state in ("eat", "drink"):
            self.state = "idle"; self.state_left = 1.5; return False
        self.decide(ctx)
        return True
