"""HX-06: one question to two or three agents, read as A, B and C without names (`chat_compare.py`).

The answers are read with a GET the page repeats while they are written. Whose each one is
does not leave the server before he chooses.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import chat_compare, chat_continue, chat_fork, chat_list
from ..agent_chat import CHAT_AGENTS, EFFORTS, ChatError
from ..agents import AGENTS
from ..chat_compare import Compare, Side
from ..chat_fork import ForkError
from .chat import _agent_error, _chat_folder, _check_confirm_container, _check_model, _json_body, _start_status
from .deps import CTX, AppContext

router = APIRouter()
_PRIVATE = {"Cache-Control": "no-store"}


def _catalog(ctx: AppContext) -> list[dict[str, Any]]:
    """The agents that can be compared here, each with its models."""
    found, off = {"claude-code": ctx.find_claude_fn, "codex": ctx.find_codex_fn}, ctx.agent_prefs["off"]
    return [{"agent": agent, "label": AGENTS.get(agent, agent),
             "models": [{"id": m, "label": v.get("label") or m} for m, v in ctx.offered(agent).items()]}
            for agent in chat_compare.AGENTS if agent not in off and found[agent]()]


@router.get("/api/chat-compares/form")
async def compare_form(ctx: AppContext = CTX):
    """Who can be asked, for the two selects."""
    return JSONResponse({"choices": await asyncio.to_thread(_catalog, ctx), "max": chat_compare.MAX_QUESTION, "most": len(chat_compare.LETTERS)},
                        headers=_PRIVATE)


async def _side(ctx: AppContext, raw: Any, catalog: list[dict[str, Any]]) -> Side:
    raw = raw if isinstance(raw, dict) else {}
    agent, model, effort = (str(raw.get(k) or "") for k in ("agent", "model", "effort"))
    offered = next((c for c in catalog if c["agent"] == agent), None)
    if offered is None or (effort or "default") not in EFFORTS:
        raise HTTPException(400, ctx.t["cmp_err_side"])
    await _check_model(ctx, agent, model)
    name = next((m["label"] for m in offered["models"] if m["id"] == model), model)
    return Side(agent, model, effort or "default", label=" · ".join(p for p in (offered["label"], name) if p))


def _evidence(source: dict | None, body: dict) -> list[dict[str, Any]]:
    """The part of the conversation both get: up to an answer (`message`), to before one of his
    messages (`before`), or, with neither, all of it."""
    if source is None:
        return []
    if body.get("before"):
        at = chat_fork.before_message(source, body["before"], CHAT_AGENTS)
        return chat_fork.copied(source["messages"], at - 1) if at else []
    if not body.get("message") and not any(m.get("role") == "assistant" for m in source.get("messages") or []):
        return []
    return chat_fork.copied(source["messages"], chat_fork.point(source, body.get("message"), CHAT_AGENTS))


async def _close(ctx: AppContext, one: Compare) -> None:
    for side in one.sides:
        await _close_side(ctx, side)


async def _close_side(ctx: AppContext, side: Side) -> None:
    """End a side's process. What it wrote is read first: it is gone with it."""
    chat = side.chat
    if chat is not None:
        side.text = side.text or side.read()[:chat_compare.MAX_KEPT]
        side.chat = None
        await asyncio.to_thread(ctx.agent_chats.close, chat.id)


@router.post("/api/chat-compares")
async def compare_start(request: Request, ctx: AppContext = CTX):
    """Ask them. Nothing is saved in the conversation it was asked from."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    body = await _json_body(request)
    question = str(body.get("question") or "").strip()
    if not question or len(question) > chat_compare.MAX_QUESTION:
        raise HTTPException(400, ctx.t["cmp_err_question"].format(n=chat_compare.MAX_QUESTION))
    raw = body.get("sides")
    if not isinstance(raw, list) or not chat_compare.LEAST <= len(raw) <= len(chat_compare.LETTERS):
        raise HTTPException(400, ctx.t["cmp_err_side"])
    catalog = await asyncio.to_thread(_catalog, ctx)
    sides = [await _side(ctx, one, catalog) for one in raw]
    if len({(s.agent, s.model, s.effort) for s in sides}) < len(sides):
        raise HTTPException(400, ctx.t["cmp_err_same"])
    thread = str(body.get("thread") or "")
    source = await asyncio.to_thread(ctx.chat_history.get_thread, thread) if thread else None
    if thread and source is None:
        raise HTTPException(404, ctx.t["fork_err_thread"])
    try:
        messages = _evidence(source, body)
    except ForkError as exc:
        raise _agent_error(ctx, exc, 400) from exc
    folder = await _chat_folder(ctx, str((source or body).get("folder_key" if source else "folder") or ""))
    if folder is None:
        raise HTTPException(409 if source else 400, ctx.t["ag_err_folder"])
    if folder["key"] == "scratch":
        folder["path"].mkdir(parents=True, exist_ok=True)
    # Read-only either way; All permissions means nothing here, so its container is Confirm's.
    asked = str((source or body).get("mode") or "confirm")
    one = chat_compare.new(question, sides, thread=thread, folder=folder["key"], mode=asked, messages=messages,
                           title=str((source or {}).get("title") or ""))
    text = chat_compare.prompt(question, messages, folder["label"])
    try:
        for side in one.sides:
            await _open(ctx, side, folder, "host" if asked == "host" else "confirm", text)
    except Exception:
        await _close(ctx, one)
        raise
    for old in ctx.compares.add(one):
        await _close(ctx, old)
    return JSONResponse(one.view(), status_code=201, headers=_PRIVATE)


async def _open(ctx: AppContext, side: Side, folder: dict, mode: str, text: str) -> None:
    """Start a side's own read-only session and ask it."""
    mode = ctx.agent_chats.resolve_mode(side.agent, mode, work_folder=folder.get("kind") == "folder", resume_id="")
    await _check_confirm_container(ctx, side.agent, mode, side.model)
    path = Path(os.path.realpath(folder["path"]))
    try:
        side.chat = await asyncio.to_thread(
            ctx.agent_chats.create, path, folder["label"], side.model, side.effort, mode,
            side.agent, folder_key=folder["key"], aside=True)
        side.chat._notes_sent = True        # his notes do not go: `chat_compare.prompt` is all it gets
        side.chat._compare = True
        await asyncio.to_thread(side.chat.submit, text)
    except ChatError as exc:
        raise _agent_error(ctx, exc, _start_status(exc)) from exc


