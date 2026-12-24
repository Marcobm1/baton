"""The inbox: what waits for him, what finished and what his helpers found, in one list (HX-127).

Nothing is kept here. Each thing is read from where it already lives (the conversations, the tasks, the debates, the proposals
of the helpers, the questions that are open), so it cannot say something else than its own page does. What is new and what he
put off is of `marks.py`, one state for all his devices.

- **What waits for him** stays until it is answered, seen or not: reading a question does not answer it.
- **The rest** is new until he sees it, here or on its own page, and leaves the list after two weeks.
- What still works is not here: the list of conversations and Tasks already say it.

The idea is of Orca's Activity inbox (github.com/stablyai/orca, MIT, Copyright (c) 2026 Lovecast Inc.); no code of it is used.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from . import chat_approvals, task_card, worker_requests
from .marks import Seen
from .task_card import AGENT_MARKS

RECENT = 14 * 86400
MOST = 80
ASKS, DONE, FAILED, LIMIT, IDEA = "asks", "done", "failed", "limit", "idea"
SIGNS = {ASKS: "circle-help", DONE: "circle-check", FAILED: "circle-alert", LIMIT: "clock", IDEA: "spark"}


@dataclass(frozen=True)
class Item:
    key: str                    # the name of its mark (`marks.py`)
    state: str                  # ASKS, DONE...: its colour
    word: str                   # and how it is said
    title: str
    href: str
    at: float
    where: str = ""             # its project or folder, or the helper that found it
    text: str = ""              # a line of what it says
    agent: str = ""
    face: str = ""              # the picture of a helper
    new: bool = False
    away: bool = False          # he put it off
    later: bool = False         # he can
    urgent: bool = False        # it runs out by itself
    ask: dict[str, Any] = field(default_factory=dict)       # what can be answered in the row
    glyph: str = ""             # the drawing of its word, when it is not the one of its state

    @property
    def sign(self) -> str:
        return self.glyph or SIGNS[self.state]

    @property
    def waits(self) -> bool:
        return self.state == ASKS

    @property
    def mark(self) -> str:
        return AGENT_MARKS.get(self.agent, "")


def short(label: str) -> str:
    """"owner/repo" as its page says it."""
    return label.rsplit("/", 1)[-1]


def _asks(seen: Seen, key: str, **more: Any) -> Item:
    # One that waits is new until he sees it, however old it is.
    return Item(key=key, state=ASKS, new=not seen.met(key), away=seen.away(key), **more)


def of_questions(asked: Iterable[Mapping[str, Any]], names: Mapping[str, str], seen: Seen, t: Mapping[str, str]) -> list[Item]:
    """The permissions and questions of the conversations at work (`chat_approvals.pending`). A permission is answered in the
    row only when all that it allows is on it; the changes of a file are read in the conversation."""
    return [_asks(seen, chat_approvals.needs_key(x), word=t["needs_ask_" + x["kind"]], title=names.get(x["thread_id"]) or x["agent_label"], href=x["href"], at=x["since"],
                  where=short(x["folder"]), text=x["title"], agent=x["agent"], urgent=True, glyph="shield-alert" if x["kind"] == "approval" else "", ask={"chat": x["chat_id"], "id": x["id"], "what": x["what"]} if x["whole"] else {})
            for x in asked]


def of_requests(rows: Iterable[Mapping[str, Any]], seen: Seen, t: Mapping[str, str]) -> list[Item]:
    """A worker an agent asks for (AO-08)."""
    return [_asks(seen, worker_requests.needs_key(r), word=t["wreq_needs"], title=str(r["what"]), href=chat_approvals.thread_href(str(r.get("thread_agent") or ""), r["thread_id"]),
                  at=float(r["created_at"] or 0), where=str(r.get("thread_title") or ""), agent=str(r.get("thread_agent") or ""), later=True)
            for r in rows]


def of_flows(items: Iterable[Mapping[str, str]], times: Mapping[str, float], seen: Seen) -> list[Item]:
    """A workflow that asks, or that stopped for him."""
    out = []
    for one in items:
        word, _, name = one["title"].partition(": ")
        out.append(_asks(seen, one["key"], word=word, title=name or word, href=one["href"], at=times.get(one["key"].partition(":")[0], 0.0), later=True))
    return out


def of_waiting_tasks(tasks: Iterable[Any], seen: Seen, t: Mapping[str, str]) -> list[Item]:
    out = []
    for x in tasks:
        key = task_card.needs_owner_key(x)
        if key:
            kind = key.rpartition(":")[2]
            word = t["ib_pull"] if kind == "pr" else t["needs_ask_question"] if kind.startswith("ask-") else t["ib_plan"] if kind.startswith("plan-") else t["your_turn"]
            out.append(_asks(seen, key, word=word, title=x.title, href=f"/tasks/{x.id}", at=task_card.waiting_since(x), where=short(x.repo), agent="cloud" if x.where == "cloud" else x.agent, later=True, glyph="pr" if kind == "pr" else ""))
    return out


def of_chats(rows: Iterable[Mapping[str, Any]], faces: Mapping[str, tuple[str, str]], seen: Seen, t: Mapping[str, str], after: float) -> list[Item]:
    """What a conversation answered, or how it failed. `rows`: as the list of conversations has them, so both say the same."""
    out = []
    for r in rows:
        state, ended = r["state"], float(r.get("answered_at") or 0)
        if state in ("failed", "limit"):
            ended = float(r["updated_at"])
        elif state or r.get("at_work") or not ended:
            continue                                    # it works, it waits for something it began, or it asks
        if ended < after:
            continue
        key, helper = "chat:" + r["id"], faces.get(r.get("aide_id") or "")
        kind = {"failed": FAILED, "limit": LIMIT}.get(state, DONE)
        out.append(Item(key=key, state=kind, word=t["chat_word_" + (state or "done")], title=r["title"] or t["chat_untitled"], href=f"/chat?agent={r['agent']}&thread={r['id']}", at=ended,
                        where=helper[0] if helper else short(r["folder_label"] or ""), agent=r["agent"], face=helper[1] if helper else "", new=seen.new(key, ended)))
    return out


def of_tasks(tasks: Iterable[Any], seen: Seen, t: Mapping[str, str]) -> list[Item]:
    """The ones that ended and wait for nobody."""
    out = []
    for x in tasks:
        if task_card.needs_owner(x) or not x.finished_at:
            continue
        failed = x.status == "failed"
        key, why = f"{x.id}:{'failed' if failed else 'done'}", task_card.failure_kind(x.message) if failed else ""
        out.append(Item(key=key, state=FAILED if failed else DONE, word=t["fail_" + why] if why else t["chat_word_failed" if failed else "chat_word_done"], title=x.title, href=f"/tasks/{x.id}", at=x.finished_at,
                        where=short(x.repo), text=("" if why else (x.message or "").strip().partition("\n")[0][:200]) if failed else task_card.summary_line(x.summary), agent="cloud" if x.where == "cloud" else x.agent,
                        new=not seen.away(key) and seen.new(key, x.finished_at)))
    return out


def of_debates(rows: Iterable[Mapping[str, Any]], seen: Seen, t: Mapping[str, str], after: float) -> list[Item]:
    return [Item(key=(key := f"hall:{r['id']}"), state=FAILED if r["status"] == "failed" else DONE, word=t["chat_word_failed" if r["status"] == "failed" else "chat_word_done"], title=r["topic"], href=f"/townhall/{r['id']}",
                 at=r["finished_at"], where=t["townhall_nav"], text=" ".join((r["summary"] or "").split())[:200], new=seen.new(key, r["finished_at"]))
            for r in rows if r["status"] in ("completed", "failed") and (r["finished_at"] or 0) >= after]


def of_looks(rows: Iterable[Mapping[str, Any]], faces: Mapping[str, tuple[str, str]], seen: Seen, t: Mapping[str, str]) -> list[Item]:
    """What the helpers propose, until he decides."""
    out = []
    for r in rows:
        if (helper := faces.get(r["aide_id"])) is not None:
            key = f"look:{r['id']}"
            out.append(Item(key=key, state=IDEA, word=t["ib_idea"], title=r["title"], href=f"/helpers?id={r['aide_id']}", at=r["at"], where=helper[0], text=r["why"], face=helper[1], new=seen.new(key, r["at"]),
                            ask={"aide": r["aide_id"], "proposal": r["id"]}))
    return out


def in_order(items: Iterable[Item]) -> list[Item]:
    """What waits for him first, and of that what runs out; the rest from the last one."""
    found = sorted(items, key=lambda x: (not x.waits, not x.urgent, -x.at))
    waits = [x for x in found if x.waits]
    return waits + [x for x in found if not x.waits][:MOST]


def count(items: Iterable[Item]) -> int:
    return sum(x.new and not x.away for x in items)


def by_day(items: Iterable[Item], now: float) -> list[tuple[str, list[Item]]]:
    """(name of the group, its rows): "waits", "today", "yesterday", "earlier". By the days of this PC, as the times of Tasks."""
    today = dt.datetime.fromtimestamp(now).date()
    groups: dict[str, list[Item]] = {}
    for x in items:
        days = (today - dt.datetime.fromtimestamp(max(x.at, 86400.0)).date()).days
        groups.setdefault("waits" if x.waits else "today" if days <= 0 else "yesterday" if days == 1 else "earlier", []).append(x)
    return list(groups.items())
