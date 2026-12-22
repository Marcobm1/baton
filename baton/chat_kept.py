"""HX-76: a conversation goes on after Huo stops in the middle of it.

An update restarts Huo, the PC goes off, or Huo fails. Until now the turn under way ended there, what
the agent had said in it was not saved, the messages waiting behind it were gone and so was a goal; and
an answer that ended with no page open was only saved when a page asked for it.

One thread (`Keeper`) looks at the open conversations while they work and

- saves each answer when its turn ends, whether a page looks or not;
- keeps what each one is in the middle of (`chat_midway`, one row): the turn, what it has said so far,
  the messages waiting and the goal. The row goes when there is nothing left of it.

When Huo starts, each row with a turn is a turn that was cut. With the switch of the interrupted tasks on
(`restart_continue`, on by default) the conversation opens again with its own session, folder, permissions
and queue, and its agent is told to go on, after checking whether the step it was on already happened.
Otherwise a line says it was cut, with a button to go on. It stays for him when

- its agent keeps no session (OpenCode, Gemini), or its session or its folder is gone;
- the switch is off;
- it was already taken up `AGAIN` times in `WITHIN`: a turn that brings Huo down must not do it forever.

A container that is not ready (Docker takes a while after the PC starts) is waited for, `READY_IN` at most.

It also does what he may turn on in Machines: going on by itself once a usage limit resets, and
compacting a long conversation before its cache goes cold. An approval is never answered here.
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
import time
from collections import deque
from typing import Any, Callable

from . import chat_limit, db, goal_check, own_settings, restart_continue
from .agent_chat import helpers_running
from .chat_context import COLD_FROM
from .chat_revive import RESUMABLE, CannotRevive, revive
from .claude_live import grown

_log = logging.getLogger(__name__)

EVERY, QUIET_EVERY = 2.0, 20.0      # seconds between looks: while something works, and otherwise
SAID_EVERY = 15.0                   # how often what it has said so far is kept, in case the PC goes off
AGAIN, WITHIN = 2, 30 * 60
READY_IN = 15 * 60
WENT_ON, CUT = "went-on", "cut"     # metas of the lines in the saved conversation

AFTER_RESTART = ("Huo restarted while you were working on this and your turn was cut; whatever you had running in the "
                 "background ended too. The owner has not written. First check whether the step you were on already "
                 "happened (a file, a command, a commit, a push) before doing it again. Then go on from there and finish.")


_WRITING = threading.Lock()


@contextlib.contextmanager
def writing(chat):
    """While a message of his is being sent and saved: a turn can end before it is, and its answer
    must not be saved in front of it."""
    began = len(chat.events)
    with _WRITING:
        if not hasattr(chat, "_writing"):
            chat._writing = []
        chat._writing.append(began)
    try:
        yield
    finally:
        with _WRITING:
            chat._writing.remove(began)
        marks = getattr(chat, "_marks", None)
        if marks is not None and marks.over:
            marks.wake()                        # the answer waited for it


def unsaved(chat: Any, seq: int) -> bool:
    """Whether his message, the event `seq`, may not be saved yet."""
    with _WRITING:
        return any(seq >= began for began in getattr(chat, "_writing", ()))


class Said:
    """What the agent has said and done since the last time it was saved."""

    def __init__(self) -> None:
        self.text: list[str] = []
        self.thought: list[str] = []
        self.tools: dict[str, dict] = {}        # the latest of each call: its events repeat per update

    def add(self, ev: dict) -> None:
        kind = ev.get("type")
        if kind in ("text", "thought"):
            buf = self.text if kind == "text" else self.thought
            if ev.get("undo"):                  # HX-31: that much of what was shown is taken back
                buf[:] = [grown("".join(buf), ev)]
            else:
                buf.append(str(ev.get("text") or ""))
        elif kind == "tool" and ev.get("id"):
            self.tools[str(ev["id"])] = {**self.tools.get(str(ev["id"]), {}), **ev}

    def take(self, over: bool = True) -> dict[str, Any] | None:
        """And begin again. `over`: the turn has ended, so a step that was running was cut."""
        text, thought, tools = "".join(self.text).strip(), "".join(self.thought).strip(), list(self.tools.values())
        self.__init__()  # type: ignore[misc]
        if over:
            tools = [t | {"status": "failed"} if t.get("status") in ("pending", "in_progress") else t for t in tools]
        return {"text": text, "thought": thought, "tools": tools} if text or thought or tools else None


class Marks:
    """What the keeper knows of one conversation, from its events."""

    def __init__(self, wake: Callable[[], None]) -> None:
        self.wake = wake
        self.turn: dict[str, Any] | None = None
        self.since = time.time()
        self.over = False               # a turn ended and its answer may not be saved
        self.limit = False              # and a usage limit ended it
        self.count = 0                  # his messages
        self.idle_done = -1             # the count at which it was compacted for being idle
        self.said_at = 0.0
        self.said: dict[str, Any] | None = None
        self.again: list[float] = []
        self.session = ""


def _read(raw: str) -> dict[str, Any]:
    try:
        state = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return state if isinstance(state, dict) else {}


def waiting(data_dir: Any, thread_id: str) -> list[dict[str, Any]]:
    """The messages that wait in a conversation that is not open."""
    items = _read(db.chat_midway(data_dir, thread_id).get(thread_id, "")).get("queue")
    return [q for q in items if isinstance(q, dict) and q.get("id") and isinstance(q.get("text"), str)] if isinstance(items, list) else []


class Keeper:
    def __init__(self, ctx: Any, *, on_quiet: Callable[[], None] = lambda: None):
        self.ctx, self.on_quiet = ctx, on_quiet
        self.data_dir = ctx.settings.data_dir
        self._lock = threading.RLock()          # one look at a time: the thread's, and the last one
        self._wake, self._stop = threading.Event(), threading.Event()
        self._closed: deque[Any] = deque()
        self._kept: dict[str, str] = {}
        self._cut: dict[str, dict[str, Any]] = {}
        self._began = time.monotonic()
        self._working = self._over = False
        self._thread: threading.Thread | None = None

    # ---------------------------------------------------------------- events
    def attach(self, chat: Any) -> None:
        """Follow a conversation. An event only leaves a mark: some come with its lock held."""
        marks = chat._marks = Marks(self._wake.set)
        orig = chat.emit

        def emit(event_type: str, /, **data: Any) -> None:
            orig(event_type, **data)
            if event_type == "user":
                if not data.get("steered"):
                    marks.turn = {"text": str(data.get("text") or ""), "note": str(data.get("note") or ""), "did": False}
                    marks.since, marks.said, marks.said_at = time.time(), None, time.monotonic()
                    marks.count += 1
                else:
                    marks.over = True           # it splits what the agent had said in two
            elif event_type == "notice" and data.get("key") == "ag_helper_woke":
                marks.turn, marks.since = {"text": "", "note": "", "did": True}, time.time()
            elif event_type in ("text", "tool"):
                if marks.turn is not None:
                    marks.turn["did"] = True
                return
            elif event_type in ("done", "error", "closed"):
                marks.turn, marks.over = None, True
                if event_type == "done":
                    marks.again = []
                marks.limit = marks.limit or bool(event_type == "error" and data.get("limit"))
                if event_type == "closed":
                    self._closed.append(chat)
            elif event_type not in ("queue", "goal", "helper"):
                return
            self._wake.set()

        chat.emit = emit

    # ---------------------------------------------------------------- thread
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="chat-keeper")
        self._thread.start()

    def _run(self) -> None:
        self._guard(self.recover)
        while not self._stop.is_set():
            self._wake.wait(EVERY if self._working else QUIET_EVERY)
            self._wake.clear()
            if not self._stop.is_set():
                self._guard(self.look)

    @staticmethod
    def _guard(run: Callable[..., Any], *args: Any) -> None:
        try:
            run(*args)
        except Exception as exc:    # one conversation that fails must not leave the others unkept
            _log.warning("Could not keep the conversations at work (%s: %s)", type(exc).__name__, exc)

    def closing(self) -> None:
        """Huo stops: a last look, with what each one has said so far saved as it is."""
        self._stop.set()
        self._wake.set()
        with self._lock:
            for chat in self._mine():
                self._guard(self._one, chat, True)
            self._over = True

    def _mine(self) -> list[Any]:
        return [c for c in self.ctx.agent_chats.open_chats() if getattr(c, "_marks", None) is not None
                and getattr(c, "_thread_id", "") and not getattr(c, "read_only", False)]

    # ------------------------------------------------------------------ looks
    def look(self) -> None:
        with self._lock:
            if self._over:
                return
            while self._closed:
                self._guard(self._ended, self._closed.popleft())
            for chat in self._mine():
                self._guard(self._one, chat, False)
            if self._cut:
                self._guard(self._go_on_all)
        was, self._working = self._working, self.ctx.agent_chats.working()
        if was and not self._working:
            self.on_quiet()                     # an update may be waiting

    def _save(self, chat: Any, partial: bool = False) -> None:
        from .routes.chat import _sync_agent_thread

        marks = chat._marks
        marks.over = False
        if not _sync_agent_thread(self.ctx, chat, force_partial=partial):
            marks.over = True                   # his own message is still being saved: the next look

    def _ended(self, chat: Any) -> None:
        """Its agent closed: idle, by him, or its program ended. What waited stays with the conversation."""
        tid = getattr(chat, "_thread_id", "")
        if not tid or getattr(chat, "read_only", False):
            return
        self._save(chat, True)
        if self.ctx.agent_chats.for_thread(tid) is None:       # it changed its mode: the new one is looked at
            with chat.cond:                     # not as the last look saw it: he may have written since
                left = [dict(q) for q in (*chat.queue_left, *chat.queue)]
            self._put(tid, {"queue": left} if left else {})

    def _one(self, chat: Any, last: bool) -> None:
        marks, tid = chat._marks, chat._thread_id
        if marks.over or last:
            self._save(chat, last)
        with chat.cond:
            if not chat.alive:
                return
            session = str(getattr(chat, "session_id", "") or "")
            turn = dict(marks.turn) if marks.turn else None
            goal = dict(chat.goal) if (getattr(chat, "goal", None) or {}).get("state") == "active" else None
            memo = {k: v for k, v in getattr(chat, "_goal_memo", {}).items()} if goal else {}
            queue = [dict(q) for q in chat.queue]
        if marks.over and turn is None:         # it ended just now, after the save above
            if not last:
                return                          # what is kept stands until its answer is saved: the next look, at once
            self._save(chat, True)
        if session and session != marks.session and chat.agent in RESUMABLE:
            marks.session = session             # to go on with, should Huo stop before the first answer
            self.ctx.chat_history.update_session(tid, session)
        if turn is None and (goal and chat.busy or helpers_running(chat)):
            turn = {"text": "", "note": "", "did": True}        # between two turns of a goal, or work in the background
        if last:
            marks.said = None                   # it has just been saved as a message
        elif turn and turn["did"] and time.monotonic() - marks.said_at > SAID_EVERY:
            marks.said, marks.said_at = self._said(chat), time.monotonic()
        state: dict[str, Any] = {}
        if turn:
            state = {"turn": turn | {"at": round(marks.since, 1)}, "said": marks.said, "again": marks.again, "goal": goal, "memo": memo,
                     "open_web": bool(getattr(chat, "open_web", False)), "fast": bool(getattr(chat, "fast", False))}
        if queue:
            state["queue"] = queue
        self._put(tid, state)
        if not last and turn is None and not chat.busy:
            self._after(chat, marks)

    @staticmethod
    def _said(chat: Any) -> dict[str, Any] | None:
        said = Said()
        for ev in list(chat.events)[int(getattr(chat, "_persisted_seq", 0)):]:
            said.add(ev)
        return said.take()

    def _put(self, tid: str, state: dict[str, Any]) -> None:
        text = json.dumps({k: v for k, v in state.items() if v}, ensure_ascii=False) if state.get("turn") or state.get("queue") else ""
        if text != self._kept.get(tid, ""):
            db.keep_chat_midway(self.data_dir, tid, text)
            self._kept[tid] = text

    # ------------------------------------------------------------ a quiet one
    def _after(self, chat: Any, marks: Marks) -> None:
        if marks.limit:
            marks.limit = False
            if own_settings.get(self.data_dir, "chat_limit"):
                self._at_reset(chat)
        if self._cold_soon(chat) and marks.idle_done != marks.count and own_settings.get(self.data_dir, "chat_compact_idle"):
            marks.idle_done = marks.count
            chat.compact()

    def _at_reset(self, chat: Any) -> None:
        from .routes.chat import send_at_reset

        try:
            send_at_reset(self.ctx, chat, on=True)
        except chat_limit.LimitError as exc:
            _log.info("A conversation stopped by its limit stays for the owner (%s)", exc.key)

    def _cold_soon(self, chat: Any) -> bool:
        """Whether a long conversation is about to be read again at full price (TL-20), or to close."""
        ttl, used = int(getattr(chat, "cache_ttl", 0) or 0), chat.context["used"]
        if not ttl or used < COLD_FROM or chat.queue or getattr(chat, "resend_at", None) or not chat.can_compact():
            return False
        idle = time.time() - (chat.answered_at or chat.last_active)
        return min(ttl - max(60, ttl / 15), self.ctx.agent_chats.idle_seconds - 120) <= idle < ttl

    # ----------------------------------------------------------- after a stop
    def recover(self) -> None:
        """Once, when Huo starts: what the last one was in the middle of."""
        self._began = time.monotonic()
        for tid, raw in db.chat_midway(self.data_dir).items():
            self._kept[tid] = raw
            if _read(raw).get("turn"):
                self._cut[tid] = _read(raw)
        self._go_on_all()

    def going_on(self, thread_id: str) -> bool:
        """Whether a cut conversation is about to go on by itself (its page waits for it)."""
        return thread_id in self._cut

    def _go_on_all(self) -> None:
        for tid, state in list(self._cut.items()):
            try:
                with self._lock:
                    if self._over or not self._go_on(tid, state):
                        continue
            except Exception as exc:
                _log.warning("A conversation cut by a restart could not go on (%s: %s)", type(exc).__name__, exc)
                self._leave(tid, state, "failed")
            self._cut.pop(tid, None)

    def _go_on(self, tid: str, state: dict[str, Any]) -> bool:
        """Take it up again, or leave it for him. False: not yet."""
        history = self.ctx.chat_history
        said = state.pop("said", None)
        if said:
            self._put(tid, state)               # first, so that it is never saved twice
            history.append_message(tid, "assistant", said.get("text") or "", reasoning=said.get("thought") or "", tools=said.get("tools") or [])
        thread = history.get_thread(tid)
        if thread is None or self.ctx.agent_chats.for_thread(tid) is not None:
            return True                         # gone, or he took it up himself
        turn, now = state["turn"], time.time()
        again = [at for at in state.get("again") or [] if now - at < WITHIN]
        # A first message cut before its agent said who it was goes again as it was.
        fresh = not thread.get("session_id") and not turn.get("did") and bool(turn.get("text"))
        try:
            if not restart_continue.enabled(self.data_dir):
                raise CannotRevive("off")
            if len(again) >= AGAIN:
                raise CannotRevive("often")
            chat = revive(self.ctx, thread, open_web=bool(state.get("open_web")), fast=bool(state.get("fast")), fresh=fresh)
        except CannotRevive as exc:
            if exc.soon and time.monotonic() - self._began < READY_IN:
                return False
            self._leave(tid, state, exc.why)
            return True
        chat._marks.again = [*again, round(now, 1)]
        with chat.cond:
            chat.queue[:] = state.get("queue") or []
        self._goal(chat, state)
        history.append_message(tid, "system", "restart", meta=WENT_ON)
        chat.prompt(turn["text"] if fresh else AFTER_RESTART, note=turn.get("note") or thread.get("title") or "", after="restart")
        _log.info("A conversation cut by a restart goes on")
        return True

    def _goal(self, chat: Any, state: dict[str, Any]) -> None:
        goal = state.get("goal")
        if not goal:
            return
        with chat.cond:
            chat.goal = goal | {"checking": False}
            chat._goal_memo = state.get("memo") or {}
        if goal.get("check"):
            chat.goal_check = goal_check.runner(self.ctx.task_checks, self.data_dir, chat._notes_folder[0], chat.folder)
            chat.goal_files = lambda folder=chat.folder: goal_check.fingerprint(folder)
        chat._goal_changed()

    def _leave(self, tid: str, state: dict[str, Any], why: str) -> None:
        """It was cut and it waits for him: a line with a button, in "Needs you", and a notice."""
        history = self.ctx.chat_history
        self._put(tid, {"queue": state.get("queue")} if state.get("queue") else {})
        history.append_message(tid, "system", why, meta=CUT)
        history.set_failed(tid, True)
        thread = history.get_thread(tid)
        hook = self.ctx.agent_chats.on_chat_event
        if thread and hook is not None:
            key = str(thread.get("folder_key") or "")
            hook({"kind": "cut", "chat_id": "", "agent": thread["agent"], "folder": thread.get("folder_label") or "", "thread_id": tid,
                  "repo": key if "/" in key and not key.startswith("folder:") else "", "text": thread.get("title") or "", "seconds": 0.0})

    # ------------------------------------------------------------- his return
    def give_back(self, chat: Any) -> None:
        """He opened the conversation again: what waited in it waits again, until he sends it."""
        tid = getattr(chat, "_thread_id", "")
        with self._lock:
            self._cut.pop(tid, None)
            items = waiting(self.data_dir, tid)
            if not items:
                return
            with chat.cond:
                if chat.queue:
                    return
                chat.queue.extend(items)
                chat.queue_held = True
        chat._queue_changed()
