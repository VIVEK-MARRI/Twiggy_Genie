"""In-process fan-out of cart and order changes to a user's open browser tabs.

One process serves the app, so a queue per listener is enough. Several replicas would need Postgres
LISTEN/NOTIFY or Redis behind the same two functions.
"""

import asyncio
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

_listeners: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)


def publish(user_id: str, kind: str, data: dict[str, Any]) -> None:
    for queue in _listeners.get(user_id, ()):
        if queue.full():  # a stalled tab loses its oldest update, never blocks an order
            queue.get_nowait()
        queue.put_nowait({"type": kind, "data": data})


@contextmanager
def subscribe(user_id: str) -> Iterator[asyncio.Queue[dict[str, Any]]]:
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
    _listeners[user_id].add(queue)
    try:
        yield queue
    finally:
        _listeners[user_id].discard(queue)
        if not _listeners[user_id]:
            del _listeners[user_id]
