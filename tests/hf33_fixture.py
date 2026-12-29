"""HF-33. In-memory debate schedules for one rehearsal. A run only records a snapshot."""

import json
import re
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

_MODELS = {"Astra", "Sonnet", "Neon", "Opus", "Flash"}
_PLAN = ("name", "topic", "people", "moderator", "hours", "window")
_FIELDS = {
    "read": {"action"},
    "create": {"action", "revision", "plan"},
    "toggle": {"action", "revision", "id"},
    "delete": {"action", "revision", "id"},
    "run": {"action", "revision", "id"},
}
# Match ECMAScript trim at both ends. C0 controls are forbidden even inside the text.
_SPACE = re.compile(r"[ \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")
_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")
_TIME = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"
_WINDOW = re.compile(f"({_TIME})-({_TIME})")


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid debate schedule request")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


def _validate_plan(plan):
    _require(isinstance(plan, dict) and plan.keys() == set(_PLAN))
    for key, limit in (("name", 60), ("topic", 300)):
        text = plan[key]
        _require(isinstance(text, str) and 1 <= len(text) <= limit and not _FORBIDDEN.search(text))
        _require(not _SPACE.match(text[0]) and not _SPACE.match(text[-1]))
    people = plan["people"]
    _require(isinstance(people, list) and 2 <= len(people) <= 4)
    _require(all(isinstance(model, str) and model in _MODELS for model in people))
    _require(len(set(people)) == len(people))
    _require(type(plan["moderator"]) is int and 0 <= plan["moderator"] < len(people))
    _require(type(plan["hours"]) is int and 1 <= plan["hours"] <= 8760)
    window = plan["window"]
    _require(isinstance(window, str))
    if window:
        match = _WINDOW.fullmatch(window)
        _require(match and match[1] != match[2])


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        # Allow both text fields to be escaped entirely as JSON surrogate pairs.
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
    if action == "read":
        return body
    _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action == "create":
        _validate_plan(body["plan"])
    else:
        _require(isinstance(body["id"], str) and re.fullmatch(r"sc-[1-9][0-9]{0,15}", body["id"])
                 and int(body["id"][3:]) <= 2**53 - 1)
    return body


def _available(ok):
    if not ok:
        raise HTTPException(409, "Debate schedule action unavailable")


def _change(state, body):
    # Copy on write: earlier responses may still be encoding after the lock is released.
    _available(body["revision"] == state["revision"])
    revision = state["revision"] + 1
    schedules, runs = state["schedules"], state["runs"]
    action = body["action"]
    if action == "create":
        _available(len(schedules) < 12)
        schedule = body["plan"] | {"id": f"sc-{revision}", "enabled": True}
        schedules = [schedule, *schedules]
    else:
        schedule = next((item for item in schedules if item["id"] == body["id"]), None)
        _available(schedule is not None)
        if action == "delete":
            schedules = [item for item in schedules if item is not schedule]
        elif action == "toggle":
            updated = schedule | {"enabled": not schedule["enabled"]}
            schedules = [updated if item is schedule else item for item in schedules]
        elif action == "run":
            _available(schedule["enabled"] and len(runs) < 24)
            run = {key: schedule[key] for key in _PLAN}
            run.update(id=f"run-{revision}", schedule=schedule["id"], people=schedule["people"].copy())
            runs = [run, *runs]
    return {"revision": revision, "schedules": schedules, "runs": runs}


def add_schedules(app: FastAPI, preview):
    ctx = app.state.ctx
    lock = Lock()
    state = {"revision": 0, "schedules": [], "runs": []}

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

    @app.post("/pilot/api/debate-schedules")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        nonlocal state
        with lock:
            pinned(request)
            if ctx.read_session(request) is None:
                raise HTTPException(401, "Authentication required")
            if body["action"] != "read":
                state = _change(state, body)
            return state
