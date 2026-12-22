"""HX-67: follow a pull request from a conversation (`baton/pull_watch.py` says what is news)."""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request

from .. import chat_files, chat_notify, pull_watch
from ..agent_chat import CHAT_AGENTS
from ..chat_documents import Document, save_for_agent, seen_path
from ..chat_kept import writing
from ..chat_revive import CannotRevive, revive
from ..github import GitHubError
from ..pulls import PullError, as_document
from ..secret_scrub import scrub
from .chat_list import close_of
from .deps import CTX, AppContext
from .pulls import ONE, private, refusal, sent
from .workers import _loop_call

_log = logging.getLogger(__name__)
router = APIRouter()
PULL = "/api/chat-threads/{thread_id}/pull"
AT_ONCE = 30                    # conversations looked at in one minute
CARDS = 20


# ------------------------------------------------------------------ the message for the agent

async def to_fix(ctx: AppContext, one: dict[str, Any]) -> dict[str, Any]:
    """{text, doc}: what he sends to have it fixed. How the failed checks end goes in the document, with what
    people wrote, as data."""
    logs: list[dict[str, str]] = []
    if one["checks"]["state"] == "failed" or any(c["state"] == "failed" for c in one["checks"]["items"]):
        try:
            logs = await asyncio.to_thread(ctx.hub.failed_logs, one["repo"], one["sha"])
        except (GitHubError, httpx.HTTPError) as exc:           # the names of the checks go all the same
            _log.info("The logs of a followed pull request could not be read (%s)", type(exc).__name__)
    t, what = ctx.t, f"{one['repo']}#{one['number']}"
    text = "\n\n".join([t["pw_fix"].format(what=what, url=one["url"]), t["pw_fix_fork" if one["fork"] else "pw_fix_branch"].format(branch=one["head"]), t["pw_fix_data"]])
    return {"text": text, "doc": as_document(one, [{"job": x["job"], "tail": scrub(x["tail"])} for x in logs])}


async def _tell(ctx: AppContext, row: dict[str, Any], one: dict[str, Any]) -> str:
    """Write to the agent by itself, as he let this conversation do: "sent", "wait" or "closed"."""
    tid = row["thread_id"]
    chat = ctx.agent_chats.for_thread(tid)
    # At work, waiting for a usage limit, or about to start again with what was said before (GN-46): later.
    if chat is not None and (chat.busy or getattr(chat, "resend_at", None) or getattr(chat, "_carry", "")):
        return "wait"
    if chat is None:
        thread = await asyncio.to_thread(ctx.chat_history.get_thread, tid)
        if thread is None:
            return "closed"
        try:
            chat = await asyncio.to_thread(revive, ctx, thread)
        except CannotRevive as exc:
            return "wait" if exc.soon else "closed"
    said = await to_fix(ctx, pull_watch.of_the_house(one))
    if not await asyncio.to_thread(pull_watch.claim, ctx.settings.data_dir, row):
        return "sent"                       # he turned it off meanwhile
    text = said["doc"]["text"]
    doc = Document(name=said["doc"]["name"], kind="text", text=text, size=len(text.encode("utf-8")))
    paths = await asyncio.to_thread(save_for_agent, Path(ctx.settings.data_dir) / "chat-uploads" / chat.id, [doc])
    files, note = [chat_files.entry(p) for p in paths], f"{ctx.t['pw_by_huo']}\n\n{said['text']}"
    refs = "\n".join(f"[Attached document: {seen_path(chat, p)}]" for p in paths)

    def send() -> None:
        with writing(chat):
            if chat.submit(f"{said['text']}\n\n{refs}", note=note, attachments=len(files), flags={"files": files}) == "started":
                ctx.chat_history.append_message(tid, "user", note, files=files)

    await asyncio.to_thread(send)
    return "sent"


# ------------------------------------------------------------------ looking

