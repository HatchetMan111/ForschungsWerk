from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import login

from forschungswerk import openrouter

MODELS = [
    {
        "id": "anthropic/claude-sonnet-5.6",
        "name": "Anthropic: Claude Sonnet 5.6",
        "context_length": 200000,
        "pricing": {"prompt": "0.000003", "completion": "0.000015"},
        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
    },
    {
        "id": "openai/gpt-6.3-astra",
        "name": "OpenAI: GPT-6.3 Astra",
        "context_length": 256000,
        "pricing": {"prompt": "0.0000025", "completion": "0.00001"},
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
    },
    {
        "id": "anthropic/claude-sonnet-5.6:batch",
        "name": "Claude Sonnet batch",
        "context_length": 200000,
        "pricing": {"prompt": "0.0000015", "completion": "0.0000075"},
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
    },
    {
        "id": "black-forest-labs/flux-2",
        "name": "Bildmodell",
        "context_length": None,
        "pricing": {"prompt": "0", "completion": "0"},
        "architecture": {"input_modalities": ["text"], "output_modalities": ["image"]},
    },
    {
        "id": "deepseek/deepseek-v4.1-flash:free",
        "name": "DeepSeek free",
        "context_length": 128000,
        "pricing": {"prompt": "0", "completion": "0"},
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
    },
]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.endswith("/key"):
            auth = self.headers.get("Authorization", "")
            if auth == "Bearer sk-or-good-1234567890":
                self._json({"data": {"label": "Testkey", "usage": 0.12, "limit": 10, "limit_remaining": 9.88, "is_free_tier": False}})
            else:
                self._json({"error": {"message": "User not found", "code": 401}}, 401)
            return
        if self.path.endswith("/models"):
            self._json({"data": MODELS})
            return
        self._json({"error": "not found"}, 404)


@pytest.fixture
def openrouter_server(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}/v1"
    monkeypatch.setenv("FW_OPENROUTER_BASE_URL", base)
    monkeypatch.delenv("FW_SKIP_OPENROUTER_CHECK", raising=False)
    openrouter._model_cache["models"] = []
    openrouter._model_cache["ts"] = 0.0
    try:
        yield base
    finally:
        server.shutdown()
        server.server_close()


def test_normalize_models_filters_and_ranks():
    models = openrouter.normalize_models(MODELS)
    ids = [m["id"] for m in models]
    assert "anthropic/claude-sonnet-5.6" in ids
    assert "openai/gpt-6.3-astra" in ids
    assert "deepseek/deepseek-v4.1-flash:free" in ids
    # Batch-Variante und Bildmodell werden ausgeblendet
    assert "anthropic/claude-sonnet-5.6:batch" not in ids
    assert "black-forest-labs/flux-2" not in ids
    assert models[0]["recommended"] is True
    assert openrouter.pick_default_model(models) == models[0]["id"]
    assert models[0]["pricing"]["prompt_per_m"] == pytest.approx(3.0)
    free = next(m for m in models if m["id"].endswith(":free"))
    assert free["free"] is True


def test_validate_key_and_fetch_models(openrouter_server):
    info = asyncio.run(openrouter.validate_key("sk-or-good-1234567890"))
    assert info["valid"] is True
    assert info["label"] == "Testkey"
    assert info["limit_remaining"] == pytest.approx(9.88)
    with pytest.raises(openrouter.OpenRouterError) as exc:
        asyncio.run(openrouter.validate_key("sk-or-bad"))
    assert "abgelehnt" in str(exc.value)
    models = asyncio.run(openrouter.fetch_models("sk-or-good-1234567890", force=True))
    assert len(models) == 3
    assert models[0]["id"] == "anthropic/claude-sonnet-5.6"


def test_settings_put_validates_key_and_picks_default_model(client, openrouter_server):
    login(client)
    bad = client.put("/api/settings", json={"openrouter_api_key": "sk-or-bad"})
    assert bad.status_code == 400
    assert "abgelehnt" in bad.json()["detail"]
    assert client.get("/api/settings").json()["openrouter_configured"] is False

    ok = client.put("/api/settings", json={"openrouter_api_key": "sk-or-good-1234567890"})
    assert ok.status_code == 200, ok.text
    data = ok.json()
    assert data["openrouter_configured"] is True
    assert data["default_model"] == "anthropic/claude-sonnet-5.6"

    status = client.get("/api/settings/openrouter").json()
    assert status["configured"] is True
    assert status["key_info"]["valid"] is True

    models = client.get("/api/openrouter/models").json()
    assert len(models["models"]) == 3

    # Test-Endpoint mit ungültigem Key
    t = client.post("/api/settings/openrouter/test", json={"api_key": "sk-or-bad"})
    assert t.status_code == 400
