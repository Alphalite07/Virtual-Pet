"""Data-driven pet library.

Add a species/breed by adding one row to BREEDS (and, if it needs a brand
new body plan, one entry to FAMILIES).  The renderer, behaviour brain,
food/toy menus and creator UI all read from this module, so new animals
can be added without touching the engine.
"""
from __future__ import annotations

# ---------------------------------------------------------------- families
# body: quadruped | round | bird | penguin | long  (small-mammal plans)
FAMILIES = {
    "dog":        dict(label="Dog", category="Dogs", body="quadruped", ear="floppy",
                       tail="wag", snout="dog", leg=0.34, head=1.0, gait=1.0,
                       sound="Woof!", foods=["Kibble bowl", "Bone", "Treat biscuit", "Chicken"],
                       toys=["Tennis ball", "Rope toy", "Stick"], special="Tail wagging & panting",
                       metabolism=1.0, fly=False),
    "cat":        dict(label="Cat", category="Cats", body="quadruped", ear="pointy",
                       tail="long", snout="cat", leg=0.32, head=1.05, gait=1.05,
                       sound="Meow~", foods=["Cat food", "Fish treat", "Salmon flakes", "Tuna"],
                       toys=["Yarn ball", "Toy mouse", "Feather wand"], special="Kneading & grooming",
                       metabolism=0.85, fly=False),
    "cow":        dict(label="Cow", category="Farm Animals", body="quadruped", ear="horn",
                       tail="swish", snout="cow", leg=0.4, head=1.05, gait=0.55,
                       sound="Moo!", foods=["Hay pile", "Fresh grass", "Apple slices"],
                       toys=["Treat ball", "Bell"], special="Chewing cud & mooing",
                       metabolism=0.75, fly=False),
    "goat":       dict(label="Goat", category="Farm Animals", body="quadruped", ear="horn",
                       tail="short", snout="goat", leg=0.38, head=0.95, gait=1.0,
                       sound="Baa!", foods=["Hay pile", "Leaves", "Apple slices"],
                       toys=["Tin can", "Treat ball"], special="Playful headbutts & hopping",
                       metabolism=0.9, fly=False),
    "sheep":      dict(label="Sheep", category="Farm Animals", body="quadruped", ear="floppy",
                       tail="short", snout="sheep", leg=0.34, head=0.9, gait=0.8,
                       sound="Baa!", foods=["Hay pile", "Fresh grass", "Carrot"],
                       toys=["Treat ball"], special="Grazing & woolly bouncing",
                       metabolism=0.75, fly=False),
    "horse":      dict(label="Horse", category="Farm Animals", body="quadruped", ear="pointy",
                       tail="long", snout="horse", leg=0.5, head=0.95, gait=1.15,
                       sound="Neigh!", foods=["Hay pile", "Apple slices", "Carrot", "Oats"],
                       toys=["Treat ball"], special="Prancing & tail swishing",
                       metabolism=0.95, fly=False),
    "pig":        dict(label="Pig", category="Farm Animals", body="quadruped", ear="pointy",
                       tail="curly", snout="pig", leg=0.26, head=1.0, gait=0.7,
                       sound="Oink!", foods=["Veggie mix", "Apple slices", "Corn"],
                       toys=["Mud ball", "Ring toy"], special="Snout-rooting & wiggling",
                       metabolism=0.85, fly=False),
    "chicken":    dict(label="Chicken", category="Farm Animals", body="bird", ear="none",
                       tail="feather", snout="beak", leg=0.22, head=0.85, gait=0.9,
                       sound="Cluck!", foods=["Seeds", "Corn kernels", "Greens"],
                       toys=["Shiny bell"], special="Pecking & wing flaps",
                       metabolism=0.8, fly=False),
    "duck":       dict(label="Duck", category="Farm Animals", body="bird", ear="none",
                       tail="feather", snout="bill", leg=0.2, head=0.9, gait=0.8,
                       sound="Quack!", foods=["Seeds", "Peas", "Greens"],
                       toys=["Floating ring"], special="Waddling & wing flaps",
                       metabolism=0.8, fly=False),
    "rabbit":     dict(label="Rabbit", category="Farm Animals", body="quadruped", ear="long",
                       tail="puff", snout="round", leg=0.3, head=1.05, gait=1.1,
                       sound="* happy nose twitches *", foods=["Carrot", "Hay pile", "Lettuce"],
                       toys=["Carrot toy", "Willow ball"], special="Binkying & nose twitches",
                       metabolism=0.95, fly=False),
    "fox":        dict(label="Fox", category="Wild Animals", body="quadruped", ear="pointy",
                       tail="bushy", snout="dog", leg=0.36, head=0.95, gait=1.15,
                       sound="Yip!", foods=["Berries", "Fish treat", "Veggie mix"],
                       toys=["Feather wand", "Ball"], special="Pouncing & tail flicks",
                       metabolism=0.9, fly=False),
    "wolf":       dict(label="Wolf", category="Wild Animals", body="quadruped", ear="pointy",
                       tail="bushy", snout="dog", leg=0.42, head=1.0, gait=1.2,
                       sound="Awoo!", foods=["Meat chunks", "Bone"],
                       toys=["Stick", "Ball"], special="Howling at the screen",
                       metabolism=1.0, fly=False),
    "deer":       dict(label="Deer", category="Wild Animals", body="quadruped", ear="antler",
                       tail="short", snout="horse", leg=0.48, head=0.9, gait=1.25,
                       sound="* soft bleat *", foods=["Leaves", "Apple slices", "Fresh grass"],
                       toys=["Treat ball"], special="Bounding & ear flicks",
                       metabolism=0.85, fly=False),
    "panda":      dict(label="Panda", category="Wild Animals", body="round", ear="round",
                       tail="puff", snout="round", leg=0.26, head=1.3, gait=0.5,
                       sound="* grumbly munch *", foods=["Bamboo", "Bamboo shoots"],
                       toys=["Bamboo toy"], special="Rolling & bamboo munching",
                       metabolism=0.6, fly=False),
    "redpanda":   dict(label="Red Panda", category="Wild Animals", body="quadruped", ear="round",
                       tail="bushy", snout="cat", leg=0.3, head=1.1, gait=0.9,
                       sound="* squeaky chuff *", foods=["Bamboo", "Berries", "Apple slices"],
                       toys=["Willow ball"], special="Climbing stretches & tail waves",
                       metabolism=0.85, fly=False),
    "bear":       dict(label="Bear", category="Wild Animals", body="quadruped", ear="round",
                       tail="puff", snout="dog", leg=0.34, head=1.1, gait=0.8,
                       sound="Grrr!", foods=["Berries", "Honey pot", "Salmon flakes"],
                       toys=["Log toy"], special="Standing tall & lumbering",
                       metabolism=0.8, fly=False),
    "raccoon":    dict(label="Raccoon", category="Wild Animals", body="quadruped", ear="pointy",
                       tail="ringed", snout="cat", leg=0.3, head=1.0, gait=0.95,
                       sound="* chitter *", foods=["Veggie mix", "Berries", "Corn"],
                       toys=["Shiny bell", "Ring toy"], special="Washing paws & mischief",
                       metabolism=0.9, fly=False),
    "otter":      dict(label="Otter", category="Wild Animals", body="long", ear="round",
                       tail="long", snout="cat", leg=0.2, head=0.95, gait=1.1,
                       sound="* playful squeaks *", foods=["Fish treat", "Salmon flakes"],
                       toys=["Floating ring", "Ball"], special="Rolling & belly slides",
                       metabolism=1.0, fly=False),
    "penguin":    dict(label="Penguin", category="Wild Animals", body="penguin", ear="none",
                       tail="feather", snout="beak", leg=0.16, head=1.0, gait=0.7,
                       sound="Honk!", foods=["Fish treat", "Salmon flakes"],
                       toys=["Ice cube toy"], special="Waddling & flipper wiggling",
                       metabolism=0.85, fly=False),
    "elephant":   dict(label="Elephant", category="Wild Animals", body="quadruped", ear="big",
                       tail="swish", snout="trunk", leg=0.42, head=1.15, gait=0.45,
                       sound="Toot!", foods=["Hay pile", "Apple slices", "Bamboo"],
                       toys=["Big ball"], special="Trunk swinging & ear flapping",
                       metabolism=0.7, fly=False),
    "capybara":   dict(label="Capybara", category="Wild Animals", body="quadruped", ear="round",
                       tail="none", snout="cow", leg=0.3, head=1.05, gait=0.7,
                       sound="* content hum *", foods=["Hay pile", "Fresh grass", "Carrot"],
                       toys=["Mud ball"], special="Calm loafing beside friends",
                       metabolism=0.65, fly=False),
    "monkey":     dict(label="Monkey", category="Wild Animals", body="quadruped", ear="round",
                       tail="long", snout="round", leg=0.36, head=1.1, gait=1.2,
                       sound="Ee-ee!", foods=["Banana", "Apple slices", "Berries"],
                       toys=["Ring toy", "Ball"], special="Swinging leaps & grooming pals",
                       metabolism=1.05, fly=False),
    "hamster":    dict(label="Hamster", category="Small Pets", body="round", ear="round",
                       tail="puff", snout="round", leg=0.18, head=1.25, gait=1.0,
                       sound="* squeak! *", foods=["Seeds", "Carrot nibbles", "Broccoli"],
                       toys=["Wheel (imaginary)", "Tunnel"], special="Cheek-stuffing & wheel zoomies",
                       metabolism=1.25, fly=False),
    "guineapig":  dict(label="Guinea Pig", category="Small Pets", body="round", ear="floppy",
                       tail="none", snout="round", leg=0.2, head=1.15, gait=0.8,
                       sound="Wheeek!", foods=["Hay pile", "Carrot", "Bell pepper"],
                       toys=["Tunnel", "Willow ball"], special="Popcorning with joy",
                       metabolism=1.0, fly=False),
    "ferret":     dict(label="Ferret", category="Small Pets", body="long", ear="round",
                       tail="long", snout="cat", leg=0.2, head=0.95, gait=1.3,
                       sound="* dook dook *", foods=["Treat biscuit", "Chicken"],
                       toys=["Tunnel", "Squeaky toy"], special="War-dancing & tunnel dashes",
                       metabolism=1.2, fly=False),
    "hedgehog":   dict(label="Hedgehog", category="Small Pets", body="round", ear="round",
                       tail="none", snout="pointy", leg=0.18, head=1.0, gait=0.7,
                       sound="* sniff sniff *", foods=["Berries", "Apple slices", "Veggie mix"],
                       toys=["Willow ball"], special="Curling into a ball",
                       metabolism=0.9, fly=False),
    "chinchilla": dict(label="Chinchilla", category="Small Pets", body="round", ear="big",
                       tail="bushy", snout="round", leg=0.22, head=1.15, gait=1.0,
                       sound="* chin chin! *", foods=["Hay pile", "Seeds"],
                       toys=["Chew stick"], special="Dust-bath rolls",
                       metabolism=1.0, fly=False),
    "squirrel":   dict(label="Squirrel", category="Small Pets", body="quadruped", ear="tuft",
                       tail="bushy", snout="round", leg=0.3, head=1.05, gait=1.3,
                       sound="Chit-chit!", foods=["Acorn", "Seeds", "Apple slices"],
                       toys=["Chew stick", "Willow ball"], special="Burying snacks & leaping",
                       metabolism=1.15, fly=False),
    "mouse":      dict(label="Mouse", category="Small Pets", body="long", ear="big",
                       tail="long", snout="pointy", leg=0.18, head=1.1, gait=1.25,
                       sound="* tiny squeaks *", foods=["Seeds", "Cheese nibble", "Oats"],
                       toys=["Tunnel"], special="Scurrying & whisker twitches",
                       metabolism=1.3, fly=False),
    "rat":        dict(label="Rat", category="Small Pets", body="long", ear="round",
                       tail="long", snout="pointy", leg=0.2, head=1.05, gait=1.2,
                       sound="* bruxxing happily *", foods=["Seeds", "Veggie mix", "Pasta"],
                       toys=["Hammock (imaginary)", "Tunnel"], special="Grooming its whiskers",
                       metabolism=1.2, fly=False),
    "frog":       dict(label="Frog", category="Wild Animals", body="round", ear="none",
                       tail="none", snout="round", leg=0.18, head=1.1, gait=1.0,
                       sound="*ribbit!*", foods=["Cricket treats", "Lettuce", "Fruit mix"],
                       toys=["Lily pad ring", "Shiny bell"], special="Tongue flicks & big hops",
                       metabolism=0.9, fly=False),
    "axolotl":    dict(label="Axolotl", category="Wild Animals", body="long", ear="gills",
                       tail="long", snout="round", leg=0.2, head=1.05, gait=0.8,
                       sound="*bloop*", foods=["Bloodworms", "Salmon flakes", "Treat biscuit"],
                       toys=["Floating ring"], special="Gill wiggling & gentle paddling",
                       metabolism=0.8, fly=False),
    "parrot":     dict(label="Parrot", category="Birds", body="bird", ear="crest",
                       tail="feather", snout="beak", leg=0.2, head=1.1, gait=0.9,
                       sound="Squawk!", foods=["Seeds", "Fruit mix", "Apple slices"],
                       toys=["Bell toy", "Chew stick"], special="Wing flaps & happy squawks",
                       metabolism=1.0, fly=True),
    "owl":        dict(label="Owl", category="Birds", body="bird", ear="tuft",
                       tail="feather", snout="beak", leg=0.18, head=1.3, gait=0.7,
                       sound="Hoo-hoo!", foods=["Meat chunks", "Treat biscuit"],
                       toys=["Feather wand"], special="Head tilting 270\u00b0 & silent hops",
                       metabolism=0.9, fly=True),
    "crow":       dict(label="Crow", category="Birds", body="bird", ear="none",
                       tail="feather", snout="beak", leg=0.24, head=0.95, gait=1.1,
                       sound="Caw!", foods=["Seeds", "Corn kernels", "Berries"],
                       toys=["Shiny bell", "Bottle cap"], special="Collecting shiny things",
                       metabolism=1.1, fly=True),
}

