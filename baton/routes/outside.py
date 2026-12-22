"""HX-78: the conversations for other agents and for the terminal: list, read, start, write, wait, stop.

What they may do is decided in `baton/outside.py`. Every request brings a token of their own in its header
(`api_tokens`), never the session of a page, and comes from this computer; a browser is refused.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shlex
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from .. import chat_copies, chat_rules, diagnostics, outside, own_settings, projects
from ..agent_chat import CHAT_AGENTS, helpers_running, is_abliterated
from ..agents import AGENTS, repo_key
from ..api_tokens import CHAT_SCOPES, CHATS, CHATS_PATH
from ..chat_kept import waiting as kept_waiting
from ..chat_queue import QueueError
from ..chat_revive import CannotRevive, revive
from ..outside import Refused
from . import chat as chats
from . import copies
from .deps import CTX, AppContext
from .pulls import usual_agent
from .workbench import here, private

_log = logging.getLogger(__name__)
router = APIRouter()
THREADS = CHATS_PATH + "threads"
LOOK_EVERY = .4                 # seconds between two looks of a wait: memory only
CLOSED_FOLDERS = ("folder", "local-ai")     # his own folders, without git; the local model's


def _no(ctx: AppContext, key: str, status: int = 409, **words: Any) -> HTTPException:
    return HTTPException(status, ctx.t["out_err_" + key].format(**words))


async def caller(request: Request, ctx: AppContext = CTX) -> dict[str, Any]:
    """Who asks, or a refusal. The middleware looked at the token already, but only when Huo has an access key."""
    scheme, _, raw = request.headers.get("authorization", "").partition(" ")
    found = await asyncio.to_thread(ctx.api_tokens.verify, raw.strip(), CHAT_SCOPES) if scheme.lower() == "bearer" else None
    if found is None:
        raise _no(ctx, "token", 401)
    if request.headers.get("origin") or not here(request):
        raise _no(ctx, "place", 403)
    if not await asyncio.to_thread(own_settings.get, ctx.settings.data_dir, "outside"):
        raise _no(ctx, "off", 403)
    if request.method != "GET" and found["scope"] != CHATS:
        raise _no(ctx, "reads", 403)
    return {**found, "who": outside.clean_name(found["name"])}


WHO = Depends(caller)


async def _sent(request: Request, ctx: AppContext) -> dict[str, Any]:
    size = request.headers.get("content-length", "")
    if not size.isdecimal() or int(size) > outside.MAX_BODY:
        raise _no(ctx, "long", 413, n=outside.MAX_TEXT)
    return await chats._json_body(request)


def _text(ctx: AppContext, body: dict[str, Any]) -> str:
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise _no(ctx, "text", 400)
    if len(text) > outside.MAX_TEXT:
        raise _no(ctx, "long", 413, n=outside.MAX_TEXT)
    return text.strip()


async def _from(ctx: AppContext, request: Request, who: dict[str, Any]) -> None:
    """Whether the caller runs inside Huo: a chat of his may ask, and the page links to it. What another agent
    started, and a task, may not: what works by itself does not set others to work."""
    found = await asyncio.to_thread(diagnostics.opener, ctx, request.client.port if request.client else 0)
    if found is None:
        return
    pid, owner = found
    if owner["kind"] == "task":
        raise _no(ctx, "task", 403)
    chat = next((c for c in ctx.agent_chats.open_chats() if getattr(getattr(getattr(c, "client", None), "proc", None), "pid", None) == pid), None)
    tid = str(getattr(chat, "_thread_id", "") or "")
    if not tid:
        return
    data = ctx.settings.data_dir
    if await asyncio.to_thread(outside.started_by, data, tid) or await asyncio.to_thread(ctx.chat_history.has_meta, tid, outside.STARTED):     # HX-79: nor what a clock did
        raise _no(ctx, "depth", 403)
    if await asyncio.to_thread(ctx.chat_history.stopped, tid):
        raise _no(ctx, "stopped", 409)
    who |= {"thread": tid, "agent": chat.agent, "title": owner["name"]}


# ------------------------------------------------------------------ what they see

async def _thread(ctx: AppContext, thread_id: str, *, sync: bool = False) -> dict[str, Any]:
    """A conversation they may know of. One with a local model is as if it were not there."""
    read = (lambda: chats._load_thread(ctx, thread_id)) if sync else (lambda: ctx.chat_history.get_thread(thread_id))
    thread = await asyncio.to_thread(read)
    if thread is None or thread["agent"] not in CHAT_AGENTS:
        raise _no(ctx, "thread", 404)
    return thread


def _at_work(ctx: AppContext, thread_id: str) -> bool:
    """In memory only: a wait asks it a few times a second, on the server's loop."""
    chat = ctx.agent_chats.for_thread(thread_id)
    if chat is None:
        return ctx.chat_keeper is not None and ctx.chat_keeper.going_on(thread_id)
    return bool(chat.busy or chat.queue and not chat.queue_held)


