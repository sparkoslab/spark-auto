"""The web server: serves the 3D viewer and a small JSON API for the vehicle, the scanner and the chat."""
from __future__ import annotations

import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .chat import Assistant, DocIndex, LlmClient, LlmUnavailable
from .config import Settings
from .obd import AdapterError, BleTransport, Elm327, MockElm327, SerialTransport, describe
from .obd.dtc import load_descriptions
from .vehicle import load_vehicle

_CODE = re.compile(r"^[PCBU][0-3][0-9A-F]{3}$")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    part_id: str | None = None
    dtcs: list[str] = Field(default_factory=list, max_length=20)
    history: list[dict] = Field(default_factory=list, max_length=40)


def make_transport(settings: Settings):
    if settings.obd_mode == "serial":
        if not settings.obd_port:
            raise ValueError("SPARK_AUTO_OBD=serial also needs SPARK_AUTO_OBD_PORT")
        return SerialTransport(settings.obd_port, settings.obd_baud)
    if settings.obd_mode == "ble":
        if not settings.obd_address:
            raise ValueError("SPARK_AUTO_OBD=ble also needs SPARK_AUTO_OBD_ADDRESS")
        return BleTransport(settings.obd_address, settings.obd_write_uuid, settings.obd_notify_uuid)
    return MockElm327()


def create_app(settings: Settings | None = None, transport=None, llm: LlmClient | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    vehicle = load_vehicle(settings.vehicle_dir)
    descriptions = load_descriptions(str(settings.dtc_file))
    scanner = Elm327(transport or make_transport(settings))
    demo = scanner.transport.name == "mock"
    docs = DocIndex(settings.docs_dir)
    llm = llm or LlmClient(settings.llm_url, settings.llm_model, settings.llm_api_key, settings.llm_timeout)
    assistant = Assistant(vehicle, docs, llm, descriptions)

    @asynccontextmanager
    async def lifespan(_app):
        yield
        try:
            scanner.close()      # let go of the adapter when the server stops
        except Exception:
            pass

    app = FastAPI(title="Spark Auto", version=__version__, lifespan=lifespan, docs_url="/api/docs-ui", redoc_url=None,
                  openapi_url="/api/openapi.json")

    def explain(code: str) -> dict:
        return {**describe(code, descriptions), "parts": assistant.parts_for_code(code)}

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__, "vehicle": vehicle["vehicle"]["name"], "parts": len(vehicle["parts"]),
                "obd": {"mode": scanner.transport.name, "demo": demo}, "llm_url": settings.llm_url}

    @app.get("/api/vehicle")
    def get_vehicle():
        return vehicle

    @app.get("/api/dtc/{code}")
    def get_code(code: str):
        code = code.upper()
        if not _CODE.match(code):
            raise HTTPException(422, "A trouble code looks like P0441: one of P, C, B, U and four more characters.")
        return explain(code)

    @app.post("/api/obd/scan")
    def scan():
        try:
            result = scanner.scan().to_dict()
        except (AdapterError, ConnectionError, TimeoutError, RuntimeError, OSError) as e:
            raise HTTPException(503, f"Scanner problem: {e}") from e
        for kind in ("stored", "pending", "permanent"):
            result[kind] = [explain(code) for code in result[kind]]
        result["demo"] = demo
        return result

    @app.get("/api/obd/live")
    def live():
        try:
            return {"demo": demo, "live": scanner.live()}
        except (AdapterError, ConnectionError, TimeoutError, RuntimeError, OSError) as e:
            raise HTTPException(503, f"Scanner problem: {e}") from e

    @app.get("/api/docs")
    def list_docs():
        return docs.summary()

    @app.get("/api/llm")
    def llm_status():
        try:
            return {"reachable": True, "url": settings.llm_url, "models": llm.models()}
        except LlmUnavailable as e:
            return {"reachable": False, "url": settings.llm_url, "error": str(e)[:200]}

    @app.post("/api/chat")
    async def chat(req: ChatRequest):
        dtcs = [c.upper() for c in req.dtcs if _CODE.match(c.upper())]
        return await run_in_threadpool(assistant.reply, req.message, req.part_id, dtcs, req.history)

    model = vehicle["model"]
    if model["type"] == "glb":
        glb_path = (settings.vehicle_dir / model["file"]).resolve()

        @app.get("/vehicle-model.glb")
        def vehicle_model():
            return FileResponse(glb_path, media_type="model/gltf-binary")

    app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app
