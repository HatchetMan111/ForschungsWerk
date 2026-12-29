"""Feynman-RPC-Protokoll (Pi --mode rpc): JSONL über stdin/stdout.

Feynman läuft als langlebiger Kindprozess; jede Zeile auf stdout ist ein
JSON-Objekt. Antworten werden über die optionale `id` korreliert, Session-
Events laufen an den Manager-Callback.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable

from . import config

log = logging.getLogger("forschungswerk.feynman")

DIALOG_METHODS = {"select", "confirm", "input", "editor"}
EventCallback = Callable[["FeynmanWorker", dict[str, Any]], Awaitable[None] | None]
ExitCallback = Callable[["FeynmanWorker"], Awaitable[None] | None]


class RpcError(Exception):
    pass


def text_from_content(content: Any) -> tuple[str, str]:
    """Extrahiert (text, thinking) aus Pi-Message-Content-Blöcken."""
    if isinstance(content, str):
        return content, ""
    texts: list[str] = []
    thinkings: list[str] = []
    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                texts.append(str(block.get("text") or ""))
            elif btype == "thinking":
                thinkings.append(str(block.get("thinking") or ""))
    return "\n".join(t for t in texts if t), "\n".join(t for t in thinkings if t)


def result_text(result: Any) -> str:
    """Extrahiert Text aus einem Tool-Result (content kann Liste/String sein)."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        if "content" in result:
            return result_text(result["content"])
        if "text" in result:
            return str(result["text"])
        return json.dumps(result, ensure_ascii=False)
    if isinstance(result, list):
        parts = []
        for item in result:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(p for p in parts if p)
    return str(result)