FAMILIES.update({
    "bigcat":   dict(label="Big Cat", category="Wild Animals", body="bigcat", ear="pointy",
                     tail="long", snout="cat", leg=0.42, head=1.08, gait=1.15,
                     sound="*soft chuff*", foods=["Meat chunks", "Salmon flakes"],
                     toys=["Ball", "Feather wand"], special="Predatory stalk & mini-roar",
                     metabolism=0.95, fly=False, eyes="feline_slit"),
    "reptile":  dict(label="Alligator", category="Wild Animals", body="reptile", ear="none",
                     tail="long", snout="gator", leg=0.2, head=1.0, gait=0.6,
                     sound="*low gator rumble*", foods=["Fish treat", "Meat chunks", "Salmon flakes"],
                     toys=["Floating ring", "Ball"], special="Jaw chomp & sun-basking",
                     metabolism=0.6, fly=False, eyes="reptile_ridge"),
    "trex":     dict(label="Mini T-Rex", category="Wild Animals", body="trex", ear="none",
                     tail="long", snout="gator", leg=0.3, head=1.25, gait=0.9,
                     sound="*tiny roar!*", foods=["Meat chunks", "Treat biscuit"],
                     toys=["Ball", "Stick"], special="Bouncy stomp & tiny arm waves",
                     metabolism=0.9, fly=False, eyes="round_glossy"),
    "mythical": dict(label="Baby Dragon", category="Wild Animals", body="mythical", ear="horn",
                     tail="long", snout="dog", leg=0.3, head=1.15, gait=1.1,
                     sound="*warm ember purr*", foods=["Apple slices", "Treat biscuit", "Berries"],
                     toys=["Ball", "Shiny bell"], special="Wing hover & ember puff",
                     metabolism=1.0, fly=True, eyes="reptile_ridge", winged=True),
    "kitsune":  dict(label="Kitsune", category="Wild Animals", body="mythical", ear="pointy",
                     tail="kitsune", snout="dog", leg=0.34, head=1.05, gait=1.2,
                     sound="*soft yip*", foods=["Fish treat", "Berries", "Treat biscuit"],
                     toys=["Feather wand", "Ball"], special="Fanned triple-tail sway",
                     metabolism=0.95, fly=False, eyes="feline_slit", winged=False),
    "aquatic":  dict(label="Aquatic", category="Wild Animals", body="aquatic", ear="none",
                     tail="fin", snout="round", leg=0.16, head=1.05, gait=1.0,
                     sound="*bloop bloop*", foods=["Fish treat", "Salmon flakes", "Seeds"],
                     toys=["Floating ring", "Ball"], special="Sinusoidal swim glide",
                     metabolism=0.9, fly=False, eyes="chibi_sparkle"),
})

