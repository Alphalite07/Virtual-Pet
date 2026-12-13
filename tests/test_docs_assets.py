"""Static-site and documentation integrity checks.

Every local asset referenced by docs/index.html (including the web sprite
manifest) and by README.md must exist on disk.  The site must stay a
zero-build static page with its live sandbox hooks present.
"""
import json, os, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")


def _local(ref):
    ref = ref.strip()
    if not ref or ref.startswith(("http://", "https://", "//", "#", "mailto:", "data:")):
        return None
    return ref.split("#", 1)[0].split("?", 1)[0]


def test_index_html_asset_paths_exist():
    html = open(os.path.join(DOCS, "index.html"), encoding="utf-8").read()
    markup = re.sub(r"<script[\s\S]*?</script>", "", html)
    refs = re.findall(r'(?:src|href)="([^"]+)"', markup)
    missing = []
    for ref in refs:
        rel = _local(ref)
        if rel and not os.path.exists(os.path.join(DOCS, rel)):
            missing.append(ref)
    assert not missing, f"broken asset paths in docs/index.html: {missing}"


def test_index_manifest_and_every_sheet_exist():
    html = open(os.path.join(DOCS, "index.html"), encoding="utf-8").read()
    assert "web_pets/pets.json" in html
    manifest_path = os.path.join(DOCS, "web_pets", "pets.json")
    assert os.path.exists(manifest_path)
    pets = json.load(open(manifest_path, encoding="utf-8"))
    assert len(pets) == 14
    names = {p["name"] for p in pets}
    assert "Baby T-Rex" in names and "Pink Axolotl" in names
    for p in pets:
        for key in ("src", "thumb"):
            path = os.path.join(DOCS, p[key])
            assert os.path.exists(path), f"{p['id']} missing {p[key]}"
            assert os.path.getsize(path) > 500, f"{p['id']} {key} too small"
            # document-relative, so the page works from file:// and Pages
            assert p[key].startswith("./web_pets/")
        assert p["states"]["idle"]["frames"] == 4
        assert p["states"]["walk"]["frames"] == 4
        assert p["states"]["sleep"]["row"] == 2


def test_manifest_js_mirror_matches_json():
    js_path = os.path.join(DOCS, "web_pets", "pets.js")
    assert os.path.exists(js_path)
    js = open(js_path, encoding="utf-8").read()
    assert "window.VPET_MANIFEST" in js
    data = js.split("=", 1)[1].strip().rstrip(";")
    pets = json.load(open(os.path.join(DOCS, "web_pets", "pets.json"),
                          encoding="utf-8"))
    assert json.loads(data) == pets
    html = open(os.path.join(DOCS, "index.html"), encoding="utf-8").read()
    # the script mirror must load before the sandbox script
    assert html.index('src="./web_pets/pets.js"') < html.index("window.VPET_MANIFEST")
    assert os.path.exists(os.path.join(DOCS, ".nojekyll"))


def test_readme_assets_and_live_demo_link():
    readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
    assert "https://alphalite07.github.io/Virtual-Pet/" in readme
    refs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme)
    refs += re.findall(r'<img[^>]+src="([^"]+)"', readme)
    missing = [r for r in refs if _local(r) and
               not os.path.exists(os.path.join(ROOT, _local(r).replace("/", os.sep)))]
    assert not missing, f"broken images in README.md: {missing}"
    assert "docs/showcase.png" in readme
    assert "docs/hub_light.png" in readme
    assert "docs/hub_dark.png" in readme
    assert "docs/pets_gallery.png" in readme
    assert "docs/logo.png" in readme


def test_no_stale_screenshots_left_in_docs():
    allowed = {"index.html", "logo.png", "showcase.png", "hub_light.png",
               "hub_dark.png", "pets_gallery.png", "web_pets", ".nojekyll"}
    assert set(os.listdir(DOCS)) == allowed


def test_index_has_live_sandbox_and_page_hooks():
    html = open(os.path.join(DOCS, "index.html"), encoding="utf-8").read()
    for needle in ('canvas id="stage"', "requestAnimationFrame", "pets.json",
                   "pets.js", "VPET_MANIFEST",
                   "throwBall", "toggleLaser", "confused", "localStorage",
                   "releases/latest", "github.com/Alphalite07/Virtual-Pet"):
        assert needle in html, needle
    # only the local manifest script: no external JS/CSS dependencies
    scripts = re.findall(r'<script[^>]*src="([^"]+)"', html)
    assert scripts == ["./web_pets/pets.js"], scripts
    assert '<link rel="stylesheet"' not in html
    assert "cdn." not in html
    # no pixel reads, so file:// never hits a tainted-canvas error
    assert "getImageData" not in html
