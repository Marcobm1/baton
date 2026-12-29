"""HF-20. Rehearse chat debates in memory. Only the test can supply turns or a synthesis."""

from collections import defaultdict
from itertools import count
import json
import re

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from baton import chat_debate, secret_scrub
from baton.routes import once
from hf17_fixture import _Guard
from hf18_fixture import _UUID


_PATH = "/api/pilot-debates/{thread}"
_HEADERS = {"Cache-Control": "private, no-store"}
_ACTIVE = {"running", "synthesizing"}
_START = {"agent", "topic", "people", "moderator", "mode", "rounds", "turns", "confirm_cost"}
_FIELDS = {"start": _START, "prepare": {"words"}, "stop": {"id"}, "retry": {"id"}}
_COMMON = {"branch", "revision", "once", "action"}


def _require(condition, status=400):
    if not condition:
        raise HTTPException(status, "Debate request refused")


def _catalogue(catalogues):
    # Use the same fictional choices as the picker, including its offline-only local model.
    labels = {"codex": "Codex", "claude-code": "Claude Code", "gemini": "Gemini", "opencode": "OpenCode",
              "local": "Local"}
    local = {"labels": {"ember:7b": "Ember 7B"}, "efforts": None}
    families = []
    eligible = {}
    for provider, catalogue in {**catalogues, "local": local}.items():
        models = []
        for model, label in catalogue["labels"].items():
            if model in catalogue.get("disabled", []):
                continue
            models.append({"id": model, "label": label})
            eligible[provider, model] = (catalogue["efforts"] or {}).get(model, [])
        families.append({"id": provider, "label": labels[provider], "available": True, "quota": {}, "models": models})
    return families, eligible


def _unique(items):
    result = dict(items)
    _require(len(result) == len(items))
    return result


async def _read(request):
    _require(not request.query_params)
    _require(request.headers.get("content-type", "").split(";")[0].strip() == "application/json")
    raw = bytearray()
    async for chunk in request.stream():
        _require(len(raw) + len(chunk) <= 160_000)
        raw.extend(chunk)
    try:
        body = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error
    _require(isinstance(body, dict))
    action = body.get("action")
    _require(isinstance(action, str) and action in _FIELDS and body.keys() == _COMMON | _FIELDS[action])
    _require(isinstance(body["once"], str) and _UUID.fullmatch(body["once"]))
    _require(type(body["revision"]) is int and body["revision"] >= 0 and isinstance(body["branch"], str))
    if action in ("stop", "retry"):
        _require(isinstance(body["id"], str))
    else:
        text = body["words" if action == "prepare" else "topic"]
        _require(isinstance(text, str) and len(text) <= chat_debate.TOPIC_LIMIT)
        _require(not re.search(r"[\x00\ud800-\udfff]", text) and not secret_scrub.known(text))
    return body