CATEGORIES = ["Dogs", "Cats", "Farm Animals", "Wild Animals", "Small Pets", "Birds"]

FEATURED_BREEDS = ["white_tiger", "alligator", "baby_dragon", "mini_shark", "kitsune"]


def archetype_of(breed):
    """Gallery archetype badge for a breed dict."""
    fam = FAMILIES[breed["family"]]
    body = fam.get("body")
    if body == "bigcat":
        return "Big Cat"
    if body in ("reptile", "trex"):
        return "Reptile"
    if body in ("mythical",):
        return "Mythical"
    if body == "aquatic":
        return "Aquatic"
    if fam["category"] == "Dogs":
        return "Dog"
    if fam["category"] == "Cats":
        return "Cat"
    if fam["category"] == "Birds":
        return "Bird"
    if fam["category"] == "Small Pets":
        return "Small Pet"
    if fam["category"] == "Farm Animals":
        return "Farm"
    return "Wild"


# signature species actions: state -> (button label, icon name)
SIGNATURE_ACTIONS = {
    "Big Cat": [("stalk", "Prowl", "search"), ("mini_roar", "Roar", "volume")],
    "Reptile": [("jaw_chomp", "Chomp", "sparkles"), ("bask", "Bask", "sun")],
    "Mythical": [("hover", "Hover", "sparkles"), ("breath_puff", "Breath Puff", "sparkles")],
    "Aquatic": [("swim", "Swim Spin", "ball")],
}


def signature_actions(breed):
    return SIGNATURE_ACTIONS.get(archetype_of(breed), [])

# ------------------------------------------------------------------- breeds
# fur / belly (secondary) / eye hex colours; pattern: none|spots|stripes|
# saddle|patches|points|rosettes|calico ; scale multiplies family size.
def B(id, name, fam, fur, belly="#f5ead9", eye="#3a2415", pattern="none", scale=1.0,
      ear=None, tail=None, fluffy=False, traits=None, blurb="", eyes=None, marking=None):
    d = dict(id=id, name=name, family=fam, fur=fur, belly=belly, eye=eye,
             pattern=pattern, scale=scale, fluffy=fluffy, blurb=blurb,
             traits=traits or {})
    if ear: d["ear"] = ear
    if tail: d["tail"] = tail
    if eyes: d["eyes"] = eyes
    if marking: d["marking"] = marking
    return d

