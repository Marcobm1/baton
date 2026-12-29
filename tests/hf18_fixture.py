"""HF-18. Opt-in, in-memory chat actions against synthetic history and SSE streams.

Only the test may advance an answer. No route accepts a command, folder, model
configuration or permission override. No CLI, agent thread or provider runs.
"""

import base64
import binascii
from hashlib import sha256
from itertools import count
import json
import re
from threading import Condition

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from baton import chat_continue, chat_fork, chat_reviewed, db, devices
from baton.agent_chat import CHAT_AGENTS
from baton.chat_helpers import Helpers
from baton.chat_queue import PromptQueue, QueueError
from baton.routes import once
from hf17_fixture import _Guard
from hf21_fixture import relations


_HEADERS = {"Cache-Control": "private, no-store"}
_AGENTS = {"pilot-a": "codex", "pilot-b": "claude-code"}
_MODELS = {"codex": "Astra", "claude-code": "Opus", "local": "ollama/local"}
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_TEXT = {"send", "queue", "steer", "helper", "handoff"}
_TARGET = {"handoff", "remove", "now", "stopHelper", "switch"}
_ACTIONS = _TEXT | _TARGET | {"stop", "resume", "fork", "rewind"}
_END = (1 << 53) - 1


def _check(condition, status=400):
    if not condition:
        raise HTTPException(status, "Turn request refused")