async def _say(ctx: AppContext, row: dict[str, Any], title: str, events: list[dict[str, Any]], asked: bool = False) -> None:
    """The card in the conversation and, when no page shows it (nor has he just `asked`), a notice like those of a
    finished answer."""
    tid = row["thread_id"]
    await asyncio.to_thread(ctx.chat_history.append_message, tid, "system", pull_watch.card(row["repo"], row["number"], title, events), meta=pull_watch.META)
    chat = ctx.agent_chats.for_thread(tid)
    if asked or chat is not None and chat_notify.watched(chat):
        return
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, tid)
    if thread:
        await asyncio.to_thread(ctx.notifier.notify_chat, {
            "kind": "pull", "thread_id": tid, "agent": thread["agent"], "folder": thread["folder_label"], "repo": row["repo"],
            "text": f"#{row['number']} {title}: {pull_watch.words(ctx.t, events)}"})


async def _hand(ctx: AppContext, row: dict[str, Any], one: dict[str, Any], now: float, asked: bool) -> None:
    data = ctx.settings.data_dir
    seen, events = pull_watch.news(row["seen"], one, now)
    over = pull_watch.ended(events)
    seen["owed"] = row["auto"] and not over and (seen["owed"] or bool(pull_watch.for_agent(one, events)))
    # Saved first: a stop in the middle loses one card, and never writes the same one twice.
    if not await asyncio.to_thread(pull_watch.save, data, row, seen, now):
        return
    if over:
        await asyncio.to_thread(pull_watch.stop, data, row["thread_id"])
    if events:
        await _say(ctx, row, one["title"], events, asked)
    if over and not asked:                  # HX-91; the one he asks about, he has open
        await close_of(ctx, row["thread_id"], row["repo"], {"number": row["number"], "ended": one["merged"] or one["closed"]})
    if not seen["owed"]:
        return
    outcome = await _tell(ctx, row, one)
    if outcome == "wait":
        return
    if outcome == "closed":
        await asyncio.to_thread(pull_watch.by_itself, data, row["thread_id"], False)
        await _say(ctx, row, one["title"], [{"kind": "asleep"}])
        return
    await asyncio.to_thread(pull_watch.save, data, row, {**seen, "owed": False}, now)
    left = await asyncio.to_thread(pull_watch.of, data, row["thread_id"])
    if left and left["told"] >= pull_watch.MOST:
        await _say(ctx, row, one["title"], [{"kind": "tired", "n": pull_watch.MOST}])


async def _missed(ctx: AppContext, row: dict[str, Any], exc: PullError, now: float) -> None:
    """GitHub says it is not there, or not for him. A network that fails is only a later look."""
    seen = {**row["seen"], "misses": row["seen"]["misses"] + (exc.status in (403, 404))}
    if await asyncio.to_thread(pull_watch.save, ctx.settings.data_dir, row, seen, now) and seen["misses"] >= pull_watch.MISSES:
        await asyncio.to_thread(pull_watch.stop, ctx.settings.data_dir, row["thread_id"])
        await _say(ctx, row, seen["title"], [{"kind": "lost"}])


async def look(ctx: AppContext, only: str = "") -> None:
    """One look at every pull request whose turn it is, or at that of one conversation when he asks."""
    now = time.time()
    rows = await asyncio.to_thread(pull_watch.every, ctx.settings.data_dir)
    rows = [r for r in rows if r["thread_id"] == only or not only and pull_watch.due(r, now)]
    groups: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for row in sorted(rows, key=lambda r: r["looked_at"])[:AT_ONCE]:
        groups.setdefault((row["repo"], row["number"]), []).append(row)
    for (repo, number), followers in groups.items():
        # What is left of GitHub's hour is kept for him: only his own press goes on.
        if not only and ctx.hub.rate.paused_until(background=True, resource="graphql"):
            return
        try:
            one = await ctx.pulls.one(repo, number, fresh=bool(only))
        except PullError as exc:
            for row in followers:
                await _missed(ctx, row, exc, now)
            if only:
                raise
            continue
        for row in followers:
            try:
                await _hand(ctx, row, one, now, bool(only))
            except Exception as exc:            # one conversation must not stop the others
                _log.warning("A followed pull request could not be told to its conversation (%s)", type(exc).__name__)


