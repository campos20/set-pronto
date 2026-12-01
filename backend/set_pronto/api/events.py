"""Fan-out of backend events (job updates, library changes) to SSE subscribers."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

HEARTBEAT_S = 15
QUEUE_SIZE = 1000


class EventBroker:
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self._subscribers: set[asyncio.Queue] = set()

    def publish(self, event: dict[str, Any]) -> None:
        """Thread-safe: callable from the scheduler's threads."""
        data = json.dumps(event, default=str)
        self.loop.call_soon_threadsafe(self._fan_out, data)

    def _fan_out(self, data: str) -> None:
        for q in list(self._subscribers):
            if q.full():
                continue  # a stalled client misses progress ticks rather than blocking everyone
            q.put_nowait(data)

    async def stream(self) -> AsyncIterator[str]:
        q: asyncio.Queue = asyncio.Queue(QUEUE_SIZE)
        self._subscribers.add(q)
        try:
            yield ": connected\n\n"
            while True:
                try:
                    data = await asyncio.wait_for(q.get(), timeout=HEARTBEAT_S)
                    yield f"data: {data}\n\n"
                except TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            self._subscribers.discard(q)
