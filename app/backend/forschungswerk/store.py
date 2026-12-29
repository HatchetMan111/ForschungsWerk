"""Datenbank-Operationen für Nutzer, Einstellungen, Projekte, Threads, Runs."""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from . import auth, config, db

SECRET_KEYS = (
    "openrouter_api_key",
    "openalex_api_key",
    "semantic_scholar_api_key",
)
SETTING_KEYS = SECRET_KEYS + ("default_model", "default_thinking", "crossref_mailto")
THINKING_LEVELS = ("off", "minimal", "low", "medium", "high", "xhigh", "max")


def new_id() -> str:
    return uuid.uuid4().hex


# ── Nutzer ──────────────────────────────────────────────────────────────────
def count_users() -> int:
    with db.db() as conn:
        return int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])


def create_user(username: str, password: str) -> dict:
    username = username.strip()
    if not username:
        raise ValueError("Benutzername darf nicht leer sein.")
    if len(password) < 8:
        raise ValueError("Passwort muss mindestens 8 Zeichen lang sein.")
    with db.db() as conn:
        cur = conn.execute(
            "INSERT INTO users(username, password_hash, created_at) VALUES (?,?,?)",
            (username, auth.hash_password(password), db.utc_now()),
        )
        uid = cur.lastrowid
        row = conn.execute("SELECT id, username, created_at FROM users WHERE id = ?", (uid,)).fetchone()
    return dict(row)


def ensure_admin(username: str, password: str) -> bool:
    """Legt den Admin nur an, wenn noch kein Nutzer existiert."""
    if count_users() > 0:
        return False
    create_user(username, password)
    return True


def get_user_by_username(username: str):
    with db.db() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()
    return dict(row) if row else None


def get_user(user_id: int):
    with db.db() as conn:
        row = conn.execute("SELECT id, username, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def set_user_password(user_id: int, password: str) -> None:
    if len(password) < 8:
        raise ValueError("Passwort muss mindestens 8 Zeichen lang sein.")
    with db.db() as conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (auth.hash_password(password), user_id))


# ── Einstellungen ───────────────────────────────────────────────────────────
def get_setting(key: str, default: str | None = None) -> str | None:
    with db.db() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str | None) -> None:
    with db.db() as conn:
        if value is None or value == "":
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        else:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )


def get_secret_settings() -> dict[str, str | None]:
    with db.db() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    data = {r["key"]: r["value"] for r in rows}
    out: dict[str, str | None] = {key: data.get(key) for key in SETTING_KEYS}
    if not out.get("default_thinking"):
        out["default_thinking"] = "medium"
    return out


def mask_secret(value: str | None) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••••••"
    return "••••••••" + value[-4:]


def public_settings() -> dict[str, Any]:
    cfg = get_secret_settings()
    return {
        "openrouter_configured": bool(cfg.get("openrouter_api_key")),
        "openrouter_api_key_masked": mask_secret(cfg.get("openrouter_api_key")),
        "default_model": cfg.get("default_model") or "",
        "default_thinking": cfg.get("default_thinking") or "medium",
        "openalex_configured": bool(cfg.get("openalex_api_key")),
        "openalex_api_key_masked": mask_secret(cfg.get("openalex_api_key")),
        "semantic_scholar_configured": bool(cfg.get("semantic_scholar_api_key")),
        "semantic_scholar_api_key_masked": mask_secret(cfg.get("semantic_scholar_api_key")),
        "crossref_mailto": cfg.get("crossref_mailto") or "",
        "thinking_levels": list(THINKING_LEVELS),
    }


# ── Projekte ────────────────────────────────────────────────────────────────
def project_dir(project_id: str) -> Path:
    return config.projects_dir() / project_id


def scaffold_project_dir(project_id: str) -> Path:
    base = project_dir(project_id)
    for rel in ("outputs/.plans", "outputs/.drafts", "papers", "notes", "uploads", ".sessions"):
        (base / rel).mkdir(parents=True, exist_ok=True)
    return base


