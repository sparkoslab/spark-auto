#!/usr/bin/env python3
"""Builds the demo that runs in a browser with no server: https://sparkoslab.github.io/demo/auto/

  python3 tools/web_demo/build.py OUT_FOLDER      (needs numpy and Pillow)

It is never edited by hand. The page is this repo's own web/ folder with the changes listed in PATCH below, its answers come from this repo's
own server and decoder, and demo.js stands in for the server. If the app changes so much that a patch no longer fits, the build stops and says so.
"""
import asyncio
import gzip
import html
import json
import re
import shutil
import struct
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from spark_auto import assistant, audio_diag, cam_copilot, maintenance, manual, obd, server  # noqa: E402

REPO, SITE, URL = "https://github.com/sparkoslab/spark-auto", "https://sparkoslab.github.io/", "https://sparkoslab.github.io/demo/auto/"
SAY = "Demo garage (3 vehicles), simulated scan & FFT profiles. Runs 100% locally in your browser."
TITLE, ABOUT = "Try Spark Auto in Your Browser: Multi-Vehicle 3D Garage, OBD-II, Co-Pilot & Oil Alerts", "Switch across 3 vehicles in 3D, run a simulated OBD-II scan, test live FFT acoustic profiles, wrench & multimeter coaching, aftermarket oil intervals, and a local receipt vault."
NUMBER = re.compile(r"\d+(?:\.\d+)? (?:ft|in)-lb")


def pretend_car(folder):
    """A copy of the demo truck where every made-up torque number says so itself, wherever it turns up."""
    src, out = ROOT / "vehicles/demo-pickup", folder / "vehicles/demo-pickup"
    shutil.copytree(src, out)
    tag = lambda s: NUMBER.sub(lambda m: m[0] + " (pretend)", s)
    walk = lambda o: {k: walk(v) for k, v in o.items()} if isinstance(o, dict) else [walk(v) for v in o] if isinstance(o, list) else tag(o) if isinstance(o, str) else o
    car = walk(json.loads((src / "vehicle.json").read_text(encoding="utf-8")))
    for x in [*car["parts"].values(), *car["jobs"]]:
        for s in x.get("specs", []):
            s["value"] += "" if "(pretend)" in s["value"] else " (pretend)"
    (out / "vehicle.json").write_text(json.dumps(car, ensure_ascii=False), encoding="utf-8")
    for f in (out / "manual").glob("*.md"):
        f.write_text(tag(f.read_text(encoding="utf-8")), encoding="utf-8")
    return folder / "vehicles"


