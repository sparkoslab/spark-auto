"""Loads and checks a vehicle folder: vehicle.json, plus an optional .glb model beside it."""
from __future__ import annotations

import json
import re
import struct
from pathlib import Path

SHAPES = {"box": 3, "cylinder": 2, "sphere": 1}   # shape type -> how many numbers "size" needs
_ID = re.compile(r"^[a-z0-9][a-z0-9_\-]*$")
_DTC = re.compile(r"^[PCBU][0-3][0-9A-F]{0,3}\*$|^[PCBU][0-3][0-9A-F]{3}$")


class VehicleError(ValueError):
    pass


def _vec(value, n: int) -> bool:
    return isinstance(value, list) and len(value) == n and all(isinstance(x, (int, float)) for x in value)


def glb_node_names(path: Path) -> list[str]:
    """Names of the nodes inside a .glb file, read straight from its JSON header."""
    with open(path, "rb") as f:
        magic, version, _length = struct.unpack("<4sII", f.read(12))
        if magic != b"glTF" or version != 2:
            raise VehicleError(f"{path.name} is not a glTF 2 binary (.glb) file")
        chunk_len, chunk_type = struct.unpack("<I4s", f.read(8))
        if chunk_type != b"JSON":
            raise VehicleError(f"{path.name}: the first block is not the JSON header")
        doc = json.loads(f.read(chunk_len))
    return [n["name"] for n in doc.get("nodes", []) if n.get("name")]


def check_vehicle(data: dict, folder: Path | None = None) -> list[str]:
    """Every problem found, as plain sentences. An empty list means the vehicle is good to load."""
    problems: list[str] = []
    if not isinstance(data.get("vehicle"), dict) or not data["vehicle"].get("name"):
        problems.append('"vehicle" needs a "name".')
    model = data.get("model") or {}
    kind = model.get("type")
    if kind not in ("primitives", "glb"):
        problems.append('"model.type" must be "primitives" or "glb".')
    node_names = None
    if kind == "glb":
        if not model.get("file"):
            problems.append('"model.file" must name the .glb file.')
        elif folder is not None:
            glb = folder / model["file"]
            if not glb.is_file():
                problems.append(f'Model file {model["file"]} is not in the vehicle folder.')
            else:
                try:
                    node_names = set(glb_node_names(glb))
                except (VehicleError, ValueError, struct.error) as e:
                    problems.append(str(e))
    groups = {g.get("id") for g in data.get("groups", []) if isinstance(g, dict)}
    parts = data.get("parts")
    if not isinstance(parts, list) or not parts:
        return problems + ['"parts" must be a list with at least one part.']
    seen = set()
    for n, part in enumerate(parts):
        pid = part.get("id")
        where = f'Part {n + 1} ("{pid}")'
        if not isinstance(pid, str) or not _ID.match(pid):
            problems.append(f"{where}: id must be lowercase letters, digits, - or _.")
        elif pid in seen:
            problems.append(f"{where}: id is used twice.")
        seen.add(pid)
        if not part.get("name"):
            problems.append(f"{where}: needs a name.")
        if part.get("group") and part["group"] not in groups:
            problems.append(f'{where}: group "{part["group"]}" is not in "groups".')
        if kind == "primitives":
            shapes = part.get("shapes")
            if not isinstance(shapes, list) or not shapes:
                problems.append(f'{where}: needs "shapes" (a list) when the model is built from primitives.')
            for shape in shapes or []:
                need = SHAPES.get(shape.get("type"))
                if need is None:
                    problems.append(f'{where}: shape type must be one of {", ".join(SHAPES)}.')
                elif not _vec(shape.get("size"), need):
                    problems.append(f'{where}: a {shape["type"]} needs "size" with {need} number(s).')
                if not _vec(shape.get("pos"), 3):
                    problems.append(f'{where}: every shape needs "pos" [x, y, z].')
                if "rot" in shape and not _vec(shape["rot"], 3):
                    problems.append(f'{where}: "rot" must be [x, y, z] in degrees.')
        if kind == "glb":
            meshes = part.get("mesh")
            meshes = [meshes] if isinstance(meshes, str) else meshes
            if not isinstance(meshes, list) or not meshes or not all(isinstance(m, str) for m in meshes):
                problems.append(f'{where}: needs "mesh", the node name (or list of names) in the .glb file.')
            elif node_names is not None:
                for m in meshes:
                    if m not in node_names:
                        problems.append(f'{where}: the .glb file has no node named "{m}".')
        aliases = part.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(a, str) and a.strip() for a in aliases):
            problems.append(f'{where}: "aliases" must be a list of other names for the part.')
        if "explode" in part and not _vec(part["explode"], 3):
            problems.append(f'{where}: "explode" must be [x, y, z].')
        hinge = part.get("hinge")
        if hinge is not None and not (_vec(hinge.get("pivot"), 3) and _vec(hinge.get("axis"), 3)
                                      and isinstance(hinge.get("angle"), (int, float))):
            problems.append(f'{where}: "hinge" needs "pivot" [x, y, z], "axis" [x, y, z] and "angle" in degrees.')
        for spec in part.get("specs", []):
            if not (spec.get("label") and spec.get("value") and spec.get("source")):
                problems.append(f'{where}: every spec needs "label", "value" and "source" (where the number came from).')
        for code in part.get("dtcs", []):
            if not isinstance(code, str) or not _DTC.match(code.upper()):
                problems.append(f'{where}: "{code}" is not a trouble code (like P0441) or a prefix (like P030*).')
    return problems


def load_vehicle(folder: Path) -> dict:
    folder = Path(folder)
    manifest = folder / "vehicle.json"
    if not manifest.is_file():
        raise VehicleError(f"No vehicle.json in {folder}")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise VehicleError(f"vehicle.json is not valid JSON: {e}") from e
    problems = check_vehicle(data, folder)
    if problems:
        raise VehicleError("vehicle.json has problems:\n- " + "\n- ".join(problems))
    return data
