"""HF-36. One in-memory access rehearsal, independent of signed-in devices."""

import json
import re
from threading import Lock
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request

from baton.devices import only_looks

_FIELDS = {
    "read": {"action"},
    "pair": {"action", "revision", "mode"},
    "accept": {"action", "revision", "id"},
    "cancel": {"action", "revision", "id"},
    "expire": {"action", "revision", "id"},
    "revoke": {"action", "revision", "id"},
}


def _initial():
    return {
        "revision": 0,
        "serial": 3,
        "devices": [
            {"id": "d1", "mode": "full"},
            {"id": "d2", "mode": "read"},
            {"id": "d3", "mode": "full"},
        ],
        "pending": None,
    }


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid access request")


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
    action = body["action"]
    _require(body.keys() == _FIELDS.get(action))
    if action == "read":
        return body
    _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action == "pair":
        _require(body["mode"] in ("full", "read"))
    else:
        _require(isinstance(body["id"], str) and re.fullmatch(r"d[1-9][0-9]{0,2}", body["id"]))
    return body


def _change(state, body):
    if body["revision"] != state["revision"]:
        raise HTTPException(409, "Stale access revision")
    # Never mutate a list or device that another response may still be encoding.
    action = body["action"]
    devices, pending, serial = state["devices"], state["pending"], state["serial"]
    if action == "pair":
        if pending is not None:
            raise HTTPException(409, "Pairing already pending")
        if len(devices) >= 8 or serial >= 999:
            raise HTTPException(422, "Device limit reached")
        serial += 1
        pending = {"id": f"d{serial}", "mode": body["mode"]}
    elif action == "revoke":
        if body["id"] == "d1":
            raise HTTPException(403, "Cannot revoke this device")
        devices = [item for item in devices if item["id"] != body["id"]]
        if len(devices) == len(state["devices"]):
            raise HTTPException(409, "Device unavailable")
    else:
        if pending is None or pending["id"] != body["id"]:
            raise HTTPException(409, "Pairing unavailable")
        if action == "accept":
            devices = [*devices, pending]
        # Cancel and simulated five-minute expiry both consume the pending id.
        pending = None
    return {"revision": state["revision"] + 1, "serial": serial, "devices": devices, "pending": pending}


def add_access(app: FastAPI, preview):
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
        if request.url.query:
            raise HTTPException(422, "Unexpected parameters")
        return await _body(request)

    @app.post("/pilot/api/access")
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
