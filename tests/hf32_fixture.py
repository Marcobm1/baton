"""HF-32. Two synthetic helpers shared only by tabs of one signed-in rehearsal."""

import json
import re
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

_SKILLS = {"reviewer": ("focus", "contrast"), "writer": ("links", "headings")}
_LIMIT = 20
_NOTE_IDS = {helper: tuple(f"{helper}-{n}" for n in range(1, _LIMIT + 1)) for helper in _SKILLS}
_WRITE = {"action", "helper", "revision"}
_FIELDS = {
    "read": {"action", "helper"},
    "alerts": _WRITE | {"enabled"},
    "skill": _WRITE | {"id", "enabled"},
    "note": _WRITE | {"text"},
    "remove": _WRITE | {"id"},
    "restore": _WRITE | {"id"},
    "decide": _WRITE | {"kind", "value"},
}
# ECMAScript trim includes the byte order mark but excludes U+0085. C0 is forbidden everywhere.
_SPACE = re.compile(r"[ \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")
_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid helper request")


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
        # A note may contain 400 code points escaped as JSON surrogate pairs.
        if len(raw) + len(chunk) > 8192:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict) and isinstance(body.get("action"), str))
    action = body["action"]
    _require(body.keys() == _FIELDS.get(action))
    helper = body["helper"]
    _require(isinstance(helper, str) and helper in _SKILLS)
    if action == "read":
        return body
    _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action in ("alerts", "skill"):
        _require(type(body["enabled"]) is bool)
        if action == "skill":
            _require(body["id"] in _SKILLS[helper])
    elif action == "note":
        text = body["text"]
        _require(isinstance(text, str) and 1 <= len(text) <= 400 and not _FORBIDDEN.search(text))
        _require(not _SPACE.match(text[0]) and not _SPACE.match(text[-1]))
    elif action in ("remove", "restore"):
        _require(body["id"] in _NOTE_IDS[helper])
    elif action == "decide":
        _require(body["kind"] in ("suggestion", "shift") and body["value"] in ("kept", "dismissed", "pending"))
    return body


def _available(ok):
    if not ok:
        raise HTTPException(409, "Helper action unavailable")


def _change(state, body):
    # Never mutate a snapshot that another request may still be encoding.
    _available(body["revision"] == state["revision"])
    result = state | {"revision": state["revision"] + 1}
    action = body["action"]
    notes = state["notes"]
    if action == "alerts":
        _available(body["enabled"] != state["alerts"])
        result["alerts"] = body["enabled"]
    elif action == "skill":
        key, enabled = body["id"], body["enabled"]
        skills = state["skills"]
        _available(enabled != (key in skills))
        result["skills"] = [*skills, key] if enabled else [skill for skill in skills if skill != key]
    elif action == "note":
        _available(len(notes) < _LIMIT and all(note["text"] != body["text"] for note in notes))
        key = _NOTE_IDS[state["helper"]][len(notes)]
        result["notes"] = [*notes, {"id": key, "text": body["text"], "removed": False}]
    elif action in ("remove", "restore"):
        index = _NOTE_IDS[state["helper"]].index(body["id"])
        removed = action == "remove"
        _available(index < len(notes) and notes[index]["removed"] != removed)
        result["notes"] = notes.copy()
        result["notes"][index] = notes[index] | {"removed": removed}
    elif action == "decide":
        kind, value = body["kind"], body["value"]
        _available((state[kind] == "pending") != (value == "pending"))
        result[kind] = value
    return result


def add_helpers(app: FastAPI, preview):
    ctx = app.state.ctx
    lock = Lock()
    states = {
        helper: {"helper": helper, "revision": 0, "alerts": False, "skills": [],
                 "notes": [], "suggestion": "pending", "shift": "pending"}
        for helper in _SKILLS
    }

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

    @app.post("/pilot/api/helpers")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        with lock:
            pinned(request)
            if ctx.read_session(request) is None:
                raise HTTPException(401, "Authentication required")
            helper = body["helper"]
            if body["action"] != "read":
                states[helper] = _change(states[helper], body)
            return states[helper]
