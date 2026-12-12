"""Bond/friendship progression: XP curve, unlocks, milestones, journal.

Pure logic (BondProgress) plus the Pet Journal dialog.  XP gains are
cooldown-gated per source so clicking frantically can't farm levels.
Levels 1-5; starter accessories from vpet.data stay always unlocked —
progression adds *bonus* tricks and accessories on top.
"""
from __future__ import annotations
import logging, math, time
from datetime import datetime

logger = logging.getLogger(__name__)

# cumulative XP required to reach each level
LEVEL_XP = {1: 0, 2: 100, 3: 250, 4: 450, 5: 700}
MAX_LEVEL = 5

# trick key -> (label, required level, emoji)
TRICKS = {
    "roll_over": ("Roll over", 2, "🔄"),
    "backflip": ("Backflip", 3, "🤸"),
    "zoomies": ("Zoomies", 4, "💨"),
    "gift_bring": ("Bring you a gift", 5, "🎁"),
}
# bonus accessory key -> (label, required level)
BONUS_ACCESSORIES = {
    "crown": ("Tiny Crown", 4),
    "wizard_hat": ("Wizard Hat", 5),
    "scarf": ("Cozy Scarf", 2),
    "headphones": ("Headphones", 3),
}

# source -> (xp, cooldown_seconds)
XP_SOURCES = {
    "pet": (2, 4.0),
    "feed": (6, 12.0),
    "drink": (3, 12.0),
    "play": (5, 8.0),
    "laser": (4, 8.0),
    "groom": (4, 20.0),
    "bathe": (3, 25.0),
    "trick": (3, 20.0),
    "perch": (4, 30.0),
    "social": (6, 30.0),
    "focus": (25, 0.0),
    "work": (4, 45.0),
    "todo": (5, 5.0),
}


def level_for_xp(xp):
    lvl = 1
    for lv, req in sorted(LEVEL_XP.items()):
        if xp >= req:
            lvl = lv
    return lvl


def xp_progress(xp):
    """(level, xp_into_level, xp_needed_for_next or 0 at max)."""
    lvl = level_for_xp(xp)
    if lvl >= MAX_LEVEL:
        return lvl, xp - LEVEL_XP[MAX_LEVEL], 0
    return lvl, xp - LEVEL_XP[lvl], LEVEL_XP[lvl + 1] - LEVEL_XP[lvl]


def unlocked_at(level):
    tricks = {k for k, (_l, req, _e) in TRICKS.items() if level >= req}
    accessories = {k for k, (_l, req) in BONUS_ACCESSORIES.items() if level >= req}
    return tricks, accessories


