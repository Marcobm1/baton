"""HX-80: what the steps of a workflow do (`baton/flow_runs.py` says when; docs/workflows.md).

Nothing here is another way of doing something Huo did already:

- a message goes as a recurring template's does (`recurring_chat.Chats`): it waits for the same things, is as free as the
  step says and never on this computer itself, and is saved with who sent it;
- a command is one that he saved in the project (`project_commands`), typed in a terminal of that folder that he can
  see and stop, and only where he could open one;
- what happens in a repository (HX-109, HX-122) comes in as a call to the address of its template would (`hooks._take`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import textwrap
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from .. import aides, db, hooks, project_commands
from ..agent_chat import helpers_running
from ..agents import repo_key
from ..chat_history import HOOK as CALLED, TIMER
from ..chat_kept import waiting as kept_waiting
from ..flow_runs import MAX_RESULT, Line, Message
from ..pulls import PullError
from ..recurring import FAILED, LIMIT, OPENED, QUEUED, STOPPED, NotYet, Refused, Run, Said, Template
from ..secret_scrub import scrub
from ..task_store import Task
from ..terminals import TerminalError, ending, printed
from . import chat as chats
from .deps import AppContext
from .hooks import _take
from .recurring_chat import _sent_by
from .workers import _loop_call

_log = logging.getLogger(__name__)
SINCE = 6 * 86400               # how old something opened while Huo was off may be: less than a delivery is known (`hooks.KEPT_DAYS`)
OTHERS = 1800                   # seconds the rest of the checks of a commit are waited for, since the last one that failed
PRINTED = 6000                  # characters of what a command printed that are kept: the end


def _short(text: str) -> str:
    """A long answer keeps how it begins and how it ends."""
    text, half = scrub(text.strip()), MAX_RESULT // 2 - 60
    return text if len(text) <= MAX_RESULT else f"{text[:half]}\n[… {len(text) - 2 * half} characters are not here …]\n{text[-half:]}"


class Doer:
    """For `flow_runs.Flows`. Each call blocks, so it comes from its thread and never from the server's loop."""

    def __init__(self, ctx: AppContext):
        self.ctx, self.chats = ctx, ctx.recurring.chats

    # ------------------------------------------------------------------ a message
    def send(self, m: Message) -> str:
        """Send it and say in which conversation. NotYet and NoQuota: later; Refused: why not."""
        self.chats.ready(m)
        try:
            return self.chats.send(m, Said(m.given, m.details) if m.given else None)
        except NotYet:
            raise
        except Refused as exc:
            if str(exc) == self.ctx.t["ag_err_too_many"]:           # four are open and at work: one will end
                raise NotYet(str(exc)) from exc
            raise

    def find(self, mark: str) -> str:
        """The conversation that has the message with this mark, also while it waits in its queue."""
        found = self.ctx.chat_history.with_mark(mark)
        return found or next((tid for tid in db.chat_midway(self.ctx.settings.data_dir)
                              if any(((q.get("flags") or {}).get("sched") or {}).get("id") == mark for q in kept_waiting(self.ctx.settings.data_dir, tid))), "")

    def outcome(self, m: Message, line: Line) -> tuple[bool, str] | None:
        """(whether it went well, the answer or why not), or None while its conversation has something to do."""
        ctx, tid = self.ctx, line.thread_id
        chat = ctx.agent_chats.for_thread(tid)
        # HX-76: cut by a stop of Huo, it goes on in a moment or it is left for him. It is open and quiet for an instant before
        # it is told to go on, so this is asked after taking the conversation and before looking whether it works.
        if ctx.chat_keeper is not None and ctx.chat_keeper.going_on(tid):
            return None
        if chat is not None:
            goes_on = (getattr(chat, "goal", None) or {}).get("state") == "active" or getattr(chat, "resend_at", None) or helpers_running(chat)
            if chat.busy or chat.pending or goes_on or chat.queue and not chat.queue_held:
                return None
        elif json.loads(db.chat_midway(ctx.settings.data_dir, tid).get(tid) or "{}").get("turn"):
            return None                                     # the same, when the keeper has not looked at what was cut yet
        if not ctx.chat_history.titles([tid]):
            return False, "rt_why_deleted"
        if ctx.chat_history.stopped(tid):
            return False, "rt_why_stopped"
        ended = self.chats.ended(m, Run(at=line.began_at, slot=None, kind=QUEUED, thread_id=tid))
        if not ended:
            return None
        how, _, why = ended.partition(":")
        if how == LIMIT:
            return False, ctx.t["fl_why_limit"].format(when=self.chats._clock(float(why)))
        if how in (FAILED, STOPPED):
            return False, (why or "rt_why_turn") if how == FAILED else "fl_why_taken"
        said = self._answer(tid, m.id)
        return (False, "fl_why_silent") if said is None else (True, said)

    def _answer(self, thread_id: str, mark: str = "") -> str | None:
        """The last thing its agent said, after the message with this mark. None: nothing at all."""
        thread = chats._load_thread(self.ctx, thread_id)
        messages = thread["messages"] if thread else []
        if mark:
            at = next((i for i in range(len(messages) - 1, -1, -1) if str(messages[i]["meta"]).startswith((f"{TIMER}{mark}:", f"{CALLED}{mark}:"))), len(messages))
            messages = messages[at:]
        answers = [m["content"] for m in messages if m["role"] == "assistant"]
        return _short(next((a for a in reversed(answers) if a.strip()), "")) if answers else None

    def last(self, thread_id: str) -> str:
        return self._answer(thread_id) or ""

    def folder(self, thread_id: str) -> str:
        thread = self.ctx.chat_history.get_thread(thread_id)
        if thread is None:
            raise Refused("rt_why_deleted")
        return thread["folder_key"]

    def go_on(self, thread_id: str) -> None:
        self.ctx.chat_history.go_on(thread_id)

    # ------------------------------------------------------------------ a command
    def run(self, folder: str, name: str) -> tuple[str, str]:
        """Type his command in a terminal of that folder: (the terminal, the command)."""
        ctx = self.ctx
        if not ctx.terminal_ready:
            raise Refused("fl_why_terminal")
        path = next((f["path"] for f in ctx.chat_folders() if f["key"] == folder), None)
        if path is None or not Path(path).is_dir():
            raise Refused("rt_why_folder")
        mine = commands(ctx, folder, name)
        if len(mine) != 1:
            raise Refused(f"fl_why_command|{name}")
        try:
            terminal = ctx.terminals.open(folder, path, 160, name=mine[0]["name"], command_id=mine[0]["id"])
            terminal.write(ending(terminal.shell, mine[0]["command"]) + "\r")
        except TerminalError as exc:
            raise (NotYet if exc.key == "term_many" else Refused)(f"wb_err_{exc.key}") from exc
        return terminal.id, mine[0]["command"]

    def ran(self, terminal_id: str) -> tuple[int, str] | None:
        """(its exit code, the end of what it printed), None while it runs. KeyError: that terminal is not there."""
        try:
            terminal = self.ctx.terminals.get(terminal_id)
        except TerminalError as exc:
            raise KeyError(terminal_id) from exc
        code = terminal.code if terminal.code is not None else terminal.pty.exit_code() if terminal.ended else None
        if not terminal.ended or code is None:
            return None
        return code, printed(terminal.since(0, 0)[1], ending(terminal.shell, "").strip())[-PRINTED:]

    # ------------------------------------------------------------------ he stopped the run
    def halt(self, m: Message | None, thread_id: str, terminal: str) -> None:
        if terminal:
            self.ctx.terminals.close(terminal)
        chat = self.ctx.agent_chats.for_thread(thread_id) if m is not None else None
        if chat is None:
            return
        for item in [q["id"] for q in list(chat.queue) if ((q.get("flags") or {}).get("sched") or {}).get("id") == m.id]:
            chat.queue_remove(item)
        if chat.busy and _sent_by(chat) == m.id:
            _loop_call(self.ctx, chats.stop_turn(self.ctx, chat)).result(timeout=60)
            self.ctx.chat_history.stop(thread_id)