def _state(ctx: AppContext, thread: dict[str, Any], stopped: bool | None = None) -> str:
    live = chats._live_state(ctx, thread["id"])
    if live in ("approval", "question"):
        return "waits_for_owner"
    if live or _at_work(ctx, thread["id"]):
        return "working"
    if ctx.chat_history.stopped(thread["id"]) if stopped is None else stopped:
        return "stopped"
    if thread.get("failed"):
        last = (thread.get("messages") or [{}])[-1].get("meta")
        return "limit" if thread.get("limited") or last == "usage-limit" else "failed"
    return "idle"


def _view(ctx: AppContext, thread: dict[str, Any], by: str = "") -> dict[str, Any]:
    return {"id": thread["id"], "title": thread["title"], "agent": thread["agent"], "model": thread["model"],
            "folder": thread["folder_key"], "state": _state(ctx, thread), "updated_at": round(thread["updated_at"]),
            "started_by": by, "link": f"/chat?agent={thread['agent']}&thread={thread['id']}"}


async def _shown(ctx: AppContext, thread: dict[str, Any]) -> dict[str, Any]:
    return await asyncio.to_thread(lambda: _view(ctx, thread, outside.started_by(ctx.settings.data_dir, thread["id"])))


def _place(ctx: AppContext, asked: Any) -> dict[str, Any] | None:
    """One of Huo's folders by its key, or the one a path of this computer is in. A path of another computer is
    not even looked at: on Windows that alone would sign in there."""
    given, folders = str(asked or "").strip()[:1000], ctx.chat_folders()
    known = next((f for f in folders if f["key"] == given), None)
    if known or not given or given.startswith(("\\\\", "//")) or not os.path.isabs(given):
        return known
    plain = lambda path: Path(os.path.normcase(os.path.realpath(path)))  # noqa: E731
    at = plain(given)
    around = [f for f in folders if at.is_relative_to(plain(f["path"]))]
    return max(around, key=lambda f: len(plain(f["path"]).parts), default=None)


@router.get(CHATS_PATH + "folders")
async def folders(who: dict = WHO, ctx: AppContext = CTX):
    """Where a conversation can start, and with which agents."""
    def read() -> dict[str, Any]:
        usable = chats._agent_availability(ctx)
        return {"folders": [{"key": f["key"], "label": f["label"], "branch": f["branch"]} for f in ctx.chat_folders() if f.get("kind") not in CLOSED_FOLDERS],
                "agents": [{"id": a, "name": AGENTS[a]} for a, why in usable.items() if not why]}
    return private(await asyncio.to_thread(read))


@router.get(THREADS)
async def threads(q: str = Query("", max_length=200), folder: str = Query("", max_length=1000), limit: int = Query(outside.LISTED, ge=1, le=outside.MAX_SHOWN),
                  who: dict = WHO, ctx: AppContext = CTX):
    def read() -> list[dict[str, Any]]:
        place = _place(ctx, folder) if folder else None
        if folder and place is None:
            raise _no(ctx, "folder", 404)
        rows = [t for t in ctx.chat_history.list_threads(limit=500, query=q) if t["agent"] in CHAT_AGENTS
                and (place is None or t["folder_key"] == place["key"] or repo_key(t["folder_key"]) == place["key"])]
        by = outside.starters(ctx.settings.data_dir)
        return [_view(ctx, t, by.get(t["id"], "")) for t in rows[:limit]]
    return private({"threads": await asyncio.to_thread(read)})


