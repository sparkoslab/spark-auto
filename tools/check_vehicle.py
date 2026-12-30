#!/usr/bin/env python3
"""Checks a car's folder and says what Spark Auto will make of it.   python3 tools/check_vehicle.py vehicles/my-car"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from spark_auto.manual import Manual  # noqa: E402
from spark_auto.vehicles import VehicleError, load  # noqa: E402

if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
    sys.exit(__doc__.split("   ")[-1])
folder = Path(sys.argv[1]).resolve()
try:
    car = load(folder)
except VehicleError as e:
    sys.exit("PROBLEM  %s" % e)
print("%s\n  3D model: %s\n  parts:    %d" % (car["name"], car["model"] or "none", len(car["parts"])))
for l in car["layers"]:
    print("    %-30s %s" % (l["name"], ", ".join(p["name"] for p in car["parts"] if p["layer"] == l["id"])[:100]))
print("  jobs:     %d" % len(car["jobs"]))
with tempfile.TemporaryDirectory() as tmp:
    m = Manual(folder, Path(tmp) / "index.json")
    m.refresh(wait=True)
    s = m.summary()
print("  manual:   %d file%s" % (len(s["files"]), "" if len(s["files"]) == 1 else "s"))
for f in s["files"]:
    print("    %-30s %s" % (f["name"], f["problem"] or "%d pages, %d pieces of text" % (f["pages"] or 1, f["pieces"])))
for n in car["notes"]:
    print("  NOTE  %s" % n)