BREEDS = [
    # Dogs ---------------------------------------------------------------
    B("golden_retriever", "Golden Retriever", "dog", "#e0a83e", "#f7e3b0", pattern="none", scale=1.05, ear="floppy", fluffy=True, traits=dict(energy=.7, play=.85, social=.9, friend=.9), blurb="Sunny, fetch-obsessed best friend."),
    B("labrador", "Labrador", "dog", "#d9b26a", "#f2e2bd", pattern="none", scale=1.05, ear="floppy", traits=dict(energy=.8, play=.85, social=.85), blurb="Gentle, hungry, perpetually wagging."),
    B("german_shepherd", "German Shepherd", "dog", "#b07a3f", "#3d2c20", eye="#2a1a0e", pattern="saddle", scale=1.1, ear="pointy", traits=dict(energy=.85, play=.6, social=.6, curious=.9), blurb="Loyal guard dog with a serious stare."),
    B("husky", "Husky", "dog", "#8d99a6", "#f2f4f6", eye="#4aa3d8", pattern="mask", scale=1.05, ear="pointy", tail="bushy", traits=dict(energy=1.0, play=.9, social=.8), blurb="Dramatic snow entrepreneur and part-time singer."),
    B("corgi", "Corgi", "dog", "#e08a3c", "#fff6ea", pattern="none", scale=0.72, ear="pointy", tail="puff", traits=dict(energy=.8, play=.9, social=.9), blurb="Loaf-bodied herding menace. Tiny but unstoppable."),
    B("shiba", "Shiba Inu", "dog", "#d97c35", "#ffe9cf", pattern="none", scale=0.8, ear="pointy", tail="curly", traits=dict(energy=.7, play=.55, social=.45, curious=.8), blurb="Independent fox-cat-dog hybrid of pure attitude."),
    B("pomeranian", "Pomeranian", "dog", "#e8a34c", "#fff0d6", pattern="none", scale=0.52, ear="pointy", tail="curly", fluffy=True, traits=dict(energy=.85, play=.8, social=.75), blurb="A cloud with opinions and a bark."),
    B("beagle", "Beagle", "dog", "#a96a35", "#f4ead8", pattern="patches", scale=0.85, ear="floppy", traits=dict(energy=.9, play=.9, social=.8, curious=1.0), blurb="Follows its nose, then its stomach, then you."),
    B("dachshund", "Dachshund", "dog", "#8a5a30", "#e8c9a0", pattern="none", scale=0.68, ear="floppy", traits=dict(energy=.7, play=.7, social=.7), blurb="Basically a hot-dog with legs and bravery."),
    B("pug", "Pug", "dog", "#d9bd8f", "#f0dfbd", pattern="mask", scale=0.72, ear="floppy", tail="curly", traits=dict(energy=.45, play=.6, social=.9), blurb="Professional comedian and professional napper."),
    B("bulldog", "Bulldog", "dog", "#c9b8a3", "#efe6d8", pattern="patches", scale=0.9, ear="floppy", tail="puff", traits=dict(energy=.4, play=.5, social=.7), blurb="Waddling philosopher. Snores in 4/4 time."),
    B("dalmatian", "Dalmatian", "dog", "#f4f2ec", "#ffffff", eye="#2a2019", pattern="spots", scale=1.0, ear="floppy", traits=dict(energy=.95, play=.85, social=.75), blurb="Polka-dotted sprinter with fire-truck dreams."),
    B("border_collie", "Border Collie", "dog", "#3a3330", "#f4efe6", pattern="mask", scale=0.95, ear="pointy", traits=dict(energy=1.0, play=1.0, social=.7, curious=.9), blurb="Will herd your cursor. Try to stop it."),
    B("rottweiler", "Rottweiler", "dog", "#4a3524", "#8a5a30", pattern="saddle", scale=1.15, ear="floppy", traits=dict(energy=.75, play=.6, social=.6), blurb="Big soft teddy-bear energy, guard-dog edition."),
    B("samoyed", "Samoyed", "dog", "#fbf7ef", "#ffffff", eye="#2f4a66", pattern="none", scale=0.95, ear="pointy", tail="curly", fluffy=True, traits=dict(energy=.8, play=.9, social=.95), blurb="A smiling cloud that sheds winter on everything."),
    B("chihuahua", "Chihuahua", "dog", "#c99a63", "#f2e0c2", pattern="none", scale=0.42, ear="pointy", traits=dict(energy=.8, play=.6, social=.55), blurb="Pocket-sized, trembling, fearless."),
    B("poodle", "Poodle", "dog", "#d9a05b", "#f6e3c2", pattern="none", scale=0.85, ear="floppy", fluffy=True, traits=dict(energy=.85, play=.8, social=.8), blurb="Curly, clever, and deeply offended by dirt."),
    B("great_dane", "Great Dane", "dog", "#9aa3ab", "#dfe5ea", pattern="none", scale=1.45, ear="floppy", traits=dict(energy=.55, play=.6, social=.85), blurb="A horse that thinks it is a lap dog."),
    B("australian_shepherd", "Australian Shepherd", "dog", "#7d8aa0", "#eef1f4", eye="#5b84b8", pattern="merle", scale=0.95, ear="pointy", traits=dict(energy=1.0, play=.9, social=.8), blurb="Marbled coat, mismatched eyes, endless herding."),
    B("whippet", "Whippet", "dog", "#b8a48c", "#e9dfcd", pattern="patches", scale=0.8, ear="floppy", traits=dict(energy=.9, play=.75, social=.6), blurb="40 km/h for ten seconds, then a professional couch ornament."),
    # Cats ---------------------------------------------------------------
    B("persian", "Persian", "cat", "#f2ead9", "#ffffff", eye="#c98a2d", pattern="none", scale=0.9, fluffy=True, traits=dict(energy=.4, play=.45, social=.55), blurb="Royalty. You may pet the royalty."),
    B("siamese", "Siamese", "cat", "#e8d5b8", "#5a4030", eye="#3f7fd0", pattern="points", scale=0.88, traits=dict(energy=.8, play=.8, social=.8), blurb="Will explain everything to you. Loudly."),
    B("maine_coon", "Maine Coon", "cat", "#8a6a45", "#e5d3ae", eye="#b5892d", pattern="stripes", scale=1.2, fluffy=True, traits=dict(energy=.65, play=.75, social=.85), blurb="Gentle giant with ear tufts and a lumberjack heart."),
    B("bengal", "Bengal", "cat", "#c98d4b", "#f2ddae", eye="#5f9e57", pattern="rosettes", scale=0.95, traits=dict(energy=1.0, play=1.0, social=.65, curious=1.0), blurb="A tiny leopard. The Bengal is not fooled, and neither are you."),
    B("british_shorthair", "British Shorthair", "cat", "#8d9aa8", "#cfd8e0", eye="#d89a2a", pattern="none", scale=1.02, traits=dict(energy=.45, play=.5, social=.55), blurb="Dignified plush owl of a cat."),
    B("ragdoll", "Ragdoll", "cat", "#e9dcc4", "#fdf8ee", eye="#5b8fd0", pattern="points", scale=1.05, fluffy=True, traits=dict(energy=.5, play=.6, social=.95), blurb="Goes completely limp in your arms. On purpose."),
    B("scottish_fold", "Scottish Fold", "cat", "#9aa4ae", "#d8dee4", eye="#c98a2d", pattern="stripes", scale=0.9, ear="fold", traits=dict(energy=.55, play=.6, social=.7), blurb="Rounded ears, eternal 'please?' face."),
    B("sphynx", "Sphynx", "cat", "#e3b8a2", "#f2d3c2", eye="#4aa362", pattern="none", scale=0.88, ear="pointy", fluffy=False, traits=dict(energy=.85, play=.85, social=.95), blurb="Half gremlin, half heating-pad. Needs a sweater."),
    B("orange_tabby", "Orange Tabby", "cat", "#e08a3c", "#ffd9a8", eye="#b5892d", pattern="stripes", scale=1.0, traits=dict(energy=.8, play=.9, social=.85), blurb="One brain cell, shared with the whole internet."),
    B("black_cat", "Black Cat", "cat", "#3a3438", "#554b52", eye="#d8a52a", pattern="none", scale=0.95, traits=dict(energy=.75, play=.8, social=.65), blurb="A shadow that knocks things off desks for fun."),
    B("calico", "Calico", "cat", "#f0e6d6", "#e08a3c", eye="#4a7a3a", pattern="calico", scale=0.95, traits=dict(energy=.7, play=.75, social=.7), blurb="Tri-colour patchwork masterpiece."),
    B("russian_blue", "Russian Blue", "cat", "#93a7b8", "#c8d6e2", eye="#57a35a", pattern="none", scale=0.9, traits=dict(energy=.6, play=.6, social=.5), blurb="Silver-blue elegance, emerald eyes, quiet judgement."),
    B("norwegian_forest", "Norwegian Forest Cat", "cat", "#96714a", "#e8d3ae", eye="#6a9e4d", pattern="stripes", scale=1.15, ear="tuft", fluffy=True, traits=dict(energy=.7, play=.75, social=.7), blurb="Viking floof with snowy ear tufts."),
    B("munchkin", "Munchkin", "cat", "#d9b48a", "#f6e8cf", eye="#4a7a3a", pattern="patches", scale=0.62, traits=dict(energy=.85, play=.9, social=.85), blurb="Corgi legs, cat attitude. Steals hearts legally."),
    # Farm ---------------------------------------------------------------
    B("cow", "Cow (Holstein)", "cow", "#f2efe8", "#3d3833", eye="#3a2415", pattern="patches", scale=1.25, traits=dict(energy=.45, play=.4, social=.7), blurb="Spotty, serene, undefeated at relaxing."),
    B("highland_cow", "Highland Cow", "cow", "#b06a35", "#d99a5f", pattern="none", scale=1.15, fluffy=True, traits=dict(energy=.4, play=.45, social=.75), blurb="Shaggy fringe, dramatic horns, cottagecore icon."),
    B("goat", "Goat", "goat", "#cbb69a", "#f0e4cf", pattern="patches", scale=0.95, traits=dict(energy=.9, play=.9, social=.75, curious=.95), blurb="Climbs everything. Eats everything else."),
    B("pygmy_goat", "Pygmy Goat", "goat", "#a98a64", "#e8d6b8", pattern="patches", scale=0.62, traits=dict(energy=1.0, play=1.0, social=.85), blurb="Tiny goat, enormous chaos."),
    B("sheep", "Sheep", "sheep", "#efe9db", "#d9cdb2", pattern="none", scale=1.0, fluffy=True, traits=dict(energy=.5, play=.5, social=.9), blurb="A cloud that occasionally says baa."),
    B("horse", "Horse", "horse", "#8a5a35", "#c99a63", pattern="none", scale=1.3, ear="pointy", traits=dict(energy=.8, play=.65, social=.7), blurb="Majestic desktop athlete."),
    B("pony", "Pony", "horse", "#b07a45", "#e8c99a", pattern="patches", scale=0.85, ear="pointy", fluffy=True, traits=dict(energy=.85, play=.8, social=.8), blurb="Small horse, big opinions."),
    B("donkey", "Donkey", "horse", "#9a958c", "#d8d2c6", pattern="none", scale=1.05, ear="long", traits=dict(energy=.55, play=.55, social=.7), blurb="Long ears, longer memories, zero hurry."),
    B("pig", "Pig", "pig", "#edb9c4", "#f9dfe6", pattern="none", scale=1.0, traits=dict(energy=.7, play=.75, social=.85), blurb="Smart, squeaky, mud enthusiast."),
    B("chicken", "Chicken", "chicken", "#f5efe2", "#e8dcc2", eye="#3a2415", pattern="none", scale=1.0, fluffy=True, traits=dict(energy=.85, play=.6, social=.8, curious=.9), blurb="Pecks first, asks questions later."),
    B("duck", "Duck", "duck", "#f5e9b8", "#fdf6da", pattern="none", scale=0.95, traits=dict(energy=.8, play=.7, social=.85), blurb="Waddles like it owns the screen."),
    B("rabbit", "Rabbit (Holland Lop)", "rabbit", "#c4a484", "#eee0c9", pattern="patches", scale=0.8, ear="floppy", traits=dict(energy=.8, play=.75, social=.7), blurb="Velvet ears, expert binkying."),
    B("rabbit_upright", "Rabbit (Rex)", "rabbit", "#8d8d94", "#c9c9cf", pattern="none", scale=0.9, ear="long", traits=dict(energy=.85, play=.8, social=.7), blurb="Sits up like a tiny lifeguard watching for snacks."),
    B("turkey", "Turkey", "chicken", "#8a6a4d", "#b08a5f", pattern="stripes", scale=1.15, traits=dict(energy=.6, play=.5, social=.6), blurb="Struts with a magnificent feather fan."),
    # Wild ---------------------------------------------------------------
    B("fox", "Fox", "fox", "#dd7c33", "#fdf0dd", pattern="none", scale=0.95, tail="bushy", traits=dict(energy=.95, play=.9, social=.6, curious=1.0), blurb="Clever, bushy-tailed desktop bandit."),
    B("wolf", "Wolf", "wolf", "#8d9299", "#d8dce0", eye="#d8a52a", pattern="saddle", scale=1.2, traits=dict(energy=.9, play=.8, social=.7), blurb="Howls at midnight windows."),
    B("deer", "Deer", "deer", "#b98a5f", "#eeddc2", pattern="none", scale=1.15, traits=dict(energy=.75, play=.65, social=.6), blurb="Gentle, long-legged, professionally shy."),
    B("fawn", "Fawn", "deer", "#cfa06d", "#f7ecd2", pattern="rosettes", scale=0.75, traits=dict(energy=.85, play=.8, social=.65), blurb="Spotted baby deer. Maximum cute."),
    B("panda", "Panda", "panda", "#f7f5ef", "#35302c", pattern="panda", scale=1.2, traits=dict(energy=.35, play=.5, social=.6), blurb="Eats bamboo, naps, repeats. An inspiration."),
    B("red_panda", "Red Panda", "redpanda", "#c4652f", "#f0d0a8", pattern="mask", scale=0.85, traits=dict(energy=.7, play=.75, social=.65), blurb="Fire-fox-cat. Related to none of them, cuter than all."),
    B("bear", "Bear", "bear", "#8a6245", "#c8a67f", pattern="none", scale=1.35, traits=dict(energy=.5, play=.55, social=.65), blurb="Big brown buddy with a honey habit."),
    B("raccoon", "Raccoon", "raccoon", "#9a958d", "#e0dcd4", pattern="mask", scale=0.9, tail="ringed", traits=dict(energy=.9, play=.9, social=.7, curious=1.0), blurb="Masked mischief professional. Wash your paws, little bandit."),
    B("otter", "Otter", "otter", "#8a6248", "#c8a17e", pattern="none", scale=0.9, traits=dict(energy=.95, play=1.0, social=.9), blurb="Slippery, splashy, holds your hand (metaphorically)."),
    B("penguin", "Penguin", "penguin", "#3d4652", "#f7f9fb", eye="#26221e", pattern="penguin", scale=1.0, traits=dict(energy=.7, play=.8, social=.9), blurb="Waddling tuxedo. Zero flying, 100% confidence."),
    B("elephant", "Elephant", "elephant", "#a8adb3", "#ccd1d6", pattern="none", scale=1.5, ear="big", traits=dict(energy=.45, play=.5, social=.85), blurb="Gentle giant with a trunk full of compliments."),
    B("capybara", "Capybara", "capybara", "#a87c4f", "#d3ac7a", pattern="none", scale=1.1, traits=dict(energy=.3, play=.4, social=1.0), blurb="Friends with absolutely everyone. Species: yes."),
    B("monkey", "Monkey", "monkey", "#a87c55", "#ecd3ac", eye="#4a2f1c", pattern="none", scale=1.0, tail="long", traits=dict(energy=1.0, play=1.0, social=.85, curious=1.0), blurb="Chaos gremlin with a prehensile tail and plans."),
    # Small pets ---------------------------------------------------------
    B("hamster", "Hamster", "hamster", "#d99a5b", "#f7e3bd", pattern="stripes", scale=0.6, traits=dict(energy=.9, play=.8, social=.5), blurb="Cheeks: briefcase. Snacks: everything."),
    B("guineapig", "Guinea Pig", "guineapig", "#f0ead8", "#e08a3c", pattern="patches", scale=0.75, traits=dict(energy=.55, play=.6, social=.95), blurb="Wheeks at the fridge that isn't there. Adorable."),
    B("ferret", "Ferret", "ferret", "#e8dcc2", "#8a6f4d", pattern="mask", scale=0.7, traits=dict(energy=1.0, play=1.0, social=.8), blurb="Body like a noodle, brain like a heist movie."),
    B("hedgehog", "Hedgehog", "hedgehog", "#9a7a55", "#e8dcc2", pattern="none", scale=0.6, traits=dict(energy=.6, play=.55, social=.6), blurb="Spiky outside, marshmallow inside."),
    B("chinchilla", "Chinchilla", "chinchilla", "#a9a9b2", "#e2e2e8", pattern="none", scale=0.7, ear="big", fluffy=True, traits=dict(energy=.85, play=.75, social=.6), blurb="Softest creature alive. Dust baths mandatory."),
    B("squirrel", "Squirrel", "squirrel", "#b5763a", "#f2ddba", pattern="none", scale=0.72, ear="tuft", tail="bushy", traits=dict(energy=1.0, play=.85, social=.65, curious=1.0), blurb="Hoards imaginary acorns in your taskbar."),
    B("mouse", "Mouse", "mouse", "#b8b0a6", "#e8e2d8", pattern="none", scale=0.45, ear="big", traits=dict(energy=1.0, play=.7, social=.7), blurb="Tiny, whiskery, permanently snack-hunting."),
    B("rat", "Rat", "rat", "#9a8d82", "#d8cec2", pattern="patches", scale=0.6, traits=dict(energy=.95, play=.9, social=.95), blurb="Brilliantly friendly pocket philosopher."),
    # Birds --------------------------------------------------------------
    B("frog", "Frog", "frog", "#6fa84f", "#cfe8b8", eye="#2a3d1e", pattern="none", scale=0.85, traits=dict(energy=.7, play=.8, social=.7, curious=.9), blurb="Wide smile, sticky tongue, champion hopper."),
    B("axolotl", "Axolotl", "axolotl", "#f2b8c9", "#fbe3ec", eye="#4a2f3a", pattern="none", scale=0.8, ear="gills", traits=dict(energy=.5, play=.6, social=.85), blurb="Perpetual smile with feathery pink gills."),
    B("parrot", "Parrot", "parrot", "#d9483b", "#f2a03d", eye="#2a211a", pattern="none", scale=1.05, traits=dict(energy=.85, play=.85, social=.85), blurb="Rainbow comedian. Repeats your typing sounds."),
    B("cockatiel", "Cockatiel", "parrot", "#b8b0a4", "#f5d54d", eye="#3a2415", pattern="crest", scale=0.75, traits=dict(energy=.8, play=.8, social=.9), blurb="Crest up = curious. Crest flat = plotting."),
    B("budgie", "Budgie", "parrot", "#6ab0d9", "#dff2fc", eye="#26221e", pattern="stripes", scale=0.5, traits=dict(energy=.95, play=.85, social=.9), blurb="Pocket rainbow with enormous energy."),
    B("owl", "Owl", "owl", "#9a7648", "#e8d3ae", eye="#d89a2a", pattern="stripes", scale=0.95, traits=dict(energy=.6, play=.6, social=.55, curious=.9), blurb="Judges you silently from the desktop. Fair."),
    B("crow", "Crow", "crow", "#35393f", "#555c64", eye="#1e2023", pattern="none", scale=0.9, traits=dict(energy=.9, play=.8, social=.7, curious=1.0), blurb="Collects shiny pixels. Brings you gifts (probably)."),
    B("lovebird", "Lovebird", "parrot", "#7fc25e", "#f2873d", eye="#2a211a", pattern="none", scale=0.55, traits=dict(energy=.9, play=.85, social=1.0), blurb="Tiny green sunset that follows you around."),
    # Big cats --------------------------------------------------------------
    B("bengal_tiger", "Bengal Tiger", "bigcat", "#E08A3C", "#F7E8CF", eye="#2A1A0E", pattern="stripes_curved", scale=1.25, eyes="feline_slit", marking="#463322", traits=dict(energy=.85, play=.85, social=.65, curious=.9), blurb="Majestic orange prowler with curved charcoal stripes."),
    B("white_tiger", "White Tiger", "bigcat", "#F2EFE6", "#FFFFFF", eye="#7FC4E8", pattern="stripes_curved", scale=1.25, eyes="feline_slit", marking="#5A6470", traits=dict(energy=.8, play=.8, social=.7), blurb="Snow-white royalty with ice-blue eyes and slate stripes."),
    B("snow_leopard", "Snow Leopard", "bigcat", "#E9E2D2", "#FBF7EE", eye="#5F9E57", pattern="rosettes", scale=1.05, eyes="feline_slit", fluffy=True, tail="bushy", traits=dict(energy=.75, play=.8, social=.65), blurb="Smoky rosettes, enormous fluffy tail, ghost-cat grace."),
    B("black_panther", "Black Panther", "bigcat", "#2A2E38", "#3E4656", eye="#57C785", pattern="sheen", scale=1.15, eyes="feline_slit", traits=dict(energy=.9, play=.85, social=.55), blurb="Obsidian shadow with glowing emerald eyes."),
    B("lion", "Lion", "bigcat", "#D9A84E", "#F2DCA8", eye="#8A5A1E", pattern="none", scale=1.3, ear="mane", eyes="feline_slit", traits=dict(energy=.6, play=.65, social=.85), blurb="Golden king with a layered mane and a very soft roar."),
    B("cheetah", "Cheetah", "bigcat", "#E3B45E", "#FBF0D2", eye="#2A1A0E", pattern="tear", scale=1.12, eyes="feline_slit", traits=dict(energy=1.0, play=.9, social=.7), blurb="Spotted sprinter with iconic tear marks — fastest napper alive."),
    # Reptiles & dinos --------------------------------------------------------
    B("alligator", "Alligator", "reptile", "#5A6E46", "#EFE3C2", eye="#D8A52A", pattern="plates", scale=1.2, eyes="reptile_ridge", traits=dict(energy=.5, play=.55, social=.6), blurb="Grinning marsh puppy. The teeth are decorative. Probably."),
    B("crocodile", "Crocodile", "reptile", "#6E6242", "#E8D9B0", eye="#C98A2D", pattern="plates", scale=1.3, eyes="reptile_ridge", traits=dict(energy=.45, play=.5, social=.55), blurb="Saltwater sweetheart with a narrower, pointier grin."),
    B("chameleon", "Chameleon", "reptile", "#5FA85A", "#CDEBC0", eye="#D8A52A", pattern="mood", scale=0.7, eyes="reptile_ridge", traits=dict(energy=.45, play=.4, social=.4, curious=.95), blurb="Mood-shifting leaf with a spiral tail and turret eyes."),
    B("bearded_dragon", "Bearded Dragon", "reptile", "#C9A227", "#F2E3AC", eye="#4A2F1C", pattern="plates", scale=0.85, ear="ruff", eyes="reptile_ridge", traits=dict(energy=.55, play=.6, social=.75), blurb="Desert pancake with a spiky beard and a sunbathing habit."),
    B("mini_trex", "Mini T-Rex", "trex", "#6FA84F", "#E4F0C9", eye="#26331C", pattern="none", scale=0.95, eyes="round_glossy", traits=dict(energy=.95, play=.95, social=.8), blurb="Chunky tiny terror. Arms useless, confidence enormous."),
    # Mythical ----------------------------------------------------------------
    B("baby_dragon", "Baby Dragon", "mythical", "#C94F4F", "#F2C14E", eye="#FFD98A", pattern="none", scale=0.8, eyes="reptile_ridge", traits=dict(energy=.85, play=.9, social=.85), blurb="Ruby baby dragon: gold horns, ember puffs, maximum waddle."),
    B("ice_dragon", "Ice Dragon", "mythical", "#7FC4E8", "#EAF6FF", eye="#2A4A66", pattern="none", scale=0.85, eyes="reptile_ridge", traits=dict(energy=.8, play=.85, social=.8), blurb="Glacier-blue dragon with silver horns and frosty little puffs."),
    B("phoenix", "Phoenix", "mythical", "#E8735A", "#F5D54D", eye="#7A2E1C", pattern="none", scale=0.85, eyes="feline_slit", traits=dict(energy=.9, play=.85, social=.75), blurb="Ember-bright wonder that glows when it's happy."),
    B("kitsune", "Kitsune", "kitsune", "#F7F3EA", "#E8735A", eye="#3A2A4A", pattern="none", scale=0.85, eyes="feline_slit", fluffy=True, traits=dict(energy=.85, play=.9, social=.8, curious=.95), blurb="Snow-white spirit fox, vermilion tail tips, three swaying tails of wisdom."),
    # Aquatic & exotic wild -----------------------------------------------------
    B("mini_shark", "Mini Shark", "aquatic", "#6E8AA8", "#FFFFFF", eye="#1E2A38", pattern="countershade", scale=0.85, eyes="chibi_sparkle", traits=dict(energy=.9, play=.85, social=.8), blurb="Tiny great white with a dorsal fin and a big grin."),
    B("sea_otter", "Sea Otter", "aquatic", "#8A6248", "#D9B98F", eye="#2A1A0E", pattern="none", scale=0.85, eyes="round_glossy", traits=dict(energy=.85, play=.95, social=.95), blurb="Floats on its back holding a pebble. Peak otter."),
    B("pink_axolotl", "Pink Axolotl", "aquatic", "#F7C9D9", "#FDEEF5", eye="#4A2F3A", pattern="none", scale=0.7, ear="gills", eyes="chibi_sparkle", traits=dict(energy=.6, play=.7, social=.9), blurb="Pastel pink smile machine with waving gill fronds."),
    B("koi", "Koi", "aquatic", "#F2EFE6", "#E8735A", eye="#26201C", pattern="koi_patches", scale=0.75, eyes="round_glossy", traits=dict(energy=.65, play=.6, social=.7), blurb="Living watercolor: cream and vermilion patches, gentle glide."),
    B("arctic_wolf", "Arctic Wolf", "wolf", "#EDEFF4", "#FFFFFF", eye="#7FC4E8", pattern="none", scale=1.15, fluffy=True, traits=dict(energy=.9, play=.85, social=.75), blurb="Snow-white howler with ice-blue eyes and a frosty coat."),
    B("giant_panda", "Giant Panda", "panda", "#F7F5EF", "#35302C", eye="#26221E", pattern="panda", scale=1.5, traits=dict(energy=.35, play=.55, social=.65), blurb="Extra-giant bamboo professional. Nap champion."),
    B("polar_bear", "Polar Bear", "bear", "#F4F1EA", "#FFFFFF", eye="#2A2019", pattern="none", scale=1.45, fluffy=True, traits=dict(energy=.55, play=.6, social=.7), blurb="Snowy gentle giant who dreams of ice floes and salmon smoothies."),
]

