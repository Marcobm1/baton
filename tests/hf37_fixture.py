"""HF-37. Only simulated model prices and human ratings live in this rehearsal."""

from decimal import Decimal, InvalidOperation
import json
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

from baton.devices import only_looks

_SCORES = ("fulfillment", "correctness", "rework")
_FIELDS = {
    "read": {"action"},
    "price": {"action", "revision", "model", "input", "output"},
    "reset": {"action", "revision", "model"},
    "rate": {"action", "revision", "job", *_SCORES, "comment"},
}


def _initial():
    return {
        "revision": 0,
        "prices": {},
        "ratings": {
            "j1": {"fulfillment": 9, "correctness": 8, "rework": 10, "comment": ""},
            "j4": {"fulfillment": 7, "correctness": 8, "rework": 9, "comment": ""},
        },
    }


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid usage request")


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
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_float=Decimal)
    except (ValueError, RecursionError, InvalidOperation) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict) and isinstance(body.get("action"), str))
    action = body["action"]
    _require(body.keys() == _FIELDS.get(action))
    if action == "read":
        return body
    _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action == "rate":
        _require(body["job"] in ("j1", "j2", "j3", "j4", "j5", "j6"))
        for key in _SCORES:
            _require(type(body[key]) is int and 1 <= body[key] <= 10)
        comment = body["comment"]
        _require(isinstance(comment, str) and "\0" not in comment)
        try:
            _require(len(comment.encode("utf-16-le")) <= 500 * 2)
        except UnicodeEncodeError as error:
            raise HTTPException(400, "Invalid comment") from error
    else:
        _require(body["model"] in ("Astra", "Opus", "Neon", "Orbit"))
        if action == "price":
            for key in ("input", "output"):
                value = body[key]
                _require(type(value) in (int, Decimal) and 0 <= value <= 10_000)
                # Check the original decimal before a float can round away extra digits.
                _require(value == Decimal(value).quantize(Decimal("0.0001")))
                body[key] = float(value)
    return body


def _change(state, body):
    if body["revision"] != state["revision"]:
        raise HTTPException(409, "Stale usage revision")
    # Earlier responses may still be encoding their snapshots.
    prices, ratings = state["prices"], state["ratings"]
    if body["action"] == "rate":
        ratings = ratings | {body["job"]: {key: body[key] for key in (*_SCORES, "comment")}}
    elif body["action"] == "price":
        prices = prices | {body["model"]: {"input": body["input"], "output": body["output"]}}
    else:
        if body["model"] not in prices:
            raise HTTPException(409, "No override")
        prices = prices.copy()
        del prices[body["model"]]
    return {"revision": state["revision"] + 1, "prices": prices, "ratings": ratings}


def add_usage(app: FastAPI, preview):
    ctx = app.state.ctx
    lock = Lock()
    state = _initial()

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

    @app.post("/pilot/api/usage")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        nonlocal state
        with lock:
            pinned(request)
            session = ctx.read_session(request)
            if session is None:
                raise HTTPException(401, "Authentication required")
            if only_looks(session.device):
                raise HTTPException(403, "Full access required")
            if body["action"] != "read":
                state = _change(state, body)
            return state
