#!/usr/bin/env python3
"""Check a vehicle folder before you load it, and list the node names inside its .glb file.

    python tools/check_vehicle.py data/vehicles/my-truck
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spark_auto.vehicle import check_vehicle, glb_node_names  # noqa: E402


def main(folder: Path) -> int:
    manifest = folder / "vehicle.json"
    glbs = sorted(folder.glob("*.glb"))
    for glb in glbs:
        names = glb_node_names(glb)
        print(f"{glb.name}: {len(names)} named nodes")
        for name in names:
            print("   ", name)
    if not manifest.is_file():
        print(f"\nNo vehicle.json in {folder} yet. Use the node names above as the \"mesh\" value of each part.")
        return 1
    data = json.loads(manifest.read_text(encoding="utf-8"))
    problems = check_vehicle(data, folder)
    if problems:
        print(f"\n{len(problems)} problem(s) in vehicle.json:")
        for p in problems:
            print("  -", p)
        return 1
    used = {m for part in data["parts"] for m in ([part["mesh"]] if isinstance(part.get("mesh"), str) else part.get("mesh", []))}
    spare = [n for glb in glbs for n in glb_node_names(glb) if n not in used] if data["model"]["type"] == "glb" else []
    print(f"\nvehicle.json is good: {len(data['parts'])} parts.")
    if spare:
        print(f"{len(spare)} node(s) in the model are not linked to a part (they still show, but cannot be tapped):")
        for n in spare:
            print("   ", n)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