def serve(folder):
    """The real server on the pretend car, with no AI model. Also what the tests compare the demo with."""
    srv = server.make_server(folder=pretend_car(Path(folder)), data=Path(folder) / "data", car="demo-pickup", brain=assistant.Brain("off"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    srv.url = "http://localhost:%d" % srv.server_port
    return srv


def scan():
    """The pretend car read by the real decoder: the full scan, then live numbers until they start to repeat."""
    async def go():
        elm = obd.Elm(obd.DemoCar(0).ask)
        await elm.setup()
        full = await elm.full()
        return full, [full["live"]] + [await elm.live() for _ in range(31)]
    full, live = asyncio.run(go())
    assert live[-8:] == live[-16:-8], "the demo car no longer repeats every 8 rounds: fix LOOP in demo.js"
    live = live[:-8]
    return dict(scan=dict(full, demo=True), ready=obd.readiness(full["monitors"]), frames=[dict(live=x, verdicts=obd.judge(x)) for x in live])


def data(srv, truck):
    get = lambda p: json.load(urllib.request.urlopen(srv.url + p))
    start, garage, m = get("/api/start"), get("/api/garage"), srv.garage.manual()
    start["car"]["url"] = "truck.bin"
    start = {k: start[k] for k in ("car", "codes")}
    garage["folder"] = "vehicles/"
    audio_sim = {s["id"]: audio_diag.analyze_request({"profile": s["id"], "rpm": 750}) for s in audio_diag.SIGNATURES}
    return dict(
        start=start, garage=garage, repo=REPO, truck=truck, codes=srv.codes, areas=server.AREAS, systems=server.SYSTEMS, drive=assistant.DRIVE,
        intent={k: v.pattern for k, v in assistant.INTENT.items()},
        symptoms=[{k: v for k, v in s.items() if k != "rx"} for s in srv.assistant.symptoms],
        stop=sorted(manual.STOP), same=manual.SAME, tight=manual.TIGHT.pattern,
        pages=[[f, n, t] for f, n, t, _ in m.chunks],
        maint=dict(presets=maintenance.OIL_PRESETS, severe_modes=maintenance.SEVERE_DUTY_MODES, schedule=maintenance.FACTORY_SCHEDULE),
        audio=dict(profiles=audio_diag.SIGNATURES, disclaimer=audio_diag.DISCLAIMER, sim=audio_sim),
        copilot=dict(orientations=list(cam_copilot.WRENCH_ORIENTATIONS.values()), modes=list(cam_copilot.MULTIMETER_MODES.values()), local_note=cam_copilot.LOCAL_NOTE),
        **scan(),
    )


def pack(path):
    """The 3D file made small: places rounded to a tenth of a millimeter, every number stored as a step from the last, then gzip. demo.js undoes it."""
    b = path.read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    head, body = b[20:20 + n], b[28 + n:]
    doc, pos, nor, idx = json.loads(head), [], [], []
    for a in doc["accessors"]:
        v, count = doc["bufferViews"][a["bufferView"]], a["count"]
        at = v.get("byteOffset", 0)
        if (a["componentType"], a["type"]) == (5126, "VEC3"):
            q = np.rint(np.frombuffer(body, "<f4", count * 3, at).astype(float) * 1e4).astype(int).reshape(-1, 3)
            assert abs(q).max() < 32768 and not v.get("byteStride")
            pos.append(np.diff(q, axis=0, prepend=0).astype(np.int16))
        elif (a["componentType"], a["type"], v.get("byteStride")) == (5120, "VEC3", 4):
            nor.append(np.diff(np.frombuffer(body, np.int8, count * 4, at).reshape(-1, 4)[:, :3].astype(int), axis=0, prepend=0).astype(np.int8))
        else:
            assert (a["componentType"], a["type"]) == (5123, "SCALAR"), "the truck has a kind of data pack() doesn't know: %s" % a
            idx.append(np.diff(np.frombuffer(body, "<u2", count, at).astype(int), prepend=0).astype(np.int16))
    zig = lambda x, bits, kind: ((x.astype(int) << 1) ^ (x.astype(int) >> bits)).astype(kind)
    planes = lambda x: b"".join(((x[:, k] >> s) & 255).astype(np.uint8).tobytes() for k in range(x.shape[1]) for s in (0, 8))
    p, q, i = np.concatenate(pos), np.concatenate(nor), np.concatenate(idx)
    return gzip.compress(struct.pack("<4I", len(head), len(p), len(q), len(i)) + head + planes(zig(p, 15, np.uint16)) + zig(q, 7, np.uint8).T.tobytes() + planes(zig(i, 15, np.uint16)[:, None]), 9, mtime=0)


# ---------- what is different from the app ----------
SCANNER = """`<p class="dim">See what a scan looks like, with numbers from a pretend car that has one fault and OBD-II odometer PID 0xA6.</p><div class="btns gap"><button class="btn primary" data-scan="demo">Try the demo</button></div>
    <div class="later"><p class="dim">Scanning your own car takes a Bluetooth ELM327 scanner. It has only been tested with a simulated one so far.</p>${DEMO.tag}${DEMO.get}</div>`;
  """
ROUTE = """const LOOKED = new Map(); let arriving = true;
function show(page, at = page, q = "") {
  if (page === "garage") page = "vehicles";
  if (page !== "copilot") stopCopilotMedia();
  $$(".page").forEach(p => p.classList.toggle("on", p.id === page));
  const navTarget = page === "car" ? "vehicles" : page;
  $$(".nav button").forEach(b => { b.classList.toggle("on", b.dataset.page === navTarget); b.toggleAttribute("aria-current", b.dataset.page === navTarget); });
  const now = location.hash.slice(1) || "home", was = LOOKED.get((history.state || {}).n) || "";
  if (now !== at || q !== was) { const n = LOOKED.size + 1; LOOKED.set(n, q); history[arriving || now === at ? "replaceState" : "pushState"]({n}, "", "#" + at); }
  scrollTo(0, 0);
}
function route() {
  const h = location.hash.slice(1), q = LOOKED.get((history.state || {}).n); arriving = true;
  if (/^[PCBU][0-3][0-9A-F]{3}$/i.test(h)) { if (h !== h.toUpperCase()) history.replaceState(history.state, "", "#" + h.toUpperCase()); arriving = false; code(h.toUpperCase()).catch(e => toast(e.message)); return; }
  if (h === "lookup" && q) look(q).catch(e => toast(e.message)); else go(h === "garage" ? "vehicles" : $$(".page").some(p => p.id === h) ? h : "home");
  arriving = false;
}
addEventListener("popstate", route);
"""
LOST3D = """const lost3d = e => { $("#car").innerHTML = `<h1>Vehicles · 3D</h1><div class="banner warn gap">${esc(e.message)}</div><div class="btns"><button class="btn primary" data-again>Try again</button><button class="btn" data-page="vehicles">Back to Garage</button></div>`; };
"""
PATCH = {
    "app.js": [
        ("await fetch(", "await DEMO.ask(", 3),
        ("localStorage", "DEMO.store", 3),
        ('"/static/viewer.js"', '"viewer.js"', 1),
        ('"Part of the 3D page didn\'t load. Tap Vehicles to try again."', "DEMO.LOST", 1),
        ("let arriving = true;", "function go(page) {", ROUTE),
        ('page === "car" ? $("#car").innerHTML = `<h1>Vehicles · 3D</h1><div class="banner warn gap">${esc(e.message)}</div><div class="btns"><button class="btn primary" data-page="vehicles">Back to Garage</button></div>` : toast(e.message)', 'page === "car" ? lost3d(e) : toast(e.message)', 1),
        ('async function in3d(kind, id) { show("car"); try { await openCar(); await Viewer[kind](id); } catch (e) { toast(e.message); } }', LOST3D + 'async function in3d(kind, id) { DEMO.wants(); show("car"); try { await openCar(); await Viewer[kind](id); } catch (e) { window.Viewer ? toast(e.message) : lost3d(e); } }', 1),
        ('  show("car");\n  await openCar();', '  DEMO.wants(); show("car");\n  await openCar();', 1),
        # home: code lookup + 3D preview card
        ('<h1>${esc(CAR.name)}</h1><p class="sub">${esc([CAR.about, odo && miles(odo), g.vehicles.length > 1 ? `${g.vehicles.length} vehicles in garage` : ""].filter(Boolean).join(" · "))}</p>\n  ${CAR.demo ?', '<div class="card"><h2>What\'s it doing?</h2>', '<h1>Try Spark Auto</h1><p class="sub">Multi-vehicle 3D garage, OBD-II scanner, live FFT acoustic &amp; camera co-pilot, aftermarket oil alerts, and local receipt vault.</p>\n  <div class="homegrid">'),
        ('Gas smell"].map(c => `<button class="chip" data-say="${c}">${c}</button>`).join("")}</div></div>', 'Gas smell"].map(c => `<button class="chip" data-say="${c}">${c}</button>`).join("")}</div></div>\n  <button class="truckcard" data-page="vehicles"><img src="truck.webp" width="810" height="450" alt="The demo truck with a see-through body"><span class="btn primary">Vehicles Garage &amp; 3D (${g.vehicles.length || 3})</span></button></div>\n  <div class="btns hero"><button class="btn primary" data-page="vehicles">Vehicles &amp; 3D</button><button class="btn" data-page="copilot">Mic &amp; Cam Co-Pilot</button><button class="btn" data-scan="demo">Run Demo Scan</button><button class="btn" data-page="log">Oil Alerts &amp; Vault</button><button class="btn spark" data-page="spark">${STAR}Ask Spark</button></div>', 1),
        ('show("lookup"); lookShell(q);', 'show("lookup", "lookup", q); lookShell(q);', 1),
        ('show("lookup"); lookShell(id);', 'show("lookup", e.id); lookShell(id);', 1),
        ('<div class="steps"><p class="manual">', '<div class="steps"><p class="faint">Made-up page. Not for a real car.</p><p class="manual">', 1),
        ("Demo number. Not for a real car.", "Made up for this demo. Never use it on a real car.", 1),
        # scan: demo only (strip Web Bluetooth so demo has zero bluetooth references)
        (', ble = !!navigator.bluetooth;', ";", 1),
        ('`<p class="dim">Plug a Bluetooth ELM327 scanner', "h += `</div>`;\n  if (s.scan)", SCANNER),
        ("  if (web) return;\n", "", 1),
        ('  if (kind === "web" ||', '  if (kind !== "stop") show("scan");', ""),
        ("/* Web Bluetooth.", "/* ---- Ask Spark ---- */", ""),
        (", web = null, pressing", ", pressing", 1),
        # chat & log demo notes
        ('!AI ? "&nbsp;" : AI.ready', "; }\nasync function drawAi", '`Answers come from the built-in guide. Your own AI model and manual: ${DEMO.tag}`'),
        ("Everything you've done to it, newest first. Kept on this computer.", "Try it: everything stays in your browser memory (zero cloud upload). The installed app saves permanently to local SQLite.", 1),
        ('toast("Saved.")', 'toast("Saved locally in browser memory.")', 1),
        ('  if (d.page) return go(d.page);', '  if (d.page === "car") DEMO.wants();\n  if (d.page) return go(d.page);\n  if ("again" in d) return Viewer.again();', 1),
        ('  try {\n    if (f === "look") await look(v.q);', '  if ((f === "look" || f === "spark") && !v.q.trim()) { e.target.q.focus(); return toast("Type a code or a few words first."); }\n  try {\n    if (f === "look") await look(v.q);', 1),
        ('    document.title = CAR.name + " · Spark Auto";\n    await syncGarageList();\n    route(); poll();', '    await syncGarageList();\n    route(); poll();', 1),
    ],
    "viewer.js": [
        (', LIBS = "/static/vendor/three/"', "", 1),
        ('      if (!window.THREE) await script', "      const groups = read(", '      const say = t => { const w = $("#wait3d"); if (w) w.textContent = t; }; await DEMO.gate($("#wait3d"));\n'),
        ("const groups = read(THREE, await new THREE.GLTFLoader().loadAsync(CAR.url));", "const file = await DEMO.truck(say), groups = read(THREE, file);", 1),
        ('flat("The 3D model didn\'t open: " + (e.message || e));', "flat(e.message || String(e), true);", 1),
        ('<button class="btn primary" data-page="vehicles">Back to Vehicles</button>', '<button class="btn primary" data-again>Try again</button>', 1),
        ("  return {open, part,", "  async function again() { const s = sel, codes = view === \"codes\"; ready = false; page.classList.remove(\"flat3d\"); await open(); if (s) s.kind === \"job\" ? job(s.id) : part(s.id); else if (codes) await set(\"codes\"); }\n  return {again, open, part,", 1),
    ],
    "index.html": [
        ('<html lang="en">', '<html lang="en">', 1),
        ("<head>\n", "</head>", "HEAD"),
        ("/static/icons/icon-180.png", "icon.png", 1),
        ('<div class="shell">', '<div class="demobar" role="note">%s</div>\n<div class="shell">' % SAY, 1),
        ('<section id="home" class="page on"></section>', '<section id="home" class="page on"><h1>Try Spark Auto</h1><p class="sub">Multi-vehicle 3D garage, OBD-II scanner, acoustic &amp; camera co-pilot, aftermarket oil alerts, and receipt vault.</p>NOSCRIPT</section>', 1),
        ("  </main>", "AFTER  </main>", 1),
        ('<script src="/static/app.js"></script>', '<script src="app.js"></script>', 1),
    ],
}


def patched(name):
    s = (ROOT / "web" / name).read_text(encoding="utf-8")
    for a, b, c in PATCH[name]:
        if isinstance(c, int):
            assert s.count(a) == c, "%s has changed. Expected %d of: %s (got %d)" % (name, c, a[:90], s.count(a))
            s = s.replace(a, b)
        else:
            i = s.find(a)
            j = s.find(b, i)
            assert s.count(a) == 1 and j > i, "%s has changed. Can't find: %s ... %s" % (name, a[:60], b[:60])
            s = s[:i] + c + s[j:]
    return s


def head():
    org, site = {"@type": "Organization", "@id": SITE + "#org", "name": "Spark OS Lab", "url": SITE}, {"@type": "WebSite", "@id": SITE + "#website", "name": "Spark OS Lab", "url": SITE, "publisher": {"@id": SITE + "#org"}}
    app = {"@type": "WebApplication", "@id": URL + "#app", "url": URL, "name": "Spark Auto browser demo", "description": ABOUT, "image": URL + "card.jpg", "applicationCategory": "UtilitiesApplication", "operatingSystem": "Any", "browserRequirements": "Needs JavaScript. The 3D view needs WebGL.",
           "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "sameAs": REPO, "publisher": {"@id": SITE + "#org"}, "isPartOf": {"@id": SITE + "#website"}}
    m = lambda kind, rows: "\n".join('<meta %s="%s" content="%s">' % (kind, k, html.escape(v)) for k, v in rows.items())
    alt = "Spark Auto in a browser: multi-vehicle 3D garage and mechanic co-pilot"
    return "\n".join(['<head>', '<meta charset="utf-8">', '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
                      '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'self\'; style-src \'self\' \'unsafe-inline\'; img-src \'self\' data: blob:; media-src \'self\' blob:; connect-src \'self\' blob:; base-uri \'none\'; form-action \'none\'">',
                      '<title>%s</title>' % TITLE, m("name", {"description": ABOUT, "theme-color": "#171203", "referrer": "no-referrer"}), '<link rel="canonical" href="%s">' % URL,
                      m("property", {"og:type": "website", "og:site_name": "Spark OS Lab", "og:url": URL, "og:title": TITLE, "og:description": ABOUT, "og:image": URL + "card.jpg", "og:image:type": "image/jpeg", "og:image:width": "1200", "og:image:height": "630", "og:image:alt": alt}),
                      m("name", {"twitter:card": "summary_large_image", "twitter:site": "@sparkoslab", "twitter:title": TITLE, "twitter:description": ABOUT, "twitter:image": URL + "card.jpg", "twitter:image:alt": alt}),
                      '<link rel="icon" type="image/png" href="icon.png">', '<link rel="stylesheet" href="style.css">',
                      '<script type="application/ld+json">\n%s\n</script>' % json.dumps({"@context": "https://schema.org", "@graph": [org, site, app]}, ensure_ascii=False, indent=1), ""])


def build(out):
    out = Path(out)
    if out.exists():
        assert not any(out.iterdir()) or (out / "truck.bin").exists(), "%s has other files in it" % out
        shutil.rmtree(out)
    (out / "vendor/three").mkdir(parents=True)
    libs = ["three.min.js", "OrbitControls.js", "GLTFLoader.js"]
    for f in libs:
        shutil.copyfile(ROOT / "web/vendor/three" / f, out / "vendor/three" / f)
    shutil.copyfile(ROOT / "web/vendor/three/LICENSE", out / "vendor/three/LICENSE.txt")
    shutil.copyfile(ROOT / "LICENSE", out / "LICENSE.txt")
    shutil.copyfile(ROOT / "vehicles/demo-pickup/LICENSE.txt", out / "TRUCK-LICENSE.txt")
    shutil.copyfile(HERE / "card.jpg", out / "card.jpg")
    truck = pack(ROOT / "vehicles/demo-pickup/demo_pickup.glb")
    (out / "truck.bin").write_bytes(truck)
    Image.open(ROOT / "docs/desktop-xray.png").convert("RGB").crop((290, 225, 1100, 675)).save(out / "truck.webp", quality=72, method=6)
    Image.open(ROOT / "web/icons/icon-192.png").convert("RGBA").resize((64, 64), Image.LANCZOS).save(out / "icon.png", optimize=True)
    with tempfile.TemporaryDirectory() as t:
        srv = serve(t)
        facts = data(srv, dict(size=len(truck), load=len(truck) + sum(len(gzip.compress((out / "vendor/three" / f).read_bytes(), 6)) for f in libs)))
        srv.shutdown()
        srv.server_close()
    note = "/* Made by tools/web_demo/build.py in %s. Don't edit this copy. Free for personal use: PolyForm Noncommercial 1.0.0. */\n" % REPO
    shim = (HERE / "demo.js").read_text(encoding="utf-8")
    app = '"use strict";\nconst DEMO_DATA = %s;\n%s' % (json.dumps(facts, ensure_ascii=False, separators=(",", ":")), shim) + patched("app.js").replace('"use strict";\n', "", 1)
    for word in ("bluetooth.", "requestDevice", "localStorage", "sessionStorage", "indexedDB", "document.cookie", "sendBeacon", "XMLHttpRequest", "WebSocket", "/static/"):
        assert word not in app + patched("viewer.js"), "the demo must not contain " + word
    (out / "app.js").write_text(note + app, encoding="utf-8")
    (out / "viewer.js").write_text(note + patched("viewer.js"), encoding="utf-8")
    (out / "style.css").write_text(note + (ROOT / "web/style.css").read_text(encoding="utf-8") + (HERE / "demo.css").read_text(encoding="utf-8"), encoding="utf-8")
    codes = "".join('<a class="row" id="%s" href="/guides/check-engine-light-codes/#%s"><span class="g"><span class="code">%s</span> %s</span></a>' % (k, k.lower(), k, html.escape(v["title"])) for k, v in facts["codes"].items())
    bye = """    <footer class="after"><div class="btns" style="margin-bottom:12px"><a class="btn primary" href="%s" target="_blank" rel="noopener">View Repo</a><a class="btn" href="/kits/">Get the Kit &amp; Log Book</a></div><p>Like it? The whole app is free on <a href="%s" target="_blank" rel="noopener">GitHub</a>, and a star there helps other people find it.</p>
    <p class="faint">This page stores nothing and sends nothing. General advice, not a diagnosis of your car. <a href="/guides/check-engine-light-codes/">All %d codes on one page</a> · <a href="/">Spark OS Lab</a> · <a href="LICENSE.txt">Free for personal use</a> · <a href="/licensing/">Commercial license</a> · <a href="vendor/three/LICENSE.txt">three.js license</a> · <a href="TRUCK-LICENSE.txt">Truck: CC0</a></p></footer>\n""" % (REPO, REPO, len(facts["codes"]))
    page = patched("index.html").replace("HEAD</head>", head() + "</head>", 1).replace("NOSCRIPT", "<noscript><div class=\"banner\">The demo needs JavaScript. These %d codes open on a plain page that doesn't.</div>%s</noscript>" % (len(facts["codes"]), codes), 1).replace("AFTER", bye, 1)
    (out / "index.html").write_text(page, encoding="utf-8")
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    o = build(sys.argv[1])
    print("built %s: %d files, %d KB" % (o, sum(f.is_file() for f in o.rglob("*")), sum(f.stat().st_size for f in o.rglob("*") if f.is_file()) // 1024))
