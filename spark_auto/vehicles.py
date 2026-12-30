"""Finds the cars in vehicles/. A car is a folder. Everything in it is optional except the folder:

  any .glb file        the 3D model. Every named object in it becomes a part you can tap
  manual/ (or loose)   repair manual pages: .pdf, .md, .txt
  vehicle.json         names, notes, jobs and trouble-code links, if you want more than what the 3D file says
"""
import json
import re
import struct
from pathlib import Path

LAYERS = [("body", "Body & Trim"), ("top", "Engine Top"), ("deep", "Engine Deep & Cooling"), ("evap", "Fuel Vapor (EVAP)"), ("elec", "Electrical & Fuses"), ("front", "Brakes, Wheels & Suspension"),
          ("rear", "Drivetrain & Frame"), ("fuel", "Exhaust & Fuel"), ("cabin", "Cabin & OBD-II"), ("other", "Everything else")]
# A first guess at where a part belongs, from its name alone. First match wins. "layer" in vehicle.json overrules it.
GUESS = [(k, re.compile(v, re.I)) for k, v in (
    ("top", r"engine.?cover|throttle|valve.?cover|spark.?plug|\bcoils?\b|ignition|injector|intake|plenum|air.?(filter|box|clean|hose)|\bmaf\b|dip.?stick|oil.?(cap|fill)|cylinder.?head|\bcam(shaft)?\b"),
    ("evap", r"evap|purge|canister|vapou?r|vent.?valve"),
    ("elec", r"battery|fuse|relay|harness|wiring|\becu\b|\becm\b|computer|\bhorn\b"),
    ("cabin", r"seat|dash|steering.?wheel|console|shifter|pedal|carpet|headliner|interior|\bobd|gauge|cabin|firewall"),
    ("body", r"hood|bonnet|door|fender|bumper|grill|roof|wind.?s(hield|creen)|glass|window|trunk|boot|tail.?gate|\bbed\b|mirror|lights?\b|lamp|quarter|panel|cowl|wiper|spoiler|skirt|paint|\bbody\b|bodywork|pillar|shell|badge|logo|liner|flare|license"),
    ("fuel", r"exhaust|muffler|cataly|tail.?pipe|header|\bo2\b|lambda|fuel|gas.?tank"),
    ("rear", r"transmission|gear.?box|drive.?shaft|prop.?shaft|axle|differential|\bdiff\b|leaf.?spring|clutch|transfer.?case|half.?shaft|\bframe\b|chassis|cross.?member|hitch"),
    ("front", r"brake|rotor|caliper|\bpads?\b|control.?arm|knuckle|strut|coil.?over|tie.?rod|steering|sway|stabili[sz]er|\bhub\b|\babs\b|suspension|spring|shock|damper|ball.?joint|wheel|tire|tyre|\brims?\b|\blug"),
    ("deep", r"radiator|coolant|cooling|\bfan\b|shroud|pump|belt|pulley|compressor|condenser|alternator|block|oil|timing|crank|engine|motor|\bhose\b|thermostat|starter|heater|piston|cylinder"),
)]
ACRONYM = re.compile(r"\b(abs|ac|obd|evap|maf|map|pcv|egr|ecu|ecm|tcm|o2|vvt|led)\b", re.I)
GENERIC = re.compile(r"^(mesh|object|node|cube|sphere|cylinder|plane|group|default|material|geometry|shape|empty|circle)[\s_.\-]*\d*$", re.I)
DTC = re.compile(r"^[PCBU][0-3][0-9A-F]{3}$|^[PCBU][0-3][0-9A-F]{0,2}\*$")
FRONTS = ("+x", "-x", "+z", "-z")


class VehicleError(ValueError):
    """The message is shown to the person as it is."""


