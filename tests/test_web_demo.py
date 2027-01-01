"""The browser demo: it builds from today's files, and its JavaScript answers are the same as the real server's."""
import json
import random
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import ROOT

pytest.importorskip("numpy")
pytest.importorskip("PIL")
sys.path.insert(0, str(ROOT / "tools/web_demo"))
import build  # noqa: E402

NODE = shutil.which("node")
RUN = """
const fs = require("fs"), vm = require("vm"), [, , dir, asks] = process.argv, src = fs.readFileSync(dir + "/app.js", "utf8"), zlib = require("zlib");
let now = 1000; const box = {Response, URL, TextDecoder, Blob, performance: {now: () => now}, console};
vm.runInNewContext(src.slice(0, src.indexOf("const $ = (s, r = document)")) + "\\nthis.DEMO = DEMO;", box);
(async () => {
  const out = [];
  for (const [path, body, wait] of JSON.parse(fs.readFileSync(asks))) { now += wait || 0; const r = await box.DEMO.ask(path, body ? {body: JSON.stringify(body)} : {}); out.push([r.status, await r.text()]); }
  const glb = new Uint8Array(box.DEMO.unpack(new Uint8Array(zlib.gunzipSync(fs.readFileSync(dir + "/truck.bin"))))); fs.writeFileSync(dir + "/../again.glb", glb);
  fs.writeFileSync(dir + "/../out.json", JSON.stringify(out));
})();
"""


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    return build.build(tmp_path_factory.mktemp("demo") / "auto")


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    s = build.serve(tmp_path_factory.mktemp("server"))
    yield s
    s.scanner.stop()
    s.shutdown()
    s.server_close()


def server_says(s, path, body):
    r = urllib.request.Request(s.url + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r) as x:
            return x.status, x.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def questions(s):
    """Codes, parts, jobs, complaints and nonsense, in the words people use."""
    rnd, car, codes = random.Random(440), s.garage.car(), list(s.codes)
    names, titles = [p["name"] for p in car["parts"]], [j["title"] for j in car["jobs"]]
    words = sorted({w for t in [c["title"] + " " + c["meaning"] for c in s.codes.values()] + [p["plain"] for p in car["parts"]] + [h[2] for h in s.garage.manual().chunks] for w in t.split()})
    q = codes + names + titles + ["PO441", "p 0303", "0420", "0999", "P0441 and P0300?", "xP0441", "P04411", "U0100 C0035 B1234", "P1234", "P3456", "p34ab", "", "  ", "?", "hasOwnProperty constructor", "__proto__", "what is the oil capacity?", "how tight are the lug nuts?", "is it safe to drive", "what's wrong with my car?",
                                 "Check engine light is on", "Shaking at idle", "Squealing brakes", "Won't start", "Gas smell", "it's overheating", "battery light came on", "12 volt", "anti-seize", "50/50 coolant", "P0441 gas cap", "Here's my scan. What's wrong, what do I check first, and can I drive it?"]
    q += ["how do I replace the " + n.lower() for n in names[::4]] + ["where is the %s?" % n.lower() for n in names[::5]] + ["how tight is the %s bolt" % n.lower() for n in names[::6]] + ["can I drive with %s?" % c for c in codes[::5]]
    return q + [" ".join(rnd.sample(words, rnd.randint(1, 6))) for _ in range(900)]


