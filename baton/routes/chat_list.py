"""HX-91: what he does with the list of conversations (`baton/chat_list.py` says what each thing is)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .. import chat_continue, chat_given, chat_handover, chat_list, diagnostics, own_settings, projects, snooze
from ..agent_chat import CHAT_AGENTS
from ..agents import repo_key
from ..pulls import PullError
from .chat import _live_state, leave_live
from .deps import CTX, AppContext
from .pulls import private, sent
from .workers import _loop_call

_log = logging.getLogger(__name__)
router = APIRouter()
_REPO = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.-]+")       # "_local/x" is a folder of this computer
_TRUNKS = ("main", "master")        # what is on them came from somewhere else


def _no(ctx: AppContext, exc: chat_list.ListError) -> HTTPException:
    return HTTPException(exc.status, ctx.t["ls_err_" + exc.key])


# ------------------------------------------------------------------ groups, order, moments

@router.post("/api/chat-groups")
async def groups(request: Request, ctx: AppContext = CTX):
    """`do`: make {name, icon, threads}, add {group, threads} ("" takes them out of theirs), change {group, name, icon} or undo {group}."""
    body = await sent(request, ctx)
    data, do, group, made = ctx.settings.data_dir, body.get("do"), body.get("group"), ""
    try:
        if do == "make":
            made = await asyncio.to_thread(chat_list.make, data, body.get("name"), body.get("threads"), body.get("icon", ""))
        elif do == "add":
            await asyncio.to_thread(chat_list.add, data, group, body.get("threads"))
        elif do == "change":
            await asyncio.to_thread(chat_list.change, data, group, body.get("name"), body.get("icon", ""))
        elif do == "undo":
            await asyncio.to_thread(chat_list.undo, data, group)
        else:
            raise chat_list.ListError("asked")
    except chat_list.ListError as exc:
        raise _no(ctx, exc) from exc
    return private({"groups": await asyncio.to_thread(chat_list.groups, data), "group": made})


@router.post("/api/chat-order")
async def order(request: Request, ctx: AppContext = CTX):
    """{"kind": "pinned" | "groups" | "projects", "ids": in his order}."""
    body = await sent(request, ctx)
    try:
        await asyncio.to_thread(chat_list.order, ctx.settings.data_dir, body.get("kind"), body.get("ids"))
    except chat_list.ListError as exc:
        raise _no(ctx, exc) from exc
    return private({"ok": True})


@router.get("/api/chat-weight")
async def weight(ctx: AppContext = CTX):
    """The conversations and tasks that hold most memory now, for the warning of the list."""
    return private({"programs": await asyncio.to_thread(diagnostics.heaviest, ctx)})


@router.get("/api/chat-projects/used")
async def used(ctx: AppContext = CTX):
    """The projects that have conversations, to show only some of them."""
    return private({"projects": await asyncio.to_thread(chat_list.used, ctx.settings.data_dir)})


@router.post("/api/chat-snooze")
async def moments(request: Request, ctx: AppContext = CTX):
    """{"lines": [...]}: the moments of "Put off until"; none of them brings back the usual ones."""
    body = await sent(request, ctx)
    lines = body.get("lines")
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise HTTPException(400, ctx.t["ls_err_asked"])
    try:
        clean = snooze.clean("\n".join(lines))
    except ValueError as exc:
        raise HTTPException(400, ctx.t["ls_err_moment"]) from exc
    await asyncio.to_thread(own_settings.put, ctx.settings.data_dir, "chat_snooze", "" if clean == snooze.USUAL else clean)
    return private({"moments": snooze.chosen(clean)})


# ------------------------------------------------------------------ to another project

async def _movable(ctx: AppContext, thread_id: str) -> dict[str, Any]:
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if thread is None or thread["agent"] not in CHAT_AGENTS:
        raise HTTPException(404, ctx.t["ls_err_gone"])
    return thread


def _places(ctx: AppContext, thread: dict[str, Any]) -> list[dict[str, Any]]:
    """The folders it can go on in: his projects and his folders that take its agent, without the one it is in."""
    return [f for f in ctx.chat_folders()
            if f["key"] != thread["folder_key"] and not f.get("hidden") and f.get("kind") not in ("copy", "local-ai")
            and thread["agent"] in chat_continue.allowed_agents(f["key"])]


@router.get("/api/chat-threads/{thread_id}/places")
async def places(thread_id: str, ctx: AppContext = CTX):
    thread = await _movable(ctx, thread_id)
    looks = projects.dressed(await asyncio.to_thread(projects.rows, ctx.settings.data_dir))
    return private({"places": [{"key": f["key"], "label": f.get("name") or f["label"], "look": looks.get(f["key"])}
                               for f in await asyncio.to_thread(_places, ctx, thread)]})


@router.post("/api/chat-threads/{thread_id}/move")
async def move(request: Request, thread_id: str, ctx: AppContext = CTX):
    """{"folder"}: from its next message it works there. Its files stay where they are, and so does the copy it had."""
    body = await sent(request, ctx)
    thread = await _movable(ctx, thread_id)
    to = next((f for f in await asyncio.to_thread(_places, ctx, thread) if f["key"] == body.get("folder")), None)
    if to is None:
        raise HTTPException(409, ctx.t["ls_err_place"])
    if not await leave_live(ctx, thread_id):
        raise HTTPException(409, ctx.t["ls_err_busy"])
    history = ctx.chat_history
    await asyncio.to_thread(history.update_folder, thread_id, to["key"], to["label"])
    await asyncio.to_thread(chat_given.forget, ctx.store.dir, thread_id)
    line = json.dumps({"from": thread["folder_label"], "to": to["label"]}, ensure_ascii=False)
    await asyncio.to_thread(history.append_message, thread_id, "system", line, meta=chat_handover.MOVED)
    return private({"folder": to["key"], "label": to["label"]})


# ------------------------------------------------------------------ done, because its pull request ended

def _end(ctx: AppContext, thread_id: str, repo: str, pull: dict[str, Any], said: float) -> bool:
    done = chat_list.ended(ctx.settings.data_dir, thread_id, repo, pull, said)
    if done:
        ctx.chat_history.ended(thread_id)           # HX-90: what its copy leaves for the end
    return done


async def close_of(ctx: AppContext, thread_id: str, repo: str, pull: dict[str, Any]) -> bool:
    """Its pull request ended: it is done, unless it works, waits for him or he said to leave it alone."""
    if not own_settings.get(ctx.settings.data_dir, "chat_done_pull") or _live_state(ctx, thread_id):
        return False
    data = ctx.settings.data_dir
    said = await asyncio.to_thread(chat_list.last_said, data, thread_id)
    return await asyncio.to_thread(_end, ctx, thread_id, repo, pull, said)


class Ended:
    """Every ten minutes: which branches of the conversations in the list had a pull request that is over."""

    EVERY = 600

    def __init__(self, ctx: AppContext):
        self.ctx, self._at, self._asked = ctx, 0.0, {}

    def branches(self, now: float) -> dict[tuple[str, str], list[dict[str, Any]]]:
        """{(repo, branch): its conversations}, the ones asked longest ago first."""
        found: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in chat_list.waiting(self.ctx.settings.data_dir, now):
            repo = repo_key(row["folder_key"])
            if _REPO.fullmatch(repo) and row["branch"] not in _TRUNKS:
                found.setdefault((repo, row["branch"]), []).append(row)
        self._asked = {k: v for k, v in self._asked.items() if k in found}
        first = sorted(found, key=lambda k: self._asked.get(k, 0.0))[:chat_list.MOST_BRANCHES]
        return {k: found[k] for k in first}

    async def look(self, branches: dict[tuple[str, str], list[dict[str, Any]]]) -> None:
        ctx = self.ctx
        for (repo, branch), rows in branches.items():
            if ctx.hub.rate.paused_until(background=True, resource="graphql"):
                return                          # what is left of GitHub's hour is his
            self._asked[(repo, branch)] = time.time()
            try:
                pulls = await ctx.pulls.of_branch(repo, branch)
            except PullError as exc:
                _log.info("The pull requests of a branch could not be read (%s)", exc.key)
                continue
            pull, shown = chat_list.which_ended(pulls), chat_list.which_shown(pulls)
            for row in rows if shown else ():               # HX-95: its row says it
                await asyncio.to_thread(chat_list.saw, ctx.settings.data_dir, row["id"], repo, shown["number"], "draft" if shown.get("draft") and shown["state"] == "open" else shown["state"])
            for row in rows if pull else ():
                if not _live_state(ctx, row["id"]):
                    await asyncio.to_thread(_end, ctx, row["id"], repo, pull, row["said"])

    def tick(self) -> None:
        """From the minute's tick, on its thread."""
        now = time.time()
        if now - self._at < self.EVERY or not own_settings.get(self.ctx.settings.data_dir, "chat_done_pull"):
            return
        self._at = now
        branches = self.branches(now)
        if not branches:
            return
        going = _loop_call(self.ctx, self.look(branches))
        try:
            going.result(timeout=170)
        except TimeoutError:
            going.cancel()
            raise