@router.get(THREADS + "/{thread_id}")
async def thread_read(thread_id: str, before: int = Query(0, ge=0), limit: int = Query(outside.LISTED, ge=1, le=outside.MAX_SHOWN),
                      who: dict = WHO, ctx: AppContext = CTX):
    thread = await _thread(ctx, thread_id, sync=True)
    messages, more = await asyncio.to_thread(lambda: outside.said(thread["messages"], before=before, limit=limit))
    return private({"note": outside.NOTE, "thread": await _shown(ctx, thread), "messages": messages, "before": messages[0]["id"] if more and messages else 0})


@router.get(THREADS + "/{thread_id}/wait")
async def thread_wait(request: Request, thread_id: str, after: int = Query(0, ge=0), seconds: float = Query(25, ge=0, le=outside.MAX_WAIT),
                      who: dict = WHO, ctx: AppContext = CTX):
    """What was said after the message `after` once its agent has finished, or how it is when the time ends. While he
    is asked something it goes on waiting: he may answer. No thread of the server waits with it."""
    await _thread(ctx, thread_id)
    until = time.monotonic() + seconds
    try:
        with ctx.outside.wait():
            while _at_work(ctx, thread_id) and time.monotonic() < until and not await request.is_disconnected():
                await asyncio.sleep(LOOK_EVERY)
    except Refused as exc:
        raise _no(ctx, exc.key, exc.status, **exc.words) from exc
    thread = await _thread(ctx, thread_id, sync=True)
    view = await _shown(ctx, thread)
    messages, _ = await asyncio.to_thread(lambda: outside.said(thread["messages"], after=after or _last_asked(thread)))
    return private({"note": outside.NOTE, "thread": view, "done": view["state"] not in ("working", "waits_for_owner"), "messages": messages})


def _last_asked(thread: dict[str, Any]) -> int:
    """The message before the last one that was not an answer, so that a wait with no number says the last exchange."""
    asked = max((m["id"] for m in thread["messages"] if m["role"] == "user"), default=0)
    return max(0, asked - 1)


# ------------------------------------------------------------------ what they do

async def _with(ctx: AppContext, body: dict[str, Any], key: str) -> tuple[str, str, str]:
    """(agent, model, effort): what was asked, else what that project (HX-68) or his new chats start with, else the last he used.
    Never how free: that is `outside.ceiling`."""
    prefs = await asyncio.to_thread(lambda: ctx.agent_prefs)
    own = (await asyncio.to_thread(projects.rows, ctx.settings.data_dir)).get(key, {})
    start, _ = await chats._start_with(ctx, prefs, own.get("start"))
    agent = str(body.get("agent") or start.get("agent") or await asyncio.to_thread(usual_agent, ctx))
    if agent not in CHAT_AGENTS:
        raise _no(ctx, "agent", 400, names=", ".join(CHAT_AGENTS))
    first = next((c for c in (start, prefs["chat"]) if c.get("agent") == agent), {})
    model = str(body.get("model") or first.get("model") or "")

    def usual() -> str:
        offered = ctx.offered_opencode() if agent == "opencode" else list(ctx.offered(agent))
        used = (t["model"] for t in ctx.chat_history.list_threads(limit=100) if t["agent"] == agent)
        return next((m for m in used if m in offered), offered[0] if offered else "")
    model = model or await asyncio.to_thread(usual)
    if agent == "opencode" and is_abliterated(model, (await asyncio.to_thread(ctx.models.overview, ctx.settings.lang))["models"]):
        raise _no(ctx, "abliterated", 403)
    return agent, model, str(body.get("effort") or ("" if body.get("model") else first.get("effort")) or "default")


def _theirs_at_work(ctx: AppContext) -> int:
    started = outside.starters(ctx.settings.data_dir)
    return sum(1 for c in ctx.agent_chats.open_chats() if c.alive and getattr(c, "_thread_id", "") in started and (c.busy or c.pending or helpers_running(c)))


