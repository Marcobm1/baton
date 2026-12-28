"""HF-17. Opt-in decisions for a disposable replay, without agents or persistent writes."""

from dataclasses import dataclass, field
from itertools import count
import json
import secrets

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from baton import chat_goal, chat_questions, chat_rules, devices, task_plan, worker_requests
from baton.agent_chat import MODES
from baton.routes.deps import AppContext
from hf16_fixture import LiveReplay


class _Guard:
    """Only the request guard of a production context, with a unique test-server token."""

    check_origin = staticmethod(AppContext.check_origin)
    check_post = AppContext.check_post
    t = {"err_token": "Invalid replay token"}

    def __init__(self):
        self.csrf_token = secrets.token_urlsafe(32)


def _require(condition, status=400):
    if not condition:
        raise HTTPException(status, "Stale decision" if status == 409 else "Invalid decision")


_COMMAND = chat_rules.Ask("command", "git status --short", program=False)
_WORKERS = [
    {"agent": "opencode", "model": "opencode-go/orbit", "effort": ""},
    {"agent": "local", "model": "ollama/local", "effort": ""},
]
_CARDS = {
    "permission": ("Run a command", _COMMAND.value),
    "question": ("Choose a preview", "Pick the first layout for the review."),
    "plan": ("Review the plan", "Check the header at both widths.\nVerify keyboard navigation."),
    "worker": ("Request a worker", "Review the layout and report any clipped controls."),
}


@dataclass
class _Session(chat_rules.Asks):
    chat: str
    generation: int
    busy: bool
    agent: str
    turn_revision: int
    revision: int
    mode: str = "confirm"
    level: str = "each"
    goal: dict | None = field(default_factory=lambda: {"state": "active", "objective": "Verify keyboard navigation"})
    cards: list[dict] = field(default_factory=list)
    plans: task_plan.Desk = field(default_factory=task_plan.Desk)

    @property
    def isolated(self):
        return self.mode != "host"

    def seed(self, kinds, ids):
        self.cards.clear()
        self.plans = task_plan.Desk()
        for kind in kinds:
            ident = f"{kind}-{next(ids)}"
            title, detail = _CARDS[kind]
            card = {"kind": kind, "id": ident, "title": title, "detail": detail}
            if kind == "permission":
                if self.mode == "full" or self.goes_on(_COMMAND):
                    continue
                offer = self.offers(_COMMAND)[0]
                card["offer"] = {"id": offer["id"], "label": "Allow this command in this chat"}
            elif kind == "question":
                card["questions"] = chat_questions.parse({"questions": [{
                    "question": "Which layout should we check?", "header": "Layout",
                    "options": [{"label": "Phone"}, {"label": "Desktop"}],
                }]})
            elif kind == "plan":
                card["round"] = 2
                self.plans.open(ident, card["round"], can_change=True)
            elif kind == "worker":
                card["choices"] = worker_requests.within(_WORKERS, worker_requests.confined(self.mode))
            self.cards.append(card)
        self.revision += 1

    def snapshot(self):
        goal = self.goal and {"text": self.goal["objective"], "paused": self.goal["state"] == "paused"}
        return {"chat": self.chat, "revision": self.revision, "busy": self.busy, "mode": self.mode,
                "modes": [m for m in ("confirm", "host", "full") if m in MODES],
                "level": self.level, "levels": list(self.levels()), "goal": goal, "cards": self.cards}

    def answer(self, kind, ident, payload):
        card = next((c for c in self.cards if c["id"] == ident and c["kind"] == kind), None)
        _require(card is not None, 409)
        note = payload.get("note", "")
        _require(isinstance(note, str))
        action = payload.get("action")
        if kind == "permission":
            allow = payload.get("allow")
            _require(isinstance(allow, bool) and len(note) <= 500)
            _require(payload.keys() <= ({"allow", "always"} if allow else {"allow", "note"}))
            if "always" in payload:
                offer = next((o for o in self.offers(_COMMAND) if o["id"] == payload["always"]), None)
                _require(offer and offer["id"] == card["offer"]["id"])
                self.rules = (*self.rules, offer)
                self.cards = [c for c in self.cards if c["kind"] != "permission"]
                return
        elif kind == "question":
            if payload.get("skip") is True:
                _require(payload.keys() <= {"skip", "note"} and len(note) <= 500)
            else:
                answers = payload.get("answers")
                _require(payload.keys() == {"answers"} and isinstance(answers, list))
                for reply in answers:
                    _require(isinstance(reply, dict) and reply.keys() <= {"choices", "other"})
                    _require(isinstance(reply.get("choices", []), list))
                    _require(isinstance(reply.get("other", ""), str) and len(reply.get("other", "")) <= chat_questions.MAX_OTHER)
                try:
                    chat_questions.build_answers(card["questions"], answers)
                except chat_questions.AnswerError as error:
                    raise HTTPException(400, "Invalid answers") from error
        elif kind == "plan":
            number = payload.get("round")
            _require(type(number) is int and action in task_plan.ACTIONS)
            _require(payload.keys() <= {"round", "action", "note"} and len(note) <= task_plan.NOTE_MAX)
            if action == task_plan.CANCEL:
                result = self.plans.cancelling(ident, number)
            else:
                result = self.plans.decide(ident, number, action, note)
            _require(result == task_plan.OK, 400 if result == task_plan.INVALID else 409)
        elif kind == "worker":
            _require(action in worker_requests.ACTIONS)
            if action == worker_requests.APPROVE:
                _require(payload.keys() <= {"action", "agent", "model", "effort", "give_result"})
                _require(isinstance(payload.get("give_result", False), bool))
                selected = {k: payload.get(k, "") for k in ("agent", "model", "effort")}
                _require(selected in card["choices"] and selected in worker_requests.within(_WORKERS, worker_requests.confined(self.mode)))
            elif action == worker_requests.CHANGE:
                _require(payload.keys() == {"action", "note"} and worker_requests.clean_note(note) and len(note) <= worker_requests.MAX_NOTE)
            else:
                _require(payload.keys() == {"action"})
        self.cards.remove(card)

    def apply(self, live, body):
        _require(body.keys() == {"chat", "revision", "kind", "id", "payload"})
        revision, kind, ident, payload = body["revision"], body["kind"], body["id"], body["payload"]
        _require(type(revision) is int and isinstance(payload, dict) and isinstance(kind, str))
        _require(body["chat"] == self.chat and self.turn_revision <= revision <= self.revision, 409)
        # Another tab may accept a card while Stop is in flight. Its authority
        # ends with the turn, including a resume on the same agent session.
        _require(kind == "cancel" or revision == self.revision, 409)
        if kind in _CARDS:
            self.answer(kind, ident, payload)
            return
        _require(ident == self.chat, 409)
        if kind == "cancel":
            _require(not payload)
            _require(self.busy, 409)
            live.finish(self.chat)
            self.busy = False
            self.cards.clear()
            self.goal = None
        elif kind == "mode":
            _require(payload.keys() == {"mode"} and payload["mode"] in MODES)
            _require(not self.busy, 409)
            self.mode, self.level, self.rules = payload["mode"], "each", ()
        elif kind == "asks":
            _require(payload.keys() == {"level"} and payload["level"] in self.levels())
            self.level = payload["level"]
        elif kind == "goal":
            _require(payload.keys() == {"action"} and payload["action"] in ("pause", "resume", "stop"))
            _require(self.goal, 409)
            if payload["action"] == "stop":
                self.goal = None
            elif payload["action"] == "pause":
                _require(self.goal["state"] == "active", 409)
                self.goal["state"] = "paused"
            else:
                _require(chat_goal.can_go_on(self.goal), 409)
                self.goal["state"] = "active"
        else:
            raise HTTPException(400, "Unknown decision")


