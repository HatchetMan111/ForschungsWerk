from __future__ import annotations

import io
import time

from conftest import configure, login

from forschungswerk import store


def wait_for(fn, predicate, timeout: float = 20.0, interval: float = 0.1):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = fn()
        if predicate(last):
            return last
        time.sleep(interval)
    raise AssertionError(f"Bedingung nicht erfüllt; letzter Zustand: {last!r}")


def _setup_project(client):
    configure(client)
    project = client.post(
        "/api/projects",
        json={"name": "Testprojekt", "description": "Beschreibung", "research_question": "Wie funktioniert X?"},
    ).json()
    thread = client.post(f"/api/projects/{project['id']}/threads", json={}).json()
    return project, thread


def test_project_thread_crud_and_artifact_security(auth_client):
    client = auth_client
    project = client.post("/api/projects", json={"name": "Mein Projekt", "description": "d", "research_question": "f"}).json()
    pid = project["id"]
    assert project["thread_count"] == 0

    patched = client.patch(f"/api/projects/{pid}", json={"name": "Umbenannt", "archived": False}).json()
    assert patched["name"] == "Umbenannt"
    assert client.get(f"/api/projects/{pid}").status_code == 200

    thread = client.post(f"/api/projects/{pid}/threads", json={"title": "Erster Thread"}).json()
    tid = thread["id"]
    assert thread["title"] == "Erster Thread"
    upd = client.patch(f"/api/threads/{tid}", json={"title": "Neuer Titel", "thinking_level": "high"}).json()
    assert upd["title"] == "Neuer Titel"
    assert upd["thinking_level"] == "high"
    assert client.patch(f"/api/threads/{tid}", json={"thinking_level": "bogus"}).status_code == 400

    # Upload + Dateiliste + Download
    up = client.post(
        f"/api/projects/{pid}/upload",
        files={"file": ("paper 01.pdf", io.BytesIO(b"%PDF-1.4 test"), "application/pdf")},
    )
    assert up.status_code == 200, up.text
    entry = up.json()
    assert entry["path"].startswith("uploads/")
    listing = client.get(f"/api/projects/{pid}/files").json()
    assert any(e["name"] == "uploads" for e in listing["entries"])
    uploads = client.get(f"/api/projects/{pid}/files", params={"path": "uploads"}).json()
    assert uploads["entries"][0]["name"].startswith("paper 01")
    f = client.get(f"/api/projects/{pid}/file", params={"path": entry["path"]})
    assert f.status_code == 200
    assert f.content == b"%PDF-1.4 test"
    assert f.headers["content-type"].startswith("application/pdf")

    # Pfad-Traversal und Session-Schutz
    assert client.get(f"/api/projects/{pid}/file", params={"path": "../etc/passwd"}).status_code == 400
    assert client.get(f"/api/projects/{pid}/file", params={"path": ".sessions/x"}).status_code == 400
    assert client.get(f"/api/projects/{pid}/file", params={"path": "outputs/../../../etc/passwd"}).status_code == 400
    assert client.get(f"/api/projects/{pid}/files", params={"path": ".sessions"}).status_code == 400

    # Dateiname wird bereinigt und dedupliziert
    up2 = client.post(f"/api/projects/{pid}/upload", files={"file": ("paper 01.pdf", io.BytesIO(b"2"), "application/pdf")}).json()
    assert up2["path"] != entry["path"]

    # Thread löschen (soft), dann Projekt löschen (inkl. Verzeichnis)
    assert client.delete(f"/api/threads/{tid}").status_code == 200
    assert client.get(f"/api/threads/{tid}").status_code == 404
    base = store.project_dir(pid)
    assert base.exists()
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert not base.exists()
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_workflows_and_meta(auth_client):
    client = auth_client
    wf = client.get("/api/workflows").json()["workflows"]
    ids = [w["id"] for w in wf]
    assert "deepresearch" in ids and "lit" in ids and "replicate" in ids
    assert all(w["command"].startswith("/") for w in wf)
    meta = client.get("/api/meta").json()
    assert meta["configured"] is False
    configure(client)
    assert client.get("/api/meta").json()["configured"] is True


def test_prompt_requires_configuration(auth_client):
    client = auth_client
    project = client.post("/api/projects", json={"name": "Ohne Key"}).json()
    thread = client.post(f"/api/projects/{project['id']}/threads", json={}).json()
    resp = client.post(f"/api/threads/{thread['id']}/prompt", json={"message": "Hallo"})
    assert resp.status_code == 400
    assert "OpenRouter" in resp.json()["detail"]


