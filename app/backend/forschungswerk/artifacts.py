"""Projekt-Dateien: sichere Pfadauflösung, Listing, Upload, Preview-Typen."""
from __future__ import annotations

import mimetypes
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config, store

TEXT_EXTENSIONS = {
    ".md", ".markdown", ".txt", ".log", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml",
    ".toml", ".ini", ".cfg", ".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".html", ".xml",
    ".sh", ".bash", ".tex", ".bib", ".r", ".ipynb", ".sql", ".dst", ".out",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"}
PDF_EXTENSIONS = {".pdf"}


class PathError(ValueError):
    pass


def project_base(project_id: str) -> Path:
    return store.project_dir(project_id).resolve()


def resolve_path(project_id: str, rel_path: str = "", *, must_exist: bool = False) -> Path:
    base = project_base(project_id)
    if not base.exists():
        raise FileNotFoundError("Projektverzeichnis nicht gefunden.")
    raw = (rel_path or "").strip().replace("\\", "/")
    raw = raw.lstrip("/")
    if not raw:
        return base
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise PathError("Ungültiger Pfad.")
    if ".sessions" in parts:
        raise PathError("Auf Session-Dateien kann nicht zugegriffen werden.")
    candidate = (base / Path(*parts)).resolve()
    if candidate != base and base not in candidate.parents:
        raise PathError("Pfad verlässt das Projektverzeichnis.")
    if must_exist and not candidate.exists():
        raise FileNotFoundError("Datei nicht gefunden.")
    return candidate


def classify(path: Path, is_dir: bool | None = None) -> str:
    if is_dir if is_dir is not None else path.is_dir():
        return "dir"
    ext = path.suffix.lower()
    if ext in PDF_EXTENSIONS:
        return "pdf"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in (".md", ".markdown"):
        return "markdown"
    if ext in TEXT_EXTENSIONS:
        return "text"
    return "other"


def content_type_for(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".md", ".markdown"):
        return "text/markdown; charset=utf-8"
    if ext in (".json", ".jsonl"):
        return "application/json; charset=utf-8"
    if ext in (".txt", ".log", ".csv", ".tsv", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".py", ".js", ".ts", ".css", ".html", ".xml", ".sh", ".tex", ".bib", ".sql"):
        return "text/plain; charset=utf-8"
    if ext in PDF_EXTENSIONS:
        return "application/pdf"
    if ext == ".svg":
        return "image/svg+xml"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def entry_for(path: Path, base: Path) -> dict[str, Any]:
    try:
        rel = path.resolve().relative_to(base).as_posix()
    except ValueError:
        rel = path.name
    is_dir = path.is_dir()
    stat = path.stat()
    return {
        "name": path.name,
        "path": "" if rel == "." else rel,
        "type": "dir" if is_dir else "file",
        "kind": classify(path, is_dir),
        "size": None if is_dir else stat.st_size,
        "mtime": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
        "hidden": path.name.startswith("."),
    }


def list_dir(project_id: str, rel_path: str = "") -> dict[str, Any]:
    base = project_base(project_id)
    target = resolve_path(project_id, rel_path, must_exist=True)
    if not target.is_dir():
        raise PathError("Kein Verzeichnis.")
    entries: list[dict[str, Any]] = []
    for child in target.iterdir():
        if child.name == ".sessions":
            continue
        if child.name.startswith(".") and target == base:
            # .sessions oben ausgeblendet; andere Root-Dotfiles (z. B. .git) ausblenden
            continue
        try:
            entries.append(entry_for(child, base))
        except OSError:
            continue
    entries.sort(key=lambda e: (e["type"] != "dir", e["hidden"], e["name"].lower()))
    rel = "" if target == base else target.relative_to(base).as_posix()
    return {"path": rel, "entries": entries}


def sanitize_filename(name: str) -> str:
    name = Path(name or "datei").name
    name = re.sub(r"[^A-Za-z0-9._\-äöüÄÖÜß ()]+", "_", name).strip(" .")
    if not name or name in (".", ".."):
        name = "datei"
    return name[:180]


def save_upload(project_id: str, filename: str, data: bytes) -> dict[str, Any]:
    if len(data) > config.max_upload_bytes():
        raise PathError(f"Datei zu groß (max. {config.max_upload_bytes() // (1024 * 1024)} MB).")
    base = project_base(project_id)
    uploads = base / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    safe = sanitize_filename(filename)
    target = uploads / safe
    if target.exists():
        stem, suffix = target.stem, target.suffix
        counter = 2
        while target.exists():
            target = uploads / f"{stem}-{counter}{suffix}"
            counter += 1
    target.write_bytes(data)
    return entry_for(target, base)
