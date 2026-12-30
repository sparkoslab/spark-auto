import httpx
from fastapi.testclient import TestClient

from spark_auto.app import create_app, make_transport
from spark_auto.chat import LlmClient
from spark_auto.config import Settings
from spark_auto.obd import MockElm327

import pytest


def test_health(client):
    body = client.get("/api/health").json()
    assert body["ok"] and body["vehicle"] == "Demo Pickup" and body["parts"] >= 40
    assert body["obd"] == {"mode": "mock", "demo": True}


def test_vehicle(client):
    body = client.get("/api/vehicle").json()
    assert body["model"]["type"] == "primitives" and {p["id"] for p in body["parts"]} >= {"hood", "purge-valve", "engine-block"}


def test_scan_explains_each_code_and_links_parts(client):
    r = client.post("/api/obd/scan")
    assert r.status_code == 200
    body = r.json()
    assert body["demo"] is True and body["mil_on"] is True
    stored = {c["code"]: c for c in body["stored"]}
    assert set(stored) == {"P0441", "P0302"} and [c["code"] for c in body["pending"]] == ["P0171"]
    assert stored["P0441"]["parts"] == ["purge-valve"] and stored["P0441"]["severity"] == "low" and stored["P0441"]["check_first"]
    assert stored["P0302"]["parts"] == ["ignition-coils"] and stored["P0302"]["severity"] == "high"    # matched through P030*
    assert body["live"]["engine_rpm"]["unit"] == "rpm"


def test_live(client):
    assert client.get("/api/obd/live").json()["live"]["coolant_temp"]["unit"] == "°F"


def test_code_lookup(client):
    assert client.get("/api/dtc/p0420").json()["parts"] == ["catalytic-converter"]
    assert client.get("/api/dtc/P1999").json()["title"] == "Maker-specific code"
    assert client.get("/api/dtc/banana").status_code == 422


def test_scanner_trouble_becomes_a_503_with_a_reason(settings):
    class Unplugged(MockElm327):
        def open(self):
            raise ConnectionError("adapter not found")
    with TestClient(create_app(settings, transport=Unplugged())) as c:
        r = c.post("/api/obd/scan")
        assert r.status_code == 503 and "adapter not found" in r.json()["detail"]
        assert c.get("/api/obd/live").status_code == 503


def test_docs_listing(client):
    body = client.get("/api/docs").json()
    assert body["files"] == {"notes.md": body["chunks"]} and body["chunks"] >= 2


def test_llm_status_up_and_down(client, settings):
    assert client.get("/api/llm").json() == {"reachable": True, "url": settings.llm_url, "models": ["test-model"]}
    def refuse(request):
        raise httpx.ConnectError("refused", request=request)
    down = LlmClient("http://model.test/v1", transport=httpx.MockTransport(refuse))
    with TestClient(create_app(settings, transport=MockElm327(), llm=down)) as c:
        assert c.get("/api/llm").json()["reachable"] is False


def test_page_and_its_files_are_served(client):
    page = client.get("/")
    assert page.status_code == 200 and "Spark Auto" in page.text and 'type="importmap"' in page.text
    for path in ("/app.js", "/viewer.js", "/style.css", "/vendor/three/three.module.min.js", "/vendor/three/OrbitControls.js", "/vendor/three/GLTFLoader.js"):
        assert client.get(path).status_code == 200, path
    assert client.get("/vehicle-model.glb").status_code == 404          # the demo is built from shapes: no model file


def test_glb_vehicle_serves_its_model(settings, tmp_path):
    import subprocess, sys
    from conftest import ROOT
    out = tmp_path / "glb"
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_demo_glb.py"), str(settings.vehicle_dir), str(out)], check=True, capture_output=True)
    settings.vehicle_dir = out
    with TestClient(create_app(settings, transport=MockElm327())) as c:
        r = c.get("/vehicle-model.glb")
        assert r.status_code == 200 and r.content[:4] == b"glTF" and r.headers["content-type"] == "model/gltf-binary"
        assert c.get("/api/vehicle").json()["model"]["type"] == "glb"


def test_settings_from_environment(tmp_path):
    s = Settings.from_env({"SPARK_AUTO_PORT": "9000", "SPARK_AUTO_OBD": "SERIAL", "SPARK_AUTO_OBD_PORT": "/dev/ttyUSB0",
                           "SPARK_AUTO_LLM_URL": "http://127.0.0.1:11434/v1", "SPARK_AUTO_LLM_MODEL": "my-model", "SPARK_AUTO_DOCS": str(tmp_path)})
    assert (s.port, s.obd_mode, s.obd_port, s.llm_url, s.llm_model, s.docs_dir) == (9000, "serial", "/dev/ttyUSB0", "http://127.0.0.1:11434/v1", "my-model", tmp_path.resolve())
    assert make_transport(s).name == "serial"
    assert Settings.from_env({}).obd_mode == "mock" and make_transport(Settings.from_env({})).name == "mock"
    with pytest.raises(ValueError):
        Settings.from_env({"SPARK_AUTO_OBD": "carrier-pigeon"})
    with pytest.raises(ValueError, match="SPARK_AUTO_OBD_ADDRESS"):
        make_transport(Settings.from_env({"SPARK_AUTO_OBD": "ble"}))
    with pytest.raises(ValueError, match="SPARK_AUTO_OBD_PORT"):
        make_transport(Settings.from_env({"SPARK_AUTO_OBD": "serial"}))
