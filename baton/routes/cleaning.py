"""HX-90: the copies and old files that go (`copy_rules.py`, `old_files.py`), where new copies live, and what the
storage page says of all of it. What is in use is only known here, where the chats, the terminals and the rest are."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import chat_copies, copy_place, copy_rules, db, flows, old_files, pull_watch, workbench
from ..copy_rules import Stay
from ..pulls import PullError
from ..task_store import Task
from .deps import CTX, AppContext
from .workers import _loop_call

router = APIRouter(prefix="/api/settings/cleaning")
ASK_SECONDS = 60                 # the most a rule waits for GitHub about one copy
MOST_BRANCHES = 20


def _chat_in(ctx: AppContext, path: Path) -> bool:
    return any(c.alive and Path(os.path.realpath(c.folder)).is_relative_to(path) for c in ctx.agent_chats.open_chats())


def used(ctx: AppContext, copy: dict[str, Any]) -> None:
    """Stay with the first thing that works in a copy, or is going to."""
    data_dir, key, repo = ctx.settings.data_dir, copy["key"], copy["repo"].lower()
    if _chat_in(ctx, copy["path"]):
        raise Stay("chat")
    if any(not t.ended for t in ctx.terminals.of(key)):
        raise Stay("terminal")
    with db.connect(data_dir) as conn:
        threads = {r["id"] for r in conn.execute("SELECT id FROM chat_threads WHERE folder_key = ?", (key,))}
        waits = {r["thread_id"] for r in conn.execute("SELECT thread_id FROM chat_midway UNION SELECT thread_id FROM chat_resends")}
    if threads & waits:
        raise Stay("waiting")
    branches = _branches(copy)
    if any(t.status in ("running", "queued") and t.repo.lower() == repo and (t.start_from in branches or t.branch in branches or t.chat_thread_id in threads) for t in ctx.store.all()):
        raise Stay("task")
    # A workflow or a scheduled message that is not on now can be tomorrow, and its folder would not be there.
    mark = json.dumps(key)
    if threads & ctx.flows.threads() or any(mark in json.dumps(run.body) for run in ctx.flows.recent(0)) or any(mark in json.dumps(one) for one in flows.every(data_dir)):
        raise Stay("flow")
    if any(t.thread_id in threads or t.folder == key for t in ctx.recurring.list()):
        raise Stay("scheduled")
    watched = pull_watch.every(data_dir)
    if any(w["thread_id"] in threads for w in watched):
        raise Stay("pull")
    there = {w["number"] for w in watched if w["repo"].lower() == repo}
    if there and there & {copy["pull"], *(p["number"] for p in _pulls(ctx, copy, branches))}:
        raise Stay("pull")


def _branches(copy: dict[str, Any]) -> set[str]:
    """All of its own, not only the one it began with: the agent can have changed. While it is aside, the ones read before."""
    if copy["path"].is_dir():
        try:
            copy["branches"] = {copy["branch"], *workbench.git(copy["path"], ["for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads"]).split()}
        except workbench.WorkbenchError as exc:
            raise Stay("unread") from exc
    return copy.get("branches", {copy["branch"]})


def _pulls(ctx: AppContext, copy: dict[str, Any], branches: set[str]) -> list[dict[str, Any]]:
    async def ask() -> list[dict[str, Any]]:
        found = [{"number": copy["pull"], "state": (await ctx.pulls.one(copy["repo"], copy["pull"], fresh=True))["state"]}] if copy["pull"] else []
        for branch in sorted(branches)[:MOST_BRANCHES]:
            found += await ctx.pulls.of_branch(copy["repo"], branch)
        return found
    try:
        return _loop_call(ctx, ask()).result(ASK_SECONDS)
    except (PullError, TimeoutError) as exc:
        raise Stay("unasked") from exc


def pull(ctx: AppContext, copy: dict[str, Any]) -> str:
    """How its pull requests are: "open" while one is, else "merged", "closed", or "" without any."""
    states = {p["state"] for p in _pulls(ctx, copy, _branches(copy))}
    return next((word for word, some in (("open", {"open", "draft"}), ("merged", {"merged"}), ("closed", {"closed"})) if states & some), "")


def cleaner(ctx: AppContext) -> copy_rules.Cleaner:
    ctx.worktree_cleanup.in_use = lambda task, wt: "a chat works in it" if _chat_in(ctx, wt) else ""
    return copy_rules.Cleaner(ctx.settings.data_dir, lambda copy: used(ctx, copy), lambda copy: pull(ctx, copy))


def unfinished(ctx: AppContext) -> set[str]:
    return {t.id for t in ctx.store.all() if not _over(t)}


def _over(task: Task) -> bool:
    return bool(task.finished)


# ------------------------------------------------------------------ what the page says

def _worded(ctx: AppContext, report: dict[str, Any]) -> dict[str, Any] | None:
    """A report in his language. Those that no rule names are only counted."""
    if not report:
        return None

    def line(one: dict[str, Any]) -> dict[str, Any]:
        text = ctx.t.get("cr_" + str(one["why"]), ctx.t["cr_unread"])
        return {"name": one["repo"], "branch": one["branch"], "why": text.format_map(_Words(one.get("words") or {})), "size": one.get("size", 0)}
    kept = [one for one in report["kept"] if one["why"] != "rule"]
    return {"at": report["at"], "by": report["by"], "gone": [line(one) for one in report["gone"]], "kept": [line(one) for one in kept],
            "rest": len(report["kept"]) - len(kept), "more": report.get("more", 0)}


class _Words(dict):
    def __missing__(self, key: str) -> str:
        return ""


def _open(ctx: AppContext) -> set[str]:
    return {c.id for c in ctx.agent_chats.open_chats()}


def state(ctx: AppContext) -> dict[str, Any]:
    data_dir = Path(ctx.settings.data_dir)
    return {"on": bool(copy_rules.chosen(data_dir)), "n": len(chat_copies.every(data_dir)),
            "copies": _worded(ctx, copy_rules.last(data_dir)), "tasks": _worded(ctx, copy_rules.last(data_dir, "tasks")),
            "place": chat_copies.chosen(data_dir), "usual": str(chat_copies.usual(data_dir)),
            "old": old_files.look(data_dir, unfinished(ctx), _open(ctx))}


async def _body(request: Request, ctx: AppContext) -> dict[str, Any]:
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["wb_err_path"])
    return body


def _json(data: Any) -> JSONResponse:
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.get("")
async def cleaning(ctx: AppContext = CTX):
    return _json(await asyncio.to_thread(state, ctx))


@router.get("/look")
async def look(ctx: AppContext = CTX):
    """What the rules would delete now. It asks GitHub, and changes nothing."""
    return _json(_worded(ctx, await asyncio.to_thread(ctx.cleaner.run, by="hand", apply=False)))


@router.post("/run")
async def run(request: Request, ctx: AppContext = CTX):
    await _body(request, ctx)
    return _json(_worded(ctx, await asyncio.to_thread(ctx.cleaner.run, by="hand")))


@router.post("/old")
async def old(request: Request, ctx: AppContext = CTX):
    """{"what": ["logs", "files"]}: which of the two go now."""
    what = (await _body(request, ctx)).get("what")
    if not isinstance(what, list) or not what or not set(map(str, what)) <= {"logs", "files"}:
        raise HTTPException(400, ctx.t["wb_err_path"])
    done = await asyncio.to_thread(lambda: old_files.clear(ctx.settings.data_dir, what, unfinished(ctx), _open(ctx)))
    return _json(done | {"old": await asyncio.to_thread(lambda: old_files.look(ctx.settings.data_dir, unfinished(ctx), _open(ctx)))})


@router.post("/place")
async def place(request: Request, ctx: AppContext = CTX):
    body = await _body(request, ctx)
    try:
        chosen = await asyncio.to_thread(copy_place.choose, ctx.settings, body.get("place"))
    except copy_place.PlaceError as exc:
        raise HTTPException(400, ctx.t["cl_place_" + exc.key]) from exc
    return _json({"place": chosen})