def commands(ctx: AppContext, folder: str, name: str) -> list[dict[str, Any]]:
    """His commands of that project with this name: none, one, or several that nobody could tell apart."""
    return [c for c in project_commands.of(ctx.settings.data_dir, repo_key(folder)) if c["name"].casefold() == name.casefold()]


# ------------------------------------------------------------------ what happens in a repository

def opened(ctx: AppContext) -> None:
    """From the minute's tick, on its thread: the reading happens on the server's loop."""
    mine = [t for t in ctx.recurring.list() if t.timing == OPENED and ctx.recurring.room(t)]
    if not mine:
        return
    going = _loop_call(ctx, _look(ctx, mine))
    try:
        going.result(timeout=170)
    except TimeoutError:
        going.cancel()
        raise


@dataclass(frozen=True)
class Happened:
    data: dict[str, Any]                    # what goes to it (`hooks.opened`), and what his conditions read
    about: dict[str, Any]
    his: bool                               # nobody else wrote it, so there a helper goes as free as it is
    own: bool = False                       # it comes from one of its own conversations: it begins nothing


Found = AsyncIterator[tuple[str, Callable[[], Awaitable[Happened | None]]]]


def _stamp(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def _on_github(ctx: AppContext, t: Template, since: float) -> Found:
    """What was opened since, or merged (HX-122)."""
    merged, start = t.opened == "merged", _stamp(since)
    found = await ctx.pulls.list("pr" if merged else t.opened, "merged" if merged else "open", repo=t.repo, words=f"{'merged' if merged else 'created'}:>={start}")

    async def read(row: dict[str, Any]) -> Happened | None:
        one = await ctx.pulls.one(row["repo"], row["number"])
        if merged and one["merged"] < start:
            return None
        about = {"kind": one["kind"], "repo": one["repo"], "number": one["number"], "title": one["title"], "url": one["url"], "fork": one.get("fork", "")}
        data = about | {"text": one["text"], "who": one["who"], "labels": ", ".join(x["name"] for x in one["labels"]), "branch": one.get("head", ""), "base": one.get("base", ""), "merged": merged}
        own = t.aide_id and one["kind"] == "pr" and await asyncio.to_thread(aides.opened_by, ctx.settings.data_dir, t.aide_id, one["repo"], one["number"])
        return Happened(data, about, bool(one["mine"]), bool(own))

    for row in sorted(found["items"], key=lambda row: row["number"]):
        if merged or row["created"] >= start:
            yield f"{row['repo']}#{row['number']}".lower(), partial(read, row)


async def _on_main(ctx: AppContext, t: Template, since: float) -> Found:
    """HX-122: the last commit of the main branch, if checks of it failed since. It waits for the ones still going, so that it is told of all at once."""
    main = await ctx.pulls.main(t.repo)
    failed = [c for c in main["checks"] if c["state"] == "failed"]
    last = max((c["to"] for c in failed), default="")
    if not last or last < _stamp(since) or last > _stamp(time.time() - OTHERS) and any(c["state"] == "pending" for c in main["checks"]):
        return

    async def read() -> Happened:
        # What is in his main branch is his: a helper that reads it at a time of the day is as free.
        return Happened({**main, "kind": "checks", "failed": failed}, {"which": main["sha"][:7]}, True)
    yield f"{main['repo']}@{main['sha']}".lower(), read


async def _on_tasks(ctx: AppContext, t: Template, since: float) -> Found:
    """HX-122: the tasks of its project that ended. One that came from outside is not his, as a pull request of somebody else."""
    for task in await asyncio.to_thread(ctx.runner.store.ended_in, t.repo, since):
        async def read(task: Task = task) -> Happened:
            data = {"kind": "task", "repo": task.repo, "title": task.title, "url": task.pr_url, "branch": task.branch, "who": task.agent, "ended": task.status, "merged": task.merged,
                    "text": task.summary, "note": task.message}
            own = await asyncio.to_thread(aides.asked_for, ctx.settings.data_dir, t.aide_id, task.chat_thread_id)
            return Happened(data, {"which": textwrap.shorten(task.title, 40, placeholder="…")}, not task.untrusted, own)
        yield f"task:{task.id}", read


_WHERE = {"pr": _on_github, "issue": _on_github, "merged": _on_github, "checks": _on_main, "task": _on_tasks}


async def _look(ctx: AppContext, templates: list[Template]) -> None:
    """Begin a run of the workflow, or a conversation of the helper (HX-109), for each thing that happened since the template was on.
    Each one is known by its number, its commit or its id, as a delivery."""
    svc, now = ctx.recurring, time.time()
    for t in templates:
        if t.opened != "task" and ctx.hub.rate.paused_until(background=True, resource="graphql"):
            continue                                        # what is left of GitHub's hour is kept for him
        # By the hour when it is not the moment he turned it on: the same question is asked once.
        since = max(t.armed_at, (now - SINCE) // 3600 * 3600)
        try:
            async for ref, read in _WHERE[t.opened](ctx, t, since):
                if not await asyncio.to_thread(svc.calls.settled, t.id, ref) and (one := await read()):
                    await _begin(ctx, t, ref, one)
        except PullError as exc:
            _log.info("What happened in a repository could not be read (%s)", exc.key)
            last = await asyncio.to_thread(svc.calls.last, t.id, 1)
            if not last or last[0].reason != "rt_call_github":          # once, not every minute
                await asyncio.to_thread(svc.calls.add, t.id, hooks.REFUSED, "rt_call_github")


async def _begin(ctx: AppContext, t: Template, ref: str, one: Happened) -> None:
    call = hooks.Call({"idempotency-key": ref, "x-event": one.data["kind"] if t.opened != "merged" else t.opened}, b"", one.data)
    if one.own:
        await asyncio.to_thread(ctx.recurring.calls.add, t.id, hooks.FILTERED, "hp_call_own", call)
        return
    outcome, why, _ = await asyncio.to_thread(_take, ctx, t, call, about=one.about, his=one.his)
    _log.info("Something happened in a repository: %s %s", outcome, why)
