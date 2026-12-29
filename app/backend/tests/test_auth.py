from __future__ import annotations

from conftest import configure, login


def test_health_is_public(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["app"] == "ForschungsWerk"
    assert "feynman_version" in data


def test_api_requires_login(client):
    assert client.get("/api/projects").status_code == 401
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is False


def test_login_logout_and_password_change(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "falsch"}).status_code == 401
    login(client)
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "admin"

    # Falsches aktuelles Passwort
    bad = client.post("/api/auth/password", json={"current_password": "nope", "new_password": "neuespasswort1"})
    assert bad.status_code == 400

    ok = client.post("/api/auth/password", json={"current_password": "testpass123", "new_password": "neuespasswort1"})
    assert ok.status_code == 200
    # Session wurde erneuert; Logout beendet sie
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").json()["authenticated"] is False
    # Neues Passwort gilt
    login(client, password="neuespasswort1")
    assert client.get("/api/auth/me").json()["authenticated"] is True


def test_login_rate_limit(client):
    for _ in range(10):
        assert client.post("/api/auth/login", json={"username": "admin", "password": "x"}).status_code == 401
    resp = client.post("/api/auth/login", json={"username": "admin", "password": "testpass123"})
    assert resp.status_code == 429


def test_settings_roundtrip(auth_client):
    client = auth_client
    data = client.get("/api/settings").json()
    assert data["openrouter_configured"] is False
    assert data["default_thinking"] == "medium"

    configure(client)
    data = client.get("/api/settings").json()
    assert data["openrouter_configured"] is True
    assert data["openrouter_api_key_masked"].endswith("7890")
    assert "sk-or-test" not in str(data)
    assert data["default_model"] == "anthropic/claude-sonnet-5.6"

    # Thinking-Level validieren
    bad = client.put("/api/settings", json={"default_thinking": "ultra"})
    assert bad.status_code == 400
    ok = client.put("/api/settings", json={"default_thinking": "high", "crossref_mailto": "test@example.org"})
    assert ok.status_code == 200
    assert ok.json()["default_thinking"] == "high"
    assert ok.json()["crossref_mailto"] == "test@example.org"

    # Key löschen
    cleared = client.put("/api/settings", json={"openrouter_api_key": ""})
    assert cleared.status_code == 200
    assert cleared.json()["openrouter_configured"] is False


def test_openrouter_test_endpoint_without_key(auth_client):
    resp = auth_client.post("/api/settings/openrouter/test", json={})
    assert resp.status_code == 400
    ok = auth_client.post("/api/settings/openrouter/test", json={"api_key": "sk-or-test-abcdef1234"})
    assert ok.status_code == 200
    assert ok.json()["ok"] is True


def test_origin_check(auth_client):
    resp = auth_client.post(
        "/api/projects",
        json={"name": "Test"},
        headers={"Origin": "https://evil.example"},
    )
    assert resp.status_code == 403
