"""Laufzeit-Manager: Feynman-Worker, Runs, Event-Normalisierung, SSE-Publishing."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config, store
from .events import EventBus, event
from .feynman import FeynmanWorker, RpcError, result_text, text_from_content

log = logging.getLogger("forschungswerk.runtime")

MAX_RESULT_CHARS = 20000


class RuntimeConflict(Exception):
    pass


class RuntimeNotConfigured(Exception):
    pass


@dataclass
class ActiveRun:
    run_id: str
    thread_id: str
    project_id: str
    model: str
    thinking: str
    assistant_count: int = 0
    current_message_id: int | None = None
    current_text: str = ""
    current_thinking: str = ""
    last_assistant_message_id: int | None = None
    last_flush: float = 0.0
    total_tokens: int = 0
    cost: float = 0.0
    stop_reason: str | None = None
    error: str | None = None
    settled_aborted: bool = False
    settled: asyncio.Event = field(default_factory=asyncio.Event)
    worker: FeynmanWorker | None = None
    task: asyncio.Task | None = None
    finalized: bool = False


class RuntimeManager:
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self.workers: dict[str, FeynmanWorker] = {}
        self.active_runs: dict[str, ActiveRun] = {}
        self.runs_by_id: dict[str, ActiveRun] = {}
        self.semaphore = asyncio.Semaphore(config.max_concurrent_runs())
        self._tasks: set[asyncio.Task] = set()
        self._reaper: asyncio.Task | None = None
        self._closing = False

    # ── Lifecycle ───────────────────────────────────────────────────────────
    async def start(self) -> None:
        self._reaper = asyncio.create_task(self._reap_loop(), name="fw-reaper")

    async def shutdown(self) -> None:
        self._closing = True
        if self._reaper:
            self._reaper.cancel()
            try:
                await self._reaper
            except (asyncio.CancelledError, Exception):
                pass
        for run in list(self.runs_by_id.values()):
            if not run.settled.is_set():
                run.error = run.error or "Server wird beendet."
                run.settled.set()
        tasks = list(self._tasks)
        for worker in list(self.workers.values()):
            try:
                await worker.close()
            except Exception:
                log.debug("Worker close fehlgeschlagen", exc_info=True)
        self.workers.clear()
        if tasks:
            try:
                await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=10)
            except asyncio.TimeoutError:
                for task in tasks:
                    task.cancel()

    async def _reap_loop(self) -> None:
        while True:
            await asyncio.sleep(30)
            if self._closing:
                return
            cutoff = time.monotonic() - config.idle_timeout_seconds()
            for thread_id, worker in list(self.workers.items()):
                if not worker.alive:
                    self.workers.pop(thread_id, None)
                    continue
                if worker.active_run is None and worker.last_used < cutoff and not worker.pending_ui:
                    log.info("Beende inaktiven Feynman-Prozess für Thread %s", thread_id[:8])
                    self.workers.pop(thread_id, None)
                    try:
                        await worker.close()
                    except Exception:
                        log.debug("Idle-Close fehlgeschlagen", exc_info=True)

    # ── Worker-Verwaltung ───────────────────────────────────────────────────
    def _project_for_thread(self, thread: dict) -> dict:
        project = store.get_project(thread["project_id"])
        if not project:
            raise RuntimeConflict("Projekt nicht gefunden.")
        return project

    async def _get_worker(self, thread: dict, project: dict) -> FeynmanWorker:
        thread_id = thread["id"]
        existing = self.workers.get(thread_id)
        if existing and existing.alive:
            existing.last_used = time.monotonic()
            return existing
        if existing:
            self.workers.pop(thread_id, None)
            try:
                await existing.close()
            except Exception:
                pass
        base = store.scaffold_project_dir(project["id"])
        sessions_dir = base / ".sessions"
        session_file = thread.get("session_file")
        if session_file and not Path(session_file).exists():
            session_file = None
        worker = FeynmanWorker(
            thread_id=thread_id,
            project_dir=base,
            sessions_dir=sessions_dir,
            session_file=session_file,
            on_event=self._handle_event,
            on_exit=self._handle_worker_exit,
        )
        await worker.start()
        self.workers[thread_id] = worker
        return worker

    async def close_thread(self, thread_id: str) -> None:
        run = self.active_runs.get(thread_id)
        if run and not run.settled.is_set():
            run.error = run.error or "Thread wurde geschlossen."
            run.settled.set()
        worker = self.workers.pop(thread_id, None)
        if worker:
            try:
                await asyncio.wait_for(worker.close(), timeout=8)
            except Exception:
                log.debug("Worker-Close beim Löschen fehlgeschlagen", exc_info=True)

    def active_for_thread(self, thread_id: str) -> dict[str, Any] | None:
        run = self.active_runs.get(thread_id)
        if not run:
            return None
        return {
            "run_id": run.run_id,
            "thread_id": run.thread_id,
            "status": "running",
            "model": run.model,
            "assistant_message_id": run.current_message_id,
        }

    def flush_active(self, thread_id: str) -> None:
        """Aktuell gestreamten Text vor einem Snapshot-Load in die DB schreiben."""
        run = self.active_runs.get(thread_id)
        if run and run.current_message_id is not None:
            store.update_message(
                run.current_message_id,
                content=run.current_text,
                thinking=run.current_thinking,
                status="streaming",
            )
            run.last_flush = time.monotonic()

    def active_summary(self) -> dict[str, Any]:
        return {
            "active_runs": len(self.active_runs),
            "workers": len(self.workers),
            "max_concurrent": config.max_concurrent_runs(),
        }

    def pending_ui_for(self, thread_id: str) -> list[dict[str, Any]]:
        worker = self.workers.get(thread_id)
        if not worker:
            return []
        return [
            {
                "id": str(rec.get("id")),
                "method": rec.get("method"),
                "title": rec.get("title") or "",
                "message": rec.get("message") or "",
                "options": rec.get("options") or [],
                "placeholder": rec.get("placeholder") or "",
                "prefill": rec.get("prefill") or "",
                "timeout": rec.get("timeout"),
            }
            for rec in worker.pending_ui.values()
        ]

    async def drop_idle_workers(self) -> None:
        """Nach Key-/Konfigurationsänderung: ruhende Prozesse neu starten lassen."""
        for thread_id, worker in list(self.workers.items()):
            if worker.active_run is None:
                self.workers.pop(thread_id, None)
                try:
                    await worker.close()
                except Exception:
                    log.debug("Worker-Close nach Konfigurationsänderung fehlgeschlagen", exc_info=True)

    # ── Prompt starten ──────────────────────────────────────────────────────
    def start_prompt(
        self,
        thread_id: str,
        message: str,
        images: list[dict[str, Any]] | None = None,
        streaming_behavior: str | None = None,
    ) -> dict[str, Any]:
        message = (message or "").strip()
        if not message and not images:
            raise ValueError("Nachricht darf nicht leer sein.")
        if thread_id in self.active_runs:
            raise RuntimeConflict("In diesem Thread läuft bereits eine Recherche.")
        thread = store.get_thread(thread_id)
        if not thread:
            raise RuntimeConflict("Thread nicht gefunden.")
        project = self._project_for_thread(thread)
        cfg = store.get_secret_settings()
        if not cfg.get("openrouter_api_key"):
            raise RuntimeNotConfigured("Kein OpenRouter-API-Key hinterlegt. Bitte in den Einstellungen speichern.")
        model = (thread.get("model") or cfg.get("default_model") or "").strip()
        if not model:
            raise RuntimeNotConfigured("Kein Standardmodell gewählt. Bitte in den Einstellungen ein Modell festlegen.")
        thinking = thread.get("thinking_level") or cfg.get("default_thinking") or "medium"
        if thinking not in store.THINKING_LEVELS:
            thinking = "medium"

        # Titel aus dem ersten Prompt ableiten, wenn noch keiner gesetzt ist.
        title = (thread.get("title") or "").strip()
        if not title or title in ("Neuer Thread", "Neue Recherche"):
            title = _derive_title(message)
            store.update_thread(thread_id, title=title)
            thread = store.get_thread(thread_id) or thread

        run_id = store.create_run(thread_id, project["id"], message, model)
        user_mid = store.add_message(thread_id, run_id, "user", content=message)
        run = ActiveRun(run_id=run_id, thread_id=thread_id, project_id=project["id"], model=model, thinking=thinking)
        self.active_runs[thread_id] = run
        self.runs_by_id[run_id] = run
        store.touch_thread(thread_id)

        with store.db.db() as conn:
            user_row = dict(conn.execute("SELECT * FROM messages WHERE id = ?", (user_mid,)).fetchone())
        self.bus.publish(thread_id, event("user_message", message=user_row))
        self._publish_run(run_id, thread_id)
        self._publish_thread(thread_id)

        task = asyncio.create_task(self._execute(run, message, images, streaming_behavior), name=f"fw-run-{run_id[:8]}")
        run.task = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return {"run_id": run_id, "message_id": user_mid, "status": "queued"}

    async def _execute(
        self,
        run: ActiveRun,
        message: str,
        images: list[dict[str, Any]] | None,
        streaming_behavior: str | None,
    ) -> None:
        worker: FeynmanWorker | None = None
        try:
            async with self.semaphore:
                if run.settled.is_set():  # während des Wartens abgebrochen/gelöscht
                    self._finalize_aborted_before_start(run)
                    return
                store.update_run(run.run_id, status="running", started_at=store.db.utc_now())
                self._publish_run(run.run_id, run.thread_id)
                thread = store.get_thread(run.thread_id)
                if not thread:
                    raise RuntimeConflict("Thread nicht mehr vorhanden.")
                project = self._project_for_thread(thread)
                worker = await self._get_worker(thread, project)
                run.worker = worker
                worker.last_used = time.monotonic()
                worker.active_run = run

                provider = config.model_provider()
                spec = f"{provider}/{run.model}"
                if worker.model_spec != spec:
                    await worker.set_model(provider, run.model)
                    worker.model_spec = spec
                if worker.thinking_level != run.thinking:
                    await worker.set_thinking_level(run.thinking)
                    worker.thinking_level = run.thinking

                await worker.prompt(message, images=images, streaming_behavior=streaming_behavior)
                timeout = float(os.getenv("FW_RUN_TIMEOUT", "21600"))
                try:
                    await asyncio.wait_for(run.settled.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    run.error = run.error or "Zeitlimit für den Lauf überschritten."
                    try:
                        await asyncio.wait_for(worker.abort(timeout=30), timeout=35)
                    except Exception:
                        pass
                await self._finalize_run(run, worker)
        except asyncio.CancelledError:
            run.error = run.error or "Lauf abgebrochen."
            raise
        except Exception as exc:
            log.exception("Run %s fehlgeschlagen", run.run_id)
            run.error = str(exc) or exc.__class__.__name__
            if not run.settled.is_set():
                run.settled.set()
            try:
                await self._finalize_run(run, worker, failed_before_message=True)
            except Exception:
                log.exception("Finalisierung nach Fehler fehlgeschlagen")
        finally:
            if worker and worker.active_run is run:
                worker.active_run = None
                worker.last_used = time.monotonic()
            self.active_runs.pop(run.thread_id, None)
            self.runs_by_id.pop(run.run_id, None)

    def _finalize_aborted_before_start(self, run: ActiveRun) -> None:
        status = "aborted"
        err = run.error or "Lauf abgebrochen, bevor er gestartet wurde."
        store.update_run(run.run_id, status=status, error=err, ended_at=store.db.utc_now())
        self._publish_run(run.run_id, run.thread_id)
        self.active_runs.pop(run.thread_id, None)
        self.runs_by_id.pop(run.run_id, None)

    async def _finalize_run(self, run: ActiveRun, worker: FeynmanWorker | None, failed_before_message: bool = False) -> None:
        if run.finalized:
            return
        run.finalized = True
        status = "done"
        if run.error or run.stop_reason in ("error",):
            status = "error"
        elif run.settled_aborted or run.stop_reason == "aborted" or run.stop_reason == "abort":
            status = "aborted"

        # Noch laufende Assistant-Nachricht abschließen (z. B. Abort mitten im Stream).
        if run.current_message_id is not None:
            msg_status = "done" if status == "done" else ("aborted" if status == "aborted" else "error")
            store.update_message(
                run.current_message_id,
                content=run.current_text,
                thinking=run.current_thinking,
                status=msg_status,
                error=run.error,
            )
            self._publish_message(run.current_message_id, run.thread_id, "message_final")

        if run.assistant_count == 0 and status != "done":
            err_text = run.error or ("Lauf abgebrochen." if status == "aborted" else "Lauf fehlgeschlagen.")
            mid = store.add_message(
                run.thread_id,
                run.run_id,
                "assistant",
                content="",
                status=status if status != "done" else "error",
                error=err_text,
            )
            self._publish_message(mid, run.thread_id, "message_final")
            run.assistant_count += 1

        # Session-Datei/ID für Resume merken – vor dem finalen Run-Status, damit
        # ein fertiger Lauf im Snapshot bereits alle Thread-Felder trägt.
        if worker and worker.alive:
            try:
                state = await worker.get_state(timeout=10)
                fields: dict[str, Any] = {}
                current = store.get_thread(run.thread_id) or {}
                if state.get("sessionId") and state["sessionId"] != current.get("session_id"):
                    fields["session_id"] = state["sessionId"]
                if state.get("sessionFile"):
                    fields["session_file"] = state["sessionFile"]
                if fields:
                    store.update_thread(run.thread_id, **fields)
            except Exception:
                log.debug("get_state nach Run fehlgeschlagen", exc_info=True)

        store.update_run(
            run.run_id,
            status=status,
            error=run.error,
            ended_at=store.db.utc_now(),
            total_tokens=run.total_tokens,
            cost=run.cost,
        )

        store.touch_thread(run.thread_id)
        self._publish_run(run.run_id, run.thread_id)
        self._publish_thread(run.thread_id)
        self.bus.publish(run.thread_id, event("files_changed", project_id=run.project_id))
        # Thread-Liste/Aktivität im Frontend auffrischen
        self.bus.publish(run.thread_id, event("done", run_id=run.run_id, status=status))

    # ── Feynman-Events ──────────────────────────────────────────────────────
    async def _handle_event(self, worker: FeynmanWorker, rec: dict[str, Any]) -> None:
        if rec.get("type") == "extension_ui_request":
            run = worker.active_run
            if run:
                self.bus.publish(
                    run.thread_id,
                    event(
                        "ui_request",
                        id=str(rec.get("id")),
                        method=rec.get("method"),
                        title=rec.get("title") or "",
                        message=rec.get("message") or "",
                        options=rec.get("options") or [],
                        placeholder=rec.get("placeholder") or "",
                        prefill=rec.get("prefill") or "",
                        timeout=rec.get("timeout"),
                    ),
                )
            return

        run = worker.active_run
        if not run:
            return
        rtype = rec.get("type")
        if rtype == "message_start":
            msg = rec.get("message") or {}
            if msg.get("role") == "assistant":
                mid = store.add_message(run.thread_id, run.run_id, "assistant", "", "", status="streaming")
                run.current_message_id = mid
                run.current_text = ""
                run.current_thinking = ""
                run.assistant_count += 1
                run.last_flush = time.monotonic()
                self.bus.publish(
                    run.thread_id,
                    event("assistant_start", run_id=run.run_id, message_id=mid),
                )
        elif rtype == "message_update":
            ass = rec.get("assistantMessageEvent") or {}
            etype = ass.get("type")
            if not run.current_message_id:
                return
            if etype == "text_delta":
                delta = str(ass.get("delta") or "")
                if delta:
                    run.current_text += delta
                    self.bus.publish(
                        run.thread_id,
                        event("message_delta", run_id=run.run_id, message_id=run.current_message_id, delta=delta),
                    )
                    self._maybe_flush_message(run)
            elif etype == "thinking_delta":
                delta = str(ass.get("delta") or "")
                if delta:
                    run.current_thinking += delta
                    self.bus.publish(
                        run.thread_id,
                        event("thinking_delta", run_id=run.run_id, message_id=run.current_message_id, delta=delta),
                    )
                    self._maybe_flush_message(run)
            elif etype == "error":
                run.error = str(ass.get("error") or ass.get("reason") or "Modellfehler")
        elif rtype == "message_end":
            msg = rec.get("message") or {}
            if msg.get("role") != "assistant":
                return
            if run.current_message_id is None:
                mid = store.add_message(run.thread_id, run.run_id, "assistant", "", "", status="streaming")
                run.current_message_id = mid
                run.assistant_count += 1
            text, thinking = text_from_content(msg.get("content"))
            if text:
                run.current_text = text
            if thinking:
                run.current_thinking = thinking
            stop = str(msg.get("stopReason") or "stop")
            run.stop_reason = stop
            err_msg = msg.get("errorMessage")
            if stop == "error":
                run.error = str(err_msg or run.error or "Modellfehler")
            elif run.error and stop == "stop":
                # Ein späterer erfolgreicher Turn nach Retry räumt den Fehler auf.
                run.error = None
            usage = msg.get("usage") or {}
            try:
                run.total_tokens += int(usage.get("totalTokens") or 0)
            except (TypeError, ValueError):
                pass
            try:
                run.cost += float((usage.get("cost") or {}).get("total") or 0)
            except (TypeError, ValueError):
                pass
            msg_status = "done"
            if stop == "error":
                msg_status = "error"
            elif stop in ("aborted", "abort"):
                msg_status = "aborted"
            store.update_message(
                run.current_message_id,
                content=run.current_text,
                thinking=run.current_thinking,
                status=msg_status,
                error=str(err_msg) if stop == "error" else None,
                usage_json=json.dumps(usage, ensure_ascii=False),
            )
            run.last_assistant_message_id = run.current_message_id
            self._publish_message(run.current_message_id, run.thread_id, "message_final")
            run.current_message_id = None
            run.current_text = ""
            run.current_thinking = ""
        elif rtype == "tool_execution_start":
            call_id = str(rec.get("toolCallId") or "")
            name = str(rec.get("toolName") or "tool")
            args = rec.get("args") or {}
            mid = run.current_message_id or run.last_assistant_message_id
            tcid = store.add_tool_call(run.thread_id, run.run_id, mid, call_id, name, args)
            self.bus.publish(
                run.thread_id,
                event(
                    "tool_start",
                    run_id=run.run_id,
                    id=tcid,
                    message_id=mid,
                    call_id=call_id,
                    name=name,
                    args=args,
                    status="running",
                    started_at=store.db.utc_now(),
                ),
            )
        elif rtype == "tool_execution_update":
            call_id = str(rec.get("toolCallId") or "")
            output = result_text(rec.get("partialResult"))[:4000]
            self.bus.publish(run.thread_id, event("tool_update", run_id=run.run_id, call_id=call_id, output=output))
        elif rtype == "tool_execution_end":
            call_id = str(rec.get("toolCallId") or "")
            name = str(rec.get("toolName") or "tool")
            is_error = bool(rec.get("isError"))
            out = result_text(rec.get("result"))[:MAX_RESULT_CHARS]
            store.finish_tool_call(call_id, out, is_error)
            self.bus.publish(
                run.thread_id,
                event(
                    "tool_end",
                    run_id=run.run_id,
                    call_id=call_id,
                    name=name,
                    status="error" if is_error else "done",
                    is_error=is_error,
                    result_text=out[:8000],
                ),
            )
            self.bus.publish(run.thread_id, event("files_changed", project_id=run.project_id))
        elif rtype == "agent_settled":
            run.settled_aborted = bool(rec.get("aborted"))
            if run.current_message_id is None and run.stop_reason is None and run.settled_aborted:
                run.stop_reason = "aborted"
            run.settled.set()
        elif rtype == "session_info_changed":
            name = rec.get("name")
            if name:
                store.update_thread(run.thread_id, title=str(name))

    def _maybe_flush_message(self, run: ActiveRun) -> None:
        now = time.monotonic()
        if run.current_message_id and (now - run.last_flush) >= 1.5:
            run.last_flush = now
            store.update_message(run.current_message_id, content=run.current_text, thinking=run.current_thinking)

    async def _handle_worker_exit(self, worker: FeynmanWorker) -> None:
        if self.workers.get(worker.thread_id) is worker:
            self.workers.pop(worker.thread_id, None)
        run = worker.active_run
        if run and not run.settled.is_set():
            tail = worker.stderr_tail.strip().splitlines()[-3:]
            run.error = "Feynman-Prozess unerwartet beendet." + (" " + " ".join(tail) if tail else "")
            run.settled.set()

    # ── Steuerung ───────────────────────────────────────────────────────────
    def abort_thread(self, thread_id: str) -> bool:
        run = self.active_runs.get(thread_id)
        if not run:
            return False
        worker = run.worker
        if worker and worker.alive:
            asyncio.create_task(self._do_abort(run, worker), name=f"fw-abort-{run.run_id[:8]}")
        elif not run.settled.is_set():
            run.error = run.error or "Lauf abgebrochen."
            run.settled.set()
        return True

    async def _do_abort(self, run: ActiveRun, worker: FeynmanWorker) -> None:
        try:
            await worker.abort(timeout=60)
        except Exception as exc:
            log.warning("Abort für Run %s fehlgeschlagen: %s", run.run_id, exc)
            if not run.settled.is_set():
                run.error = run.error or f"Abort fehlgeschlagen: {exc}"
                run.settled.set()
                try:
                    await worker.close()
                except Exception:
                    pass

    async def respond_ui(self, thread_id: str, request_id: str, payload: dict[str, Any]) -> None:
        worker = self.workers.get(thread_id)
        if not worker or not worker.alive:
            raise RuntimeConflict("Kein aktiver Feynman-Prozess für diesen Thread.")
        if request_id not in worker.pending_ui:
            raise RuntimeConflict("Diese Rückfrage ist nicht mehr offen.")
        await worker.respond_ui(request_id, payload)

    # ── Publish-Helfer ──────────────────────────────────────────────────────
    def _publish_run(self, run_id: str, thread_id: str) -> None:
        run = store.get_run(run_id)
        if run:
            self.bus.publish(thread_id, event("run_update", run=run))

    def _publish_thread(self, thread_id: str) -> None:
        thread = store.get_thread(thread_id)
        if thread:
            self.bus.publish(thread_id, event("thread_updated", thread=thread))

    def _publish_message(self, message_id: int, thread_id: str, kind: str) -> None:
        with store.db.db() as conn:
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if not row:
            return
        msg = dict(row)
        msg["usage"] = store._json_or(msg.get("usage_json"), None)
        self.bus.publish(thread_id, event(kind, message=msg))


def _derive_title(message: str) -> str:
    text = " ".join(message.strip().split())
    if not text:
        return "Neue Recherche"
    if len(text) > 78:
        text = text[:75].rstrip() + "…"
    return text
