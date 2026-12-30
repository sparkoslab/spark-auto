import json
import re

import pytest
from conftest import ROOT, box_glb, pdf
from spark_auto import vehicles
from spark_auto.manual import Manual, cite


def test_demo_truck_is_whole():
    c = vehicles.load(ROOT / "vehicles" / "demo-pickup")
    ids = {p["id"] for p in c["parts"]}
    assert len(ids) > 200 and not c["notes"] and c["demo"]
    assert vehicles.code_parts(c, "P0441")[0] == "purge_valve" and {"hood", "engine_cover", "obd_port", "wheel_fl"} <= ids
    for j in c["jobs"]:
        assert j["main"] in ids and j["steps"] and any("made up" in w for w in j["watch"])


def test_every_demo_number_is_in_the_demo_manual():
    text = (ROOT / "vehicles/demo-pickup/manual/demo_service_notes.md").read_text()
    c = vehicles.load(ROOT / "vehicles" / "demo-pickup")
    for s in [s for x in c["parts"] + c["jobs"] for s in x["specs"]]:
        for n in re.findall(r"[\d./]+ (?:in-lb|ft-lb|quarts)", s["value"]):
            assert n in text, s


def test_a_bare_glb_is_enough(tmp_path):
    f = tmp_path / "Old_Wagon"
    f.mkdir()
    box_glb(f / "x.glb", [("Hood", (0, 1, 2), (1, .1, 1)), ("brakeRotor_FL", (1, .4, 1.5), (.1, .4, .4)), (None, (0, 0, 0), (1, 1, 1))])
    c = vehicles.load(f)
    assert c["name"] == "Old Wagon" and [p["name"] for p in c["parts"]] == ["Hood", "Brake Rotor (front left)", "Object 2"]
    assert [p["layer"] for p in c["parts"]] == ["body", "front", "other"]


def test_mistakes_are_said_in_words(tmp_path):
    (tmp_path / "vehicle.json").write_text('{"parts": {"a": {"layer": "nope", "codes": ["X1"], "specs": [{"what": "bolt", "value": "9"}]}}}')
    with pytest.raises(vehicles.VehicleError, match="layer must be one of.*not a trouble code.*source"):
        vehicles.load(tmp_path)
    (tmp_path / "vehicle.json").write_text("{oops")
    with pytest.raises(vehicles.VehicleError, match="typing mistake"):
        vehicles.load(tmp_path)
    (tmp_path / "vehicle.json").write_text("{}")
    (tmp_path / "bad.glb").write_bytes(b"not a model at all")
    with pytest.raises(vehicles.VehicleError, match="not a .glb"):
        vehicles.load(tmp_path)


def test_manual_text_and_pdf(tmp_path):
    pytest.importorskip("pypdf")
    f = tmp_path / "car"
    f.mkdir()
    pdf(f / "shop manual.pdf", [["Contents"], ["Wheel bearing replacement", "Remove the axle nut and the hub bolts."], ["Alternator", "Alternator mounting bolt torque: 41 ft-lb."]])
    (f / "notes.txt").write_text("Coolant type: green. Capacity 7 quarts.")
    m = Manual(f, tmp_path / "i.json")
    m.refresh(wait=True)
    assert cite(m.search("how tight is the alternator bolt", 3, True)[0]) == "shop manual.pdf, page 3"
    assert cite(m.search("coolant capacity")[0]) == "notes.txt" and not m.search("zzz")
    again = Manual(f, tmp_path / "i.json")                  # the second start reads the kept index
    again.refresh(wait=True)
    assert len(again.chunks) == len(m.chunks) > 2
    (f / "notes.txt").write_text("Changed: use orange coolant.")
    m.refresh(wait=True)
    assert "orange" in m.search("coolant")[0]["text"]


def test_a_scanned_manual_says_so(tmp_path):
    pytest.importorskip("pypdf")
    pdf(tmp_path / "scan.pdf", [[]])
    m = Manual(tmp_path, tmp_path / "out" / "i.json")
    m.refresh(wait=True)
    assert "OCR" in m.summary()["files"][0]["problem"]


def test_code_list():
    codes = json.loads((ROOT / "data/dtc_generic.json").read_text())["codes"]
    assert len(codes) > 90 and codes["P0441"]["severity"] == "low" and codes["P0301"]["severity"] == "high"
    for k, v in codes.items():
        assert re.fullmatch(r"[PCBU]\d[0-9A-F]{3}", k) and v["title"] and v["meaning"] and v["check_first"] and v["severity"] in ("low", "medium", "high")