class BondProgress:
    def __init__(self, data=None):
        d = normalize_bond(data)
        self.xp = d["xp"]
        self.milestones = d["milestones"]    # [{t, icon, text}]
        self.keepsakes = d["keepsakes"]      # [{t, kind, name}]
        self.friends = list(d["friends"])    # pet ids
        self.counters = dict(d["counters"])
        self._last_gain = {}                 # source -> epoch ts (not persisted)

    @property
    def level(self):
        return level_for_xp(self.xp)

    def unlocked_tricks(self):
        return unlocked_at(self.level)[0]

    def unlocked_accessories(self):
        return unlocked_at(self.level)[1]

    def trick_unlocked(self, key):
        return key in self.unlocked_tricks()

    # ------------------------------------------------------------ XP
    def gain(self, source, now=None):
        """Award XP for a source, respecting its anti-spam cooldown.
        Returns (gained, leveled_up, new_unlock_labels)."""
        if source not in XP_SOURCES:
            logger.debug("unknown XP source %r", source)
            return 0, False, []
        amount, cooldown = XP_SOURCES[source]
        now = time.time() if now is None else now
        last = self._last_gain.get(source)
        if last is not None and now - last < cooldown:
            return 0, False, []
        self._last_gain[source] = now
        before = self.level
        self.xp += amount
        self.counters[source] = self.counters.get(source, 0) + 1
        after = self.level
        unlocks = []
        if after > before:
            bt, ba = unlocked_at(after)
            pt, pa = unlocked_at(before)
            unlocks = [TRICKS[k][0] for k in sorted(bt - pt)] + \
                      [BONUS_ACCESSORIES[k][0] for k in sorted(ba - pa)]
            self.add_milestone(f"Reached Bond Level {after}!", "⭐", now)
        return amount, after > before, unlocks

    # ------------------------------------------------------------ journal data
    def add_milestone(self, text, icon="•", now=None, dedupe_prefix=None):
        now = time.time() if now is None else now
        if dedupe_prefix and any(m["text"].startswith(dedupe_prefix) for m in self.milestones):
            return False
        self.milestones.append({"t": float(now), "icon": icon, "text": text})
        self.milestones = self.milestones[-200:]
        return True

    def record_friend(self, pet_id, pet_name, now=None):
        """True the first time this pair bonds."""
        if not pet_id or pet_id in self.friends:
            return False
        self.friends.append(pet_id)
        self.add_milestone(f"Became friends with {pet_name}!", "🐾", now,
                           dedupe_prefix=f"Became friends with {pet_name}")
        return True

    def add_keepsake(self, kind, name, now=None):
        now = time.time() if now is None else now
        self.keepsakes.append({"t": float(now), "kind": kind, "name": name})
        self.keepsakes = self.keepsakes[-50:]
        self.counters["gifts"] = self.counters.get("gifts", 0) + 1
        if self.counters["gifts"] == 1:
            self.add_milestone(f"Received a first gift: {name}", "🎁", now)

    def to_dict(self):
        return {"xp": self.xp, "milestones": list(self.milestones),
                "keepsakes": list(self.keepsakes), "friends": list(self.friends),
                "counters": dict(self.counters)}


_COUNTER_KEYS = ("pet", "feed", "drink", "play", "laser", "groom", "bathe",
                 "trick", "perch", "social", "focus", "gifts")


def normalize_bond(raw):
    """Sanitize a bond record from disk (schema v1->v2 migration path)."""
    out = {"xp": 0, "milestones": [], "keepsakes": [], "friends": [],
           "counters": {k: 0 for k in _COUNTER_KEYS}}
    if not isinstance(raw, dict):
        return out
    try:
        xp = float(raw.get("xp", 0))
    except (TypeError, ValueError):
        xp = 0.0
    out["xp"] = max(0.0, xp) if math.isfinite(xp) else 0
    ms = raw.get("milestones")
    if isinstance(ms, list):
        for m in ms[-200:]:
            if isinstance(m, dict) and isinstance(m.get("text"), str):
                try:
                    t = float(m.get("t", 0))
                except (TypeError, ValueError):
                    t = 0.0
                out["milestones"].append({"t": t if math.isfinite(t) else 0.0,
                                          "icon": str(m.get("icon", "•")), "text": m["text"]})
    ks = raw.get("keepsakes")
    if isinstance(ks, list):
        for k in ks[-50:]:
            if isinstance(k, dict) and isinstance(k.get("name"), str):
                try:
                    t = float(k.get("t", 0))
                except (TypeError, ValueError):
                    t = 0.0
                out["keepsakes"].append({"t": t if math.isfinite(t) else 0.0,
                                         "kind": str(k.get("kind", "keepsake")),
                                         "name": k["name"]})
    fr = raw.get("friends")
    if isinstance(fr, list):
        out["friends"] = [str(f) for f in fr if isinstance(f, (str, int))]
    ct = raw.get("counters")
    if isinstance(ct, dict):
        for k in _COUNTER_KEYS:
            try:
                v = float(ct.get(k, 0))
            except (TypeError, ValueError):
                v = 0.0
            out["counters"][k] = int(v) if math.isfinite(v) and v > 0 else 0
    return out


