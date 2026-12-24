"""The page of the inbox (HX-127): gathers what `inbox.py` puts in one list. It decides nothing by itself: a permission is
answered, a proposal dismissed and a thing put off or marked as read by the same calls their own pages use."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .. import aide_looks, aides, chat_approvals, flow_runs, inbox, marks, worker_requests
from ..task_card import relative_time
from . import chat as chats, workspace
from .deps import CTX, AppContext

log = logging.getLogger("baton.inbox")
router = APIRouter()
CHATS, DEBATES, WORDS = 100, 30, 200
AGE = 20.0


def gather(ctx: AppContext, now: float) -> list[inbox.Item]:
    """All of it, read from where each thing lives."""
    t, folder, open_chats = ctx.t, ctx.settings.data_dir, ctx.agent_chats.open_chats()
    seen, after = marks.seen(folder, now), now - inbox.RECENT
    faces = {a.id: (a.name, a.icon) for a in aides.every(folder)}
    asked = chat_approvals.pending(open_chats, now)
    names = ctx.chat_history.titles([x["thread_id"] for x in asked if x["thread_id"]]) if asked else {}
    found = inbox.of_questions(asked, names, seen, t)
    found += inbox.of_requests(worker_requests.waiting(folder), seen, t)
    found += inbox.of_flows(flow_runs.needs_items(ctx.flows, t), {run.id: run.changed_at for run in ctx.flows.waiting()}, seen)
    found += inbox.of_waiting_tasks(ctx.store.maybe_waiting_on_owner(), seen, t)
    # What he put away, put off or said that is done is not brought back here.
    found += inbox.of_chats(chats._list_threads(ctx, limit=CHATS), faces, seen, t, after)
    found += inbox.of_tasks(ctx.store.ended_since(after), seen, t)
    found += inbox.of_debates(ctx.townhall.store.list_sessions(limit=DEBATES), seen, t, after)
    found += inbox.of_looks(aide_looks.waiting(folder), faces, seen, t)
    return inbox.in_order(found)


def fresh(ctx: AppContext) -> int:
    """How many are new, for the dot that every page carries. Counted again when something of it changed, by the same signs
    that tell the pages (`workspace.revisions`), and every AGE for what has none: debates, proposals and what time brings back."""
    now = time.time()
    try:
        asked = tuple((x["chat_id"], x["id"]) for x in chat_approvals.pending(ctx.agent_chats.open_chats(), now))
        at_work = tuple((c.id, bool(c.busy)) for c in ctx.agent_chats.open_chats())
        signs = (sorted(workspace.revisions(ctx.settings.data_dir).items()), asked, at_work)
        kept = ctx.inbox_kept
        if kept is None or kept[0] != signs or not 0 <= now - kept[1] < AGE:
            ctx.inbox_kept = kept = (signs, now, inbox.count(gather(ctx, now)))
        return kept[2]
    except Exception as exc:                        # the dot must not break a page
        log.warning("Inbox: could not count what is new (%s)", type(exc).__name__)
        return 0


def _row(ctx: AppContext, item: inbox.Item, now: float) -> dict[str, Any]:
    text = item.text
    if not text and item.key.startswith("chat:") and (said := ctx.chat_history.last_words(item.key[5:], WORDS)) and said["role"] == "assistant":
        text = said["text"]
    return {"it": item, "text": text, "when": relative_time(item.at, now, ctx.t), "age": int(max(0, now - item.at)), "iso": dt.datetime.fromtimestamp(item.at, dt.timezone.utc).isoformat(timespec="seconds")}


@router.get("/inbox", response_class=HTMLResponse)
async def inbox_page(request: Request, show: str = "", ctx: AppContext = CTX):
    """What waits for him and what is new; `show=all`, what he has seen too."""
    now, everything = time.time(), show == "all"

    def read() -> tuple[list[tuple[str, list[dict[str, Any]]]], int]:
        found = gather(ctx, now)
        shown = [x for x in found if everything or x.waits or x.new]
        return [(name, [_row(ctx, x, now) for x in rows]) for name, rows in inbox.by_day(shown, now)], inbox.count(found)

    groups, new = await asyncio.to_thread(read)
    return ctx.page(request, "inbox.html", "inbox", groups=groups, new=new, everything=everything)
