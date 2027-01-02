"""The real page in a real browser, with software 3D. Skipped when Playwright isn't installed."""
import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import box_glb, pdf
from spark_auto import obd

sync_api = pytest.importorskip("playwright.sync_api")
FLAGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
QUIET = ("GL Driver Message", "GPU stall")                 # software 3D reports how slow it is
# A pretend Bluetooth scanner. It answers with the demo car's raw text, cut into 20-byte pieces like a real one.
SCANNER = """(answers) => {
  const rx = new EventTarget(); Object.assign(rx, {properties: {notify: true}, startNotifications: async () => rx});
  const quiet = new EventTarget(); Object.assign(quiet, {properties: {notify: true}, startNotifications: async () => quiet});
  const tx = {properties: {writeWithoutResponse: true}, writeValueWithoutResponse: async b => {
    const cmd = new TextDecoder().decode(b).trim(), out = new TextEncoder().encode(answers[cmd] ?? "OK\\r\\r>"); (window.sent ||= []).push(cmd);
    for (let i = 0; i < out.length; i += 20) { rx.value = new DataView(out.slice(i, i + 20).buffer); rx.dispatchEvent(new Event("characteristicvaluechanged")); }
  }};
  const dead = {properties: {write: true}, writeValueWithResponse: async () => {}};
  const gatt = {connected: true, connect: async () => gatt, disconnect() { gatt.connected = false; window.unplugged = true; }, getPrimaryServices: async () => [{getCharacteristics: async () => [quiet, dead]}, {getCharacteristics: async () => [rx, tx]}]};
  Object.defineProperty(navigator, "bluetooth", {configurable: true, value: {requestDevice: async o => { window.asked = o; return {gatt}; }}});
}"""


@pytest.fixture(scope="module")
def chrome():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(args=FLAGS)
        except sync_api.Error as e:
            pytest.skip("no browser: %s" % str(e)[:80])
        yield b
        b.close()


@pytest.fixture(params=["desktop", "phone"])
def size(request):
    return dict(viewport=dict(width=390, height=844), is_mobile=True, has_touch=True) if request.param == "phone" else dict(viewport=dict(width=1200, height=760))


class Page:
    def __init__(self, chrome, url, **kw):
        self.ctx = chrome.new_context(**{"reduced_motion": "reduce", **kw})      # software 3D is slow, so most tests skip the camera flights
        self.p = self.ctx.new_page()
        self.p.set_default_timeout(30000)
        self.bad = []
        self.p.on("pageerror", lambda e: self.bad.append(str(e)))
        self.p.on("console", lambda m: self.bad.append(m.text) if m.type in ("error", "warning") and not any(q in m.text for q in QUIET) else None)
        self.p.on("request", lambda r: self.bad.append("left the computer: " + r.url) if not r.url.startswith((url, "blob:", "data:")) else None)
        self.p.goto(url)
        self.p.wait_for_selector("#home h1")

    def until(self, js, sec=60):
        end = time.time() + sec
        while not self.p.evaluate(js):
            assert time.time() < end, "waited too long for %s %s" % (js, self.bad)
            self.p.wait_for_timeout(60)

    def go(self, page):
        self.p.click(".nav [data-page=%s]" % page)

    def open3d(self):
        self.go("vehicles")
        self.p.wait_for_selector("[data-opencar]")
        self.p.click("[data-opencar]")
        self.until("() => !!window.Viewer && Viewer.state.ready")
        assert self.p.evaluate("Viewer.state.problem") == ""
        self.still()

    def still(self):
        self.until("() => !Viewer.three.moving()")

    def picture(self):
        """Every 97th pixel of the 3D picture, read right after it's drawn."""
        return self.p.evaluate("""() => new Promise(ok => { Viewer.three.wake(); requestAnimationFrame(() => { const s = document.querySelector("#stage3d canvas"), c = document.createElement("canvas"); c.width = 160; c.height = 100;
          const x = c.getContext("2d"); x.drawImage(s, 0, 0, 160, 100); const d = x.getImageData(0, 0, 160, 100).data, o = []; for (let i = 0; i < d.length; i += 4) o.push(d[i] + d[i + 1] + d[i + 2]); ok(o); }); })""")

    def done(self):
        assert self.bad == []
        assert self.p.evaluate("document.documentElement.scrollWidth <= innerWidth")      # nothing sticks out sideways
        self.ctx.close()


