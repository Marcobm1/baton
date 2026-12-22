"""The same form sent twice makes one thing (GN-238).

On a phone, a send whose answer does not arrive is sent again: he presses twice, or reloads and the
browser repeats the post. Each form that starts work carries a mark of its page (`once`). A second
post with the same mark and the same content waits for the first and goes where that one went, with
a line that says so. The same page with anything changed in it is another send, and so is a refused
one: only what was made is kept, for two days.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.routing import APIRoute

from .. import db

FIELD = "once"
KEEP = 2 * 86400
_MARK = re.compile(r"[A-Za-z0-9_-]{16,64}")


def key_of(path: str, form: Any) -> str:
    """What is the same send: the page's mark and everything the form says. "" without a mark."""
    mark = form.get(FIELD)
    if not isinstance(mark, str) or not _MARK.fullmatch(mark):
        return ""
    said = sorted((k, str(v)) for k, v in form.multi_items() if k not in (FIELD, "csrf"))
    return hashlib.sha256(json.dumps([path, mark, said]).encode()).hexdigest()


def kept(data_dir: Path, key: str) -> str:
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT url FROM sent_forms WHERE key = ?", (key,)).fetchone()
    return row["url"] if row else ""


def keep(data_dir: Path, key: str, url: str) -> None:
    now = time.time()
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM sent_forms WHERE at < ?", (now - KEEP,))
        conn.execute("INSERT OR IGNORE INTO sent_forms (key, url, at) VALUES (?, ?, ?)", (key, url, now))


def said_already(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(query=urlencode([*parse_qsl(parts.query), ("already", "1")])))


_locks: dict[str, tuple[asyncio.Lock, list[int]]] = {}


def message_key(place: str, mark: Any) -> str:
    """HX-82: a message to an agent whose answer was lost on the way and is sent again. "" without a mark."""
    return hashlib.sha256(f"{place}\n{mark}".encode()).hexdigest() if isinstance(mark, str) and _MARK.fullmatch(mark) else ""


@asynccontextmanager
async def alone(key: str) -> AsyncIterator[None]:
    lock, waiting = _locks.setdefault(key, (asyncio.Lock(), [0]))
    waiting[0] += 1
    try:
        async with lock:
            yield
    finally:
        waiting[0] -= 1
        if not waiting[0]:
            _locks.pop(key, None)


class OnceRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Any]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            path = request.url.path
            key = key_of(path, await request.form())        # Starlette keeps it for the route itself
            if not key:
                return await original(request)
            data_dir = request.app.state.ctx.store.dir
            async with alone(key):
                before = await asyncio.to_thread(kept, data_dir, key)
                if before:
                    return RedirectResponse(said_already(before), status_code=303)
                response = await original(request)
                where = response.headers.get("location", "")
                if response.status_code == 303 and where.startswith(path + "/") and not where.startswith(path + "/new"):
                    await asyncio.to_thread(keep, data_dir, key, where)
                return response
        return handler


def post(router: APIRouter, path: str) -> Callable[[Callable], Callable]:
    """`@router.post(path)` for a form that starts work."""
    def add(fn: Callable) -> Callable:
        router.add_api_route(path, fn, methods=["POST"], route_class_override=OnceRoute)
        return fn
    return add
