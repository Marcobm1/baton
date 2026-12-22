"""HX-39: make and delete the copy a conversation works in (`baton/chat_copies.py`); HX-67: one on a pull request;
HX-90: the preparation of one, seen while it happens (`baton/copy_setup.py`)."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from .. import agent_prefs, chat_copies, copy_rules, copy_setup, own_settings, projects
from ..pulls import PullError
from ..workbench import WorkbenchError
from .cleaning import used
from .deps import CTX, AppContext
from .pulls import clone_of, private, refusal

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/workbench/copies")
_making = threading.Lock()              # one clone at a time: it is the disk that waits


async def _body(request: Request, ctx: AppContext) -> dict[str, Any]:
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, ctx.t["wb_err_path"])
    return body


def _lost(ctx: AppContext, left: dict[str, Any]) -> str:
    names = left["ignored"]
    shown = ", ".join(names[:chat_copies.SHOWN]) + (f" (+{len(names) - chat_copies.SHOWN})" if len(names) > chat_copies.SHOWN else "")
    return " ".join([*([ctx.t["wb_err_copy_work"].format(**left)] if left["files"] or left["commits"] else []),
                     *([ctx.t["wb_err_copy_ignored"].format(names=shown)] if names else [])])


def _error(ctx: AppContext, exc: chat_copies.CopyError) -> HTTPException:
    why = exc.__cause__
    if exc.key == "git" and isinstance(why, WorkbenchError) and why.key != "git":        # GitHub, or his login
        return HTTPException(why.status, {"text": ctx.t["wb_err_" + why.key], "ask": False})
    return HTTPException(exc.status, {"text": ctx.t["wb_err_copy_" + exc.key].format(**exc.words), "ask": False})


async def _ask(ctx: AppContext, key: str, terminal: bool) -> None:
    """What he has to know before it goes, all of it at once: his next press deletes it."""
    why = [ctx.t["wb_err_copy_terminal"]] if terminal else []
    try:
        await asyncio.to_thread(chat_copies.check, ctx.settings.data_dir, key)
    except chat_copies.CopyError as exc:
        if exc.key not in ("work", "unread"):
            raise
        why.append(_lost(ctx, exc.words) if exc.key == "work" else ctx.t["wb_err_copy_unread"])
    if why:
        raise HTTPException(409, {"text": " ".join(why), "ask": True})


def _of(ctx: AppContext, key: str) -> dict[str, Any]:
    folder = next((f for f in ctx.chat_folders() if f["key"] == key), None)
    if folder is None or folder.get("kind") or key == "scratch":
        raise chat_copies.CopyError("repo", 400)
    return folder


def _create(ctx: AppContext, key: str, hint: str, start: str, name: str, **more: Any) -> dict[str, Any]:
    folder, own = _of(ctx, key), projects.rows(ctx.settings.data_dir).get(key, {})
    with _making:
        return chat_copies.create(ctx.settings.data_dir, key, folder["path"], hint, start, name, prefix=own.get("prefix", ""),
                                  sparse=own.get("sparse", "").splitlines(), **more)


async def make(ctx: AppContext, key: str, hint: str, start: str = "", name: str = "") -> dict[str, Any]:
    try:
        return await asyncio.to_thread(_create, ctx, key, hint, start, name)
    except chat_copies.CopyError as exc:
        raise _error(ctx, exc) from exc


def _name(ctx: AppContext, one: copy_setup.Setup, agent: str, said: str) -> None:
    """HX-90: the branch of a copy, named by the model that names conversations. Nothing waits for it: the copy is made
    with the name his message gives, and changes it when the answer comes, if nobody has used it yet."""
    if not said.strip() or not own_settings.get(ctx.settings.data_dir, "copy_names"):
        return
    one.naming = True

    def work() -> None:
        try:
            words = ctx.namer.branch(agent, said)
            while words and not one.over and one.stages[0]["state"] in (copy_setup.WAIT, copy_setup.GOING):
                time.sleep(.1)
            if words and one.copy and not one.over:
                own = projects.rows(ctx.settings.data_dir).get(one.repo, {})
                one.copy["branch"] = chat_copies.call_it(ctx.settings.data_dir, one.copy, words, own.get("prefix", ""))
        except Exception as exc:
            _log.warning("The branch of a copy keeps its first name (%s)", type(exc).__name__)
        one.naming = False
    threading.Thread(target=work, name="copy-name", daemon=True).start()


@router.post("")
async def copy_make(request: Request, ctx: AppContext = CTX):
    """Answers when the copy is made; his commands for it (HX-44) have started."""
    copy = await make(ctx, *_asked(ctx, await _body(request, ctx)))
    one = await asyncio.to_thread(ctx.setups.adopt, copy)
    return private({"key": copy["key"], "label": ctx.copy_label(copy["repo"]), "branch": copy["branch"],
                    "preparing": [{"id": s["terminal"], "name": s["name"]} for s in one.stages if s["terminal"]]}, 201)


def _asked(ctx: AppContext, body: dict[str, Any]) -> tuple[str, str, str, str]:
    key, hint = str(body.get("folder") or ""), body.get("hint")
    start, name = body.get("start") or "", body.get("name") or ""               # HX-65
    if not isinstance(start, str) or not isinstance(name, str) or len(start) > 300:
        raise HTTPException(400, ctx.t["wb_err_path"])
    return key, hint[:200] if isinstance(hint, str) else "", start, name


# ------------------------------------------------------------------ HX-90: its preparation, seen

def setups(ctx: AppContext) -> copy_setup.Setups:
    return copy_setup.Setups(ctx.settings.data_dir, ctx.terminals, lambda: ctx.terminal_ready, lambda copy: _undo(ctx, copy))


def _undo(ctx: AppContext, copy: dict[str, Any]) -> str:
    """Why a copy he no longer wants stays, or "" when it went. The refusals are the ones of the rules (`copy_rules.take`)."""
    for left in range(8, -1, -1):
        try:
            copy_rules.take(ctx.settings.data_dir, copy, lambda: used(ctx, copy))
            return ""
        except copy_rules.Stay as exc:
            stay = exc
        if stay.key not in ("program", "busy") or not left:
            break
        time.sleep(.5)                           # the command that was stopped, or a look at its git for the page, is ending
    return ctx.t["wb_setup_stays"].format(why=ctx.t.get("cr_" + stay.key, ctx.t["cr_unread"]).format_map(copy_rules.Words(stay.words)))


def _shown(ctx: AppContext, one: copy_setup.Setup, more: bool = False) -> dict[str, Any]:
    said = ctx.setups.view(one, more)
    for stage in said["stages"]:
        known = ctx.t.get("wb_setup_why_" + stage["why"]) or ctx.t.get("wb_err_" + stage["why"])
        stage["why"] = known.replace("{n}", str(stage["code"])) if known else stage["why"]
    return said | {"label": ctx.copy_label(one.repo) if one.copy else ""}


@router.post("/begin")
async def setup_begin(request: Request, ctx: AppContext = CTX):
    """Answers at once with how it is; the page asks again until it is ready. {folder, hint, start, name, agent}"""
    body = await _body(request, ctx)
    asked, said, agent = _asked(ctx, body), str(body.get("hint") or "")[:2000], str(body.get("agent") or "")
    try:
        await asyncio.to_thread(_of, ctx, asked[0])
    except chat_copies.CopyError as exc:
        raise _error(ctx, exc) from exc

    def copy(one: copy_setup.Setup) -> dict[str, Any]:
        try:
            return _create(ctx, *asked, stop=lambda: one.over)
        except chat_copies.CopyError as exc:
            raise copy_setup.Failed(_error(ctx, exc).detail["text"]) from exc
    one = ctx.setups.begin(asked[0], copy)
    if not asked[3] and agent in agent_prefs.MANAGED:
        _name(ctx, one, agent, said)
    return private(_shown(ctx, one), 201)


def _setup(ctx: AppContext, id_: str) -> copy_setup.Setup:
    one = ctx.setups.get(id_)
    if one is None:
        raise HTTPException(404, ctx.t["wb_setup_gone"])
    return one


@router.get("/setup")
async def setup_of(folder: str = Query(max_length=300), ctx: AppContext = CTX):
    """The one of a copy, if there is something to say of it."""
    one = await asyncio.to_thread(ctx.setups.of, folder)
    return private({"setup": await asyncio.to_thread(_shown, ctx, one) if one else None})


@router.get("/setup/{id_}")
async def setup_view(id_: str, more: bool = False, ctx: AppContext = CTX):
    return private(await asyncio.to_thread(_shown, ctx, _setup(ctx, id_), more))


@router.post("/setup/{id_}/{what}")
async def setup_press(id_: str, what: str, request: Request, ctx: AppContext = CTX):
    """`retry` what failed, `stop` its commands, `cancel` all of it (the copy goes if nothing is only there), `dismiss` the card."""
    await _body(request, ctx)
    one = _setup(ctx, id_)
    if what not in ("retry", "stop", "cancel", "dismiss"):
        raise HTTPException(404, ctx.t["wb_setup_gone"])
    stays = await asyncio.to_thread(getattr(ctx.setups, what), one)
    return private(await asyncio.to_thread(_shown, ctx, one) | {"stays": stays or ""})


@router.post("/pull")
async def copy_of_pull(request: Request, ctx: AppContext = CTX):
    """HX-67: a copy on the branch of a pull request. His commands for a new copy (`npm install`) do not start
    in it: they would run what the pull request brings, and opening it runs nothing."""
    body = await _body(request, ctx)
    copy = await of_pull(ctx, str(body.get("repo") or ""), body.get("number"))
    return private({k: copy[k] for k in ("key", "branch", "fork")}, 201)


async def of_pull(ctx: AppContext, repo: str, number: Any) -> dict[str, Any]:
    try:
        if type(number) is not int or repo.count("/") != 1:
            raise PullError("asked", 400)
        one = await ctx.pulls.one(repo, number)
        if one["kind"] != "pr":
            raise PullError("asked", 400)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
    key = await asyncio.to_thread(clone_of, ctx, one["repo"])
    if not key:
        raise HTTPException(409, ctx.t["gh_no_folder"])
    pull = {k: one[k] for k in ("number", "head", "base", "fork")} | {"open": one["state"] in ("open", "draft")}
    try:
        def copy() -> dict[str, Any]:
            own = projects.rows(ctx.settings.data_dir).get(key, {})
            with _making:
                return chat_copies.create(ctx.settings.data_dir, key, ctx.runner.repos.all()[key], pull=pull, sparse=own.get("sparse", "").splitlines())
        return await asyncio.to_thread(copy)
    except chat_copies.CopyError as exc:
        raise _error(ctx, exc) from exc


@router.post("/delete")
async def copy_delete(request: Request, ctx: AppContext = CTX):
    """Not while something works in it. Without `sure`, not while it holds work that is nowhere else."""
    body = await _body(request, ctx)
    key = str(body.get("folder") or "")
    terminals = ctx.terminals.of(key)
    try:
        place = (await asyncio.to_thread(chat_copies.get, ctx.settings.data_dir, key))["path"]
        # By the folder itself: a comparison or a question aside runs there too.
        here = [c for c in ctx.agent_chats.open_chats() if Path(os.path.realpath(c.folder)).is_relative_to(place)]
        if any(c.alive and (c.busy or c.pending) for c in here):
            raise chat_copies.CopyError("running")
        if body.get("sure") is not True:
            await _ask(ctx, key, any(not t.ended for t in terminals))
        # An agent that waits for his next message holds the folder open, and Windows would keep it.
        for chat in here:
            await asyncio.to_thread(ctx.agent_chats.close, chat.id)
        for terminal in terminals:
            await asyncio.to_thread(ctx.terminals.close, terminal.id)
        await asyncio.to_thread(chat_copies.remove, ctx.settings.data_dir, key)
    except chat_copies.CopyError as exc:
        raise _error(ctx, exc) from exc
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