def test_every_3d_button(run, chrome, size):
    g = Page(chrome, run().url, **size)
    g.open3d()
    seen = {"start": g.picture()}
    assert sum(v > 60 for v in seen["start"]) > 1500, "the 3D picture is blank"
    for key, check in (("cut", "s.xray && !s.bodyOn"), ("body", "s.bodyOn && !s.xray"), ("hood", "s.hoodUp"), ("cover", "s.cover === false"), ("engine", "s.view === 'engine'"), ("under", "s.view === 'under'"), ("codes", "s.view === 'codes'"), ("reset", "s.view === 'all' && !s.hoodUp && s.cover")):
        g.p.click("[data-view3d=%s]" % key)
        g.until("() => { const s = Viewer.state; return !!(%s); }" % check)
        g.still()
        seen[key] = g.picture()
    changed = lambda a, b: sum(abs(x - y) > 40 for x, y in zip(seen[a], seen[b]))
    for a, b in (("start", "cut"), ("body", "hood"), ("hood", "cover"), ("cover", "engine"), ("engine", "under"), ("under", "codes")):
        assert changed(a, b) > 60, (a, b, changed(a, b))
    assert changed("start", "reset") < 200                 # reset really goes back
    g.done()


def test_turn_zoom_tap_search_and_layers(run, chrome):
    g = Page(chrome, run().url, viewport=dict(width=1100, height=720), reduced_motion="no-preference")
    g.open3d()
    b = g.p.locator("#stage3d canvas").bounding_box()
    cam = lambda: g.p.evaluate("Viewer.three.cam.position.toArray()")
    a = cam()
    g.p.mouse.move(b["x"] + 300, b["y"] + 200)
    g.p.mouse.down()
    g.p.mouse.move(b["x"] + 420, b["y"] + 230, steps=6)
    g.p.mouse.up()
    g.still()
    c = cam()
    assert sum(abs(x - y) for x, y in zip(a, c)) > 1
    g.p.mouse.wheel(0, -400)
    g.p.wait_for_timeout(200)
    g.still()
    size = lambda v: sum(x * x for x in v)
    assert size(cam()) < size(c)
    g.p.click("[data-view3d=reset]")
    g.still()
    x, y = g.p.evaluate("Viewer.three.at('rear_door_l')")
    g.p.mouse.click(b["x"] + x, b["y"] + y)
    g.until("() => !!Viewer.state.sel")
    assert g.p.evaluate("Viewer.state.sel.id") == "rear_door_l" and g.p.inner_text("#panel3d .title") == "Rear door (left)" and g.p.inner_text(".tag3d.name") == "Rear door (left)"
    g.p.fill("#find3d", "P0441")
    g.p.press("#find3d", "Enter")
    g.until("() => Viewer.state.sel && Viewer.state.sel.id === 'purge-valve'")
    assert "71 in-lb" in g.p.inner_text("#panel3d") and "Demo number" in g.p.inner_text("#panel3d")
    g.p.click("[data-view3d=reset]")
    g.p.click("[data-layer3d=none]")
    g.still()
    assert g.p.evaluate("Object.values(Viewer.three.parts).every(p => p.op === 0)")
    g.p.click("[data-layer3d=all]")
    for slider in ("fade3d", "apart3d"):
        g.p.evaluate("(id) => { const e = document.getElementById(id); e.value = 60; e.dispatchEvent(new Event('input')); e.dispatchEvent(new Event('change')); }", slider)
        g.still()
    assert g.p.evaluate("Viewer.state.apart") == .6
    g.done()


def test_demo_scan_to_answer(run, chrome, size):
    g = Page(chrome, run().url, **size)
    g.go("scan")
    g.p.click("#scan [data-scan=demo]")
    g.p.wait_for_selector("[data-freeze]")
    text = g.p.inner_text("#scan")
    assert "P0441" in text and "Safe to drive" in text and "The moment P0441 set" in text and "45 mph" in text and "check engine light is on" in text and "pretend car" in text
    rpm = "document.querySelector('[data-gauge=rpm] .v').textContent"
    first = g.p.evaluate(rpm)
    g.until("() => %s !== %s" % (rpm, json.dumps(first)), 10)      # the dials are live
    g.p.click("[data-sendscan]")
    g.p.wait_for_selector("#chat [data-engine=guide]")
    text = g.p.inner_text("#chat")
    assert "P0441" in text and "Can you drive it?" in text and "Replace the purge valve" in text and "demo number" in text
    g.p.click("#chat [data-show3d=part]")
    g.until("() => !!window.Viewer && Viewer.state.ready && Viewer.state.sel && Viewer.state.sel.id === 'purge_valve'")
    g.go("home")
    g.p.wait_for_selector("#home [data-code=P0441]")
    g.p.click("#home [data-code=P0441]")
    g.p.wait_for_selector("[data-card=P0441]")
    g.done()


