"""In-Memory-SSE-Bus pro Thread."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)

    @asynccontextmanager
    async def subscribe(self, thread_id: str) -> AsyncIterator[asyncio.Queue]:
        queue: asyncio.Queue = asyncio.Queue(maxsize=2000)
        self._subs[thread_id].add(queue)
        try:
            yield queue
        finally:
            self._subs[thread_id].discard(queue)
            if not self._subs[thread_id]:
                self._subs.pop(thread_id, None)

    def publish(self, thread_id: str, event: dict[str, Any]) -> None:
        for queue in list(self._subs.get(thread_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Langsame Clients verlieren Live-Deltas; sie laden den
                # Snapshot beim nächsten Öffnen/Reconnect neu.
                pass

    def subscriber_count(self, thread_id: str) -> int:
        return len(self._subs.get(thread_id, ()))


def event(kind: str, **payload: Any) -> dict[str, Any]:
    return {"type": kind, **payload}
