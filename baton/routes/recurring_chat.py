"""HX-79: what a recurring template writes in a conversation (`baton/recurring.py` says when).

It goes the way of a message he writes: `open_chat()` opens the conversation when its agent is closed, `say()` sends
it, or leaves it in the queue when the agent is at work. Before that, `Chats.ready` says why not:

- he stopped the conversation or put it away, or messages of his wait in it: it is his until he writes there again;
- a goal, a usage limit or a restart is in the middle: later;
- its agent has no quota left, or its container is not ready;
- a call to an address (`hooks.py`) may only write where the agent asks him as much as he said in the template, and
  never on this computer itself.

`Chats.ended` says afterwards how each run came out, from the conversation itself.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .. import aide_looks, aides, chat_limit, chat_rules, next_step, outside, own_settings, quotas
from ..agents import AGENTS
from ..chat_history import HOOK as CALLED, TIMER
from ..chat_kept import waiting as kept_waiting
from ..chat_queue import QUEUE_MAX
from ..recurring import FAILED, HOOK, LIMIT, OK, STOPPED, Gone, NoQuota, NotYet, Refused, Run, Said, Skip, Template, zone_info
from ..sandbox import is_local_opencode_model
from . import chat as chats
from . import copies, looks
from .deps import AppContext
from .outside import CLOSED_FOLDERS, undo
from .workers import _loop_call

AT_ONCE = 2                     # at work by themselves; Huo opens 4 in all, and he needs his
OPENING = 300                   # seconds: a container that starts for the first time takes its time


def _sent_by(chat: Any) -> str:
    """The template whose message this conversation is answering, or ""."""
    last = next((ev for ev in reversed(list(chat.events)) if ev.get("type") == "user" and not ev.get("steered")), {})
    return str((last.get("sched") or {}).get("id") or "")


def _waits(chat: Any, template_id: str) -> bool:
    return any(((q.get("flags") or {}).get("sched") or {}).get("id") == template_id for q in list(chat.queue))


class Chats:
    """For `RecurringTasks`: each call blocks, so it comes from the minute's thread or one of its own."""

    def __init__(self, ctx: AppContext):
        self.ctx = ctx

    # ---------------------------------------------------------------- before
    def ready(self, t: Template, *, limited: float = 0.0) -> None:
        ctx, agent, model, mode, chat = self.ctx, t.agent, t.model, "full" if t.asks == "full" and not t.look else "confirm", None
        if t.thread_id:
            thread = ctx.chat_history.get_thread(t.thread_id)
            if thread is None:
                raise Gone("rt_why_deleted")
            chat = ctx.agent_chats.for_thread(t.thread_id)
            self._his(t, thread, chat)
            agent, model = thread["agent"], thread["model"]
            mode = chat.mode if chat is not None else self._mode(thread)
            if t.timing == HOOK:
                self._bounded(t, thread, chat, mode)
        elif (folder := next((f for f in ctx.chat_folders() if f["key"] == t.folder), None)) is None or folder.get("kind") in CLOSED_FOLDERS:
            raise Refused("rt_why_folder")
        if t.look and t.agent not in aide_looks.READERS:
            raise Refused("hp_err_reader")
        if t.look and t.aide_id in ctx.looks.now:
            raise NotYet("hp_err_looking")
        if chat is None and self._missing(agent, new=not t.thread_id):
            raise Refused(ctx.t["rt_why_agent"].format(agent=AGENTS[agent]))
        self._quota(agent, model, limited)
        if chat is None:
            steps = ctx.agent_chats.sandbox_setup(agent) if mode == "full" else ctx.agent_chats.confirm_setup(agent, model) if mode == "confirm" else []
            if steps:
                raise NotYet("rt_why_container", bad=True)          # Docker takes a while after the PC starts
        if (chat is None or not chat.busy) and sum(1 for c in ctx.agent_chats.open_chats() if c.busy and _sent_by(c)) >= AT_ONCE:
            raise NotYet("rt_why_others")

    def _his(self, t: Template, thread: dict[str, Any], chat: Any) -> None:
        ctx, tid = self.ctx, t.thread_id
        if thread["archived_at"]:
            raise Skip("rt_why_archived")
        if ctx.chat_history.stopped(tid):
            raise Skip("rt_why_stopped")
        if chat is None:
            if kept_waiting(ctx.settings.data_dir, tid):
                raise Skip("rt_why_held")
            if ctx.chat_keeper is not None and ctx.chat_keeper.going_on(tid):
                raise NotYet("rt_why_restart")
            return
        if chat.queue_held and chat.queue:
            raise Skip("rt_why_held")
        if (getattr(chat, "goal", None) or {}).get("state") == "active":
            raise NotYet("rt_why_goal")                 # any message ends it
        if getattr(chat, "resend_at", None):
            raise NotYet("rt_why_limit")
        if len(chat.queue) >= QUEUE_MAX - 2:
            raise NotYet("rt_why_queue")                # the last places are for him

    def _mode(self, thread: dict[str, Any]) -> str:
        kind = next((f.get("kind") for f in self.ctx.chat_folders() if f["key"] == thread["folder_key"]), "")
        return self.ctx.agent_chats.resolve_mode(thread["agent"], thread["mode"], work_folder=kind == "folder", resume_id=str(thread["session_id"] or ""))

    def _bounded(self, t: Template, thread: dict[str, Any], chat: Any, mode: str) -> None:
        """What came from outside does not go where an agent may do more by itself than he said here."""
        if chat is None:
            kept = chat_rules.kept(str(thread.get("asks") or ""), thread["mode"]) or {}
            how = {"level": kept.get("level") or own_settings.get(self.ctx.settings.data_dir, "chat_asks"), "rules": bool(kept.get("rules")), "open_web": False}
        else:
            how = {"level": chat.level, "rules": bool(chat.rules), "open_web": bool(getattr(chat, "open_web", False))}
        if mode == "host":
            raise Refused("rt_why_host")
        if outside.freer(*(("full", "each") if t.asks == "full" else ("confirm", t.asks)), mode=mode, **how):
            raise Refused("rt_why_free")

    def _missing(self, agent: str, *, new: bool) -> bool:
        usable = chats._agent_availability(self.ctx)
        # One he turned off takes nothing new; a conversation it already has goes on (HX-74).
        return bool(usable.get(agent, "missing")) and (new or agent not in self.ctx.agent_prefs["off"])

    def _quota(self, agent: str, model: str, limited: float) -> None:
        if agent == "opencode" and is_local_opencode_model(model):
            return
        ctx, now = self.ctx, time.time()
        windows = quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home)
        if limited <= now and agent not in next_step.spent_agents(windows):
            return
        until = limited if limited > now else (chat_limit.reset_time(agent, "", windows) or {}).get("resets_at")
        name = AGENTS[agent]
        raise NoQuota(ctx.t["rt_why_quota_until"].format(agent=name, when=self._clock(until)) if until else ctx.t["rt_why_quota"].format(agent=name))

    def _clock(self, at: float) -> str:
        return datetime.fromtimestamp(at, zone_info(self.ctx.recurring.zone())).strftime("%d/%m %H:%M")

    # ----------------------------------------------------------------- the message
    def send(self, t: Template, said: Said | None) -> str:
        """Send it and return its conversation. Refused with the page's own words when it does not go."""
        going = _loop_call(self.ctx, self._send(t, said))
        try:
            return going.result(timeout=OPENING)
        except HTTPException as exc:
            raise Refused(str(exc.detail["text"] if isinstance(exc.detail, dict) else exc.detail)) from exc
        except TimeoutError as exc:
            going.cancel()
            raise Refused("rt_why_slow") from exc

    async def _send(self, t: Template, said: Said | None) -> str:
        ctx, history = self.ctx, self.ctx.chat_history
        if t.look:                  # HX-110: no conversation comes of it; what it proposes is on the helper's page
            try:
                await looks.begin(ctx, t.aide_id, focus=t.details, alone=True)
            except aides.AideError as exc:
                raise Refused("hp_err_" + exc.key) from exc
            return ""
        about = said.about if said else {}
        which = f" · {about['which']}" if about.get("which") else f" · #{about['number']}" if about.get("number") else ""          # HX-109: what began it
        what: dict[str, Any] = {"sched": {"id": t.id, "name": " ".join(t.title.split())[:80] + which, "hook": said is not None}, "given": said.given if said else ""}
        body = {"text": said.shown if said else t.details}
        if t.thread_id:
            chat = ctx.agent_chats.for_thread(t.thread_id)
            if chat is None:
                thread = await asyncio.to_thread(history.get_thread, t.thread_id)
                if thread is None:
                    raise Gone("rt_why_deleted")
                chat = await chats.open_chat(ctx, {"agent": thread["agent"], "model": thread["model"], "effort": thread["effort"] or "default",
                                                   "mode": thread["mode"], "folder": thread["folder_key"], "thread_id": thread["id"]})
            # Again, now that it is open: opening took its time, and he may have stopped it or let it do more.
            await asyncio.to_thread(self._still, t, chat)
            await chats.say(ctx, chat, body, **what)
            return t.thread_id
        day, copy, chat = datetime.fromtimestamp(time.time(), zone_info(ctx.recurring.zone())), None, None
        pull = getattr(t, "pull", None)                 # HX-80: a workflow's step can work in a copy of its own, on the pull request that began it
        try:
            if getattr(t, "copy", False):
                copy = await (copies.of_pull(ctx, *pull) if pull else copies.make(ctx, t.folder, t.title))
            chat = await chats.open_chat(ctx, {"agent": t.agent, "model": t.model, "effort": t.effort or "default", "folder": copy["key"] if copy else t.folder,
                                               "mode": "full" if t.asks == "full" else "confirm", "asks": t.asks, "aide": getattr(t, "aide_id", "")},
                                         title=t.title + (which or f" · {day:%d/%m}"))
            if chat.mode == "host":
                raise Refused("rt_why_host")            # nothing that goes by itself works on this computer without a container
            tid = chat._thread_id
            await asyncio.to_thread(history.append_message, tid, "system", json.dumps({"who": what["sched"]["name"], "item": t.id}, ensure_ascii=False), meta=outside.STARTED)
            await asyncio.to_thread(chats._keep_asks, ctx, chat)            # again: now it is known that he did not start it
            await chats.say(ctx, chat, body, **what)
        except BaseException:
            await undo(ctx, chat, None if pull else copy)       # the one of a pull request may be his from before
            raise
        return tid

    def _still(self, t: Template, chat: Any) -> None:
        thread = self.ctx.chat_history.get_thread(t.thread_id)
        if thread is None:
            raise Gone("rt_why_deleted")
        self._his(t, thread, chat)
        if t.timing == HOOK:
            self._bounded(t, thread, chat, chat.mode)

    # ----------------------------------------------------------------- after
    def ended(self, t: Template, run: Run) -> str:
        """How a run came out ("ok", "failed:<why>", "limit:<until>", "stopped"), or "" while it has not."""
        ctx, tid = self.ctx, run.thread_id
        if t.look:
            if t.aide_id in ctx.looks.now:
                return ""
            one = aides.get(ctx.settings.data_dir, t.aide_id)
            return f"{FAILED}:{one.look_note}" if one is not None and one.look_note else OK
        chat = ctx.agent_chats.for_thread(tid)
        if ctx.chat_keeper is not None and ctx.chat_keeper.going_on(tid):
            return ""                                   # HX-76: also while it is open again and nothing was sent in it yet
        if chat is not None and (_waits(chat, t.id) or chat.busy and _sent_by(chat) == t.id):
            return ""
        if chat is None and any(((q.get("flags") or {}).get("sched") or {}).get("id") == t.id for q in kept_waiting(ctx.settings.data_dir, tid)):
            return ""
        thread = chats._load_thread(ctx, tid)
        if thread is None:
            return STOPPED                              # he deleted it
        asked = [m for m in thread["messages"] if m["role"] == "user"]
        mine = next((m for m in reversed(asked) if str(m["meta"]).startswith((f"{TIMER}{t.id}:", f"{CALLED}{t.id}:")) and m["created_at"] >= run.at - 60), None)
        if mine is None:
            return STOPPED                              # he took it out of the queue
        if mine is not asked[-1] or not thread["failed"]:
            return OK                                   # he went on with it, or it ended well
        last = thread["messages"][-1]
        if last["meta"] == "usage-limit":
            found = chat_limit.reset_time(thread["agent"], last["content"], quotas.all_windows(ctx.settings.data_dir, ctx.settings.codex_home))
            if found:
                return f"{LIMIT}:{found['resets_at']}"
        return f"{FAILED}:{last['content'] if last['meta'] == 'usage-limit' else 'rt_why_turn'}"


def folder_repo(ctx: AppContext, key: str) -> str:
    """The repository of a conversation's folder when this computer has its clone: a named check runs there."""
    from ..agents import repo_key

    repo = repo_key(key)
    return repo if ctx.runner.repos.get(repo) and Path(ctx.runner.repos.get(repo)).is_dir() else ""
