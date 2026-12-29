"""FastAPI-Anwendung für ForschungsWerk."""
from __future__ import annotations

import asyncio
import json
import logging
import mimetypes
import os
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel

from . import APP_NAME, VERSION, artifacts, auth, config, db, openrouter, store
from .events import EventBus
from .runtime import RuntimeConflict, RuntimeManager, RuntimeNotConfigured

logging.basicConfig(level=os.getenv("FW_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("forschungswerk")

_health_cache: dict[str, Any] = {"ts": 0.0, "feynman_version": ""}

WORKFLOWS: list[dict[str, Any]] = [
    {
        "id": "deepresearch",
        "command": "/deepresearch",
        "label": "Deep Research",
        "description": "Geplante, quellenreiche Untersuchung mit parallelen Researcher-Agenten und Zitatprüfung.",
        "placeholder": "Thema oder Forschungsfrage, z. B. mechanistische Interpretierbarkeit in LLMs",
        "needs_confirmation": False,
    },
    {
        "id": "lit",
        "command": "/lit",
        "label": "Literaturreview",
        "description": "Literaturüberblick mit Konsens, Widersprüchen und offenen Fragen.",
        "placeholder": "Thema, Labor, PI oder Autor, z. B. RLHF-Alternativen",
        "needs_confirmation": False,
    },
    {
        "id": "summarize",
        "command": "/summarize",
        "label": "Zusammenfassen",
        "description": "Zusammenfassung eines Papers, Repos, PDFs oder einer URL.",
        "placeholder": "arXiv-ID, URL oder Datei im Projekt (z. B. uploads/paper.pdf)",
        "needs_confirmation": False,
    },
    {
        "id": "review",
        "command": "/review",
        "label": "Review",
        "description": "Kritik mit Schweregraden und konkretem Überarbeitungsplan.",
        "placeholder": "Paper, Entwurf, arXiv-ID oder Datei im Projekt",
        "needs_confirmation": False,
    },
    {
        "id": "audit",
        "command": "/audit",
        "label": "Code-Audit",
        "description": "Behauptungen eines Papers gegen den öffentlichen Code prüfen.",
        "placeholder": "arXiv-ID, Paper-URL oder Repo",
        "needs_confirmation": False,
    },
    {
        "id": "compare",
        "command": "/compare",
        "label": "Quellenvergleich",
        "description": "Vergleichsmatrix mehrerer Quellen zu einem Thema.",
        "placeholder": "Thema oder zu vergleichende Quellen",
        "needs_confirmation": False,
    },
    {
        "id": "draft",
        "command": "/draft",
        "label": "Paper-Draft",
        "description": "Paper-artiger Entwurf aus vorhandenen Rechercheergebnissen.",
        "placeholder": "Thema oder Fragestellung des Drafts",
        "needs_confirmation": False,
    },
    {
        "id": "recipe",
        "command": "/recipe",
        "label": "ML-Rezept",
        "description": "Rangfolge umsetzbarer Trainingsrezepte mit Datensätzen und Code.",
        "placeholder": "Aufgabe, z. B. kleines Modell für Mathe-Reasoning finetunen",
        "needs_confirmation": False,
    },
    {
        "id": "replicate",
        "command": "/replicate",
        "label": "Replikation",
        "description": "Replikationsplan für ein Paper, einen Claim oder Benchmark.",
        "placeholder": "Paper, Claim oder Benchmark",
        "needs_confirmation": True,
        "note": "Feynman fragt vor der Ausführung nach Bestätigung und Umgebung.",
    },
    {
        "id": "autoresearch",
        "command": "/autoresearch",
        "label": "Autoresearch",
        "description": "Begrenzte Experiment-Schleife gegen einen Benchmark.",
        "placeholder": "Idee oder Hypothese",
        "needs_confirmation": True,
        "note": "Feynman fragt vor dem Start der Experiment-Schleife nach Bestätigung.",
    },
]


def get_feynman_version() -> str:
    import time

    now = time.monotonic()
    if now - _health_cache["ts"] < 60 and _health_cache["feynman_version"]:
        return _health_cache["feynman_version"]
    try:
        proc = subprocess.run([config.feynman_bin(), "--version"], capture_output=True, text=True, timeout=8)
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        version = out[-1].strip() if out else ""
    except Exception:
        version = ""
    _health_cache["ts"] = now
    _health_cache["feynman_version"] = version
    return version


def is_configured() -> bool:
    cfg = store.get_secret_settings()
    return bool(cfg.get("openrouter_api_key") and cfg.get("default_model"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    admin_pw = os.getenv("FW_ADMIN_PASSWORD")
    if admin_pw and store.count_users() == 0:
        store.ensure_admin(os.getenv("FW_ADMIN_USERNAME", "admin"), admin_pw)
        log.info("Admin-Konto aus FW_ADMIN_PASSWORD angelegt.")
    config.write_feynman_settings()
    app.state.bus = EventBus()
    app.state.runtime = RuntimeManager(app.state.bus)
    await app.state.runtime.start()
    try:
        yield
    finally:
        await app.state.runtime.shutdown()


app = FastAPI(title=APP_NAME, version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ── Middleware: Origin-Prüfung für schreibende API-Aufrufe ──────────────────
@app.middleware("http")
async def origin_check(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/"):
        origin = request.headers.get("origin")
        if origin:
            allowed = {urlparse(origin).netloc}
            extra = os.getenv("FW_ALLOWED_ORIGINS", "")
            for item in extra.split(","):
                item = item.strip()
                if item:
                    allowed.add(urlparse(item).netloc or item)
            host = request.headers.get("host", "")
            if host not in allowed:
                return JSONResponse({"detail": "Ungültige Herkunft (Origin)."}, status_code=403)
    response = await call_next(request)
    return response


def bus(request: Request) -> EventBus:
    return request.app.state.bus


def runtime(request: Request) -> RuntimeManager:
    return request.app.state.runtime


# ── Auth-Abhängigkeit ───────────────────────────────────────────────────────
def current_user(request: Request) -> dict:
    token = request.cookies.get(auth.COOKIE_NAME)
    user = auth.get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Nicht angemeldet.")
    return user


def _client_key(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ── Pydantic-Bodies ─────────────────────────────────────────────────────────
class LoginIn(BaseModel):
    username: str
    password: str


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


class ProjectIn(BaseModel):
    name: str
    description: str = ""
    research_question: str = ""


class ProjectPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    research_question: str | None = None
    archived: bool | None = None


class ThreadIn(BaseModel):
    title: str | None = None
    model: str | None = None
    thinking_level: str | None = None


class ThreadPatch(BaseModel):
    title: str | None = None
    model: str | None = None
    thinking_level: str | None = None


class PromptIn(BaseModel):
    message: str = ""
    images: list[dict[str, Any]] | None = None
    streaming_behavior: str | None = None


class UIResponseIn(BaseModel):
    id: str
    value: str | None = None
    confirmed: bool | None = None
    cancelled: bool | None = None


class SettingsIn(BaseModel):
    openrouter_api_key: str | None = None
    default_model: str | None = None
    default_thinking: str | None = None
    openalex_api_key: str | None = None
    semantic_scholar_api_key: str | None = None
    crossref_mailto: str | None = None


class KeyTestIn(BaseModel):
    api_key: str | None = None


# ── Health / Meta ───────────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": VERSION,
        "feynman_version": get_feynman_version(),
        "configured": is_configured(),
    }


@app.get("/api/meta")
async def meta(user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    cfg = store.get_secret_settings()
    return {
        "app": APP_NAME,
        "version": VERSION,
        "feynman_version": get_feynman_version(),
        "configured": bool(cfg.get("openrouter_api_key") and cfg.get("default_model")),
        "default_model": cfg.get("default_model") or "",
        "default_thinking": cfg.get("default_thinking") or "medium",
        "runtime": mgr.active_summary(),
    }


# ── Auth ────────────────────────────────────────────────────────────────────
def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=auth.COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=config.cookie_secure(),
        max_age=config.session_ttl_days() * 86400,
        path="/",
    )


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    key = _client_key(request)
    if not auth.login_limiter.allow(key):
        raise HTTPException(status_code=429, detail="Zu viele Anmeldeversuche. Bitte einige Minuten warten.")
    user = store.get_user_by_username(body.username)
    if not user or not auth.verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Benutzername oder Passwort falsch.")
    auth.login_limiter.reset(key)
    token = auth.create_session(user["id"])
    _set_session_cookie(response, token)
    return {"id": user["id"], "username": user["username"]}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    auth.revoke_session(request.cookies.get(auth.COOKIE_NAME))
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    token = request.cookies.get(auth.COOKIE_NAME)
    user = auth.get_user_by_token(token)
    if not user:
        return {"authenticated": False}
    return {"authenticated": True, "id": user["id"], "username": user["username"]}


@app.post("/api/auth/password")
def change_password(body: PasswordIn, request: Request, response: Response, user: dict = Depends(current_user)):
    row = store.get_user_by_username(user["username"])
    if not row or not auth.verify_password(body.current_password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="Aktuelles Passwort ist falsch.")
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="Neues Passwort muss mindestens 8 Zeichen lang sein.")
    store.set_user_password(user["id"], body.new_password)
    auth.revoke_all_sessions(user["id"])
    token = auth.create_session(user["id"])
    _set_session_cookie(response, token)
    return {"ok": True}


# ── Einstellungen ───────────────────────────────────────────────────────────
@app.get("/api/settings")
def get_settings(user: dict = Depends(current_user)):
    data = store.public_settings()
    data["app_version"] = VERSION
    data["feynman_version"] = get_feynman_version()
    return data


@app.get("/api/settings/openrouter")
async def openrouter_status(user: dict = Depends(current_user)):
    cfg = store.get_secret_settings()
    key = cfg.get("openrouter_api_key") or ""
    if not key:
        return {"configured": False}
    try:
        info = await openrouter.validate_key(key)
        return {"configured": True, "key_info": info}
    except openrouter.OpenRouterError as exc:
        return {"configured": True, "key_info": None, "error": str(exc)}


@app.post("/api/settings/openrouter/test")
async def openrouter_test(body: KeyTestIn, user: dict = Depends(current_user)):
    key = (body.api_key or "").strip() or (store.get_secret_settings().get("openrouter_api_key") or "")
    if not key:
        raise HTTPException(status_code=400, detail="Kein API-Key angegeben.")
    try:
        info = await openrouter.validate_key(key)
    except openrouter.OpenRouterError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "key_info": info}


@app.put("/api/settings")
async def update_settings(body: SettingsIn, request: Request, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    fields = body.model_fields_set
    key_changed = False
    try:
        if "openrouter_api_key" in fields:
            new_key = (body.openrouter_api_key or "").strip()
            if new_key:
                info = await openrouter.validate_key(new_key)
                store.set_setting("openrouter_api_key", new_key)
                key_changed = True
                try:
                    openrouter.refresh_model_cache(await openrouter.fetch_models(new_key, force=True))
                except openrouter.OpenRouterError:
                    pass
            else:
                store.set_setting("openrouter_api_key", None)
                key_changed = True
        if "default_model" in fields:
            model = (body.default_model or "").strip()
            store.set_setting("default_model", model or None)
        if "default_thinking" in fields:
            level = (body.default_thinking or "medium").strip()
            if level not in store.THINKING_LEVELS:
                raise ValueError("Ungültiges Thinking-Level.")
            store.set_setting("default_thinking", level)
        if "openalex_api_key" in fields:
            store.set_setting("openalex_api_key", (body.openalex_api_key or "").strip() or None)
        if "semantic_scholar_api_key" in fields:
            store.set_setting("semantic_scholar_api_key", (body.semantic_scholar_api_key or "").strip() or None)
        if "crossref_mailto" in fields:
            store.set_setting("crossref_mailto", (body.crossref_mailto or "").strip() or None)
    except openrouter.OpenRouterError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # Wenn ein Key gesetzt ist, aber noch kein Modell gewählt wurde, Empfehlung setzen.
    cfg = store.get_secret_settings()
    if cfg.get("openrouter_api_key") and not cfg.get("default_model"):
        try:
            models = await openrouter.fetch_models(cfg["openrouter_api_key"])
            default = openrouter.pick_default_model(models)
            if default:
                store.set_setting("default_model", default)
        except openrouter.OpenRouterError:
            pass

    config.write_feynman_settings()
    if key_changed:
        await mgr.drop_idle_workers()
    data = store.public_settings()
    data["app_version"] = VERSION
    data["feynman_version"] = get_feynman_version()
    return data


@app.get("/api/openrouter/models")
async def openrouter_models(refresh: bool = False, user: dict = Depends(current_user)):
    cfg = store.get_secret_settings()
    try:
        models = await openrouter.fetch_models(cfg.get("openrouter_api_key"), force=refresh)
    except openrouter.OpenRouterError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"models": models, "default": openrouter.pick_default_model(models)}


# ── Workflows ───────────────────────────────────────────────────────────────
@app.get("/api/workflows")
def workflows(user: dict = Depends(current_user)):
    return {"workflows": WORKFLOWS}


# ── Projekte ────────────────────────────────────────────────────────────────
@app.get("/api/projects")
async def list_projects(include_archived: bool = False, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    projects = store.list_projects(include_archived=include_archived)
    for project in projects:
        project["active_runs"] = sum(1 for tid in mgr.active_runs if store.get_thread(tid) and store.get_thread(tid)["project_id"] == project["id"])
    return {"projects": projects}


@app.post("/api/projects")
def create_project(body: ProjectIn, user: dict = Depends(current_user)):
    try:
        project = store.create_project(body.name, body.description, body.research_question)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return project


@app.get("/api/projects/{project_id}")
async def get_project(project_id: str, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    project = store.project_overview(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.")
    for thread in project.get("threads", []):
        thread["active"] = thread["id"] in mgr.active_runs
    return project


@app.patch("/api/projects/{project_id}")
def patch_project(project_id: str, body: ProjectPatch, user: dict = Depends(current_user)):
    try:
        project = store.update_project(project_id, **body.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not project:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.")
    return project


@app.delete("/api/projects/{project_id}")
async def delete_project(project_id: str, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.")
    for thread in store.list_threads(project_id):
        await mgr.close_thread(thread["id"])
    with store.db.db() as conn:
        rows = conn.execute("SELECT id FROM threads WHERE project_id = ?", (project_id,)).fetchall()
    for row in rows:
        await mgr.close_thread(row["id"])
    store.delete_project(project_id)
    return {"ok": True}


# ── Threads ─────────────────────────────────────────────────────────────────
@app.post("/api/projects/{project_id}/threads")
def create_thread(project_id: str, body: ThreadIn, user: dict = Depends(current_user)):
    try:
        return store.create_thread(project_id, title=body.title or "", model=body.model, thinking_level=body.thinking_level)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/threads/{thread_id}")
async def get_thread(thread_id: str, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    if not store.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="Thread nicht gefunden.")
    mgr.flush_active(thread_id)
    detail = store.get_thread_detail(thread_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Thread nicht gefunden.")
    detail["project"] = store.get_project(detail["thread"]["project_id"])
    detail["active_run"] = mgr.active_for_thread(thread_id)
    detail["pending_ui"] = mgr.pending_ui_for(thread_id)
    return detail


@app.patch("/api/threads/{thread_id}")
def patch_thread(thread_id: str, body: ThreadPatch, user: dict = Depends(current_user)):
    fields = body.model_dump(exclude_unset=True)
    if "thinking_level" in fields and fields["thinking_level"] not in store.THINKING_LEVELS:
        raise HTTPException(status_code=400, detail="Ungültiges Thinking-Level.")
    if "title" in fields and fields["title"] is not None and not fields["title"].strip():
        raise HTTPException(status_code=400, detail="Titel darf nicht leer sein.")
    thread = store.update_thread(thread_id, **fields)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread nicht gefunden.")
    return thread


@app.delete("/api/threads/{thread_id}")
async def delete_thread(thread_id: str, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    if not store.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="Thread nicht gefunden.")
    await mgr.close_thread(thread_id)
    store.soft_delete_thread(thread_id)
    return {"ok": True}


@app.post("/api/threads/{thread_id}/prompt", status_code=202)
async def prompt_thread(thread_id: str, body: PromptIn, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    try:
        return mgr.start_prompt(thread_id, body.message, images=body.images, streaming_behavior=body.streaming_behavior)
    except RuntimeNotConfigured as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/threads/{thread_id}/abort")
async def abort_thread(thread_id: str, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    if not store.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="Thread nicht gefunden.")
    return {"aborted": mgr.abort_thread(thread_id)}


@app.post("/api/threads/{thread_id}/ui-response")
async def ui_response(thread_id: str, body: UIResponseIn, user: dict = Depends(current_user), mgr: RuntimeManager = Depends(runtime)):
    payload: dict[str, Any] = {}
    if body.cancelled:
        payload["cancelled"] = True
    else:
        if body.value is not None:
            payload["value"] = body.value
        if body.confirmed is not None:
            payload["confirmed"] = body.confirmed
        if not payload:
            payload["cancelled"] = True
    try:
        await mgr.respond_ui(thread_id, body.id, payload)
    except RuntimeConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"ok": True}


@app.get("/api/threads/{thread_id}/events")
async def thread_events(thread_id: str, request: Request, user: dict = Depends(current_user), event_bus: EventBus = Depends(bus)):
    if not store.get_thread(thread_id):
        raise HTTPException(status_code=404, detail="Thread nicht gefunden.")

    async def stream():
        async with event_bus.subscribe(thread_id) as queue:
            yield ": verbunden\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Artefakte ───────────────────────────────────────────────────────────────
@app.get("/api/projects/{project_id}/files")
def list_files(project_id: str, path: str = "", user: dict = Depends(current_user)):
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.")
    try:
        return artifacts.list_dir(project_id, path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except artifacts.PathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/projects/{project_id}/file")
def get_file(project_id: str, path: str = Query(...), download: bool = False, user: dict = Depends(current_user)):
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.")
    try:
        target = artifacts.resolve_path(project_id, path, must_exist=True)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except artifacts.PathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if target.is_dir():
        raise HTTPException(status_code=400, detail="Pfad ist ein Verzeichnis.")
    headers = {"Cache-Control": "no-cache"}
    if download:
        return FileResponse(target, media_type=artifacts.content_type_for(target), filename=target.name, headers=headers)
    return FileResponse(target, media_type=artifacts.content_type_for(target), headers=headers)


@app.post("/api/projects/{project_id}/upload")
async def upload_file(project_id: str, file: UploadFile = File(...), user: dict = Depends(current_user)):
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.")
    data = await file.read(config.max_upload_bytes() + 1)
    try:
        entry = artifacts.save_upload(project_id, file.filename or "datei", data)
    except artifacts.PathError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return entry


# ── Frontend / statische Dateien ────────────────────────────────────────────
def _dist() -> Path:
    return config.frontend_dist()


def _serve_dist_file(rel: str) -> Response | None:
    dist = _dist()
    try:
        target = (dist / rel).resolve()
    except Exception:
        return None
    if dist.resolve() not in target.parents and target != dist.resolve():
        return None
    if not target.is_file():
        return None
    if target.suffix == ".js":
        media = "text/javascript; charset=utf-8"
    elif target.suffix == ".css":
        media = "text/css; charset=utf-8"
    elif target.suffix == ".html":
        media = "text/html; charset=utf-8"
    elif target.suffix == ".webmanifest" or target.name == "manifest.webmanifest":
        media = "application/manifest+json"
    elif target.suffix == ".svg":
        media = "image/svg+xml"
    else:
        media = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    headers = {"Cache-Control": "no-cache" if target.name in ("index.html", "sw.js", "manifest.webmanifest", "theme-init.js") else "public, max-age=31536000, immutable"}
    return FileResponse(target, media_type=media, headers=headers)


@app.get("/manifest.webmanifest")
def manifest():
    resp = _serve_dist_file("manifest.webmanifest")
    if not resp:
        raise HTTPException(status_code=404, detail="Manifest nicht gefunden.")
    resp.media_type = "application/manifest+json"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/sw.js")
def service_worker():
    resp = _serve_dist_file("sw.js")
    if not resp:
        raise HTTPException(status_code=404, detail="Service Worker nicht gefunden.")
    resp.media_type = "application/javascript"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.get("/{full_path:path}")
def spa_fallback(full_path: str):
    if full_path.startswith("api/") or full_path == "health":
        raise HTTPException(status_code=404, detail="Nicht gefunden.")
    resp = _serve_dist_file(full_path)
    if resp:
        return resp
    index = _serve_dist_file("index.html")
    if index:
        return index
    return JSONResponse({"detail": "Frontend-Build nicht gefunden.", "api": True}, status_code=503)