def slug(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "part"


def pretty(name):
    """front_door_L.001 -> Front door (left)"""
    n = re.sub(r"\.\d{3}$", "", name)
    n = re.sub(r"([a-z])([A-Z])", r"\1 \2", n)
    n = re.sub(r"[_\-.\s]+", " ", n).strip()
    side = re.search(r"(?i) (l|r|lh|rh|left|right|fl|fr|rl|rr)$", n)
    if side:
        n = n[:side.start()] + {"l": " (left)", "r": " (right)", "fl": " (front left)", "fr": " (front right)", "rl": " (rear left)", "rr": " (rear right)"}[
            {"lh": "l", "left": "l", "rh": "r", "right": "r"}.get(side[1].lower(), side[1].lower())]
    n = ACRONYM.sub(lambda m: {"ac": "A/C", "obd": "OBD-II"}.get(m[0].lower(), m[0].upper()), n)
    return n[:1].upper() + n[1:]


def guess_layer(name):
    n = re.sub(r"([a-z])([A-Z])", r"\1 \2", name).replace("_", " ").replace("-", " ")
    return next((k for k, rx in GUESS if rx.search(n)), "other")


def glb_objects(path):
    """Names of the objects inside a .glb file, in order, read from its header. Only objects that have a shape."""
    try:
        with open(path, "rb") as f:
            magic, version, _ = struct.unpack("<4sII", f.read(12))
            if magic != b"glTF" or version != 2:
                raise VehicleError("%s is not a .glb file (glTF 2, binary)." % path.name)
            size, kind = struct.unpack("<I4s", f.read(8))
            if kind != b"JSON":
                raise VehicleError("%s is damaged: its header can't be read." % path.name)
            doc = json.loads(f.read(size))
    except (struct.error, ValueError) as e:
        raise e if isinstance(e, VehicleError) else VehicleError("%s is damaged: its header can't be read." % path.name)
    if {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_texture_basisu"} & set(doc.get("extensionsRequired", [])):
        raise VehicleError("%s is a compressed .glb, which this viewer can't open. Export it again with compression turned off." % path.name)
    nodes = doc.get("nodes", [])
    named = [n.get("name") or doc["meshes"][n["mesh"]].get("name") or "Object %d" % i for i, n in enumerate(nodes) if "mesh" in n]
    return list(dict.fromkeys(named))


def load(folder):
    """One car, ready for the page. Raises VehicleError with a plain sentence when the folder can't be used."""
    folder, spec, notes = Path(folder), {}, []
    f = folder / "vehicle.json"
    if f.is_file():
        try:
            spec = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            raise VehicleError("vehicle.json has a typing mistake: %s" % e)
        if not isinstance(spec, dict):
            raise VehicleError("vehicle.json must start with { and end with }.")
    problems = check(spec)
    if problems:
        raise VehicleError("vehicle.json: " + " ".join(problems[:4]))
    found = sorted(p for p in folder.rglob("*") if p.suffix.lower() == ".glb" and not p.name.startswith("."))
    model = folder / spec["model"] if spec.get("model") else found[0] if found else None
    if model and (not model.is_file() or folder.resolve() not in model.resolve().parents):
        raise VehicleError("vehicle.json names a 3D file that isn't in this folder: %s" % spec["model"])
    if len(found) > 1 and not spec.get("model"):
        notes.append("There are %d .glb files. Using %s. Name another one in vehicle.json with \"model\"." % (len(found), model.name))
    if not model and any(p.suffix.lower() in (".gltf", ".obj", ".fbx", ".stl", ".blend", ".step", ".usdz") for p in folder.rglob("*")):
        notes.append("There is a 3D file here, but not a .glb. Open it in Blender and use File > Export > glTF 2.0, format glTF Binary (.glb).")
    names = glb_objects(model) if model else []
    told, objects, parts = spec.get("parts", {}), {}, {}
    for pid, p in told.items():
        for o in p.get("objects", [pid]):
            objects[o] = pid
    for n in names:
        pid = objects.setdefault(n, slug(re.sub(r"\.\d{3}$", "", n)))
        if pid not in parts:
            t = told.get(pid, {})
            name = t.get("name") or pretty(n)
            parts[pid] = dict(id=pid, name=name, layer=t.get("layer") or guess_layer(name if t.get("name") else n), plain=t.get("plain", ""), held=t.get("held", ""), place=t.get("place", ""), words=t.get("words", []),
                              codes=t.get("codes", []), specs=t.get("specs", []), known=bool(t))
    lost = [k for k in told if k not in parts]
    if model and lost:
        notes.append("In vehicle.json but not in the 3D file: %s." % ", ".join(lost[:8]))
    if not model:                                          # no 3D file yet: the parts list still works
        parts = {k: dict(dict(id=k, name=pretty(k), layer=guess_layer(k), plain="", held="", place="", words=[], codes=[], specs=[], known=True), **{a: b for a, b in t.items() if a != "objects"}) for k, t in told.items()}
    plain = [n for n in names if GENERIC.match(n)]
    if names and len(plain) > len(names) / 2:
        notes.append("Most objects in the 3D file have no real names (like \"%s\"). Name them in Blender and each one becomes a labeled part." % plain[0])
    if names and len(names) < 5:
        notes.append("The 3D file is only %d piece%s, so there isn't much to tap or X-ray. A model split into parts works best." % (len(names), "" if len(names) == 1 else "s"))
    if parts and not any(p["layer"] == "body" for p in parts.values()):
        for p in parts.values():
            p["layer"] = "body" if p["layer"] == "other" else p["layer"]
    jobs = []
    for j in spec.get("jobs", []):
        j = dict(dict(words=[], codes=[], intro="", tools=[], watch=[], specs=[], after=""), **j)
        notes += ['Job "%s" lists a part that isn\'t there: %s.' % (j["id"], p) for p in j.get("parts", []) if p not in parts][:2]
        j["parts"] = [p for p in j.get("parts", []) if p in parts]
        j["main"] = j.get("main") if j.get("main") in parts else (j["parts"] or [None])[0]
        jobs.append(j)
    for p in parts.values():
        p["jobs"] = [j["id"] for j in jobs if p["id"] in j["parts"]]
    count = {k: sum(p["layer"] == k for p in parts.values()) for k, _ in LAYERS}
    return dict(id=folder.name, name=spec.get("name") or pretty(folder.name), about=spec.get("about", ""), kind=spec.get("kind", "car"), demo=bool(spec.get("demo")), front=spec.get("front", ""), note=spec.get("note", ""),
                model=str(model.relative_to(folder)).replace("\\", "/") if model else None, stamp=int(model.stat().st_mtime) if model else 0, objects=objects, parts=list(parts.values()), jobs=jobs,
                layers=[dict(id=k, name=n, count=count[k]) for k, n in LAYERS if count[k]], notes=notes, has_spec=bool(spec))


def check(spec):
    """Every mistake in a vehicle.json, as plain sentences."""
    out = []
    if not isinstance(spec.get("parts", {}), dict):
        return ['"parts" must be a list of names inside { }.']
    if spec.get("front") and spec["front"] not in FRONTS:
        out.append('"front" must be one of %s.' % ", ".join(FRONTS))
    layers = [k for k, _ in LAYERS]
    for pid, p in spec.get("parts", {}).items():
        if not isinstance(p, dict):
            out.append('Part "%s" must be inside { }.' % pid)
            continue
        if p.get("layer") and p["layer"] not in layers:
            out.append('Part "%s": layer must be one of %s.' % (pid, ", ".join(layers)))
        out += ['Part "%s": "%s" is not a trouble code.' % (pid, c) for c in p.get("codes", []) if not DTC.match(str(c))]
        out += ['Part "%s": every spec needs "what", "value" and "source".' % pid for s in p.get("specs", []) if not (isinstance(s, dict) and s.get("what") and s.get("value") and s.get("source"))][:1]
    ids = set()
    for j in spec.get("jobs", []) if isinstance(spec.get("jobs", []), list) else []:
        if not isinstance(j, dict) or not j.get("id") or not j.get("title") or not j.get("steps"):
            out.append('Every job needs an "id", a "title" and "steps".')
            continue
        if j["id"] in ids:
            out.append('Two jobs are called "%s".' % j["id"])
        ids.add(j["id"])
        out += ['Job "%s": every step needs a "title" and a list of "items".' % j["id"] for s in j["steps"] if not (isinstance(s, dict) and s.get("title") and isinstance(s.get("items"), list))][:1]
        out += ['Job "%s": every spec needs "what", "value" and "source".' % j["id"] for s in j.get("specs", []) if not (isinstance(s, dict) and s.get("what") and s.get("value") and s.get("source"))][:1]
    return out


def folders(root):
    root = Path(root)
    return sorted((p for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))), key=lambda p: p.name) if root.is_dir() else []


def code_parts(car, code):
    """Parts a trouble code points at. "P044*" in a part's list covers the whole family; an exact match comes first."""
    exact = [p["id"] for p in car["parts"] if code in p["codes"]]
    return exact or [p["id"] for p in car["parts"] if any(c.endswith("*") and code.startswith(c[:-1]) for c in p["codes"])]