@router.post(THREADS)
async def thread_start(request: Request, who: dict = WHO, ctx: AppContext = CTX):
    """{folder, text} and, if wanted, {title, agent, model, effort, copy}. How free it is comes from Settings."""
    body = await _sent(request, ctx)
    text, title = _text(ctx, body), " ".join(str(body.get("title") or "").split())[:outside.MAX_TITLE]
    await _from(ctx, request, who)
    place = await asyncio.to_thread(_place, ctx, body.get("folder"))
    if place is None or place.get("kind") in CLOSED_FOLDERS:
        raise _no(ctx, "folder" if place is None else "folder_kind", 400)
    agent, model, effort = await _with(ctx, body, place["key"])
    data, history = ctx.settings.data_dir, ctx.chat_history
    copy = chat = None
    try:
        with ctx.outside.start(who, lambda: _theirs_at_work(ctx)) as began:
            try:
                if body.get("copy") is True:
                    copy = await copies.make(ctx, place["key"], title or text[:80])
                mode, level = await asyncio.to_thread(outside.ceiling, data)
                chat = await chats.open_chat(ctx, {"agent": agent, "model": model, "effort": effort, "mode": mode, "asks": level,
                                                   "folder": copy["key"] if copy else place["key"]}, title=title)
                tid = chat._thread_id
                await asyncio.to_thread(began, tid)
                await asyncio.to_thread(chats._keep_asks, ctx, chat)        # again: now it is known whose it is
                await asyncio.to_thread(history.append_message, tid, "system", outside.started_line(who), meta=outside.STARTED)
                await chats.say(ctx, chat, {"text": text}, by=who["who"])
            except BaseException:
                await undo(ctx, chat, copy)
                raise
    except Refused as exc:
        raise _no(ctx, exc.key, exc.status, **exc.words) from exc
    _log.info("Another agent started a conversation (%s)", tid)
    thread = await _thread(ctx, tid)
    return JSONResponse({"thread": await _shown(ctx, thread), "after": 0, "queued": False}, status_code=201)


async def undo(ctx: AppContext, chat: Any, copy: dict[str, Any] | None) -> None:
    """A start that failed leaves nothing behind: neither an empty conversation nor a copy nobody asked to keep."""
    if chat is not None:
        await asyncio.to_thread(ctx.agent_chats.close, chat.id)
        await asyncio.to_thread(ctx.chat_history.delete_thread, chat._thread_id)
    if copy is not None:
        try:
            await asyncio.to_thread(chat_copies.check, ctx.settings.data_dir, copy["key"])          # HX-90: not with work in it
            await asyncio.to_thread(chat_copies.remove, ctx.settings.data_dir, copy["key"])
        except chat_copies.CopyError as exc:
            _log.warning("The copy of a conversation that did not start stays (%s)", exc.key)


async def _open(ctx: AppContext, thread: dict[str, Any], started: bool) -> Any:
    """The live conversation to write in, or a refusal: not one that is his alone now, nor a freer one."""
    data, tid = ctx.settings.data_dir, thread["id"]
    if await asyncio.to_thread(ctx.chat_history.stopped, tid):
        raise _no(ctx, "stopped")
    if thread["archived_at"]:
        raise _no(ctx, "archived")
    chat = ctx.agent_chats.for_thread(tid)
    if chat is None:
        kept = chat_rules.kept(str(thread.get("asks") or ""), thread["mode"]) or {}
        level = kept.get("level") or await asyncio.to_thread(own_settings.get, data, "chat_asks")       # what it opens with
        if await asyncio.to_thread(lambda: outside.too_free(data, mode=thread["mode"], level=level, rules=bool(kept.get("rules")), open_web=False, started=started)):
            raise _no(ctx, "free", 403)
        if await asyncio.to_thread(kept_waiting, data, tid) or ctx.chat_keeper is not None and ctx.chat_keeper.going_on(tid):
            raise _no(ctx, "his")
        try:
            chat = await asyncio.to_thread(revive, ctx, thread)
        except CannotRevive as exc:
            raise _no(ctx, "later" if exc.soon else "closed") from exc
    if await asyncio.to_thread(lambda: outside.too_free(data, mode=chat.mode, level=chat.level, rules=bool(chat.rules), open_web=bool(getattr(chat, "open_web", False)), started=started)):
        raise _no(ctx, "free", 403)
    goal = getattr(chat, "goal", None) or {}
    if goal.get("state") == "active" or getattr(chat, "resend_at", None) or getattr(chat, "_carry", "") or chat.queue_held and chat.queue:
        raise _no(ctx, "his")
    if sum(1 for q in list(chat.queue) if (q.get("flags") or {}).get("by")) >= outside.WAITING_EACH:
        raise _no(ctx, "queue", 429, n=outside.WAITING_EACH)
    return chat