BREED_BY_ID = {b["id"]: b for b in BREEDS}

PERSONALITIES = {
    "playful":     dict(label="Playful",     play=1.6, energy=1.2, social=1.1, friend=1.0, curious=1.0, lazy=0.6),
    "lazy":        dict(label="Lazy",        play=0.5, energy=0.5, social=0.8, friend=1.0, curious=0.6, lazy=1.8),
    "shy":         dict(label="Shy",         play=0.7, energy=0.8, social=0.4, friend=0.9, curious=0.8, lazy=1.0),
    "curious":     dict(label="Curious",     play=1.1, energy=1.0, social=1.0, friend=1.0, curious=1.8, lazy=0.8),
    "energetic":   dict(label="Energetic",   play=1.3, energy=1.7, social=1.1, friend=1.0, curious=1.1, lazy=0.4),
    "affectionate":dict(label="Affectionate",play=0.9, energy=0.9, social=1.5, friend=1.4, curious=1.0, lazy=1.0),
    "mischievous": dict(label="Mischievous", play=1.4, energy=1.2, social=1.0, friend=0.8, curious=1.5, lazy=0.6),
    "calm":        dict(label="Calm",        play=0.6, energy=0.7, social=0.9, friend=1.1, curious=0.7, lazy=1.5),
    "clingy":      dict(label="Clingy",      play=1.0, energy=1.0, social=1.8, friend=1.6, curious=1.0, lazy=0.9),
}

