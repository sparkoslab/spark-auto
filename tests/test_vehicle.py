import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from spark_auto.vehicle import VehicleError, check_vehicle, glb_node_names, load_vehicle

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "data" / "vehicles" / "demo-pickup"


@pytest.fixture(scope="module")
def demo():
    return load_vehicle(DEMO)


def test_demo_vehicle_loads_clean(demo):
    assert check_vehicle(demo, DEMO) == []
    assert len(demo["parts"]) >= 40 and demo["model"]["type"] == "primitives"
    assert sum(1 for p in demo["parts"] if p.get("hinge")) == 1          # the hood
    assert any(p.get("xray") for p in demo["parts"])


def test_every_demo_number_says_it_is_a_placeholder(demo):
    specs = [s for p in demo["parts"] for s in p.get("specs", [])]
    assert specs and all("demo placeholder" in s["source"] for s in specs)


def test_every_code_on_a_demo_part_has_a_description(demo, settings):
    table = json.loads(settings.dtc_file.read_text())["codes"]
    for part in demo["parts"]:
        for code in part.get("dtcs", []):
            if code.endswith("*"):
                assert any(k.startswith(code[:-1]) for k in table), code
            else:
                assert code in table, code


@pytest.mark.parametrize("change,expect", [
    (lambda d: d["parts"][0].pop("name"), "needs a name"),
    (lambda d: d["parts"][1].update(id=d["parts"][0]["id"]), "used twice"),
    (lambda d: d["parts"][0].update(id="Bad Id"), "lowercase"),
    (lambda d: d["parts"][0].update(group="nope"), 'not in "groups"'),
    (lambda d: d["parts"][0]["shapes"][0].update(size=[1, 2]), "needs \"size\" with 3"),
    (lambda d: d["parts"][0]["shapes"][0].update(type="cone"), "shape type must be"),
    (lambda d: d["parts"][0].update(explode=[1, 2]), '"explode" must be'),
    (lambda d: d["parts"][0].update(hinge={"pivot": [0, 0, 0]}), '"hinge" needs'),
    (lambda d: d["parts"][0].update(specs=[{"label": "Bolt", "value": "10 ft-lb"}]), "where the number came from"),
    (lambda d: d["parts"][0].update(dtcs=["P04"]), "not a trouble code"),
    (lambda d: d["model"].update(type="obj"), '"model.type" must be'),
    (lambda d: d.update(parts=[]), "at least one part"),
])
def test_mistakes_are_caught_with_a_plain_sentence(demo, change, expect):
    data = copy.deepcopy(demo)
    change(data)
    assert any(expect in p for p in check_vehicle(data, DEMO)), check_vehicle(data, DEMO)


def test_missing_or_broken_manifest(tmp_path):
    with pytest.raises(VehicleError, match="No vehicle.json"):
        load_vehicle(tmp_path)
    (tmp_path / "vehicle.json").write_text("{ not json")
    with pytest.raises(VehicleError, match="not valid JSON"):
        load_vehicle(tmp_path)


def test_glb_tool_makes_a_vehicle_that_loads(tmp_path, demo):
    out = tmp_path / "glb"
    run = subprocess.run([sys.executable, str(ROOT / "tools" / "make_demo_glb.py"), str(DEMO), str(out)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    glb = load_vehicle(out)
    assert glb["model"] == {"type": "glb", "file": "model.glb"}
    assert sorted(glb_node_names(out / "model.glb")) == sorted(p["id"] for p in demo["parts"])
    assert all(p["mesh"] == p["id"] and "shapes" not in p for p in glb["parts"])
    check = subprocess.run([sys.executable, str(ROOT / "tools" / "check_vehicle.py"), str(out)], capture_output=True, text=True)
    assert check.returncode == 0 and "vehicle.json is good" in check.stdout


def test_glb_part_pointing_at_a_missing_node_is_caught(tmp_path):
    out = tmp_path / "glb"
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_demo_glb.py"), str(DEMO), str(out)], check=True, capture_output=True)
    data = json.loads((out / "vehicle.json").read_text())
    data["parts"][0]["mesh"] = "no-such-node"
    assert any('no node named "no-such-node"' in p for p in check_vehicle(data, out))
    (out / "model.glb").write_bytes(b"not a glb file at all")
    assert any("not a glTF 2 binary" in p for p in check_vehicle(data, out))
