"""HF-34. An opt-in clock and run history shared by tabs in one disposable rehearsal."""

from datetime import UTC, datetime, timedelta
import json
import re
from threading import Lock
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Request

_FIELDS = {
    "read": {"action"},
    "create": {"action", "revision", "plan"},
    "run": {"action", "revision", "id"},
    "cancel": {"action", "revision", "id"},
    "retry": {"action", "revision", "id"},
    "advance": {"action", "revision", "hours"},
}
_PLAN = {"kind", "title", "detail", "zone", "local", "cadence", "target"}
# Match ECMAScript trim at both ends, including U+FEFF but not U+0085.
_SPACE = re.compile(r"[ \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]")
_FORBIDDEN = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff]")
_LOCAL = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")


def _initial():
    daily = {"zone": "Europe/Madrid", "local": "2026-03-28T10:00", "cadence": "daily",
             "state": "active", "next": "2026-03-28T09:00Z"}
    return {
        "revision": 0, "now": "2026-03-28T08:00Z",
        "schedules": [
            daily | {"id": "s1", "kind": "task", "title": "Atlas", "detail": "Check dependencies", "target": "Astra"},
            daily | {"id": "s2", "kind": "reminder", "title": "Demo", "detail": "Review changes", "target": "chat"},
            daily | {"id": "s3", "kind": "workflow", "title": "Release", "detail": "Review checks", "target": "review"},
        ],
        "runs": [{"id": "r1", "schedule": "s3", "at": "2026-03-28T07:45Z",
                  "status": "failed", "source": "webhook", "retryOf": None}],
    }


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid automation request")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


def _instant(local, zone):
    # The two folds give different offsets both for missing and for repeated wall times.
    here = local.replace(tzinfo=zone, fold=0)
    if here.utcoffset() != here.replace(fold=1).utcoffset():
        return None
    return here.astimezone(UTC)


def _stamp(instant):
    return instant.isoformat(timespec="minutes").replace("+00:00", "Z")


def _first(plan):
    _require(isinstance(plan, dict) and plan.keys() == _PLAN)
    _require(all(isinstance(value, str) for value in plan.values()))
    for key, limit in (("title", 60), ("detail", 240)):
        text = plan[key]
        _require(1 <= len(text) <= limit and not _FORBIDDEN.search(text))
        _require(not _SPACE.match(text[0]) and not _SPACE.match(text[-1]))
    kind, target = plan["kind"], plan["target"]
    _require((kind == "task" and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}", target)
              and all(part not in ("", ".", "..") for part in target.split("/")))
             or (kind == "reminder" and target == "chat")
             or (kind == "workflow" and target in ("review", "checks")))
    _require(plan["zone"] in ("Europe/Madrid", "UTC", "America/New_York"))
    _require(plan["cadence"] in ("once", "daily", "weekly"))
    _require(_LOCAL.fullmatch(plan["local"]))
    try:
        first = _instant(datetime.fromisoformat(plan["local"]), ZoneInfo(plan["zone"]))
    except (ValueError, OverflowError) as error:
        raise HTTPException(400, "Invalid local date") from error
    _require(first is not None)
    return first


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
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
    if action != "read":
        _require(type(body["revision"]) is int and 0 <= body["revision"] <= 2**53 - 1)
    if action == "advance":
        _require(type(body["hours"]) is int and body["hours"] in (1, 24))
    elif action in ("run", "cancel", "retry"):
        key = body["id"]
        prefix = "r" if action == "retry" else "s"
        _require(isinstance(key, str) and re.fullmatch(prefix + r"[1-9][0-9]{0,15}", key)
                 and int(key[1:]) <= 2**53 - 1)
    return body


def _record(runs, schedule, at, status, source, retry_of=None):
    if len(runs) >= 128:
        raise HTTPException(422, "Run history full")
    runs.append({"id": f"r{len(runs) + 1}", "schedule": schedule["id"], "at": at,
                 "status": status, "source": source, "retryOf": retry_of})


def _advance(schedules, runs, now):
    for schedule in schedules:
        if schedule["state"] != "active":
            continue
        slot = datetime.fromisoformat(schedule["next"])
        if slot > now:
            continue
        once = schedule["cadence"] == "once"
        if once:
            schedule.update(state="done", next=None)
        else:
            zone = ZoneInfo(schedule["zone"])
            step = timedelta(days=1 if schedule["cadence"] == "daily" else 7)
            local = slot.astimezone(zone).replace(tzinfo=None)
            # A 24-hour advance can cross two daily slots on a short day. Keep only the latest.
            while True:
                local += step
                following = _instant(local, zone)
                if following is None:
                    continue
                if following > now:
                    schedule["next"] = _stamp(following)
                    break
                slot = following
        reminder = once and schedule["kind"] == "reminder"
        grace = timedelta(hours=24) if reminder else timedelta(minutes=10)
        _record(runs, schedule, _stamp(slot), "missed" if now - slot > grace else "done", "timer")


def _find(items, key):
    for item in items:
        if item["id"] == key:
            return item
    raise HTTPException(404, "Unknown automation ID")


def _available(ok):
    if not ok:
        raise HTTPException(409, "Automation action unavailable")


def _change(state, body):
    _available(body["revision"] == state["revision"])
    # Discard the whole candidate on overflow, including the clock and any earlier due slots.
    schedules = [item.copy() for item in state["schedules"]]
    runs = state["runs"].copy()
    now = datetime.fromisoformat(state["now"])
    action = body["action"]
    if action == "create":
        first = _first(body["plan"])
        _require(now < first <= now + timedelta(days=365))
        if len(schedules) >= 16:
            raise HTTPException(422, "Schedule list full")
        schedules.append(body["plan"] | {"id": f"s{len(schedules) + 1}", "state": "active", "next": _stamp(first)})
    elif action == "advance":
        now += timedelta(hours=body["hours"])
        _advance(schedules, runs, now)
    else:
        retry = action == "retry"
        key = body["id"]
        if retry:
            run = _find(runs, key)
            _available(run["status"] == "failed" and not any(item["retryOf"] == key for item in runs))
            key = run["schedule"]
        schedule = _find(schedules, key)
        _available(schedule["state"] == "active")
        if action == "cancel":
            schedule.update(state="cancelled", next=None)
            _record(runs, schedule, state["now"], "cancelled", "manual")
        elif retry:
            _record(runs, schedule, state["now"], "done", "retry", body["id"])
        else:
            _record(runs, schedule, state["now"], "done", "manual")
    return {"revision": state["revision"] + 1, "now": _stamp(now), "schedules": schedules, "runs": runs}


def add_automations(app: FastAPI, preview):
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

    @app.post("/pilot/api/automations")
    def act(request: Request, body: Annotated[dict, Depends(check)]):
        nonlocal state
        with lock:
            pinned(request)
            if ctx.read_session(request) is None:
                raise HTTPException(401, "Authentication required")
            if body["action"] != "read":
                state = _change(state, body)
            return state