PATTERNS = ["none", "spots", "stripes", "stripes_curved", "saddle", "patches", "points",
            "rosettes", "calico", "mask", "merle", "panda", "penguin", "plates", "sheen",
            "tear", "koi_patches", "countershade", "mood"]
ART_STYLES = ["cartoon", "kawaii", "pixel", "realistic"]
ACCESSORIES = ["none", "collar", "bow", "hat", "flower", "bandana", "sweater", "glasses"]

# item emoji-ish names used by renderer icons
# Item glyphs are crisp vector icon names (no OS emoji anywhere).
FOOD_ICONS = {
    "Kibble bowl": "bowl",
    "Bone": "bone",
    "Treat biscuit": "cookie",
    "Chicken": "bowl",
    "Cat food": "bowl",
    "Fish treat": "bone",
    "Salmon flakes": "bone",
    "Tuna": "bone",
    "Hay pile": "leaf",
    "Fresh grass": "leaf",
    "Apple slices": "bowl",
    "Leaves": "leaf",
    "Carrot": "bowl",
    "Oats": "bowl",
    "Veggie mix": "bowl",
    "Corn": "bowl",
    "Seeds": "bowl",
    "Greens": "leaf",
    "Lettuce": "leaf",
    "Corn kernels": "bowl",
    "Peas": "bowl",
    "Berries": "bowl",
    "Meat chunks": "bone",
    "Bamboo": "leaf",
    "Bamboo shoots": "leaf",
    "Honey pot": "bowl",
    "Banana": "bowl",
    "Acorn": "bowl",
    "Cheese nibble": "bowl",
    "Pasta": "bowl",
    "Broccoli": "bowl",
    "Bell pepper": "bowl",
    "Fruit mix": "bowl",
}
TOY_ICONS = {
    "Tennis ball": "ball",
    "Rope toy": "ball",
    "Stick": "ball",
    "Yarn ball": "ball",
    "Toy mouse": "ball",
    "Feather wand": "ball",
    "Treat ball": "ball",
    "Bell": "ball",
    "Tin can": "ball",
    "Mud ball": "ball",
    "Ring toy": "ball",
    "Shiny bell": "ball",
    "Bell toy": "ball",
    "Chew stick": "ball",
    "Carrot toy": "ball",
    "Willow ball": "ball",
    "Bamboo toy": "ball",
    "Log toy": "ball",
    "Floating ring": "ball",
    "Ice cube toy": "ball",
    "Big ball": "ball",
    "Ball": "ball",
    "Tunnel": "ball",
    "Wheel (imaginary)": "ball",
    "Squeaky toy": "ball",
    "Hammock (imaginary)": "ball",
    "Bottle cap": "ball",
}