class DecisionReplay:
    """Only Python tests seed cards and grant the synthetic device write access."""

    def __init__(self, *, write=False):
        self.write = write
        self.accepted = []
        self._states: dict[str, _Session] = {}
        self._pending = {}
        self._ids = count(1)
        self.live: LiveReplay | None = None

    def seed(self, thread, kinds):
        assert thread in ("pilot-a", "pilot-b") and all(kind in _CARDS for kind in kinds)
        if self.live is None:
            self._pending[thread] = list(kinds)
            return
        with self.live.locked_turn(thread) as turn:
            self._pending[thread] = list(kinds)
            if turn:
                # Bind to this turn immediately, even before a tab first reads it.
                self._state(thread, turn)
            self.live.invalidate("approvals")

    def _state(self, thread, turn, *, post=False):
        state = self._states.get(thread)
        if not turn or (not state and thread not in self._pending):
            raise HTTPException(409 if post else 404, "Missing decision session")
        fresh = state is None or state.chat != turn.chat
        if fresh:
            start = state.revision + 1 if state else 1
            agent = "codex" if thread == "pilot-a" else "claude-code"
            state = _Session(turn.chat, turn.generation, turn.busy, agent, start, start)
            self._states[thread] = state
        if state.generation != turn.generation or state.busy != turn.busy:
            state.generation, state.busy = turn.generation, turn.busy
            state.revision += 1
            fresh = True
            state.cards.clear()
        if thread in self._pending:
            state.seed(self._pending.pop(thread), self._ids)
        if fresh:
            state.turn_revision = state.revision
        return state

    def register(self, app, live):
        self.live = live
        ctx = _Guard()
        for thread in list(self._pending):
            with live.locked_turn(thread) as turn:
                if turn:
                    self._state(thread, turn)
        headers = {"Cache-Control": "private, no-store"}

        @app.get("/api/pilot-decisions/{thread}")
        async def decisions(thread: str):
            with live.locked_turn(thread) as turn:
                snapshot = self._state(thread, turn).snapshot()
                return JSONResponse({"thread": thread, "write": self.write, "csrf": ctx.csrf_token, **snapshot}, headers=headers)

        @app.post("/api/pilot-decisions/{thread}")
        async def decide(thread: str, request: Request):
            token = request.headers.get("x-baton-csrf", "")
            ctx.check_post(request, token if token.isascii() else "")
            origin = str(request.base_url).rstrip("/")
            if request.headers.get("origin", origin) != origin:
                raise HTTPException(403, "Invalid origin")
            if not self.write and not devices.may_look(request.method, request.url.path):
                raise HTTPException(403, "Read-only device")
            _require(not request.query_params)
            _require(request.headers.get("content-type", "").split(";")[0].strip() == "application/json")
            raw = await request.body()
            _require(len(raw) <= 32_768)
            try:
                body = json.loads(raw)
            except (ValueError, RecursionError) as error:
                raise HTTPException(400, "Invalid JSON") from error
            _require(isinstance(body, dict))
            with live.locked_turn(thread) as turn:
                if not self.write:
                    raise HTTPException(403, "Read-only device")
                state = self._state(thread, turn, post=True)
                state.apply(live, body)
                state.revision += 1
                self.accepted.append(body)
                live.invalidate("approvals")
            return JSONResponse({"ok": True}, headers=headers)
