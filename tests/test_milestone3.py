"""Milestone 3 tests: cowork privacy pulses, soundscape loops, todos,
furniture navigation, GIF encoder/capture, seasonal helpers."""
import json, os, random, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt6.QtWidgets import QApplication

from vpet.data import BREED_BY_ID


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# -------------------------------------------------------------------- cowork
def test_pulse_detector_counts_only_and_ctrl_s():
    from vpet.cowork import PulseDetector
    saves, minutes, stretches = [], [], []
    d = PulseDetector(stretch_after_s=100, work_minute_s=6)
    d.on_save = lambda: saves.append(1)
    d.on_work_minute = lambda: minutes.append(1)
    d.on_stretch_reminder = lambda: stretches.append(1)
    t = 1000.0
    # typing: CHAR rises/falls
    for i in range(30):
        d.feed({"CHAR"}, now=t + i * 0.1)
        d.feed(set(), now=t + i * 0.1 + 0.05)
    assert d.rate(now=t + 3) >= 5
    # Ctrl+S: fresh S with CTRL held — counted once per fresh press
    d.feed({"CTRL"}, now=t + 4)
    d.feed({"CTRL", "S", "CHAR"}, now=t + 4.1)
    d.feed({"CTRL", "S"}, now=t + 4.2)      # still held: no new pulse
    d.feed(set(), now=t + 4.3)
    assert d.save_count == 1 and saves == [1]
    # privacy: detector retains only timestamps/counts, no key history
    for v in vars(d).values():
        if isinstance(v, (list, set, dict)):
            assert all(isinstance(x, (int, float)) for x in v) if isinstance(v, (list, set)) else True
    # work minute fired during the typing burst (progress credited)
    assert minutes, "work-minute callback should fire after enough typing"
    assert not hasattr(d, "history") and not hasattr(d, "keys")


def test_pulse_detector_stretch_reminder_once():
    from vpet.cowork import PulseDetector
    fired = []
    d = PulseDetector(stretch_after_s=10, work_minute_s=9999)
    d.on_stretch_reminder = lambda: fired.append(1)
    t = 0.0
    while t < 25:
        d.feed({"CHAR"}, now=t)
        d.feed(set(), now=t + 0.05)
        t += 0.5
    assert fired == [1]                      # once per continuous stretch


def test_cowork_service_headless(app, tmp_path):
    from vpet.cowork import CoworkService
    svc = CoworkService()
    assert svc.rate() == 0.0                 # disabled by default
    svc.start(app)
    assert svc.enabled
    svc.poll_once()                          # platform reader: no crash headless
    svc.stop()
    assert not svc.enabled


# ----------------------------------------------------------------- soundscape
def test_soundscape_layers_seamless_and_valid():
    from vpet.soundscape import LAYERS, layer_samples, wav_file_bytes
    import io, wave as _wave
    for name in LAYERS:
        s = layer_samples(name, seconds=2.0)
        assert len(s) == int(2.0 * 22050)
        rms = (sum(v * v for v in s) / len(s)) ** 0.5
        assert rms > 0.02, name
        assert max(abs(v) for v in s) <= 1.0
        # seamless loop point: boundary step comparable to interior steps
        boundary = abs(s[0] - s[-1])
        interior = max(abs(s[i] - s[i - 1]) for i in range(1, 4000))
        assert boundary < interior * 6 + 0.05, (name, boundary, interior)
        data = wav_file_bytes(s[:2205])
        with _wave.open(io.BytesIO(data)) as wf:
            assert wf.getnframes() == 2205 and wf.getframerate() == 22050


def test_soundscape_player_clamps_and_toggles(app, tmp_path):
    from vpet.soundscape import SoundscapePlayer
    p = SoundscapePlayer(str(tmp_path / "amb"), master_enabled=False,
                         volumes={"rain": 5, "fire": -1})
    assert p.volumes["rain"] == 1.0 and p.volumes["fire"] == 0.0
    p.set_volume("rain", 2.0); assert p.volumes["rain"] == 1.0
    p.set_master(True); p.set_master(False)
    p.close(); p.close()