class FeynmanWorker:
    """Ein Feynman/Pi-RPC-Prozess für genau einen Thread."""

    def __init__(
        self,
        *,
        thread_id: str,
        project_dir: Path,
        sessions_dir: Path,
        session_file: str | None,
        on_event: EventCallback,
        on_exit: ExitCallback,
    ) -> None:
        self.thread_id = thread_id
        self.project_dir = project_dir
        self.sessions_dir = sessions_dir
        self.session_file = session_file
        self.on_event = on_event
        self.on_exit = on_exit

        self.proc: asyncio.subprocess.Process | None = None
        self._pending: dict[str, asyncio.Future] = {}
        self._write_lock = asyncio.Lock()
        self._read_task: asyncio.Task | None = None
        self._stderr_task: asyncio.Task | None = None
        self._closing = False
        self._exit_notified = False
        self.stderr_tail = ""
        self.pending_ui: dict[str, dict[str, Any]] = {}
        self.active_run: Any = None
        self.last_used = time.monotonic()
        self.model_spec: str | None = None
        self.thinking_level: str | None = None

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.returncode is None and not self._closing

    async def start(self) -> None:
        config.write_feynman_settings()
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            config.feynman_bin(),
            "--mode",
            "rpc",
            "--cwd",
            str(self.project_dir),
            "--session-dir",
            str(self.sessions_dir),
        ]
        if self.session_file and Path(self.session_file).exists():
            cmd += ["--session", self.session_file]
        env = config.subprocess_env({"NO_COLOR": "1"})
        log.info("Starte Feynman RPC für Thread %s (cwd=%s, session=%s)", self.thread_id, self.project_dir, bool(self.session_file))
        self.proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(self.project_dir),
            env=env,
            limit=16 * 1024 * 1024,
        )
        self._read_task = asyncio.create_task(self._read_loop(), name=f"fw-read-{self.thread_id}")
        self._stderr_task = asyncio.create_task(self._stderr_loop(), name=f"fw-err-{self.thread_id}")

    async def _stderr_loop(self) -> None:
        assert self.proc and self.proc.stderr
        while True:
            chunk = await self.proc.stderr.read(4096)
            if not chunk:
                break
            text = chunk.decode("utf-8", errors="replace")
            self.stderr_tail = (self.stderr_tail + text)[-8000:]
            for line in text.splitlines():
                if line.strip():
                    log.info("feynman[%s] stderr: %s", self.thread_id[:8], line[:500])

    async def _read_loop(self) -> None:
        assert self.proc and self.proc.stdout
        buf = b""
        try:
            while True:
                chunk = await self.proc.stdout.read(65536)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    raw = raw.rstrip(b"\r")
                    if not raw.strip():
                        continue
                    try:
                        record = json.loads(raw.decode("utf-8"))
                    except Exception as exc:
                        log.warning("Ungültige JSONL-Zeile von Feynman: %s (%r)", exc, raw[:200])
                        continue
                    await self._dispatch(record)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Leseschleife für Thread %s abgebrochen", self.thread_id)
        finally:
            await self._handle_exit()

    async def _dispatch(self, record: dict[str, Any]) -> None:
        rtype = record.get("type")
        if rtype == "response":
            rid = record.get("id")
            fut = self._pending.pop(rid, None) if rid is not None else None
            if fut and not fut.done():
                fut.set_result(record)
            return
        if rtype == "extension_ui_request":
            method = record.get("method")
            if method in DIALOG_METHODS:
                self.pending_ui[str(record.get("id"))] = record
                try:
                    result = self.on_event(self, record)
                    if asyncio.iscoroutine(result):
                        await result
                except Exception:
                    log.exception("UI-Event-Handler fehlgeschlagen")
            # Fire-and-forget (setWidget, notify, ...) wird bewusst ignoriert.
            return
        try:
            result = self.on_event(self, record)
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            log.exception("Event-Handler fehlgeschlagen: %r", record.get("type"))

    async def _handle_exit(self) -> None:
        if self._exit_notified:
            return
        self._exit_notified = True
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(RpcError(f"Feynman-Prozess beendet. {self.stderr_tail[-500:]}"))
        self._pending.clear()
        if not self._closing:
            log.warning("Feynman-Prozess für Thread %s unerwartet beendet (rc=%s)", self.thread_id, self.proc.returncode if self.proc else "?")
        try:
            result = self.on_exit(self)
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            log.exception("Exit-Handler fehlgeschlagen")

    async def _write(self, obj: dict[str, Any]) -> None:
        if not self.proc or not self.proc.stdin or self.proc.stdin.is_closing():
            raise RpcError("Feynman-Prozess ist nicht verbunden.")
        line = json.dumps(obj, ensure_ascii=False) + "\n"
        async with self._write_lock:
            self.proc.stdin.write(line.encode("utf-8"))
            await self.proc.stdin.drain()

    async def request(self, command: str, timeout: float = 60.0, **fields: Any) -> dict[str, Any]:
        rid = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[rid] = fut
        payload = {"id": rid, "type": command, **{k: v for k, v in fields.items() if v is not None}}
        try:
            await self._write(payload)
            record = await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError as exc:
            self._pending.pop(rid, None)
            raise RpcError(f"Zeitüberschreitung bei Feynman-Befehl '{command}'.") from exc
        except Exception:
            self._pending.pop(rid, None)
            raise
        if not record.get("success"):
            raise RpcError(str(record.get("error") or f"Feynman-Befehl '{command}' fehlgeschlagen."))
        return record.get("data") or {}

    async def get_state(self, timeout: float = 30.0) -> dict[str, Any]:
        return await self.request("get_state", timeout=timeout)

    async def set_model(self, provider: str, model_id: str) -> dict[str, Any]:
        return await self.request("set_model", provider=provider, modelId=model_id)

    async def set_thinking_level(self, level: str) -> dict[str, Any]:
        return await self.request("set_thinking_level", level=level)

    async def get_available_models(self) -> list[dict[str, Any]]:
        data = await self.request("get_available_models")
        return data.get("models") or []

    async def get_commands(self) -> list[dict[str, Any]]:
        data = await self.request("get_commands")
        return data.get("commands") or []

    async def get_session_stats(self) -> dict[str, Any]:
        return await self.request("get_session_stats")

    async def get_messages(self) -> list[dict[str, Any]]:
        data = await self.request("get_messages")
        return data.get("messages") or []

    async def prompt(self, message: str, images: list[dict[str, Any]] | None = None, streaming_behavior: str | None = None) -> dict[str, Any]:
        data = await self.request("prompt", timeout=30.0, message=message, images=images, streamingBehavior=streaming_behavior)
        return data

    async def abort(self, timeout: float = 180.0) -> None:
        await self.request("abort", timeout=timeout)

    async def respond_ui(self, request_id: str, payload: dict[str, Any]) -> None:
        self.pending_ui.pop(request_id, None)
        await self._write({"type": "extension_ui_response", "id": request_id, **payload})

    async def close(self) -> None:
        self._closing = True
        proc = self.proc
        if proc is None:
            return
        try:
            if proc.stdin and not proc.stdin.is_closing():
                proc.stdin.close()
        except Exception:
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        for task in (self._read_task, self._stderr_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
