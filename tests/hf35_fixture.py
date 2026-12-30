"""HF-35. Synthetic lessons and readings shared only within one signed-in rehearsal."""

from copy import deepcopy
import json
import re
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

_ANSWERS = {"lists": 1, "copies": 2, "mean": 0, "median": 1}
_FIELDS = {
    "read": {"action"},
    "mark": {"action", "revision", "lesson"},
    "answer": {"action", "revision", "lesson", "choice"},
    "note": {"action", "revision", "lesson", "note"},
    "check": {"action", "revision", "code"},
    "add": {"action", "revision", "title", "text"},
    "reading": {"action", "revision", "id", "done", "note"},
}
# ECMAScript trim includes U+FEFF and excludes U+0085.
_SPACE = re.compile(r"[\t-\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")
_FORBIDDEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


def _initial():
    return {
        "revision": 0, "current": "lists", "seen": [], "passed": [], "review": ["mean"],
        "notes": dict.fromkeys(_ANSWERS, ""), "python": "new",
        "readings": [
            {"id": "p1", "title": "Python", "text": "Lists", "done": False, "note": ""},
            {"id": "p2", "title": "Data", "text": "Median", "done": True, "note": ""},
        ],
    }


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid learning request")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


def _text(value, minimum, limit, *, trimmed=False):
    _require(isinstance(value, str) and minimum <= len(value) <= limit and not _FORBIDDEN.search(value))
    if trimmed:
        _require(not _SPACE.match(value[0]) and not _SPACE.match(value[-1]))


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
    action = body["action"]
    _require(body.keys() == _FIELDS.get(action))
    if action == "read":
        return body
    _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
    if "lesson" in body:
        _require(isinstance(body["lesson"], str) and body["lesson"] in _ANSWERS)
    if "note" in body:
        _text(body["note"], 0, 800)
    if action == "answer":
        _require(type(body["choice"]) is int and body["choice"] in (0, 1, 2))
    elif action == "check":
        _text(body["code"], 1, 600)
    elif action == "add":
        _text(body["title"], 1, 100, trimmed=True)
        _require(not re.search(r"[\t\r\n]", body["title"]))
        _text(body["text"], 1, 2000, trimmed=True)
    elif action == "reading":
        _require(isinstance(body["id"], str) and re.fullmatch(r"p[1-9][0-9]{0,2}", body["id"]))
        _require(type(body["done"]) is bool)
    return body


def _append_once(items, lesson):
    if lesson not in items:
        items.append(lesson)


def _change(state, body):
    if body["revision"] != state["revision"]:
        raise HTTPException(409, "Stale learning revision")
    # Earlier responses may still be encoding their nested notes and readings.
    data = deepcopy(state)
    action = body["action"]
    if action == "mark":
        data["current"] = body["lesson"]
        _append_once(data["seen"], body["lesson"])
    elif action == "answer":
        lesson = body["lesson"]
        if body["choice"] == _ANSWERS[lesson]:
            _append_once(data["passed"], lesson)
            if lesson in data["review"]:
                data["review"].remove(lesson)
        else:
            _append_once(data["review"], lesson)
    elif action == "note":
        data["notes"][body["lesson"]] = body["note"]
    elif action == "check":
        # Compare text only. Never run or keep an exercise submission.
        attempt = body["code"].strip("\r\n")
        match = re.fullmatch(r"[ \t]*return[ \t]+items[ \t]*\+[ \t]*\[[ \t]*item[ \t]*\][ \t]*", attempt)
        if data["python"] != "passed":
            data["python"] = "passed" if match else "retry"
    elif action == "add":
        readings = data["readings"]
        if len(readings) >= 20:
            raise HTTPException(422, "Reading list full")
        readings.append({"id": f"p{len(readings) + 1}", "title": body["title"], "text": body["text"],
                         "done": False, "note": ""})
    elif action == "reading":
        reading = next((item for item in data["readings"] if item["id"] == body["id"]), None)
        if reading is None:
            raise HTTPException(404, "Unknown reading")
        reading.update(done=body["done"], note=body["note"])
    data["revision"] += 1
    return data


def add_learning(app: FastAPI, preview):
    ctx = app.state.ctx
    lock = Lock()
    state = _initial()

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

    @app.post("/pilot/api/learning")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        nonlocal state
        with lock:
            pinned(request)
            if ctx.read_session(request) is None:
                raise HTTPException(401, "Authentication required")
            if body["action"] != "read":
                state = _change(state, body)
            return state
