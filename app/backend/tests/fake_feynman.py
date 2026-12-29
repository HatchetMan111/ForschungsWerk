#!/usr/bin/env python3
"""Fake-Feynman für Tests und UI-Entwicklung.

Spricht das Pi-RPC-Protokoll (JSONL) ohne LLM/Netzwerk und simuliert
Streaming, Tool-Aufrufe, Artefakt-Dateien, Bestätigungsdialoge und Abort.
Aufruf wie Feynman: fake_feynman.py --mode rpc --cwd <projekt> --session-dir <dir> [--session <file>]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

MODEL_INFO = {
    "type": "chat",
    "provider": "openrouter",
    "id": "anthropic/claude-sonnet-5.6",
    "name": "Claude Sonnet 5.6 (Mock)",
    "contextWindow": 200000,
    "maxTokens": 8192,
    "cost": {"input": 3.0, "output": 15.0, "cacheRead": 0, "cacheWrite": 0},
}
AVAILABLE_MODELS = [
    MODEL_INFO,
    {"type": "chat", "provider": "openrouter", "id": "openai/gpt-6.3-astra", "name": "GPT-6.3 Astra (Mock)", "contextWindow": 256000, "maxTokens": 8192, "cost": {"input": 2.5, "output": 10.0, "cacheRead": 0, "cacheWrite": 0}},
    {"type": "chat", "provider": "openrouter", "id": "deepseek/deepseek-v4.1-flash", "name": "DeepSeek V4.1 Flash (Mock)", "contextWindow": 128000, "maxTokens": 8192, "cost": {"input": 0.2, "output": 0.8, "cacheRead": 0, "cacheWrite": 0}},
]


class FakeFeynman:
    def __init__(self, args: argparse.Namespace) -> None:
        self.cwd = Path(args.cwd).resolve()
        self.session_dir = Path(args.session_dir).resolve()
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.session_file: Path | None = None
        self.session_id = uuid.uuid4().hex
        if args.session:
            p = Path(args.session)
            self.session_file = p
            if p.exists():
                try:
                    first = p.read_text(encoding="utf-8").splitlines()[0]
                    self.session_id = json.loads(first).get("id") or self.session_id
                except Exception:
                    pass
        self.model = dict(MODEL_INFO)
        self.thinking_level = "medium"
        self.running = False
        self.abort_event = asyncio.Event()
        self.current_task: asyncio.Task | None = None
        self.pending_dialog: dict[str, asyncio.Future] = {}
        self.messages: list[dict] = []
        self.total_tokens = 0
        self.cost = 0.0
        self.delay = float(os.getenv("FAKE_FEYNMAN_DELAY", "0.015"))
        self._write_lock = asyncio.Lock()

    async def emit(self, obj: dict) -> None:
        async with self._write_lock:
            sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    async def respond(self, rid, command: str, data=None, success=True, error=None) -> None:
        rec = {"type": "response", "command": command, "success": success}
        if rid is not None:
            rec["id"] = rid
        if data is not None:
            rec["data"] = data
        if error:
            rec["error"] = error
        await self.emit(rec)

    def ensure_session_file(self) -> Path:
        if self.session_file is None:
            stamp = time.strftime("%Y-%m-%dT%H-%M-%S", time.gmtime())
            self.session_file = self.session_dir / f"{stamp}_{self.session_id}.jsonl"
            self.session_file.write_text(
                json.dumps({"type": "session", "version": 3, "id": self.session_id, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()), "cwd": str(self.cwd)}) + "\n",
                encoding="utf-8",
            )
        return self.session_file

    def append_session(self, msg: dict) -> None:
        try:
            with self.ensure_session_file().open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"type": "message", "message": msg}, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def state(self) -> dict:
        sf = str(self.session_file) if self.session_file else None
        return {
            "model": self.model,
            "thinkingLevel": self.thinking_level,
            "isStreaming": self.running,
            "isCompacting": False,
            "steeringMode": "all",
            "followUpMode": "one-at-a-time",
            "sessionFile": sf,
            "sessionId": self.session_id,
            "autoCompactionEnabled": True,
            "messageCount": len(self.messages),
            "pendingMessageCount": 0,
        }

    def stats(self) -> dict:
        sf = str(self.session_file) if self.session_file else None
        return {
            "sessionFile": sf,
            "sessionId": self.session_id,
            "userMessages": sum(1 for m in self.messages if m.get("role") == "user"),
            "assistantMessages": sum(1 for m in self.messages if m.get("role") == "assistant"),
            "toolCalls": 0,
            "toolResults": 0,
            "totalMessages": len(self.messages),
            "tokens": {"input": max(0, self.total_tokens - 50), "output": min(50, self.total_tokens), "cacheRead": 0, "cacheWrite": 0, "total": self.total_tokens},
            "cost": round(self.cost, 6),
            "contextUsage": {"tokens": 1200, "contextWindow": self.model.get("contextWindow", 200000), "percent": 1},
        }

    async def handle_command(self, rec: dict) -> None:
        rid = rec.get("id")
        cmd = rec.get("type")
        if cmd == "get_state":
            await self.respond(rid, cmd, self.state())
        elif cmd == "get_session_stats":
            await self.respond(rid, cmd, self.stats())
        elif cmd == "get_available_models":
            await self.respond(rid, cmd, {"models": AVAILABLE_MODELS})
        elif cmd == "get_commands":
            names = ["deepresearch", "lit", "review", "audit", "replicate", "recipe", "compare", "draft", "summarize", "autoresearch"]
            await self.respond(rid, cmd, {"commands": [{"name": n, "description": f"/{n} (Mock)"} for n in names]})
        elif cmd == "get_messages":
            await self.respond(rid, cmd, {"messages": self.messages})
        elif cmd == "set_model":
            if not rec.get("modelId"):
                await self.respond(rid, cmd, success=False, error="modelId fehlt")
                return
            self.model = {**MODEL_INFO, "provider": rec.get("provider", "openrouter"), "id": rec["modelId"], "name": rec["modelId"]}
            await self.respond(rid, cmd, self.model)
        elif cmd == "set_thinking_level":
            self.thinking_level = rec.get("level", "medium")
            await self.respond(rid, cmd, {"level": self.thinking_level})
        elif cmd == "new_session":
            self.session_id = uuid.uuid4().hex
            self.session_file = None
            self.messages = []
            await self.respond(rid, cmd, {"cancelled": False})
        elif cmd == "prompt":
            if self.running:
                await self.respond(rid, cmd, success=False, error="Agent läuft bereits.")
                return
            message = str(rec.get("message") or "")
            await self.respond(rid, cmd, {"disposition": "started"})
            self.current_task = asyncio.create_task(self.run_turn(message))
        elif cmd == "abort":
            self.abort_event.set()
            if self.current_task and not self.current_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(self.current_task), timeout=10)
                except Exception:
                    self.current_task.cancel()
            await self.respond(rid, cmd, {})
        else:
            await self.respond(rid, cmd, success=False, error=f"Unbekannter Befehl: {cmd}")

    async def stream_text(self, content_index: int, text: str, thinking: str = "") -> None:
        if thinking:
            await self.emit({"type": "message_update", "assistantMessageEvent": {"type": "thinking_start", "contentIndex": 0}})
            for chunk in _chunks(thinking, 12):
                await asyncio.sleep(self.delay)
                await self.emit({"type": "message_update", "assistantMessageEvent": {"type": "thinking_delta", "contentIndex": 0, "delta": chunk}})
                if self.abort_event.is_set():
                    return
            await self.emit({"type": "message_update", "assistantMessageEvent": {"type": "thinking_end", "contentIndex": 0, "content": thinking}})
        await self.emit({"type": "message_update", "assistantMessageEvent": {"type": "text_start", "contentIndex": 1 if thinking else 0}})
        for chunk in _chunks(text, 14):
            await asyncio.sleep(self.delay)
            await self.emit({"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "contentIndex": 1 if thinking else 0, "delta": chunk}})
            if self.abort_event.is_set():
                return
        await self.emit({"type": "message_update", "assistantMessageEvent": {"type": "text_end", "contentIndex": 1 if thinking else 0, "content": text}})

    async def run_turn(self, prompt: str) -> None:
        self.running = True
        self.abort_event.clear()
        slug = _slug(prompt)
        try:
            await self.emit({"type": "agent_start"})
            await self.emit({"type": "turn_start"})
            user_msg = {"role": "user", "content": prompt, "timestamp": int(time.time() * 1000)}
            await self.emit({"type": "message_start", "message": user_msg})
            await self.emit({"type": "message_end", "message": user_msg})
            self.messages.append(user_msg)
            self.append_session(user_msg)

            confirm_requested = "BESTÄTIGUNG" in prompt.upper() or prompt.startswith("/replicate") or prompt.startswith("/autoresearch")
            if confirm_requested:
                dialog_id = uuid.uuid4().hex
                fut: asyncio.Future = asyncio.get_running_loop().create_future()
                self.pending_dialog[dialog_id] = fut
                await self.emit({
                    "type": "extension_ui_request",
                    "id": dialog_id,
                    "method": "confirm",
                    "title": "Bestätigung erforderlich",
                    "message": "Diesen Lauf wirklich starten?",
                })
                try:
                    resp = await asyncio.wait_for(fut, timeout=60)
                except asyncio.TimeoutError:
                    resp = {"cancelled": True}
                self.pending_dialog.pop(dialog_id, None)
                if resp.get("cancelled") or not resp.get("confirmed"):
                    text = "Lauf abgebrochen: Bestätigung wurde nicht erteilt."
                    await self._assistant_text(text, thinking="")
                    await self._finish_turn(aborted=False)
                    return

            tool_needed = any(k in prompt.lower() for k in ("tool", "/deepresearch", "/lit", "/summarize", "/review", "/audit", "recherch", "artifact"))
            if tool_needed and not self.abort_event.is_set():
                # assistant message 1 mit Tool-Call
                msg1 = {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "Ich starte die Recherche und prüfe die Quellen."}],
                    "stopReason": "toolUse",
                    "usage": _usage(120),
                    "errorMessage": None,
                }
                await self.emit({"type": "message_start", "message": {**msg1, "content": []}})
                await self.stream_text(0, "Ich starte die Recherche und prüfe die Quellen.", thinking="Ich zerlege die Frage in Teilaspekte und wähle passende Suchquellen.")
                if self.abort_event.is_set():
                    await self._abort_finish()
                    return
                await self.emit({"type": "message_end", "message": msg1})
                self._account(msg1)
                self.messages.append(msg1)
                self.append_session(msg1)

                call_id = "call_" + uuid.uuid4().hex[:10]
                args = {"query": prompt[:120], "source": "web+openalex"}
                await self.emit({"type": "tool_execution_start", "toolCallId": call_id, "toolName": "web_search", "args": args})
                await self.emit({"type": "tool_execution_update", "toolCallId": call_id, "toolName": "web_search", "args": args, "partialResult": {"content": [{"type": "text", "text": "Suche läuft…"}]}})
                for _ in range(3):
                    await asyncio.sleep(self.delay * 4)
                    if self.abort_event.is_set():
                        break
                artifact_rel = ""
                if tool_needed:
                    artifact_rel = self.write_artifact(slug, prompt)
                await self.emit({
                    "type": "tool_execution_end",
                    "toolCallId": call_id,
                    "toolName": "web_search",
                    "result": {"content": [{"type": "text", "text": f"3 Quellen gefunden; Artefakt: {artifact_rel or '—'}"}]},
                    "isError": False,
                })
                if self.abort_event.is_set():
                    await self._abort_finish()
                    return

            if self.abort_event.is_set():
                await self._abort_finish()
                return

            text = self.answer_text(prompt, slug)
            thinking = "Die wichtigsten Punkte sind gesammelt; ich strukturiere die Antwort mit Quellenhinweisen und offenen Fragen."
            await self._assistant_text(text, thinking=thinking, step=1 if tool_needed else 0)
            if self.abort_event.is_set():
                await self._abort_finish()
                return
            await self._finish_turn(aborted=False)
        except asyncio.CancelledError:
            pass
        finally:
            self.running = False
            self.current_task = None

    async def _assistant_text(self, text: str, thinking: str, step: int = 0) -> None:
        msg = {
            "role": "assistant",
            "content": ([{"type": "thinking", "thinking": thinking}] if thinking else []) + [{"type": "text", "text": text}],
            "stopReason": "stop",
            "usage": _usage(60 + step * 10),
            "errorMessage": None,
        }
        await self.emit({"type": "message_start", "message": {**msg, "content": []}})
        await self.stream_text(0, text, thinking=thinking)
        await self.emit({"type": "message_end", "message": msg})
        if not self.abort_event.is_set():
            self._account(msg)
            self.messages.append(msg)
            self.append_session(msg)

    async def _finish_turn(self, aborted: bool) -> None:
        await self.emit({"type": "turn_end", "message": self.messages[-1] if self.messages else {}, "toolResults": []})
        await self.emit({"type": "agent_end", "messages": [], "willRetry": False})
        await self.emit({"type": "agent_settled", "aborted": aborted})

    async def _abort_finish(self) -> None:
        msg = {
            "role": "assistant",
            "content": [{"type": "text", "text": "Lauf abgebrochen."}],
            "stopReason": "aborted",
            "usage": _usage(10),
            "errorMessage": None,
        }
        await self.emit({"type": "message_end", "message": msg})
        self.messages.append(msg)
        await self._finish_turn(aborted=True)

    def _account(self, msg: dict) -> None:
        usage = msg.get("usage") or {}
        self.total_tokens += int(usage.get("totalTokens") or 0)
        self.cost += float((usage.get("cost") or {}).get("total") or 0)

    def write_artifact(self, slug: str, prompt: str) -> str:
        out_dir = self.cwd / "outputs"
        out_dir.mkdir(parents=True, exist_ok=True)
        (self.cwd / "papers").mkdir(exist_ok=True)
        (self.cwd / "notes").mkdir(exist_ok=True)
        md = f"""# Recherche: {slug}