async def _find(ctx: AppContext, compare_id: str) -> Compare:
    one = ctx.compares.get(compare_id)
    if one is None:
        raise HTTPException(404, ctx.t["cmp_err_gone"])
    return one


@router.get("/api/chat-compares/{compare_id}")
async def compare_view(compare_id: str, ctx: AppContext = CTX):
    one = ctx.compares.get(compare_id)
    if one is None:
        kept = await asyncio.to_thread(chat_compare.saved, ctx.store.dir, compare_id)
        if kept is None:
            raise HTTPException(404, ctx.t["cmp_err_gone"])
        return JSONResponse(kept, headers=_PRIVATE)
    await asyncio.to_thread(one.settle, ctx.agent_chats.close)
    return JSONResponse(one.view(), headers=_PRIVATE)


@router.post("/api/chat-compares/{compare_id}/choose")
async def compare_choose(request: Request, compare_id: str, ctx: AppContext = CTX):
    """He picks a letter or none (""). Then, and only then, the names are told. A letter also
    makes the chat that goes on from that answer; nothing is sent to its agent yet."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    letter = str((await _json_body(request)).get("side") or "")
    one = await _find(ctx, compare_id)
    if letter and letter not in chat_compare.LETTERS[:len(one.sides)]:
        raise HTTPException(400, ctx.t["cmp_err_side"])
    await asyncio.to_thread(one.settle, ctx.agent_chats.close)
    side = one.sides[chat_compare.LETTERS.index(letter)] if letter else None
    if side is not None and side.state != "done":
        raise HTTPException(409, ctx.t["cmp_err_wait"])
    if ctx.compares.drop(compare_id) is None:       # chosen already, from another tab
        raise HTTPException(404, ctx.t["cmp_err_gone"])
    await _close(ctx, one)      # what an unfinished one had written is kept too
    one.chosen = letter
    if side is not None:
        one.new_thread = await asyncio.to_thread(_go_on, ctx, one, side)
    await asyncio.to_thread(chat_compare.save, ctx.store.dir, one)
    href = f"/chat?agent={side.agent}&thread={one.new_thread}" if side is not None else ""
    return JSONResponse({**one.view(), "href": href}, headers=_PRIVATE)


def _go_on(ctx: AppContext, one: Compare, side: Side) -> str:
    """The chat that starts from the chosen answer. Returns its id."""
    history = ctx.chat_history
    source = history.get_thread(one.thread) if one.thread else None
    title = chat_fork.title(one.title) if source and one.title else " ".join(one.question.split())[:chat_continue.MAX_TITLE]
    folder = next((f for f in ctx.chat_folders() if f["key"] == one.folder), {"label": ""})
    new_id = history.create_thread(agent=side.agent, model=side.model, effort=side.effort, folder_key=one.folder,
                                   folder_label=folder["label"], mode=one.mode, title=title)["id"]
    history.replace_messages(new_id, [*one.messages, {"role": "user", "content": one.question},
                                      {"role": "assistant", "content": side.text}])
    if source:
        history.append_message(new_id, "system", chat_continue.link_text(source["agent"], source["id"], one.title),
                               meta=chat_fork.FROM_META)
        history.append_message(source["id"], "system", chat_continue.link_text(side.agent, new_id, title),
                               meta=chat_fork.TO_META)
        chat_list.along(ctx.settings.data_dir, new_id, source["id"])
    history.append_message(new_id, "system", one.id, meta=chat_compare.META)
    return new_id


@router.post("/api/chat-compares/{compare_id}/close")
async def compare_close(request: Request, compare_id: str, ctx: AppContext = CTX):
    """He leaves without deciding: the sessions end and nothing is kept."""
    ctx.check_post(request, request.headers.get("x-baton-csrf", ""))
    one = ctx.compares.drop(compare_id)
    if one is not None:
        await _close(ctx, one)
    return JSONResponse({"ok": True})