def tick(ctx: AppContext) -> None:
    """From the minute's tick, on its thread: the reading happens on the server's loop."""
    now = time.time()
    if not any(pull_watch.due(r, now) for r in pull_watch.every(ctx.settings.data_dir)):
        return
    going = _loop_call(ctx, look(ctx))
    try:
        going.result(timeout=170)
    except TimeoutError:
        going.cancel()
        raise


# ------------------------------------------------------------------ his presses

async def _thread(ctx: AppContext, thread_id: str) -> dict[str, Any]:
    thread = await asyncio.to_thread(ctx.chat_history.get_thread, thread_id)
    if thread is None or thread["agent"] not in CHAT_AGENTS:
        raise HTTPException(404, ctx.t["pw_err_thread"])
    return thread


async def _now(ctx: AppContext, thread_id: str) -> dict[str, Any]:
    """What its page shows: the one it follows, and the cards, for a page drawn before them."""
    thread, row = await _thread(ctx, thread_id), await asyncio.to_thread(pull_watch.of, ctx.settings.data_dir, thread_id)
    cards = [{"id": m["id"], "content": m["content"]} for m in thread["messages"] if m["meta"] == pull_watch.META][-CARDS:]
    if row is None:
        return {"pull": None, "cards": cards}
    seen = row["seen"]
    return {"pull": {"repo": row["repo"], "number": row["number"], "auto": row["auto"], "looked": row["looked_at"],
                     **{k: seen[k] for k in ("title", "url", "state", "fork", "counts", "conflicting")}}, "cards": cards}


@router.get(PULL)
async def pull_followed(thread_id: str, ctx: AppContext = CTX):
    return private(await _now(ctx, thread_id))


@router.post(PULL)
async def pull_follow(request: Request, thread_id: str, ctx: AppContext = CTX):
    """`do`: follow {repo, number}, stop, look now, or auto {on}."""
    body = await sent(request, ctx)
    await _thread(ctx, thread_id)
    do, data = body.get("do"), ctx.settings.data_dir
    try:
        if do == "follow":
            repo, number = body.get("repo"), body.get("number")
            if not isinstance(repo, str) or type(number) is not int:
                raise PullError("asked", 400)
            one = await ctx.pulls.one(repo, number, fresh=True)
            if one["kind"] != "pr":
                raise PullError("asked", 400)
            if one["state"] not in ("open", "draft"):
                raise HTTPException(409, ctx.t["pw_err_ended"])
            await asyncio.to_thread(pull_watch.follow, data, thread_id, one)
        elif do == "stop":
            await asyncio.to_thread(pull_watch.stop, data, thread_id)
        elif do == "look":
            await look(ctx, only=thread_id)
        elif do == "auto" and isinstance(body.get("on"), bool):
            row = await asyncio.to_thread(pull_watch.of, data, thread_id)
            if row and row["seen"]["fork"] and body["on"]:
                raise HTTPException(409, ctx.t["pw_err_fork"])
            if not row or not await asyncio.to_thread(pull_watch.by_itself, data, thread_id, body["on"]):
                raise HTTPException(409, ctx.t["pw_err_none"])
        else:
            raise PullError("asked", 400)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
    return private(await _now(ctx, thread_id))


@router.get(ONE + "/fix")
async def pull_fix(owner: str, name: str, number: int, ctx: AppContext = CTX):
    """What "Ask it to fix this" puts in his box: he reads it and sends it, or not."""
    try:
        one = await ctx.pulls.one(f"{owner}/{name}", number, fresh=True)
        if one["kind"] != "pr":
            raise PullError("asked", 400)
    except PullError as exc:
        raise refusal(ctx, exc) from exc
    return private(await to_fix(ctx, one))