def _validate(body, local):
    _check(isinstance(body, dict))
    if "files" in body:
        _check(body.get("action") in ("send", "queue"))
        _check(isinstance(body["files"], list) and 1 <= len(body["files"]) <= 10)
        total = 0
        for item in body["files"]:
            _check(isinstance(item, dict) and item.keys() == {"name", "data"})
            name = item["name"]
            _check(isinstance(name, str) and 0 < len(name) <= 255 and name not in (".", ".."))
            _check(not re.search(r"[\\/\x00-\x1f\ud800-\udfff]", name))
            _check(isinstance(item["data"], str))
            try:
                payload = base64.b64decode(item.pop("data"), validate=True)
            except (ValueError, binascii.Error) as exc:
                raise HTTPException(400, "Invalid file") from exc
            total += len(payload)
            _check(total <= 4 * 1024 * 1024)
            # A disposable sink. Keep only the name and digest for exact retries.
            item["digest"] = sha256(payload).hexdigest()
    _check(body.keys() - {"files"} == {"revision", "once", "action", "text", "target"})
    _check(type(body["revision"]) is int and body["revision"] >= 0)
    _check(all(isinstance(body[key], str) for key in ("once", "action", "text", "target")))
    action, text, target = body["action"], body["text"], body["target"]
    _check(_UUID.fullmatch(body["once"]) and action in _ACTIONS)
    _check(len(text) <= (2000 if action == "handoff" else 8000))
    _check(not re.search(r"[\x00\ud800-\udfff]", text))
    _check(text.strip() if action in _TEXT else not text)
    if local:
        _check(action == "send" and target == "local")
    elif action in _TARGET:
        _check(re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", target))
    else:
        _check(not target)


class _Branch(PromptQueue, Helpers):
    """Use Huo's queue and helper lifecycle. Substitute only delivery and the process."""

    alive = True

    def __init__(self, replay, thread, agent, action="", before=_END, added=()):
        self.live, self.thread = replay.live, thread
        self.agent = self.owner = agent
        self.action, self.before, self.added = action, before, list(added)
        self.cond = Condition()
        self.busy = self.stopped = False
        self.events = []
        self._queue_init()
        self._helpers_init()
        # A branch retains a prefix of immutable seeded history and a private
        # tail. Even an old branch loads at most one page from the seed.
        with db.connect(replay.directory) as conn:
            self.count = conn.execute("SELECT COUNT(*) FROM chat_messages WHERE thread_id=? AND id<?",
                                      (thread, before)).fetchone()[0]
            self.seed = replay.page(conn, thread, before=before, limit=48)
        if self.seed and before == _END:
            self.seed[-1]["tools"] = replay.tools[thread]

    def recent(self):
        return (self.seed + self.added)[-48:]

    def source(self):
        return {"agent": self.owner, "folder_key": "sample/atlas@ab12cd34",
                "messages": [{**m, "meta": m.get("meta", "")} for m in self.seed + self.added]}

    def can_steer(self):
        return self.busy and self.agent == "codex"

    def emit(self, event, **fields):
        # The workspace invalidation publishes helper and queue changes. A
        # steering event, unlike a pending queue item, also joins history.
        if event == "user":
            self._user(fields["note"], fields.get("attachment_id"))

    def steer(self, text):
        return self.can_steer()

    def _user(self, note, attachment_id):
        self.live.append_user(self.thread, note)
        if attachment_id:
            self.added[-1]["attachment_id"] = attachment_id

    def prompt(self, text, *, note, attachment_id=None):
        self._user(note, attachment_id)
        self.live.start(self.thread)
        self.busy, self.stopped = True, False

    def _deliver(self, item):
        # PromptQueue's default implementation would start a real worker thread.
        self.prompt(item["text"], note=item["note"], **item.get("flags", {}))

    def cancel(self):
        self.complete(cancelled=True)

    def complete(self, *, cancelled=False):
        with self.live.locked_turn(self.thread) as turn:
            self.live.finish(turn.chat)
            self.stopped = cancelled
            self.events = [{"type": "done", "reason": "cancelled" if cancelled else "completed"}]
            self._finish_turn()

    def resume(self):
        with self.live.locked_turn(self.thread) as turn:
            if turn:
                self.live.resume(turn.chat)
            else:
                self.live.start(self.thread)
            self.busy, self.stopped = True, False


class TurnReplay:
    """One bounded rehearsal per loopback profile. Only Python tests configure policy."""

    def __init__(self, *, write=False, host=False, worktree=True):
        self.write, self.host, self.worktree = write, host, worktree
        self.fail_next = False
        self.accepted = []
        self._receipts = {}
        self._ids = count(1)
        self._branches = {}
        self._selected = {}
        self._revisions = {}

    def supports(self, thread):
        return thread in _AGENTS

    def _current(self, thread):
        _check(self.supports(thread), 404)
        return self._branches[thread][self._selected[thread]]

    def project(self, row, *, history=False):
        # LiveReplay calls this under the lock shared with every mutation.
        thread = row["id"]
        branch = self._current(thread)
        row.update(pilot_branch=self._selected[thread], agent=branch.agent, model=_MODELS[branch.agent],
                   msg_count=branch.count + len(branch.added))
        if history:
            row["messages"] = branch.recent()

    def older(self, thread, before):
        with self.live.locked_turn(thread), db.connect(self.directory) as conn:
            branch = self._current(thread)
            _check(any(m["id"] == before for m in branch.added) or (before < branch.before and conn.execute(
                "SELECT 1 FROM chat_messages WHERE id=? AND thread_id=?", (before, thread)
            ).fetchone()), 404)
            seed = self.page(conn, thread, before=min(before, branch.before), limit=100)
            return (seed + [m for m in branch.added if m["id"] < before])[-100:]

    def _changed(self, thread):
        self._revisions[thread] += 1
        self.live.invalidate("chats")

    def finish(self, thread, text):
        """End this reply and deliver at most one queued prompt, oldest first."""
        with self.live.locked_turn(thread) as turn:
            branch = self._current(thread)
            assert turn and branch.busy
            if text:
                self.live.emit(turn.chat, "text", text=text)
            # If authority vanished while the agent worked, hold its queue.
            if branch.queue and not self._permitted():
                branch.queue_held = True
            branch.complete()
            self._changed(thread)

    def finish_helper(self, thread, ident, status, result=""):
        """Only the test can simulate a helper returning a report or failing."""
        with self.live.locked_turn(thread):
            branch = self._current(thread)
            assert branch.helpers[ident]["status"] == "running"
            assert status in ("completed", "failed", "stopped")
            branch.helper_end(ident, status, result)
            self._changed(thread)

    def _permitted(self):
        return self.write and not self.host and self.worktree

    def _snapshot(self, thread, turn):
        branch = self._current(thread)
        messages = branch.seed + branch.added
        idle = not branch.busy and not branch.queue
        return {
            "thread": thread, "revision": self._revisions[thread], "write": self.write,
            "chat": turn.chat if turn else "", "busy": branch.busy, "agent": branch.agent, "owner": branch.owner,
            "branch": self._selected[thread], "canResume": branch.stopped, "canSteer": branch.can_steer(),
            "canFork": idle and any(m["role"] == "assistant" for m in messages),
            "canRewind": idle and any(m["role"] == "user" for m in messages),
            "queue": [{"id": q["id"], "text": q["note"], **q.get("flags", {})} for q in branch.queue],
            "helpers": [{"id": ident, "text": h["prompt"]} for ident, h in branch.helpers.items()
                        if h["status"] == "running"],
            "relations": relations(self._branches[thread], self._selected[thread], _MODELS),
            "branches": [{"id": ident, "agent": b.owner, "action": b.action}
                         for ident, b in self._branches[thread].items() if ident != "main"],
        }

    def _select(self, thread, action, text, target):
        current = self._current(thread)
        _check(not current.busy and not current.queue, 409)
        branches = self._branches[thread]
        note = ""
        if action == "switch":
            _check(target in branches and target != self._selected[thread], 409)
            ident = target
        else:
            _check(len(branches) < 17, 409)
            source = current.source()
            rows = source["messages"]
            if action == "handoff":
                _check(target in _AGENTS.values())
                chat_continue.check(source, target, CHAT_AGENTS)
                note = chat_reviewed.check_note(text)
                branch = _Branch(self, thread, target, action, before=0)
            else:
                if action == "fork":
                    end = chat_fork.point(source, None, CHAT_AGENTS) + 1
                else:
                    message = next((m["id"] for m in reversed(rows) if m["role"] == "user"), None)
                    end = chat_fork.before_message(source, message, CHAT_AGENTS)
                before = rows[end]["id"] if end < len(current.seed) else current.before
                added = current.added[:max(0, end - len(current.seed))]
                branch = _Branch(self, thread, current.owner, action, before=before, added=added)
            branch.source_owner = current.owner
            ident = f"branch-{next(self._ids)}"
            branches[ident] = branch
        self._selected[thread] = ident
        self.live.select(thread, branches[ident].added)
        if note:
            # The pilot transcript supports just the two visible author roles.
            # Display the reviewed note without launching or copying other text.
            self.live.append_user(thread, note)

    def _launch(self):
        _check(self._permitted(), 403)
        if self.fail_next:
            self.fail_next = False
            raise HTTPException(503, "Launch failed")

    def _perform(self, thread, body):
        branch = self._current(thread)
        action, text, target = body["action"], body["text"].strip(), body["target"]
        if action in ("send", "queue"):
            _check(branch.busy == (action == "queue"), 409)
            if action == "send":
                _check(not branch.queue, 409)
                self._launch()
                branch.agent = "local" if target else branch.owner
            else:
                _check(self._permitted(), 403)
            files = body.get("files", [])
            flags = {"attachment_id": body["once"]} if files else None
            branch.submit(text, attachments=len(files), flags=flags, item_id=f"queued-{next(self._ids)}")
        elif action == "steer":
            _check(self._permitted(), 403)
            _check(branch.steer(text), 409)
            branch.emit("user", note=text)
        elif action == "stop":
            _check(branch.busy, 409)
            branch.user_stop()
        elif action == "resume":
            _check(branch.stopped and not branch.busy, 409)
            self._launch()
            branch.resume()
        elif action == "now":
            _check(any(q["id"] == target for q in branch.queue), 409)
            self._launch()
            branch.queue_send_now(target)
        elif action == "remove":
            branch.queue_remove(target)
        elif action == "helper":
            _check(branch.helpers_running() < 2, 409)
            self._launch()
            _check(branch.helper_start(f"helper-{next(self._ids)}", prompt=text, background=True), 409)
        elif action == "stopHelper":
            _check(branch.helpers.get(target, {}).get("status") == "running", 409)
            branch.helper_end(target, "stopped")
        else:
            _check(self._permitted(), 403)
            self._select(thread, action, text, target)

    def register(self, app, live, page):
        self.live, self.directory, self.page = live, app.state.ctx.store.dir, page
        self.tools = {}
        for thread, agent in _AGENTS.items():
            self.tools[thread] = app.state.ctx.chat_history.get_thread(thread)["messages"][-1]["tools"]
            initial = _Branch(self, thread, agent)
            self._branches[thread] = {"main": initial}
            self._selected[thread] = "main"
            self._revisions[thread] = 1
            live.select(thread, initial.added)
        ctx = _Guard()

        @app.get("/api/pilot-turns/{thread}")
        async def snapshot(thread: str, request: Request):
            with live.locked_turn(thread) as turn:
                data = self._snapshot(thread, turn)
                marker = request.headers.get("x-huo-pilot-receipt")
                if marker is not None:
                    _check(_UUID.fullmatch(marker))
                    data["receipt"] = self._receipts.get(once.message_key(thread, marker))
                return JSONResponse({**data, "csrf": ctx.csrf_token}, headers=_HEADERS)

        async def submit(request, thread, *, local):
            token = request.headers.get("x-baton-csrf", "")
            ctx.check_post(request, token if token.isascii() else "")
            _check(request.headers.get("origin") == str(request.base_url).rstrip("/"), 403)
            _check(self.write or devices.may_look(request.method, request.url.path), 403)
            _check(self.supports(thread), 404)
            _check(not request.query_params)
            _check(request.headers.get("content-type", "").split(";")[0].strip() == "application/json")
            raw = bytearray()
            async for chunk in request.stream():
                _check(len(raw) + len(chunk) <= 6_000_000)
                raw.extend(chunk)
            try:
                body = json.loads(raw)
            except (ValueError, RecursionError) as error:
                raise HTTPException(400, "Invalid JSON") from error
            _check(len(raw) <= 100_000 or isinstance(body, dict) and "files" in body)
            _validate(body, local)
            key = once.message_key(thread, body["once"])
            _check(key)
            # Same ordering and message key as /api/agents/{chat_id}/prompt.
            # Receipts last for the lifetime of this server, never in SQLite.
            async with once.alone(key):
                with live.locked_turn(thread):
                    _check(self.write, 403)
                    if key in self._receipts:
                        _check(self._receipts[key] == body, 409)
                    else:
                        _check(body["revision"] == self._revisions[thread], 409)
                        _check(len(self._receipts) < 512, 409)
                        try:
                            self._perform(thread, body)
                        except (chat_fork.ForkError, chat_continue.ContinueError) as error:
                            raise HTTPException(400, "Invalid branch") from error
                        except QueueError as error:
                            raise HTTPException(409, "Queue changed") from error
                        self._receipts[key] = body
                        self.accepted.append(body)
                        self._changed(thread)
            return JSONResponse({"ok": True, "once": body["once"]}, headers=_HEADERS)

        @app.post("/api/pilot-turns/{thread}")
        async def command(thread: str, request: Request):
            return await submit(request, thread, local=False)

        @app.post("/api/pilot-turns/{thread}/local")
        async def local_command(thread: str, request: Request):
            return await submit(request, thread, local=True)
