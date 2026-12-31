"""HF-38. One simulated machine per rehearsal, with fresh consent per session."""

from dataclasses import dataclass
import json
import re
import secrets
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

from baton.devices import only_looks

_FIELDS = {
    "read": {"action"},
    "prepare": {"action", "revision", "operation"},
    "confirm": {"action", "revision", "operation", "ticket"},
    "cancel": {"action", "revision", "operation", "ticket"},
}
_CHANGES = {
    "stop": ("worker", False),
    "clean": ("cache", False),
    "enableTool": ("tool", True),
    "disableTool": ("tool", False),
    "enableMcp": ("mcp", True),
    "disableMcp": ("mcp", False),
}


@dataclass(frozen=True)
class _Pending:
    ticket: str
    operation: str
    revision: int
    expires: float


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid machines request")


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
        if len(raw) + len(chunk) > 32768:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict) and isinstance(body.get("action"), str))
    _require(body.keys() == _FIELDS.get(body["action"]))
    if body["action"] != "read":
        _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
        _require(isinstance(body["operation"], str) and body["operation"] in _CHANGES)
    if "ticket" in body:
        _require(isinstance(body["ticket"], str))
    return body


def add_machines(app: FastAPI, preview, *, clock=None):
    ctx = app.state.ctx
    clock = clock or monotonic
    lock = Lock()
    state = {"revision": 0, "worker": True, "tool": True, "mcp": False, "cache": True, "ticket": None}
    pending: dict[tuple[int, int, str], _Pending] = {}

    def pinned(request: Request):
        active = preview.active
        if (not active or request.headers.getlist("x-huo-pilot") != [active.digest]
                or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
            raise HTTPException(409, "Inactive rehearsal")
        if not ctx.auth_enabled:
            raise HTTPException(401, "Authentication required")

    async def check(request: Request):
        pinned(request)
        origin = f"{request.url.scheme}://{request.url.netloc}"
        if (request.headers.getlist("host") != [request.url.netloc]
                or request.headers.getlist("origin") != [origin]
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        tokens = request.headers.getlist("x-baton-csrf")
        if len(tokens) != 1 or not tokens[0].isascii():
            raise HTTPException(403, "Invalid CSRF token")
        ctx.check_post(request, tokens[0])
        _require(not request.url.query)
        return await _body(request)

    @app.post("/pilot/api/machines")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        nonlocal state, pending
        with lock:
            pinned(request)
            session = ctx.read_session(request)
            if session is None:
                raise HTTPException(401, "Authentication required")
            if only_looks(session.device):
                raise HTTPException(403, "Full access required")
            action = body["action"]
            if action == "read":
                return state
            operation, revision = body["operation"], body["revision"]
            field, value = _CHANGES[operation]
            if revision != state["revision"] or state[field] == value:
                raise HTTPException(409, "Machine operation unavailable")

            # Renewal keeps these session fields, but rotates the cookie.
            owner = (session.generation, session.issued, session.device)
            now = clock()
            if action == "prepare":
                pending = {key: item for key, item in pending.items() if now < item.expires}
                ticket = secrets.token_hex(16)
                pending[owner] = _Pending(ticket, operation, revision, now + 60)
                return state | {"ticket": ticket}

            item = pending.get(owner)
            if (not item or now >= item.expires or item.operation != operation or item.revision != revision
                    or not re.fullmatch("[0-9a-f]{32}", body["ticket"])
                    or not secrets.compare_digest(item.ticket, body["ticket"])):
                raise HTTPException(409, "Confirmation unavailable")
            if action == "cancel":
                del pending[owner]
            else:
                state = state | {field: value, "revision": revision + 1}
                pending.clear()
            return state
