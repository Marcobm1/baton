"""HF-30. An in-memory inbox shared by the tabs of one signed-in rehearsal."""

from collections.abc import Callable
import json
from threading import Lock
from time import time_ns
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

_INITIAL = ("permission", "question", "proposal", "task", "reply", "debate")
_DECISIONS = {
    "permission": ("allow", "deny"),
    "question": ("compact", "wide"),
    "proposal": ("accept", "dismiss"),
}
_ITEM_ACTIONS = {"seen", "unread", "snooze", "wake", "restore"}.union(*_DECISIONS.values())


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid inbox request")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 4096:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict) and isinstance(body.get("action"), str))
    action = body["action"]
    if action == "read":
        _require(body.keys() == {"action"})
        return body
    _require(type(body.get("revision")) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action in ("markAll", "notify", "claim"):
        _require(body.keys() == {"action", "revision"})
    else:
        _require(action in _ITEM_ACTIONS and body.keys() == {"action", "id", "revision"})
        _require(body["id"] in (*_INITIAL, "arrival"))
    return body


def _available(ok):
    if not ok:
        raise HTTPException(409, "Inbox action unavailable")


def _item(key):
    return {"id": key, "seen": key == "debate", "until": 0, "result": ""}


def _change(item, action, now):
    key = item["id"]
    if action in ("seen", "unread"):
        return item | {"seen": action == "seen"}
    if action == "restore":
        _available(key == "proposal" and item["result"] == "dismiss")
        return item | {"seen": False, "result": ""}
    _available(not item["result"])
    if action in ("snooze", "wake"):
        _available(key in ("question", "proposal"))
        if action == "wake":
            _available(item["until"] > 0)
            return item | {"until": 0}
        _available(item["until"] <= now)
        return item | {"until": now + 3_600_000}
    _available(action in _DECISIONS.get(key, ()))
    return item | {"result": action, "seen": True, "until": 0}


def add_inbox(app: FastAPI, preview, *, clock: Callable[[], int] | None = None):
    """The optional clock returns epoch milliseconds, just like the client."""
    ctx = app.state.ctx
    lock = Lock()
    items = {key: _item(key) for key in _INITIAL}
    revision = 0
    claimed = False

    def pinned(request: Request):
        active = preview.active
        if (not active or request.headers.getlist("x-huo-pilot") != [active.digest]
                or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
            raise HTTPException(409, "Inactive rehearsal")

    async def check(request: Request):
        pinned(request)
        if not ctx.auth_enabled:
            raise HTTPException(401, "Authentication required")
        origin = f"{request.url.scheme}://{request.url.netloc}"
        if (request.headers.getlist("host") != [request.url.netloc]
                or request.headers.getlist("origin") != [origin]
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        tokens = request.headers.getlist("x-baton-csrf")
        if len(tokens) != 1 or not tokens[0].isascii():
            raise HTTPException(403, "Invalid CSRF token")
        ctx.check_post(request, tokens[0])
        if request.url.query:
            raise HTTPException(422, "Unexpected parameters")
        return await _body(request)

    @app.post("/pilot/api/inbox")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        nonlocal revision, claimed
        with lock:
            # Recheck after parsing and queueing behind any other tab.
            pinned(request)
            if ctx.read_session(request) is None:
                raise HTTPException(401, "Authentication required")
            action = body["action"]
            if action != "read" and body["revision"] != revision:
                raise HTTPException(409, "Refresh the inbox")
            now = clock() if clock is not None else time_ns() // 1_000_000
            if action == "markAll":
                for key in items:
                    items[key] = items[key] | {"seen": True}
            elif action == "notify":
                _available("arrival" not in items)
                items["arrival"] = _item("arrival")
            elif action == "claim":
                _available("arrival" in items and not items["arrival"]["seen"] and not claimed)
                claimed = True
            elif action != "read":
                key = body["id"]
                _available(key in items)
                items[key] = _change(items[key], action, now)
            if action != "read":
                revision += 1
            # Writes replace rows so later requests cannot change a response during serialization.
            return {"revision": revision, "now": now, "claimed": claimed, "items": list(items.values())}