def _project_dict(row, stats: dict[str, Any] | None = None) -> dict[str, Any]:
    out = dict(row)
    out["archived"] = bool(out.get("archived"))
    if stats is not None:
        out.update(stats)
    return out


def create_project(name: str, description: str = "", research_question: str = "") -> dict:
    name = name.strip()
    if not name:
        raise ValueError("Projektname darf nicht leer sein.")
    pid = new_id()
    now = db.utc_now()
    with db.db() as conn:
        conn.execute(
            "INSERT INTO projects(id, name, description, research_question, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            (pid, name, description.strip(), research_question.strip(), now, now),
        )
    scaffold_project_dir(pid)
    return get_project(pid)


def _project_stats(project_id: str) -> dict[str, Any]:
    with db.db() as conn:
        threads = conn.execute(
            "SELECT COUNT(*) AS c, MAX(last_activity_at) AS last FROM threads WHERE project_id = ? AND deleted = 0",
            (project_id,),
        ).fetchone()
        msgs = conn.execute(
            """SELECT COUNT(*) AS c FROM messages m JOIN threads t ON t.id = m.thread_id
               WHERE t.project_id = ? AND t.deleted = 0""",
            (project_id,),
        ).fetchone()
        agg = conn.execute(
            "SELECT COALESCE(SUM(total_tokens),0) AS tokens, COALESCE(SUM(cost),0) AS cost FROM runs WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        project = conn.execute("SELECT updated_at FROM projects WHERE id = ?", (project_id,)).fetchone()
    last = threads["last"] or (project["updated_at"] if project else None)
    return {
        "thread_count": int(threads["c"]),
        "message_count": int(msgs["c"]),
        "total_tokens": int(agg["tokens"]),
        "cost": float(agg["cost"]),
        "last_activity_at": last,
    }


def list_projects(include_archived: bool = False) -> list[dict]:
    with db.db() as conn:
        if include_archived:
            rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
        else:
            rows = conn.execute("SELECT * FROM projects WHERE archived = 0 ORDER BY updated_at DESC").fetchall()
    return [_project_dict(r, _project_stats(r["id"])) for r in rows]


def get_project(project_id: str) -> dict | None:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not row:
        return None
    return _project_dict(row, _project_stats(project_id))


def update_project(project_id: str, **fields: Any) -> dict | None:
    allowed = {"name", "description", "research_question", "archived"}
    sets: list[str] = []
    vals: list[Any] = []
    for key, value in fields.items():
        if key not in allowed or value is None:
            continue
        if key == "name":
            value = str(value).strip()
            if not value:
                raise ValueError("Projektname darf nicht leer sein.")
        elif key == "archived":
            value = 1 if value else 0
        else:
            value = str(value).strip()
        sets.append(f"{key} = ?")
        vals.append(value)
    if not sets:
        return get_project(project_id)
    sets.append("updated_at = ?")
    vals.append(db.utc_now())
    vals.append(project_id)
    with db.db() as conn:
        cur = conn.execute(f"UPDATE projects SET {', '.join(sets)} WHERE id = ?", vals)
        if cur.rowcount == 0:
            return None
    return get_project(project_id)


def delete_project(project_id: str) -> bool:
    with db.db() as conn:
        row = conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not row:
            return False
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    base = project_dir(project_id).resolve()
    root = config.projects_dir().resolve()
    if base.parent == root and base.exists():
        shutil.rmtree(base, ignore_errors=True)
    return True


# ── Threads ─────────────────────────────────────────────────────────────────
def _thread_dict(row) -> dict:
    return dict(row)


def create_thread(project_id: str, title: str = "", model: str | None = None, thinking_level: str | None = None) -> dict:
    if not get_project(project_id):
        raise ValueError("Projekt nicht gefunden.")
    tid = new_id()
    now = db.utc_now()
    with db.db() as conn:
        conn.execute(
            """INSERT INTO threads(id, project_id, title, model, thinking_level, created_at, updated_at, last_activity_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (tid, project_id, title.strip(), model, thinking_level, now, now, now),
        )
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
    return get_thread(tid)


def get_thread(thread_id: str) -> dict | None:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM threads WHERE id = ? AND deleted = 0", (thread_id,)).fetchone()
    return _thread_dict(row) if row else None


def list_threads(project_id: str) -> list[dict]:
    with db.db() as conn:
        rows = conn.execute(
            "SELECT * FROM threads WHERE project_id = ? AND deleted = 0 ORDER BY last_activity_at DESC, created_at DESC",
            (project_id,),
        ).fetchall()
    out = []
    for row in rows:
        t = dict(row)
        with db.db() as conn:
            agg = conn.execute(
                "SELECT COUNT(*) AS runs, COALESCE(SUM(total_tokens),0) AS tokens, COALESCE(SUM(cost),0) AS cost FROM runs WHERE thread_id = ?",
                (row["id"],),
            ).fetchone()
            last_run = conn.execute(
                "SELECT status, error, ended_at FROM runs WHERE thread_id = ? ORDER BY created_at DESC LIMIT 1",
                (row["id"],),
            ).fetchone()
        t["run_count"] = int(agg["runs"])
        t["total_tokens"] = int(agg["tokens"])
        t["cost"] = float(agg["cost"])
        if last_run:
            t["last_run_status"] = last_run["status"]
            t["last_error"] = last_run["error"]
        out.append(t)
    return out


def update_thread(thread_id: str, **fields: Any) -> dict | None:
    allowed = {"title", "model", "thinking_level", "session_id", "session_file", "last_activity_at"}
    sets: list[str] = []
    vals: list[Any] = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key == "title":
            value = (value or "").strip()
        sets.append(f"{key} = ?")
        vals.append(value)
    if not sets:
        return get_thread(thread_id)
    sets.append("updated_at = ?")
    vals.append(db.utc_now())
    vals.append(thread_id)
    with db.db() as conn:
        cur = conn.execute(f"UPDATE threads SET {', '.join(sets)} WHERE id = ? AND deleted = 0", vals)
        if cur.rowcount == 0:
            return None
    return get_thread(thread_id)


def touch_thread(thread_id: str) -> None:
    now = db.utc_now()
    with db.db() as conn:
        conn.execute("UPDATE threads SET last_activity_at = ?, updated_at = ? WHERE id = ?", (now, now, thread_id))


def soft_delete_thread(thread_id: str) -> bool:
    with db.db() as conn:
        cur = conn.execute("UPDATE threads SET deleted = 1, updated_at = ? WHERE id = ? AND deleted = 0", (db.utc_now(), thread_id))
    return cur.rowcount > 0


# ── Runs, Messages, Tool-Calls ──────────────────────────────────────────────
def create_run(thread_id: str, project_id: str, prompt: str, model: str | None) -> str:
    rid = new_id()
    with db.db() as conn:
        conn.execute(
            "INSERT INTO runs(id, thread_id, project_id, prompt, status, model, created_at) VALUES (?,?,?,?,?,?,?)",
            (rid, thread_id, project_id, prompt, "queued", model, db.utc_now()),
        )
    return rid


def update_run(run_id: str, **fields: Any) -> None:
    allowed = {"status", "error", "started_at", "ended_at", "total_tokens", "cost", "model"}
    sets = []
    vals: list[Any] = []
    for key, value in fields.items():
        if key in allowed:
            sets.append(f"{key} = ?")
            vals.append(value)
    if not sets:
        return
    vals.append(run_id)
    with db.db() as conn:
        conn.execute(f"UPDATE runs SET {', '.join(sets)} WHERE id = ?", vals)


def get_run(run_id: str) -> dict | None:
    with db.db() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    return dict(row) if row else None


def add_message(thread_id: str, run_id: str | None, role: str, content: str = "", thinking: str = "", status: str = "done", error: str | None = None) -> int:
    now = db.utc_now()
    with db.db() as conn:
        cur = conn.execute(
            """INSERT INTO messages(thread_id, run_id, role, content, thinking, status, error, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (thread_id, run_id, role, content, thinking, status, error, now, now),
        )
        mid = cur.lastrowid
    return int(mid)


def update_message(message_id: int, **fields: Any) -> None:
    allowed = {"content", "thinking", "status", "error", "usage_json"}
    sets = []
    vals: list[Any] = []
    for key, value in fields.items():
        if key in allowed:
            sets.append(f"{key} = ?")
            vals.append(value)
    if not sets:
        return
    sets.append("updated_at = ?")
    vals.append(db.utc_now())
    vals.append(message_id)
    with db.db() as conn:
        conn.execute(f"UPDATE messages SET {', '.join(sets)} WHERE id = ?", vals)


def add_tool_call(thread_id: str, run_id: str, message_id: int | None, call_id: str, name: str, args: Any) -> int:
    with db.db() as conn:
        cur = conn.execute(
            """INSERT INTO tool_calls(thread_id, run_id, message_id, call_id, name, args_json, status, started_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (thread_id, run_id, message_id, call_id, name, json.dumps(args or {}, ensure_ascii=False), "running", db.utc_now()),
        )
        return int(cur.lastrowid)


def finish_tool_call(call_id: str, result_text: str, is_error: bool) -> None:
    with db.db() as conn:
        conn.execute(
            "UPDATE tool_calls SET status = ?, result_text = ?, is_error = ?, ended_at = ? WHERE call_id = ? AND status = 'running'",
            ("error" if is_error else "done", result_text, 1 if is_error else 0, db.utc_now(), call_id),
        )


def get_thread_detail(thread_id: str) -> dict | None:
    thread = get_thread(thread_id)
    if not thread:
        return None
    with db.db() as conn:
        messages = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE thread_id = ? ORDER BY id", (thread_id,)).fetchall()]
        tools = [dict(r) for r in conn.execute("SELECT * FROM tool_calls WHERE thread_id = ? ORDER BY id", (thread_id,)).fetchall()]
        runs = [dict(r) for r in conn.execute("SELECT * FROM runs WHERE thread_id = ? ORDER BY created_at DESC LIMIT 20", (thread_id,)).fetchall()]
        agg = conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(total_tokens),0) AS tokens, COALESCE(SUM(cost),0) AS cost FROM runs WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
    tools_by_message: dict[int, list[dict]] = {}
    orphan_tools: list[dict] = []
    for tc in tools:
        mid = tc.get("message_id")
        tc["args"] = _json_or(tc.get("args_json"), {})
        tc.pop("args_json", None)
        if mid:
            tools_by_message.setdefault(mid, []).append(tc)
        else:
            orphan_tools.append(tc)
    for msg in messages:
        msg["tool_calls"] = tools_by_message.get(msg["id"], [])
        msg["usage"] = _json_or(msg.get("usage_json"), None)
    return {
        "thread": thread,
        "messages": messages,
        "orphan_tool_calls": orphan_tools,
        "runs": runs,
        "totals": {
            "run_count": int(agg["c"]),
            "total_tokens": int(agg["tokens"]),
            "cost": float(agg["cost"]),
        },
    }


def project_overview(project_id: str) -> dict | None:
    project = get_project(project_id)
    if not project:
        return None
    threads = list_threads(project_id)
    with db.db() as conn:
        recent_runs = [
            dict(r)
            for r in conn.execute(
                "SELECT r.*, t.title AS thread_title FROM runs r JOIN threads t ON t.id = r.thread_id WHERE r.project_id = ? ORDER BY r.created_at DESC LIMIT 10",
                (project_id,),
            ).fetchall()
        ]
        agg = conn.execute(
            "SELECT COUNT(*) AS runs, COALESCE(SUM(total_tokens),0) AS tokens, COALESCE(SUM(cost),0) AS cost FROM runs WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    project["threads"] = threads
    project["recent_runs"] = recent_runs
    project["stats"] = {
        "run_count": int(agg["runs"]),
        "total_tokens": int(agg["tokens"]),
        "cost": float(agg["cost"]),
    }
    return project


def _json_or(text: str | None, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except Exception:
        return fallback


def iter_projects_with_threads() -> list[dict]:
    with db.db() as conn:
        rows = conn.execute("SELECT id, name FROM projects").fetchall()
    return [dict(r) for r in rows]
