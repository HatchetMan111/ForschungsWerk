from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

FAKE_FEYNMAN = Path(__file__).with_name("fake_feynman.py")
os.chmod(FAKE_FEYNMAN, 0o755)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("FW_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FW_FEYNMAN_BIN", str(FAKE_FEYNMAN))
    monkeypatch.setenv("FW_FRONTEND_DIST", str(tmp_path / "dist"))
    monkeypatch.setenv("FW_SKIP_OPENROUTER_CHECK", "1")
    monkeypatch.setenv("FW_ADMIN_PASSWORD", "testpass123")
    monkeypatch.setenv("FAKE_FEYNMAN_DELAY", "0.004")
    monkeypatch.setenv("FW_IDLE_TIMEOUT", "60")
    monkeypatch.setenv("FW_RUN_TIMEOUT", "60")
    from forschungswerk import auth, db, openrouter

    db.reset_initialization_flag()
    auth.login_limiter._hits.clear()
    openrouter._model_cache["models"] = []
    openrouter._model_cache["ts"] = 0.0
    from forschungswerk.main import app

    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, username: str = "admin", password: str = "testpass123") -> None:
    resp = client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text


def configure(client: TestClient, model: str = "anthropic/claude-sonnet-5.6") -> None:
    resp = client.put("/api/settings", json={"openrouter_api_key": "sk-or-test-1234567890", "default_model": model})
    assert resp.status_code == 200, resp.text


@pytest.fixture
def auth_client(client):
    login(client)
    return client