def family_of(breed):
    return FAMILIES[breed["family"]]

def breed_traits(breed):
    t = dict(energy=.7, play=.7, social=.7, friend=.8, curious=.7, lazy=.9)
    t.update(breed.get("traits", {}))
    return t

# --------------------------------------------------------- custom requests
_COLOR_WORDS = {
    "fluffy white": ("#fbf7ef", None), "white": ("#f7f3ea", None), "black": ("#3a3438", None),
    "orange": ("#e08a3c", None), "ginger": ("#dd7c33", None), "brown": ("#8a5f3a", None),
    "golden": ("#e0a83e", None), "grey": ("#9aa0a8", None), "gray": ("#9aa0a8", None),
    "pink": ("#edb9c4", None), "blue": ("#6ab0d9", None), "green": ("#7fc25e", None),
    "red": ("#c4652f", None), "cream": ("#f2ead9", None), "chocolate": ("#5a3d28", None),
    "silver": ("#b8c4ce", None), "yellow": ("#f5d54d", None), "purple": ("#a98ad9", None),
    "a fluffy": (None, True),
}
_SPECIES_WORDS = {
    "samoyed": "samoyed", "puppy": "golden_retriever", "dog": "golden_retriever",
    "kitten": "orange_tabby", "cat": "orange_tabby", "highland cow": "highland_cow",
    "cow": "cow", "pygmy goat": "pygmy_goat", "goat": "goat", "budgie": "budgie",
    "parrot": "parrot", "cockatiel": "cockatiel", "owl": "owl", "crow": "crow",
    "lovebird": "lovebird", "panda": "panda", "red panda": "red_panda", "fox": "fox",
    "wolf": "wolf", "deer": "deer", "fawn": "fawn", "bear": "bear", "raccoon": "raccoon",
    "otter": "otter", "penguin": "penguin", "elephant": "elephant", "capybara": "capybara",
    "monkey": "monkey", "hamster": "hamster", "guinea pig": "guineapig", "ferret": "ferret",
    "hedgehog": "hedgehog", "chinchilla": "chinchilla", "squirrel": "squirrel",
    "mouse": "mouse", "rat": "rat", "duck": "duck", "chicken": "chicken",
    "rabbit": "rabbit", "bunny": "rabbit", "pig": "pig", "horse": "horse",
    "pony": "pony", "donkey": "donkey", "sheep": "sheep", "turkey": "turkey",
    "corgi": "corgi", "husky": "husky", "shiba": "shiba", "pug": "pug",
    "persian": "persian", "siamese": "siamese", "maine coon": "maine_coon",
    "bengal": "bengal", "tabby": "orange_tabby", "calico": "calico",
    "sphynx": "sphynx", "dalmatian": "dalmatian", "beagle": "beagle",
    "dachshund": "dachshund", "poodle": "poodle", "chihuahua": "chihuahua",
}
_SIZE_WORDS = {"tiny": 0.55, "little": 0.7, "small": 0.8, "baby": 0.65, "huge": 1.4, "giant": 1.55, "big": 1.2}