def test_bluetooth_scan(run, chrome):
    async def collect():
        car = obd.DemoCar(0)
        return {c: await car.ask(c) for c in [*obd.INIT, obd.WAKE, *obd.FULL_CMDS]}
    with ThreadPoolExecutor(1) as t:                       # Playwright already runs an event loop in this thread
        answers = t.submit(lambda: asyncio.run(collect())).result()
    s = run()
    g = Page(chrome, s.url)
    g.p.evaluate(SCANNER, answers)
    g.go("scan")
    g.p.click("[data-scan=web]")
    g.p.wait_for_selector("[data-freeze]")
    assert "P0441" in g.p.inner_text("[data-codes]") and g.p.query_selector("#scan .banner.demo") is None
    assert set(g.p.evaluate("window.sent")) <= obd.ALLOWED | {"ATI"}
    assert g.p.evaluate("asked.filters.length > 5 && asked.optionalServices.length === 4")
    g.p.click("[data-savescan]")
    assert g.p.input_value("[name=codes]") == "P0441"
    g.go("scan")
    g.p.click("[data-scan=stop]")
    g.until("() => window.unplugged === true")
    assert (s.garage.data / "demo-pickup" / "last_scan.json").exists()
    g.done()


def test_look_up_and_log(run, chrome, size):
    g = Page(chrome, run().url, **size)
    g.go("lookup")
    for q, want in (("p0301", "Cylinder 1 misfire"), ("P1234", "maker"), ("brake pads", "Replace the front brake pads"), ("canister", "EVAP canister"), ("zzzz", "Nothing matches")):
        g.p.fill("#lookup input", q)
        g.p.press("#lookup input", "Enter")
        g.until("() => document.querySelector('#found').innerText.includes(%s)" % json.dumps(want), 10)
    g.go("log")
    g.p.click("#log summary")
    g.p.fill("[name=title]", "<b>New battery</b>")
    g.p.click("#log form .btn.primary")
    g.p.wait_for_selector(".tl li")
    assert "<b>New battery</b>" in g.p.inner_text(".tl")      # shown as typed, never run as page code
    g.done()


def test_your_own_car(run, chrome, tmp_path):
    root = tmp_path / "vehicles"
    (root / "my-car").mkdir(parents=True)
    (root / "just-a-manual").mkdir()
    (root / "just-a-manual" / "notes.md").write_text("# Belt\n\nDrive belt part: see dealer. Belt tensioner bolt: 30 ft-lb.")
    # in millimeters, nose toward -x, and no engine cover
    box_glb(root / "my-car" / "car.glb", [("Hood", (-1.6, 1, 0), (1, .1, 1.5)), ("Cabin_Shell", (.2, 1.2, 0), (1.8, .8, 1.6)), ("Trunk", (1.7, .9, 0), (.8, .3, 1.5)), ("wheel_FL", (-1.4, .3, .8), (.6, .6, .2)), ("alternator", (-1.5, .7, .3), (.2, .2, .2))], scale=1000)
    pytest.importorskip("pypdf")
    pdf(root / "my-car" / "manual.pdf", [["Alternator", "Alternator mounting bolt torque: 41 ft-lb"]])
    s = run(folder=root)
    g = Page(chrome, s.url)
    g.go("vehicles")
    g.p.click("[data-vehicle=my-car] [data-opencar]")
    g.until("() => !!window.Viewer && Viewer.state.ready")
    g.still()
    at = g.p.evaluate("Object.fromEntries(Object.entries(Viewer.three.parts).map(([k, p]) => [k, p.mid.toArray()]))")
    assert at["hood"][2] > 1 and at["trunk"][2] < -1 and 0 < at["wheel_fl"][1] < 1      # turned to face front, and shrunk from millimeters
    assert g.p.is_disabled("[data-view3d=cover]") and g.p.is_enabled("[data-view3d=hood]") and g.p.is_disabled("[data-view3d=engine]")
    g.p.click("[data-view3d=hood]")
    g.still()
    assert g.p.evaluate("Viewer.three.hood()") == 1
    g.p.evaluate("Viewer.part('alternator')")
    g.p.wait_for_selector("#pages3d details")
    assert "manual.pdf, page 1" in g.p.inner_text("#pages3d")
    g.p.click("#panel3d [data-sparkask]")
    g.p.fill("#ask", "How tight is it?")
    g.p.press("#ask", "Enter")
    g.p.wait_for_selector("#chat [data-engine=guide]")
    assert "41 ft-lb" in g.p.inner_text("#chat") and "demo" not in g.p.inner_text("#chat").lower()
    g.go("vehicles")
    g.p.click("[data-vehicle=just-a-manual] [data-opencar]")
    g.p.wait_for_selector(".flat3d")
    assert "no 3D model yet" in g.p.inner_text("#wait3d")
    g.done()