class DebateReplay:
    """An opt-in companion to TurnReplay. All operations share its branch lock."""

    def __init__(self, *, write=False):
        self.write = write
        self.updating = False
        self.accepted = []
        self._receipts = {}
        self._ids = count(1)
        self._runs = defaultdict(list)
        self._changes = defaultdict(int)

    def _snapshot(self, thread, turn):
        if thread == "pilot-empty":
            branch, agent, revision = "main", self.empty_owner, 1
        else:
            # The selected version's owner remains authoritative during a local turn.
            source = self.turns._snapshot(thread, turn)
            branch, agent, revision = source["branch"], source["owner"], source["revision"]
        return {"thread": thread, "branch": branch, "agent": agent, "csrf": self.guard.csrf_token,
                "write": self.write and self.turns.write, "revision": revision + self._changes[thread],
                "runs": self._runs[thread, branch]}

    def _changed(self, thread):
        self._changes[thread] += 1
        self.live.invalidate("chats")

    def advance(self, thread, text, *, fail=False):
        with self.live.locked_turn(thread) as turn:
            run = next(r for r in self._snapshot(thread, turn)["runs"] if r["state"] in _ACTIVE)
            if run["state"] == "running":
                assert not fail and text
                size = len(run["people"])
                limit = size * (run["rounds"] + 1) if run["mode"] == "council" else run["turns"]
                entries = run["entries"]
                entries.append({"speaker": len(entries) % size, "text": text})
                if len(entries) == limit:
                    run["state"] = "synthesizing"
            else:
                assert fail or text
                run.update(state="failed" if fail else "done", summary="" if fail else text)
            self._changed(thread)

    def _start(self, view, body):
        payload = {key: body[key] for key in _START | {"once"}}
        try:
            start = chat_debate.Start.model_validate({**payload, "thread": view["thread"]}, strict=True)
        except ValueError as error:
            raise HTTPException(400, "Invalid proposal") from error
        _require(start.agent == view["agent"] and start.topic.strip() and start.moderator < len(start.people))
        pairs = [(person.provider, person.model) for person in start.people]
        _require(len(set(pairs)) == len(pairs) and set(pairs) <= self.eligible.keys(), 409)
        for person, pair in zip(start.people, pairs, strict=True):
            _require(not person.effort or person.effort in self.eligible[pair], 409)
            _require(start.confirm_cost or not chat_debate.metered(*pair), 409)
        proposal = start.model_dump(include={"once", "people", "moderator", "mode", "rounds", "turns"})
        view["runs"].insert(0, {**proposal, "topic": start.topic.strip(), "id": f"debate-{next(self._ids)}",
                                "state": "running", "entries": [], "summary": ""})

    def _perform(self, view, body):
        action = body["action"]
        runs = view["runs"]
        if action in ("start", "retry"):
            _require(not self.updating, 503)
            _require(not any(run["state"] in _ACTIVE for run in runs), 409)
        if action == "start":
            self._start(view, body)
        else:
            run = next((r for r in runs if r["id"] == body["id"]), None)
            _require(run, 409)
            if action == "stop":
                _require(run["state"] in _ACTIVE, 409)
                run["state"] = "stopped"
            else:
                _require(run["state"] == "failed", 409)
                run["state"] = "synthesizing"

    def register(self, app, live, turns, catalogues):
        self.live, self.turns = live, turns
        self.empty_owner = app.state.ctx.chat_history.who("pilot-empty")["agent"]
        self.families, self.eligible = _catalogue(catalogues)
        ctx = self.guard = _Guard()

        @app.get(_PATH)
        async def snapshot(thread: str, request: Request):
            _require(not request.query_params)
            with live.locked_turn(thread) as turn:
                return JSONResponse(self._snapshot(thread, turn), headers=_HEADERS)

        @app.post(_PATH)
        async def submit(thread: str, request: Request):
            token = request.headers.get("x-baton-csrf", "")
            ctx.check_post(request, token if token.isascii() else "")
            _require(request.headers.get("origin") == str(request.base_url).rstrip("/"), 403)
            _require(self.write and turns.write, 403)
            body = await _read(request)
            key = once.message_key("pilot-debate", body["once"])
            # Compare JSON types too. Python dictionary equality treats False as 0.
            receipt = (thread, json.dumps(body, sort_keys=True))
            async with once.alone(key):
                with live.locked_turn(thread) as turn:
                    view = self._snapshot(thread, turn)
                    _require(view["write"], 403)
                    _require(body["branch"] == view["branch"], 409)
                    if key in self._receipts:
                        _require(self._receipts[key] == receipt, 409)
                        return JSONResponse(view, headers=_HEADERS)
                    _require(body["revision"] == view["revision"], 409)
                    if body["action"] == "prepare":
                        return JSONResponse(chat_debate.unpack(body["words"], self.families), headers=_HEADERS)
                    _require(len(self._receipts) < 512, 409)
                    self._perform(view, body)
                    self._receipts[key] = receipt
                    self.accepted.append(body)
                    self._changed(thread)
                    return JSONResponse(self._snapshot(thread, turn), headers=_HEADERS)