**Frage:** {prompt}

## Kernergebnisse

- Erster Befund mit Quellenhinweis [1].
- Zweiter Befund, gestützt auf zwei unabhängige Quellen [2][3].
- Offene Frage: Die Datenlage zu Randbedingungen ist uneinheitlich.

## Quellen

1. Beispielstudie A (2025). *Research Note*. https://example.org/a
2. Beispielstudie B (2026). *Journal of Examples*. https://example.org/b
3. Übersicht C (2024). https://example.org/c

## Einordnung

Dieses Artefakt wurde vom Fake-Feynman für Tests und UI-Entwicklung erzeugt.
"""
        rel = f"outputs/{slug}.md"
        (self.cwd / rel).write_text(md, encoding="utf-8")
        prov = f"""# Provenance: {slug}

- Workflow: deepresearch
- Verification: verified (Mock)
- Quellen: 3 geprüft
"""
        (self.cwd / f"outputs/{slug}.provenance.md").write_text(prov, encoding="utf-8")
        plan_dir = out_dir / ".plans"
        plan_dir.mkdir(exist_ok=True)
        (plan_dir / f"{slug}.md").write_text(f"# Plan: {slug}\n\n1. Suche\n2. Synthese\n3. Verifikation\n", encoding="utf-8")
        return rel

    def answer_text(self, prompt: str, slug: str) -> str:
        if prompt.startswith("/deepresearch"):
            return (
                f"## Deep Research: {slug}\n\n"
                "**Kurzfassung:** Die Recherche zeigt drei belastbare Befunde und zwei offene Punkte.\n\n"
                "### Befunde\n\n"
                "1. **Befund eins** – gestützt auf mehrere Primärquellen [1].\n"
                "2. **Befund zwei** – wird durch unabhängige Arbeiten bestätigt [2].\n"
                "3. **Befund drei** – gilt nur unter bestimmten Annahmen [3].\n\n"
                "### Offene Fragen\n\n"
                "- Die Übertragbarkeit auf andere Datensätze ist unklar.\n"
                "- Ein Teil der Quellen ist nicht unabhängig überprüft.\n\n"
                "Der vollständige Bericht liegt unter `outputs/" + slug + ".md`, die Provenance-Datei daneben.\n\n"
                "> Hinweis: Diese Antwort stammt vom Fake-Feynman (Mock-Modus, kein LLM)."
            )
        return (
            "**Antwort (Mock):** Ich habe deine Eingabe erhalten:\n\n"
            f"> {prompt[:200]}\n\n"
            "In der echten Umgebung übernimmt Feynman hier die Recherche mit OpenRouter als Modell. "
            "Dies ist der Testmodus für die Oberfläche."
        )


def _usage(output_tokens: int) -> dict:
    inp = 100
    return {
        "input": inp,
        "output": output_tokens,
        "cacheRead": 0,
        "cacheWrite": 0,
        "totalTokens": inp + output_tokens,
        "cost": {"input": inp * 0.000003, "output": output_tokens * 0.000015, "cacheRead": 0, "cacheWrite": 0, "total": round(inp * 0.000003 + output_tokens * 0.000015, 6)},
    }


def _chunks(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]


def _slug(prompt: str) -> str:
    text = re.sub(r"^/[a-z]+", "", prompt.strip().lower())
    text = re.sub(r"[^a-z0-9äöüß]+", "-", text).strip("-")
    return "-".join(text.split("-")[:5]) or "recherche"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode")
    parser.add_argument("--cwd", default=".")
    parser.add_argument("--session-dir", default=".sessions")
    parser.add_argument("--session")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--thinking")
    args, _unknown = parser.parse_known_args()
    if args.version:
        print("0.5.92-fake")
        return 0

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    fake = FakeFeynman(args)
    if args.model:
        fake.model["id"] = args.model.split("/", 1)[-1]
    if args.thinking:
        fake.thinking_level = args.thinking

    async def handle_line(line: str) -> None:
        try:
            rec = json.loads(line)
        except Exception:
            return
        if rec.get("type") == "extension_ui_response":
            fut = fake.pending_dialog.get(str(rec.get("id")))
            if fut and not fut.done():
                fut.set_result({k: v for k, v in rec.items() if k not in ("type", "id")})
            return
        await fake.handle_command(rec)

    import threading

    def reader() -> None:
        try:
            while True:
                line = sys.stdin.readline()
                if not line:
                    break
                loop.call_soon_threadsafe(lambda l=line: loop.create_task(handle_line(l)))
        finally:
            loop.call_soon_threadsafe(loop.stop)

    threading.Thread(target=reader, daemon=True).start()
    try:
        loop.run_forever()
    finally:
        for task in asyncio.all_tasks(loop):
            task.cancel()
        loop.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
