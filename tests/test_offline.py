"""The page must work with the network cable pulled: nothing it loads may come from another server."""
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
OURS = ["index.html", "app.js", "viewer.js", "style.css"]


def test_our_page_files_name_no_outside_address():
    for name in OURS:
        text = (WEB / name).read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")   # an XML label, never fetched
        assert not re.search(r"https?://|//cdn|@import", text), name


def test_every_import_points_at_a_file_in_this_folder():
    for name in ["app.js", "viewer.js", "vendor/three/OrbitControls.js", "vendor/three/GLTFLoader.js", "vendor/three/BufferGeometryUtils.js"]:
        for target in re.findall(r"""^\s*(?:import|export)\s[^'"]*?from\s+['"]([^'"]+)['"]""", (WEB / name).read_text(encoding="utf-8"), flags=re.M | re.S):
            if target == "three":
                continue                                             # mapped to vendor/three/three.module.min.js in index.html
            assert target.startswith("./"), f"{name} imports {target}"
            assert ((WEB / name).parent / target).is_file(), f"{name} imports {target}, which is missing"
    assert '"three": "./vendor/three/three.module.min.js"' in (WEB / "index.html").read_text()
    assert (WEB / "vendor/three/three.module.min.js").stat().st_size > 500_000 and (WEB / "vendor/three/LICENSE").is_file()