def test_prompt_streams_answer_tool_and_artifact(auth_client):
    client = auth_client
    project, thread = _setup_project(client)
    tid = thread["id"]
    resp = client.post(
        f"/api/threads/{tid}/prompt",
        json={"message": "/deepresearch Testthema zu Tool und Artefakt"},
    )
    assert resp.status_code == 202, resp.text
    detail = wait_for(
        lambda: client.get(f"/api/threads/{tid}").json(),
        lambda d: bool(d["runs"]) and d["runs"][0]["status"] in ("done", "error", "aborted"),
    )
    run = detail["runs"][0]
    assert run["status"] == "done", run
    assert run["total_tokens"] > 0
    assert run["cost"] > 0
    assert detail["thread"]["title"].startswith("/deepresearch Testthema")
    assert detail["thread"]["session_file"]

    msgs = detail["messages"]
    assert msgs[0]["role"] == "user"
    assistant = [m for m in msgs if m["role"] == "assistant"]
    assert len(assistant) >= 2
    assert "Ich starte die Recherche" in assistant[0]["content"]
    assert assistant[0]["thinking"]
    assert assistant[0]["tool_calls"], assistant[0]
    tc = assistant[0]["tool_calls"][0]
    assert tc["name"] == "web_search"
    assert tc["status"] == "done"
    assert "Quellen gefunden" in tc["result_text"]
    final = assistant[-1]
    assert "Deep Research" in final["content"]
    assert final["status"] == "done"
    assert final["usage"]["totalTokens"] > 0

    # Artefakte wurden vom Agenten im Projektordner angelegt
    files = client.get(f"/api/projects/{project['id']}/files").json()["entries"]
    outputs = next(e for e in files if e["name"] == "outputs")
    assert outputs["type"] == "dir"
    out_files = client.get(f"/api/projects/{project['id']}/files", params={"path": "outputs"}).json()["entries"]
    names = [e["name"] for e in out_files]
    assert any(n.startswith("testthema-zu-tool") and n.endswith(".md") for n in names)
    md_path = next(e["path"] for e in out_files if e["name"].startswith("testthema-zu-tool") and e["name"].endswith(".md"))
    content = client.get(f"/api/projects/{project['id']}/file", params={"path": md_path})
    assert content.status_code == 200
    assert "Kernergebnisse" in content.text


def test_confirmation_dialog_roundtrip(auth_client):
    client = auth_client
    project, thread = _setup_project(client)
    tid = thread["id"]
    resp = client.post(f"/api/threads/{tid}/prompt", json={"message": "/replicate 2401.12345 BESTÄTIGUNG"})
    assert resp.status_code == 202
    detail = wait_for(
        lambda: client.get(f"/api/threads/{tid}").json(),
        lambda d: bool(d["pending_ui"]),
    )
    ui = detail["pending_ui"][0]
    assert ui["method"] == "confirm"
    assert ui["title"] == "Bestätigung erforderlich"
    r = client.post(f"/api/threads/{tid}/ui-response", json={"id": ui["id"], "confirmed": True})
    assert r.status_code == 200
    detail = wait_for(
        lambda: client.get(f"/api/threads/{tid}").json(),
        lambda d: bool(d["runs"]) and d["runs"][0]["status"] in ("done", "error", "aborted"),
    )
    assert detail["runs"][0]["status"] == "done", detail["runs"][0]
    assistant = [m for m in detail["messages"] if m["role"] == "assistant"]
    assert assistant and "Antwort (Mock)" in assistant[-1]["content"]


def test_abort_running_turn(auth_client, monkeypatch):
    client = auth_client
    monkeypatch.setenv("FAKE_FEYNMAN_DELAY", "0.06")
    project, thread = _setup_project(client)
    tid = thread["id"]
    resp = client.post(
        f"/api/threads/{tid}/prompt",
        json={"message": "/deepresearch Sehr langer Lauf mit Tool und vielen Textstücken zum Abbrechen"},
    )
    assert resp.status_code == 202
    time.sleep(0.25)
    # Während des Laufs: zweiter Prompt wird abgelehnt
    second = client.post(f"/api/threads/{tid}/prompt", json={"message": "Nochmal"})
    assert second.status_code == 409
    ab = client.post(f"/api/threads/{tid}/abort")
    assert ab.status_code == 200 and ab.json()["aborted"] is True
    detail = wait_for(
        lambda: client.get(f"/api/threads/{tid}").json(),
        lambda d: bool(d["runs"]) and d["runs"][0]["status"] in ("done", "error", "aborted"),
        timeout=25,
    )
    assert detail["runs"][0]["status"] in ("aborted", "done"), detail["runs"][0]
    assert detail["active_run"] is None
