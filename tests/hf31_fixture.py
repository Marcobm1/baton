"""HF-31. A disposable task queue for tabs sharing one signed-in rehearsal."""

import json
import re
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

_LIMIT = 53
_INITIAL = ("pilot-notes", *(f"q-{n}" for n in range(1, 13)))
_HISTORY = {f"h-{n}": n for n in range(1, 381)}
_QUEUE_IDS = {
    *_INITIAL,
    *(f"new-{n}" for n in range(1, _LIMIT - len(_INITIAL) + 1)),
    *(f"retry-{n}" for n in _HISTORY.values() if n % 5 == 1),
}
_STANDARD = ("", "low", "medium", "high")
_EFFORTS = {
    "Astra": (*_STANDARD, "xhigh"), "Astra-mini": ("",),
    "Opus": (*_STANDARD, "max"), "Sonnet": _STANDARD,
    "Neon": _STANDARD, "Flash": ("",),
    "ollama/local": ("",), "opencode-go/orbit": ("",), "ember:7b": ("",),
}
_FIELDS = {
    "read": {"action"},
    "create": {"action", "revision", "draft"},
    "retry": {"action", "revision", "id"},
    "move": {"action", "revision", "id", "index"},
}
# ECMAScript trim includes the byte order mark but excludes U+0085.
_SPACE = re.compile(r"[ \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")
_FORBIDDEN = re.compile(r"[\x00-\x09\x0b-\x1f\x7f\ud800-\udfff]")


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid task request")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


def _validate_draft(draft):
    _require(isinstance(draft, dict) and draft.keys() == {"project", "title", "description", "model", "effort", "fast"})
    _require(all(isinstance(draft[key], str) for key in ("project", "title", "description", "model", "effort")))
    _require(draft["project"] in ("Atlas", "Beacon"))
    title, description = draft["title"], draft["description"]
    _require(1 <= len(title) <= 120 and not _SPACE.match(title[0]) and not _SPACE.match(title[-1]))
    _require("\n" not in title and not _FORBIDDEN.search(title))
    _require(len(description) <= 1200 and not _FORBIDDEN.search(description))
    _require(draft["effort"] in _EFFORTS.get(draft["model"], ()))
    _require(type(draft["fast"]) is bool and (not draft["fast"] or draft["model"] in ("Astra", "Opus")))


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        # Leave room for 1,320 code points escaped as JSON surrogate pairs.
        if len(raw) + len(chunk) > 16 * 1024:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict) and isinstance(body.get("action"), str))
    action = body["action"]
    _require(body.keys() == _FIELDS.get(action))
    if action == "read":
        return body
    _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action == "create":
        _validate_draft(body["draft"])
    elif action == "retry":
        _require(isinstance(body["id"], str) and body["id"] in _HISTORY)
    else:
        _require(isinstance(body["id"], str) and body["id"] in _QUEUE_IDS)
        _require(type(body["index"]) is int and 0 <= body["index"] < _LIMIT)
    return body


def _available(ok):
    if not ok:
        raise HTTPException(409, "Task action unavailable")


def _change(state, body):
    # Copy on write so a subsequent write cannot change a response still being encoded.
    _available(body["revision"] == state["revision"])
    order = state["order"].copy()
    result = state | {"revision": state["revision"] + 1, "order": order}
    if body["action"] == "move":
        key, index = body["id"], body["index"]
        _available(key in order and index < len(order) and order[index] != key)
        order.remove(key)
        order.insert(index, key)
    elif body["action"] == "create":
        _available(len(order) < _LIMIT)
        result["created"] = [*state["created"], body["draft"]]
        order.append(f"new-{len(result['created'])}")
    else:
        key = body["id"]
        number = _HISTORY[key]
        _available(len(order) < _LIMIT and number % 5 == 1 and key not in state["retries"])
        result["retries"] = [*state["retries"], key]
        order.append(f"retry-{number}")
    return result


def add_tasks(app: FastAPI, preview):
    ctx = app.state.ctx
    lock = Lock()
    state = {"revision": 0, "order": list(_INITIAL), "created": [], "retries": []}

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

    @app.post("/pilot/api/tasks")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        nonlocal state
        with lock:
            pinned(request)
            if ctx.read_session(request) is None:
                raise HTTPException(401, "Authentication required")
            if body["action"] != "read":
                state = _change(state, body)
            return state
