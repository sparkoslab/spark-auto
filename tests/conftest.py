import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from spark_auto.app import create_app  # noqa: E402
from spark_auto.chat import LlmClient  # noqa: E402
from spark_auto.config import Settings  # noqa: E402
from spark_auto.obd import MockElm327  # noqa: E402


class FakeModelServer:
    """Stands in for llama.cpp / Ollama / vLLM: answers the two OpenAI-style routes the app uses."""

    def __init__(self, answer="Tighten the fuel cap first.", up=True):
        self.answer, self.up, self.requests = answer, up, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if not self.up:
            raise httpx.ConnectError("connection refused", request=request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"object": "list", "data": [{"id": "test-model"}]})
        if request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content)
            self.requests.append({"body": body, "auth": request.headers.get("authorization")})
            return httpx.Response(200, json={"choices": [{"index": 0, "message": {"role": "assistant", "content": self.answer}}]})
        return httpx.Response(404)


@pytest.fixture
def settings(tmp_path):
    s = Settings()
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "notes.md").write_text((ROOT / "my_vehicle_docs" / "EXAMPLE_demo_pickup_notes.md").read_text(encoding="utf-8"), encoding="utf-8")
    s.docs_dir = docs
    return s


@pytest.fixture
def model_server():
    return FakeModelServer()


@pytest.fixture
def client(settings, model_server):
    llm = LlmClient("http://model.test/v1", transport=httpx.MockTransport(model_server))
    with TestClient(create_app(settings, transport=MockElm327(), llm=llm)) as c:
        yield c
