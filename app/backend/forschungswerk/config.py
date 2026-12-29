"""Zentrale Konfiguration für ForschungsWerk.

Alle Pfade und Laufzeitparameter kommen aus Umgebungsvariablen, damit Tests
und der Proxmox-Installer dieselbe Anwendung mit anderen Datenverzeichnissen
betreiben können.
"""
from __future__ import annotations

import os
from pathlib import Path

VERSION = "1.0.0"
APP_NAME = "ForschungsWerk"
FEYNMAN_PACKAGE = "@companion-ai/feynman"
FEYNMAN_VERSION = "0.5.92"


def data_dir() -> Path:
    return Path(os.getenv("FW_DATA_DIR", "/var/lib/forschungs-werk")).resolve()


def frontend_dist() -> Path:
    return Path(os.getenv("FW_FRONTEND_DIST", "/opt/forschungs-werk/frontend/dist")).resolve()


def feynman_bin() -> str:
    return os.getenv("FW_FEYNMAN_BIN", "feynman")


def feynman_home() -> Path:
    return data_dir() / "feynman-home"


def projects_dir() -> Path:
    return data_dir() / "projects"


def db_path() -> Path:
    return data_dir() / "forschungswerk.sqlite3"


def max_concurrent_runs() -> int:
    try:
        return max(1, int(os.getenv("FW_MAX_CONCURRENT", "2")))
    except ValueError:
        return 2


def idle_timeout_seconds() -> int:
    try:
        return max(30, int(os.getenv("FW_IDLE_TIMEOUT", "900")))
    except ValueError:
        return 900


def max_upload_bytes() -> int:
    try:
        return max(1024 * 1024, int(os.getenv("FW_MAX_UPLOAD_MB", "50")) * 1024 * 1024)
    except ValueError:
        return 50 * 1024 * 1024


def openrouter_base_url() -> str:
    return os.getenv("FW_OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")


def model_provider() -> str:
    """Pi-Provider-ID für das Modell-Backend (Standard: openrouter; Tests: mock)."""
    return os.getenv("FW_MODEL_PROVIDER", "openrouter").strip() or "openrouter"


def skip_openrouter_check() -> bool:
    return os.getenv("FW_SKIP_OPENROUTER_CHECK", "") in ("1", "true", "yes")


def cookie_secure() -> bool:
    return os.getenv("FW_COOKIE_SECURE", "") in ("1", "true", "yes")


def session_ttl_days() -> int:
    try:
        return max(1, int(os.getenv("FW_SESSION_TTL_DAYS", "30")))
    except ValueError:
        return 30


def ensure_runtime_dirs() -> None:
    """Legt Datenverzeichnisse an, falls sie fehlen."""
    for path in (data_dir(), projects_dir(), feynman_home() / ".feynman" / "agent", data_dir() / "home"):
        path.mkdir(parents=True, exist_ok=True)


def subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Umgebung für Feynman/Pi-Kindprozesse inkl. Pfaden und API-Keys."""
    from . import store  # late import to avoid cycles

    env = dict(os.environ)
    base = data_dir()
    env["HOME"] = str(base / "home")
    env["FEYNMAN_HOME"] = str(feynman_home())
    env["FEYNMAN_TELEMETRY"] = "off"
    env["DO_NOT_TRACK"] = "1"
    env["PYTHONUNBUFFERED"] = "1"

    # Node/Feynman-Pfade auch bei minimalem systemd-PATH finden
    extra_path = [p for p in (os.getenv("FW_NODE_BIN_DIR", ""),) if p]
    bin_local = base / "bin"
    bin_local.mkdir(parents=True, exist_ok=True)
    path = env.get("PATH", "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
    env["PATH"] = ":".join(extra_path + [path])

    settings = store.get_secret_settings()
    if settings.get("openrouter_api_key"):
        env["OPENROUTER_API_KEY"] = settings["openrouter_api_key"]
    if settings.get("openalex_api_key"):
        env["OPENALEX_API_KEY"] = settings["openalex_api_key"]
    if settings.get("semantic_scholar_api_key"):
        env["SEMANTIC_SCHOLAR_API_KEY"] = settings["semantic_scholar_api_key"]
    if settings.get("crossref_mailto"):
        env["CROSSREF_MAILTO"] = settings["crossref_mailto"]
    if extra:
        env.update(extra)
    return env


def write_feynman_settings() -> Path:
    """Schreibt die globale Feynman-Settingsdatei für neue RPC-Prozesse."""
    import json

    from . import store

    agent_dir = feynman_home() / ".feynman" / "agent"
    agent_dir.mkdir(parents=True, exist_ok=True)
    cfg = store.get_secret_settings()
    data: dict[str, object] = {"defaultThinkingLevel": cfg.get("default_thinking") or "medium"}
    model = cfg.get("default_model")
    if model:
        data["defaultProvider"] = model_provider()
        data["defaultModel"] = model
    path = agent_dir / "settings.json"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path