def parse_custom_request(text):
    """Local rule-based 'AI' custom-pet generator.

    Understands free-text requests like 'a fluffy white samoyed puppy',
    'a tiny orange kitten' or 'a blue budgie' and maps them onto the
    closest real breed + colour/size/fluff overrides.  Unknown animals
    fall back to the closest family by keyword (bird / furry / farm...).
    Returns dict(breed_id, overrides, description).
    """
    low = (text or "").lower()
    breed_id = None
    # longest species phrase first so 'highland cow' beats 'cow'
    for phrase in sorted(_SPECIES_WORDS, key=len, reverse=True):
        if phrase in low:
            breed_id = _SPECIES_WORDS[phrase]
            break
    overrides = {}
    fluffy = "fluff" in low or "furry" in low or "long-haired" in low or "long hair" in low
    if fluffy:
        overrides["fluffy"] = True
    for word, (fur, flag) in _COLOR_WORDS.items():
        if word in low and fur:
            overrides["fur"] = fur
            break
    for word, s in _SIZE_WORDS.items():
        if word in low:
            overrides["scale_mul"] = s
            break
    if "spotted" in low or "spots" in low or "dalmatian" in low:
        overrides["pattern"] = "spots"
    if "striped" in low or "stripes" in low or "tabby" in low:
        overrides["pattern"] = "stripes"
    if not breed_id:
        if any(w in low for w in ("bird", "feather", "wing", "beak", "fly")):
            breed_id = "parrot"
        elif any(w in low for w in ("fish", "sea", "water")):
            breed_id = "otter"
        elif any(w in low for w in ("farm", "barn", "pasture")):
            breed_id = "goat"
        else:
            breed_id = "orange_tabby"
    base = BREED_BY_ID[breed_id]
    bits = []
    if fluffy: bits.append("fluffy coat")
    if "fur" in overrides: bits.append("custom-coloured coat")
    desc = (f"Generated from '{text}': closest match is a {base['name']} "
            f"({family_of(base)['label']})" + (", " + ", ".join(bits) if bits else "") +
            ". Tweak colours, patterns and accessories below, or spawn it as-is.")
    return dict(breed_id=breed_id, overrides=overrides, description=desc)
