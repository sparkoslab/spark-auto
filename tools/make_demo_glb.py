#!/usr/bin/env python3
"""Turn a vehicle built from simple shapes into a vehicle that uses a .glb model file.

    python tools/make_demo_glb.py data/vehicles/demo-pickup data/vehicles/demo-pickup-glb

It writes model.glb (one named node per part) and a vehicle.json whose parts point at
those nodes with "mesh". Use the result as a worked example of the .glb layout, and to
check that the .glb path works on your machine. Standard library only.
"""
from __future__ import annotations

import json
import math
import struct
import sys
from pathlib import Path


def _rotate(v, rot):
    """Rotate by [x, y, z] degrees, the same order the viewer uses (Z, then Y, then X)."""
    x, y, z = v
    rx, ry, rz = (math.radians(a) for a in rot)
    x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    return (x, y, z)


def _box(size):
    sx, sy, sz = (s / 2 for s in size)
    pos, nor, idx = [], [], []
    for axis in range(3):
        for sign in (1, -1):
            n = [0, 0, 0]; n[axis] = sign
            u, w = (axis + 1) % 3, (axis + 2) % 3
            base = len(pos)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = [0, 0, 0]; p[axis] = sign; p[u] = a; p[w] = b
                pos.append((p[0] * sx, p[1] * sy, p[2] * sz)); nor.append(tuple(n))
            idx += [base, base + 1, base + 2, base, base + 2, base + 3] if sign > 0 else [base, base + 2, base + 1, base, base + 3, base + 2]
    return pos, nor, idx


def _cylinder(size, seg=28):
    r, h = size[0], size[1] / 2
    pos, nor, idx = [], [], []
    for i in range(seg + 1):
        a = 2 * math.pi * i / seg
        c, s = math.cos(a), math.sin(a)
        pos += [(r * c, h, r * s), (r * c, -h, r * s)]; nor += [(c, 0, s), (c, 0, s)]
    for i in range(seg):
        a = i * 2
        idx += [a, a + 2, a + 1, a + 1, a + 2, a + 3]
    for y, ny in ((h, 1), (-h, -1)):
        center = len(pos); pos.append((0, y, 0)); nor.append((0, ny, 0))
        for i in range(seg + 1):
            a = 2 * math.pi * i / seg
            pos.append((r * math.cos(a), y, r * math.sin(a))); nor.append((0, ny, 0))
        for i in range(seg):
            idx += [center, center + 2 + i, center + 1 + i] if ny > 0 else [center, center + 1 + i, center + 2 + i]
    return pos, nor, idx


def _sphere(size, seg=24, rings=14):
    r = size[0]
    pos, nor, idx = [], [], []
    for j in range(rings + 1):
        t = math.pi * j / rings
        for i in range(seg + 1):
            a = 2 * math.pi * i / seg
            n = (math.sin(t) * math.cos(a), math.cos(t), math.sin(t) * math.sin(a))
            pos.append((n[0] * r, n[1] * r, n[2] * r)); nor.append(n)
    for j in range(rings):
        for i in range(seg):
            a, b = j * (seg + 1) + i, (j + 1) * (seg + 1) + i
            idx += [a, a + 1, b, b, a + 1, b + 1]
    return pos, nor, idx


def _linear(hex_color):
    def channel(v):
        v /= 255
        return round(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4, 5)
    h = hex_color.lstrip("#")
    return [channel(int(h[i:i + 2], 16)) for i in (0, 2, 4)] + [1.0]


def build(source: Path, out: Path) -> dict:
    doc = json.loads((source / "vehicle.json").read_text(encoding="utf-8"))
    if doc["model"]["type"] != "primitives":
        raise SystemExit("The source vehicle must be built from simple shapes (model.type = primitives).")
    group_color = {g["id"]: g.get("color", "#8a93a3") for g in doc.get("groups", [])}
    blob = bytearray()
    gltf = {"asset": {"version": "2.0", "generator": "spark-auto make_demo_glb"}, "scene": 0, "scenes": [{"nodes": []}],
            "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [], "buffers": []}
    materials: dict[str, int] = {}

    def view(data: bytes, target: int) -> int:
        while len(blob) % 4:
            blob.append(0)
        gltf["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
        blob.extend(data)
        return len(gltf["bufferViews"]) - 1

    def accessor(values, kind, component, target, bounds=False) -> int:
        flat = [x for v in values for x in v] if kind != "SCALAR" else values
        entry = {"bufferView": view(struct.pack(f"<{len(flat)}{'f' if component == 5126 else 'I'}", *flat), target),
                 "componentType": component, "count": len(values), "type": kind}
        if bounds:
            entry["min"] = [min(v[i] for v in values) for i in range(3)]
            entry["max"] = [max(v[i] for v in values) for i in range(3)]
        gltf["accessors"].append(entry)
        return len(gltf["accessors"]) - 1

    triangles = 0
    for part in doc["parts"]:
        by_color: dict[str, tuple[list, list, list]] = {}
        for shape in part.pop("shapes"):
            pos, nor, idx = {"box": _box, "cylinder": _cylinder, "sphere": _sphere}[shape["type"]](shape["size"])
            rot, at = shape.get("rot", [0, 0, 0]), shape["pos"]
            pos = [tuple(c + o for c, o in zip(_rotate(p, rot), at)) for p in pos]
            nor = [_rotate(n, rot) for n in nor]
            p_all, n_all, i_all = by_color.setdefault(shape.get("color") or group_color.get(part.get("group"), "#8a93a3"), ([], [], []))
            i_all += [i + len(p_all) for i in idx]; p_all += pos; n_all += nor
        primitives = []
        for color, (pos, nor, idx) in by_color.items():
            if color not in materials:
                materials[color] = len(gltf["materials"])
                gltf["materials"].append({"name": color, "pbrMetallicRoughness": {"baseColorFactor": _linear(color), "metallicFactor": 0.45, "roughnessFactor": 0.5}})
            primitives.append({"attributes": {"POSITION": accessor(pos, "VEC3", 5126, 34962, True), "NORMAL": accessor(nor, "VEC3", 5126, 34962)},
                               "indices": accessor(idx, "SCALAR", 5125, 34963), "material": materials[color]})
            triangles += len(idx) // 3
        gltf["meshes"].append({"name": part["id"], "primitives": primitives})
        gltf["scenes"][0]["nodes"].append(len(gltf["nodes"]))
        gltf["nodes"].append({"name": part["id"], "mesh": len(gltf["meshes"]) - 1})
        part["mesh"] = part["id"]

    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"].append({"byteLength": len(blob)})
    header = json.dumps(gltf, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "model.glb", "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(header) + 8 + len(blob)))
        f.write(struct.pack("<I4s", len(header), b"JSON") + header)
        f.write(struct.pack("<I4s", len(blob), b"BIN\x00") + bytes(blob))
    doc["model"] = {"type": "glb", "file": "model.glb"}
    doc["vehicle"]["name"] += " (GLB)"
    (out / "vehicle.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return {"parts": len(doc["parts"]), "triangles": triangles, "bytes": (out / "model.glb").stat().st_size}


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    print(build(Path(sys.argv[1]), Path(sys.argv[2])))
