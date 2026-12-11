import os, random, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from vpet.data import BREEDS, BREED_BY_ID, FAMILIES, parse_custom_request
from vpet.behavior import PetBrain

REQUIRED = ["Golden Retriever","Labrador","German Shepherd","Husky","Corgi","Shiba Inu",
"Pomeranian","Beagle","Dachshund","Pug","Bulldog","Dalmatian","Border Collie","Rottweiler",
"Persian","Siamese","Maine Coon","Bengal","British Shorthair","Ragdoll","Scottish Fold",
"Sphynx","Orange Tabby","Black Cat","Calico","Cow (Holstein)","Highland Cow","Goat","Sheep",
"Horse","Pony","Donkey","Pig","Chicken","Duck","Parrot","Cockatiel","Budgie","Owl","Crow",
"Lovebird","Fox","Wolf","Panda","Red Panda","Bear","Raccoon","Otter","Penguin","Elephant",
"Capybara","Monkey","Hamster","Guinea Pig","Ferret","Hedgehog","Chinchilla","Squirrel",
"Mouse","Rat","Deer","Rabbit (Holland Lop)","Turkey"]

def test_library_complete():
    names = {b["name"] for b in BREEDS}
    assert len(BREEDS) >= 68, len(BREEDS)
    missing = [n for n in REQUIRED if n not in names]
    assert not missing, f"missing breeds: {missing}"
    for b in BREEDS:
        assert b["family"] in FAMILIES, b
        fam = FAMILIES[b["family"]]
        assert fam["foods"] and fam["toys"] and fam["sound"], b["id"]

def test_brain_needs_and_personality():
    rng = random.Random(42)
    lazy = PetBrain(BREED_BY_ID["pug"], "lazy", rng=random.Random(1))
    hyper = PetBrain(BREED_BY_ID["border_collie"], "energetic", rng=random.Random(1))
    assert lazy.eff("energy") < hyper.eff("energy")
    # very tired pet chooses sleep
    tired = PetBrain(BREED_BY_ID["corgi"], "playful", rng=random.Random(7),
                     stats=dict(energy=5, sleepiness=95, hunger=80))
    assert tired.decide({}) in ("sleep", "idle")
    # fed reaction restores hunger
    b = PetBrain(BREED_BY_ID["corgi"], "playful", rng=random.Random(3), stats=dict(hunger=10))
    b.react_fed(); assert b.stats["hunger"] > 30 and b.state == "eat"
    # stat decay over time
    b2 = PetBrain(BREED_BY_ID["hamster"], "playful", rng=random.Random(3))
    h0 = b2.stats["hunger"]; b2.tick_stats(60)
    assert b2.stats["hunger"] < h0

def test_custom_parser():
    r = parse_custom_request("A fluffy white Samoyed puppy")
    assert r["breed_id"] == "samoyed" and r["overrides"].get("fluffy")
    r = parse_custom_request("a tiny orange kitten")
    assert r["breed_id"] == "orange_tabby" and r["overrides"].get("scale_mul") == 0.55
    r = parse_custom_request("a black Highland cow")
    assert r["breed_id"] == "highland_cow"
    r = parse_custom_request("a blue budgie")
    assert r["breed_id"] == "budgie" and r["overrides"].get("fur") == "#6ab0d9"
    r = parse_custom_request("some animal nobody has heard of")
    assert r["breed_id"] in BREED_BY_ID  # graceful fallback, never rejects

def test_render_and_windows_offscreen():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from vpet.renderer import render_pixmap
    from vpet.pet_window import PetWindow, ItemWindow
    from vpet import storage
    # every family renders a non-blank pixmap in a couple of states
    seen = {}
    for b in BREEDS:
        seen.setdefault(b["family"], b)
    for fam_id, breed in seen.items():
        for st in ("walk", "eat", "sleep", "special"):
            pm = render_pixmap(breed, {}, state=st, t=1.3)
            # count non-transparent pixels via a cheap scan
            img = pm.toImage()
            nontriv = 0
            for y in range(0, img.height(), 6):
                for x in range(0, img.width(), 6):
                    if img.pixelColor(x, y).alpha() > 10: nontriv += 1
            assert nontriv > 20, (fam_id, st, nontriv)

    class Mgr:
        settings = {"sound": False, "global_speed": 1.0}
        def others_of(self, pet): return []
        def save_all(self): pass
        def play_sound(self, *a): pass
    rec = storage.new_pet_record("corgi", "Testy", "playful", cfg={})
    w = PetWindow(Mgr(), rec); w.show()
    app.processEvents()
    w._tick(); w.brain.react_petted(); assert w.brain.stats["affection"] > 55
    w._feed("Bone", "food")  # mgr stub has no spawn_item_for -> must not crash
    w.take_photo()
    w.close()
    item = ItemWindow("food", "Bone", "🦴", (100, 100)); item.show(); app.processEvents()
    item.consume(); app.processEvents()