# ================================================================ journal dialog
def build_journal_dialog(snapshot, parent=None):
    """Pet Journal / Scrapbook for one pet snapshot dict:
    {name, breed_name, personality, cfg, bond(dict), stats, portrait(pixmap|None)}"""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPixmap
    from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget,
                                 QProgressBar, QVBoxLayout, QWidget)
    bond = BondProgress(snapshot.get("bond"))
    lvl, into, need = xp_progress(bond.xp)
    dlg = QDialog(parent)
    dlg.setWindowTitle(f"📖 {snapshot.get('name', 'Pet')} — Pet Journal")
    dlg.setMinimumSize(560, 560)
    root = QVBoxLayout(dlg); root.setContentsMargins(16, 16, 16, 16); root.setSpacing(12)

    head = QHBoxLayout()
    portrait = QLabel()
    pm = snapshot.get("portrait")
    if isinstance(pm, QPixmap) and not pm.isNull():
        portrait.setPixmap(pm.scaled(120, 100, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))
    else:
        portrait.setText("🐾"); portrait.setStyleSheet("font-size:48px")
    head.addWidget(portrait)
    info = QVBoxLayout()
    title = QLabel(f"<big><b>{snapshot.get('name', 'Pet')}</b></big> · {snapshot.get('breed_name', '')}")
    info.addWidget(title)
    info.addWidget(QLabel(f"Personality: {snapshot.get('personality', '?')} · "
                          f"Bond Level {lvl} / {MAX_LEVEL}"))
    bar = QProgressBar()
    bar.setRange(0, need if need else into)
    bar.setValue(int(into))
    bar.setFormat(f"{int(bond.xp)} XP" + (f" — {int(need - into)} to Lv {lvl + 1}" if need else " (max!)"))
    info.addWidget(bar)
    stats = snapshot.get("stats", {})
    if stats:
        info.addWidget(QLabel(
            f"🍗 {stats.get('hunger', 0):.0f} · 💧 {stats.get('thirst', 0):.0f} · "
            f"♥ {stats.get('happiness', 0):.0f} · ⚡ {stats.get('energy', 0):.0f} · "
            f"✨ {stats.get('cleanliness', 0):.0f}"))
    head.addLayout(info)
    root.addLayout(head)

    tricks, accessories = bond.unlocked_tricks(), bond.unlocked_accessories()
    trick_lines = [f"{TRICKS[k][2]} {TRICKS[k][0]}" if k in tricks else
                   f"🔒 {TRICKS[k][0]} (Bond Lv {TRICKS[k][1]})" for k in TRICKS]
    acc_lines = [BONUS_ACCESSORIES[k][0] if k in accessories else
                 f"🔒 {BONUS_ACCESSORIES[k][0]} (Bond Lv {BONUS_ACCESSORIES[k][1]})"
                 for k in BONUS_ACCESSORIES]
    root.addWidget(QLabel("<b>✨ Tricks</b>"))
    root.addWidget(QLabel(" · ".join(trick_lines)))
    root.addWidget(QLabel("<b>🎀 Bonus accessories</b>"))
    root.addWidget(QLabel(" · ".join(acc_lines)))
    if bond.keepsakes:
        root.addWidget(QLabel("<b>🎁 Keepsakes</b>"))
        root.addWidget(QLabel(" · ".join(k["name"] for k in bond.keepsakes[-12:])))
    c = bond.counters
    root.addWidget(QLabel(
        f"<b>📊 Lifetime</b> — pets {c.get('pet', 0)} · meals {c.get('feed', 0)} · "
        f"play {c.get('play', 0)} · grooms {c.get('groom', 0) + c.get('bathe', 0)} · "
        f"perches {c.get('perch', 0)} · focus sessions {c.get('focus', 0)} · friends {len(bond.friends)}"))

    root.addWidget(QLabel("<b>🗓 Milestones</b>"))
    lst = QListWidget()
    for m in reversed(bond.milestones):
        when = datetime.fromtimestamp(m["t"]).strftime("%Y-%m-%d %H:%M") if m["t"] else "—"
        lst.addItem(f"{m['icon']} {m['text']}  ·  {when}")
    if not bond.milestones:
        lst.addItem("(no milestones yet — go make some memories!)")
    root.addWidget(lst, 1)
    from PyQt6.QtWidgets import QPushButton
    ok = QPushButton("Close"); ok.setObjectName("primaryBtn"); ok.clicked.connect(dlg.accept)
    root.addWidget(ok)
    return dlg
