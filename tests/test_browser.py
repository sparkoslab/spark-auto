"""Drives the real page in a hidden browser. Skipped unless Playwright is installed:

    pip install playwright && playwright install chromium
"""
import socket
import subprocess
import sys
import threading
import time

import httpx
import pytest
import uvicorn

from conftest import ROOT, FakeModelServer
from spark_auto.app import create_app
from spark_auto.chat import LlmClient
from spark_auto.obd import MockElm327

sync_api = pytest.importorskip("playwright.sync_api")


def _serve(settings, answer):
    llm = LlmClient("http://model.test/v1", transport=httpx.MockTransport(FakeModelServer(answer=answer)))
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]; sock.close()
    server = uvicorn.Server(uvicorn.Config(create_app(settings, transport=MockElm327(), llm=llm), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, f"http://127.0.0.1:{port}"


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        except Exception as e:      # Playwright is installed but its browser is not
            pytest.skip(f"no browser for Playwright: {str(e).splitlines()[0]}")
        yield b
        b.close()


def _open(browser, base, **viewport):
    page = browser.new_page(viewport=viewport or {"width": 1360, "height": 860})
    problems, outside = [], []
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("request", lambda r: outside.append(r.url) if not r.url.startswith((base, "data:", "blob:")) else None)
    page.goto(base)
    page.wait_for_function("window.sparkAuto && (window.sparkAuto.ready || window.sparkAuto.error)", timeout=30000)
    assert page.evaluate("window.sparkAuto.error || ''") == ""
    return page, problems, outside


def _settle(page, key, value):
    page.wait_for_function(f"Math.abs(window.sparkAuto.viewer.state.{key} - {value}) < 0.001", timeout=10000)


def test_viewer_scanner_and_chat_in_a_real_page(browser, settings):
    server, base = _serve(settings, "Check the fuel cap first, then the EVAP purge valve.")
    try:
        page, problems, outside = _open(browser, base)
        stats = page.evaluate("window.sparkAuto.viewer.stats()")
        assert stats["parts"] == 52 and stats["triangles"] > 2000 and stats["frames"] >= 1 and stats["missing"] == []
        assert page.locator(".part-row").count() == 52 and page.locator("#demo-flag").is_visible()

        # the picture is not blank: many different colors on the canvas
        colors = page.evaluate("""() => { const v = window.sparkAuto.viewer; v.renderer.render(v.scene, v.camera);
            const gl = v.renderer.getContext(), w = gl.drawingBufferWidth, h = gl.drawingBufferHeight, px = new Uint8Array(w * h * 4);
            gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px); const seen = new Set();
            for (let i = 0; i < px.length; i += 4 * 97) seen.add(px[i] >> 3 << 10 | px[i + 1] >> 3 << 5 | px[i + 2] >> 3); return seen.size; }""")
        assert colors > 25, f"only {colors} colors drawn"

        # exploded view moves parts apart, and back
        home = page.evaluate("window.sparkAuto.viewer.parts.get('engine-block').objects[0].position.y")
        page.evaluate("document.getElementById('explode').value = 100; document.getElementById('explode').dispatchEvent(new Event('input'))")
        _settle(page, "explode", 1)
        assert page.evaluate("window.sparkAuto.viewer.parts.get('engine-block').objects[0].position.y") == pytest.approx(home + 60, abs=0.01)
        page.click("#reset"); _settle(page, "explode", 0)
        assert page.evaluate("window.sparkAuto.viewer.parts.get('engine-block').objects[0].position.y") == pytest.approx(home, abs=0.01)

        # hood opens on its hinge: the front edge rises
        page.click("#hood"); _settle(page, "hood", 1)
        assert page.get_attribute("#hood", "aria-pressed") == "true"
        assert page.evaluate("""() => { const v = window.sparkAuto.viewer, o = v.parts.get('hood').objects[0]; o.updateMatrixWorld(true);
            const front = o.children[0].localToWorld(new (o.position.constructor)(22, 0, 0)); return front.y; }""") > 60
        page.click("#hood"); _settle(page, "hood", 0)

        # X-ray makes body panels see-through and leaves the engine solid
        page.click("#xray")
        assert page.evaluate("window.sparkAuto.viewer.parts.get('cab').meshes[0].material.opacity") < 0.3
        assert page.evaluate("window.sparkAuto.viewer.parts.get('engine-block').meshes[0].material.opacity") == 1
        page.click("#xray")
        assert page.evaluate("window.sparkAuto.viewer.parts.get('cab').meshes[0].material.opacity") == 1

        # picking a part from the list shows its numbers, flagged as demo values
        page.click(".part-row[data-part='oil-pan']")
        assert page.inner_text("#tab-part h2") == "Oil pan"
        assert "25 ft-lb" in page.inner_text("#tab-part") and "Demo value. Not for a real vehicle." in page.inner_text("#tab-part")
        assert page.evaluate("window.sparkAuto.viewer.selected") == "oil-pan" and page.get_attribute("#xray", "aria-pressed") == "true"

        # tapping the vehicle itself selects what is under the pointer
        page.click("#reset"); page.wait_for_function("!window.sparkAuto.viewer.fly"); page.wait_for_timeout(400)
        spot = page.evaluate("window.sparkAuto.viewer.screenPoint('wheel-front-right')")
        page.mouse.click(spot["x"], spot["y"])
        assert page.inner_text("#tab-part h2") == "Front wheel, passenger side"

        # scan: codes appear with their meaning, and their parts light up
        page.click("button[data-tab='scan']"); page.click("#scan-go")
        page.wait_for_selector(".card[data-code='P0441']")
        scan_text = page.inner_text("#scan-out")
        assert "Demo mode" in scan_text and "EVAP purge flow incorrect" in scan_text and "P0302" in scan_text and "P0171" in scan_text
        assert sorted(page.evaluate("[...window.sparkAuto.viewer.faults]")) == ["ignition-coils", "intake-manifold", "purge-valve"]
        assert page.locator(".part-row.fault").count() == 3

        # chat: asking from a code card sends the question and shows the answer, its parts and its sources
        page.click(".card[data-code='P0441'] >> text=Ask the repair chat about P0441")
        page.wait_for_selector(".msg.bot[data-mode='model']")
        assert "Check the fuel cap first" in page.inner_text(".msg.bot")
        assert page.locator(".msg.bot .chip[data-part='purge-valve']").count() == 1
        assert "From your documents" in page.inner_text(".msg.bot summary")

        assert problems == [], problems
        assert outside == [], outside
        page.close()
    finally:
        server.should_exit = True


def test_phone_size_layout(browser, settings):
    server, base = _serve(settings, "ok")
    try:
        page, problems, outside = _open(browser, base, width=390, height=844)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "the page scrolls sideways on a phone"
        assert not page.locator("#parts-panel").is_visible()
        page.click("button[data-tab='parts']")
        assert page.locator("#tab-parts .part-row").count() == 52
        page.click("#tab-parts .part-row[data-part='battery']")
        assert page.inner_text("#tab-part h2") == "Battery"
        assert problems == [] and outside == []
        page.close()
    finally:
        server.should_exit = True


def test_glb_vehicle_in_a_real_page(browser, settings, tmp_path):
    out = tmp_path / "glb"
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_demo_glb.py"), str(settings.vehicle_dir), str(out)], check=True, capture_output=True)
    settings.vehicle_dir = out
    server, base = _serve(settings, "ok")
    try:
        page, problems, outside = _open(browser, base)
        stats = page.evaluate("window.sparkAuto.viewer.stats()")
        assert stats["parts"] == 52 and stats["missing"] == [] and stats["triangles"] == 5180
        home = page.evaluate("window.sparkAuto.viewer.parts.get('engine-block').objects[0].position.y")
        page.evaluate("document.getElementById('explode').value = 100; document.getElementById('explode').dispatchEvent(new Event('input'))")
        _settle(page, "explode", 1)
        assert page.evaluate("window.sparkAuto.viewer.parts.get('engine-block').objects[0].position.y") == pytest.approx(home + 60, abs=0.01)
        page.click("#reset"); _settle(page, "explode", 0); page.wait_for_function("!window.sparkAuto.viewer.fly"); page.wait_for_timeout(400)
        spot = page.evaluate("window.sparkAuto.viewer.screenPoint('wheel-front-right')")
        page.mouse.click(spot["x"], spot["y"])
        assert page.inner_text("#tab-part h2") == "Front wheel, passenger side"
        assert problems == [] and outside == []
        page.close()
    finally:
        server.should_exit = True
