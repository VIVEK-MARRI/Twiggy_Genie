"""In-process fan-out of cart and order changes to a user's open browser tabs.

One process serves the app, so a queue per listener is enough. Several replicas would need Postgres
LISTEN/NOTIFY or Redis behind the same two functions.
"""

import asyncio
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from twiggy.domain.errors import DomainError

_listeners: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

# A user may hold a few live streams; more would pile up connections for one account.
MAX_STREAMS = 8
_open: dict[str, int] = defaultdict(int)


def check_stream_limit(user_id: str) -> None:
    count = _open[user_id]
    if count >= MAX_STREAMS:
        raise DomainError(
            "TOO_MANY_STREAMS", f"At most {MAX_STREAMS} open streams for one account.", status=429
        )
    _open[user_id] = count + 1


def release_stream_limit(user_id: str) -> None:
    count = _open.get(user_id, 0) - 1
    if count > 0:
        _open[user_id] = count
    else:
        _open.pop(user_id, None)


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