@router.post(THREADS + "/{thread_id}/messages")
async def thread_send(request: Request, thread_id: str, who: dict = WHO, ctx: AppContext = CTX):
    """{text}: a turn of its own, or in the queue behind the one that runs. It never goes into a running turn."""
    text = _text(ctx, await _sent(request, ctx))
    thread = await _thread(ctx, thread_id, sync=True)
    await _from(ctx, request, who)
    if who.get("thread") == thread_id:
        raise _no(ctx, "itself")
    started = bool(await asyncio.to_thread(outside.started_by, ctx.settings.data_dir, thread_id))
    chat = await _open(ctx, thread, started)
    try:
        await asyncio.to_thread(ctx.outside.send, who, thread_id)
    except Refused as exc:
        raise _no(ctx, exc.key, exc.status, **exc.words) from exc
    outcome = await chats.say(ctx, chat, {"text": text}, by=who["who"])
    after = max((m["id"] for m in thread["messages"]), default=0)
    return JSONResponse({"thread": await _shown(ctx, await _thread(ctx, thread_id)), "after": after, "queued": outcome == "queued"}, status_code=202)


@router.post(THREADS + "/{thread_id}/stop")
async def thread_stop(request: Request, thread_id: str, who: dict = WHO, ctx: AppContext = CTX):
    """End the turn of a conversation that another agent started, and take back what waited in it. His own are his to stop."""
    await _thread(ctx, thread_id)
    await _from(ctx, request, who)
    if not await asyncio.to_thread(outside.started_by, ctx.settings.data_dir, thread_id):
        raise _no(ctx, "not_theirs", 403)
    chat = ctx.agent_chats.for_thread(thread_id)
    if chat is not None and (chat.busy or chat.queue):
        await chats.stop_turn(ctx, chat)
        await _take_back(chat)
    return private({"thread": await _shown(ctx, await _thread(ctx, thread_id, sync=True))})


async def _take_back(chat: Any) -> None:
    """The messages of other agents that wait in a conversation, out of it."""
    for item in [q["id"] for q in list(getattr(chat, "queue", ())) if (q.get("flags") or {}).get("by")]:
        with contextlib.suppress(QueueError):       # he took it out or sent it just now
            await asyncio.to_thread(chat.queue_remove, item)


async def turned_off(ctx: AppContext) -> None:
    """He turned it off: what other agents had started and is at work ends, and what they wrote and waits goes."""
    for chat in ctx.agent_chats.open_chats():
        await _take_back(chat)
    for tid in await asyncio.to_thread(outside.starters, ctx.settings.data_dir):
        chat = ctx.agent_chats.for_thread(tid)
        if chat is not None and (chat.busy or chat.queue):
            await chats.stop_turn(ctx, chat)
            await asyncio.to_thread(ctx.chat_history.stop, tid)


# ------------------------------------------------------------------ how to connect them (/settings)

def connect(name: str, *, python: str, data_dir: Path, windows: bool) -> dict[str, str]:
    """What he copies for a token called `name`: `keep`, which asks for the token, and one for each kind of client.
    No command carries the token. `python` in full: Huo's own is seldom on the PATH. With `-P`, because an agent starts
    this in the folder it works in, and `-m` alone would run a `baton` or a `json.py` that some repository has there."""
    more = ["--as", outside.slug(name), *([] if Path(data_dir) == Path.home() / ".baton" else ["--data-dir", str(data_dir)])]
    huo = ["-P", "-m", "baton"]
    server, quoted = [*huo, "mcp", *more], lambda words: " ".join(_quoted(w, windows) for w in words)
    # PowerShell runs a quoted path only after an "&"; one without spaces needs neither.
    first = "& " if windows and " " in python else ""
    return {"keep": first + quoted([python, *huo, "thread", "token", *more]),
            "claude-code": "claude mcp add --scope user huo -- " + quoted([python, *server]),
            "codex": "codex mcp add huo -- " + quoted([python, *server]),
            "gemini": json.dumps({"mcpServers": {"huo": {"command": python, "args": server}}}, indent=2, ensure_ascii=False),
            "opencode": json.dumps({"mcp": {"huo": {"type": "local", "command": [python, *server], "enabled": True}}}, indent=2, ensure_ascii=False),
            "terminal": first + quoted([python, *huo, "thread", "list", *more])}


def _quoted(word: str, windows: bool) -> str:
    return (f'"{word}"' if re.search(r"[\s&()]", word) else word) if windows else shlex.quote(word)