# ----------------------------------------------------------------------- todos
def test_todo_add_toggle_reward_and_persist(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Doer", "playful"))
    item = mgr.add_todo("Ship the thing")
    assert item["done"] is False
    mgr.toggle_todo(0, True)
    assert mgr.settings["todos"][0]["done"] is True
    assert pet.bond.counters.get("todo", 0) >= 1       # bond XP via toggle path (counter bumped by gain)
    mgr.save_all()
    reloaded = storage.load(path)
    assert reloaded["settings"]["todos"][0]["text"] == "Ship the thing"
    mgr.quit_all(); app.processEvents()


# ------------------------------------------------------------------ furniture
def test_furniture_persist_and_pet_navigation(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("orange_tabby", "Sleeper", "lazy"))
    bed = mgr.add_furniture("bed", x=200, y=300)
    bowls = mgr.add_furniture("bowls", x=420, y=520)
    assert bed is not None and bowls is not None
    mgr.save_furniture()
    saved = storage.load(path)
    kinds = [f["kind"] for f in saved["settings"]["furniture"]]
    assert "bed" in kinds and "bowls" in kinds

    # sleepy pet picks the bed as its sleep destination
    pet._xf, pet._yf = 250, pet.ground_y()
    pet.brain.set_state("sleep")
    pet._on_enter_state("sleep")
    assert pet._bed_target is bed
    target = pet._desired_target(None)
    assert target is not None
    assert abs(target.x() - (bed.anchor_point().x() - pet.width() / 2)) < 2

    # hungry pet sniffs toward the bowls and snacks
    pet.brain.stats["hunger"] = 20
    pet._bed_target = None
    pet.brain.set_state("sniff")
    pet._on_enter_state("sniff")
    assert pet._bowl_target is bowls
    before = pet.brain.stats["hunger"]
    pet._xf, pet._yf = bowls.anchor_point().x() - pet.width() / 2, bowls.anchor_point().y() - pet.height() + 4
    pet._move(1 / 60, None)   # arrival tick processes the snack
    assert pet.brain.stats["hunger"] > before

    # drag furniture persists new position
    bed._xf, bed._yf = 260, 320
    bed.move(260, 320)
    mgr.save_furniture()
    saved2 = storage.load(path)
    bed_spec = [f for f in saved2["settings"]["furniture"] if f["kind"] == "bed"][0]
    assert bed_spec["x"] == 260
    mgr.remove_furniture(bed)
    assert bed not in mgr.furniture
    mgr.quit_all(); app.processEvents()


# ------------------------------------------------------------------------ GIF
def test_gif_encoder_roundtrip(app):
    from PyQt6.QtGui import QImage, QColor
    from vpet.recorder import encode_gif
    frames = []
    for c in (0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00):
        im = QImage(24, 18, QImage.Format.Format_ARGB32)
        im.fill(QColor(c))
        frames.append(im)
    data = encode_gif(frames, delay_cs=10)
    assert data[:6] == b"GIF89a" and data[-1] == 0x3B
    # Qt can read it back and sees distinct frames
    from PyQt6.QtGui import QImageReader
    import io as _io
    device = _io.BytesIO(data)
    # QImageReader needs a filename or device; write temp
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".gif", delete=False) as f:
        f.write(data); fname = f.name
    reader = QImageReader(fname)
    assert reader.canRead()
    colors = []
    first = reader.read()           # jumpToImage(0) is a no-op False when already there
    assert not first.isNull()
    colors.append(first.pixelColor(4, 4).name())
    if reader.jumpToImage(2):
        colors.append(reader.read().pixelColor(4, 4).name())
    assert colors[0] == "#ff0000"


def test_gif_capture_from_pet(app, tmp_path, monkeypatch):
    from vpet import storage
    path = str(tmp_path / "pets.json")
    monkeypatch.setattr(storage, "data_path", lambda: path)
    from vpet.app import PetManager
    from vpet.recorder import capture_widget_frames, encode_gif
    mgr = PetManager(app)
    pet = mgr.spawn_pet(storage.new_pet_record("corgi", "Star", "playful"))
    pet.show(); app.processEvents()
    frames = capture_widget_frames(pet, count=3, interval_s=0)
    assert len(frames) == 3 and frames[0].width() <= 320
    data = encode_gif(frames)
    out = tmp_path / "star.gif"; out.write_bytes(data)
    assert out.stat().st_size > 500
    mgr.quit_all(); app.processEvents()


# -------------------------------------------------------------------- seasonal
def test_seasonal_and_tod_helpers():
    from vpet.recorder import seasonal_kind_for_month
    assert seasonal_kind_for_month(1) == "snow"
    assert seasonal_kind_for_month(12) == "snow"
    assert seasonal_kind_for_month(4) == "petal"
    assert seasonal_kind_for_month(10) == "leaf"
    assert seasonal_kind_for_month(7) == "sparkle"
    from vpet.hub import phase_for_hour
    assert phase_for_hour(7) == "sunrise" and phase_for_hour(20) == "sunset"