@pytest.mark.skipif(not NODE, reason="node isn't installed")
def test_same_answers_as_the_server(made, real, tmp_path):
    qs, asks = questions(real), []
    for q in qs:
        asks += [("/api/lookup?q=" + urllib.parse.quote(q), None), ("/api/pages?q=" + urllib.parse.quote(q), None), ("/api/chat", dict(question=q))]
    asks += [("/api/code?id=" + c, None) for c in list(real.codes) + ["P0999", "P1234", "P2BCD", "P3400", "B0001", "C1234", "U3FFF", "hello", "p0441", ""]]
    car = real.garage.car()
    asks += [("/api/chat", dict(question="how tight?", part=p["id"], name=p["name"])) for p in car["parts"]] + [("/api/chat", dict(question="what do I check first?", job=j["id"])) for j in car["jobs"]] + [("/api/chat", dict(question="can I drive it?", code=c)) for c in real.codes]
    asks += [("/api/chat", dict(question="how tight?", history=[dict(role="user", text="replace the spark plugs"), dict(role="spark", text="ok")]))]
    asks += [("/api/my-codes", None), ("/api/garage", None)]
    first = len(asks)
    asks += [("/api/scan/start", dict(demo=True)), ("/api/scan", None, 1500), ("/api/my-codes", None)] + [("/api/chat", dict(question=q)) for q in ("what's wrong with my car?", "check engine light is on", "P0300", "smog check")]
    (tmp_path / "asks.json").write_text(json.dumps(asks))
    (tmp_path / "run.js").write_text(RUN)
    subprocess.run([NODE, str(tmp_path / "run.js"), str(made), str(tmp_path / "asks.json")], check=True, timeout=120)
    got, bad = json.loads((made.parent / "out.json").read_text()), []

    def plain(path, text):      # the only answers that are meant to differ: the note under a chat answer, and two sentences about what isn't in the demo
        if path == "/api/chat" and text.startswith("data: "):
            ev = [json.loads(x[6:]) for x in text.strip().split("\n\n")]
            assert ev[-1].pop("note")
            return [dict(e, text=e["text"].replace("Open Scan, plug in your scanner or tap Try the demo", "Open Scan and tap Try the demo")) if "text" in e else e for e in ev]
        d = json.loads(text)
        d.pop("folder", None)
        return d
    with ThreadPoolExecutor(12) as pool:      # before the scan, order doesn't matter
        wanted = list(pool.map(lambda x: server_says(real, x[0], x[1]), asks[:first]))
    for n, ((path, body, *_), (status, text)) in enumerate(zip(asks, got)):
        if path == "/api/scan":      # let the real one finish its first read
            while json.loads(server_says(real, path, None)[1])["state"] == "connecting":
                time.sleep(.05)
        want = wanted[n] if n < first else server_says(real, path, body)
        a, b = plain(path, text), plain(path, want[1])
        if path.startswith("/api/scan"):
            if a["state"] == "live":
                assert a["scan"] == b["scan"] and a["ready"] == b["ready"] and a["live"] in [f["live"] for f in build.scan()["frames"]]
            continue
        if (status, a) != (want[0], b):
            bad.append((path, body, a, b))
    assert not bad, "%d of %d differ. First: %s" % (len(bad), len(asks), bad[0])
    assert len(got) == len(asks) > first > 3000


@pytest.mark.skipif(not NODE, reason="node isn't installed")
def test_truck_comes_back_whole(made, tmp_path):
    import numpy as np
    (tmp_path / "asks.json").write_text("[]")
    (tmp_path / "run.js").write_text(RUN)
    subprocess.run([NODE, str(tmp_path / "run.js"), str(made), str(tmp_path / "asks.json")], check=True, timeout=120)
    a, b = (ROOT / "vehicles/demo-pickup/demo_pickup.glb").read_bytes(), (made.parent / "again.glb").read_bytes()
    n = int.from_bytes(a[12:16], "little")
    assert len(a) == len(b) and a[:20 + n] == b[:20 + n]
    doc = json.loads(a[20:20 + n])
    for x in doc["accessors"]:
        v, kind = doc["bufferViews"][x["bufferView"]], {5126: "<f4", 5120: "i1", 5123: "<u2"}[x["componentType"]]
        p, q = (np.frombuffer(f, kind, v["byteLength"] // np.dtype(kind).itemsize, 28 + n + v.get("byteOffset", 0)) for f in (a, b))
        assert abs(p - q).max() < 6e-5 if kind == "<f4" else (p == q).all()


def test_nothing_looks_like_a_real_torque_number(made):
    for f in ("app.js", "index.html"):
        t = (made / f).read_text(encoding="utf-8")
        assert all(t[m.end():].startswith(" (pretend)") for m in build.NUMBER.finditer(t)), f
    assert "(pretend)" in t or "(pretend)" in (made / "app.js").read_text(encoding="utf-8")
