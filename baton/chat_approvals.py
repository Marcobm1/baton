"""Chat approvals waiting for the owner, for the "Needs attention" inbox (GN-83).

An agent chat in Confirm mode asks before it runs a command or edits a file.
The question used to reach only the chat page (and a Telegram reminder). Here
the projects page lists every question the server can still verify: it lives
in an open conversation's `pending` map, in memory. Nothing is stored, so a
restart (which ends the conversations) also empties the list.

Each question is checked again when its link is opened and when it is
answered: by then it may have been answered on another device, or expired
(its 10-minute timer denied it, the turn was stopped, the chat closed).

A question with options from Claude (GN-163) waits in the same map and is
listed the same way, with `kind` "question" instead of "approval".
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

AGENT_LABELS = {"opencode": "OpenCode", "gemini": "Gemini",
                "claude-code": "Claude Code", "codex": "Codex"}

PENDING, ANSWERED, EXPIRED = "pending", "answered", "expired"
# `permission_done` outcomes that mean the owner (here or on another device) answered:
# an approval allowed or denied, a question answered or skipped (GN-163).
_ANSWERED_OUTCOMES = frozenset({"allowed", "denied", "replied", "skipped"})
_ASKING_EVENTS = ("permission", "question")
WHOLE = 4000            # HX-127: longer than this, it is read in the conversation


def _asked(chat: Any, permission_id: str) -> dict:
    """The `permission` or `question` event that asked this (its title and kind)."""
    for ev in reversed(list(getattr(chat, "events", []))):
        if ev.get("type") in _ASKING_EVENTS and ev.get("id") == permission_id:
            return ev
    return {}


def thread_href(agent: str, thread_id: str) -> str:
    query = {"agent": agent, **({"thread": thread_id} if thread_id else {})}
    return "/chat?" + urlencode(query)


def pending(chats: list[Any], now: float | None = None) -> list[dict]:
    """Every unanswered question of the open conversations, the longest waiting first."""
    now = time.time() if now is None else now
    items: list[dict] = []
    for chat in chats:
        with chat.cond:
            if not chat.alive:
                continue
            waiting = [(pid, perm) for pid, perm in chat.pending.items() if perm.expires > now]
        thread_id = str(getattr(chat, "_thread_id", "") or "")
        for pid, perm in waiting:
            asked = _asked(chat, pid)
            items.append({
                "chat_id": chat.id,
                "id": pid,
                "thread_id": thread_id,
                "kind": "question" if asked.get("type") == "question" else "approval",
                "agent": chat.agent,
                "agent_label": AGENT_LABELS.get(chat.agent, chat.agent),
                "folder": chat.folder_label,
                "title": str(asked.get("title") or asked.get("kind") or ""),
                # HX-127: what is allowed with it, and whether that says all of it: not when it changes files or was cut.
                "what": (what := str(asked.get("command") or asked.get("input") or "")),
                "whole": bool(what and asked.get("type") != "question" and asked.get("can_allow", True) and not asked.get("diffs") and len(what) < WHOLE),
                "since": perm.created,
                "waiting": max(0.0, now - perm.created),
                "expires": perm.expires,
                "href": "/approvals/{}/{}?{}".format(
                    chat.id, pid, urlencode({"agent": chat.agent, "thread": thread_id})),
            })
    return sorted(items, key=lambda item: item["since"])


def needs_key(asked: dict) -> str:
    """The name of one of `pending`, for "Needs you" and the inbox."""
    return re.sub(r"\s", "_", f"chat-{asked['thread_id'] or asked['chat_id']}:ask-{asked['id']}")


def needs_items(chats: list[Any], titles: Callable[[list[str]], dict[str, str]],
                labels: dict[str, str]) -> list[dict[str, str]]:
    """The same questions as "Needs you" items ({key, href, title}), the longest waiting first
    (HX-12). The title is the conversation's name and never the command: read-only tokens and
    a toast over any page show it. An answer, here or on Telegram, empties `pending` and with
    it the item, so nothing can be resolved twice."""
    asked = pending(chats)
    names = titles([x["thread_id"] for x in asked if x["thread_id"]]) if asked else {}
    return [{"key": needs_key(x),
             "href": x["href"],
             "title": f"{labels[x['kind']]}: {names.get(x['thread_id']) or x['agent_label']}"} for x in asked]


def state(chat: Any | None, permission_id: str, now: float | None = None) -> str:
    """Whether a question can still be answered: pending, answered or expired.

    A closed or vanished conversation can no longer take an answer, so its
    questions count as expired even if nobody saw how they ended.
    """
    now = time.time() if now is None else now
    if chat is None:
        return EXPIRED
    with chat.cond:
        perm = chat.pending.get(permission_id) if chat.alive else None
        events = list(chat.events)
    if perm is not None and perm.expires > now:
        return PENDING
    return ANSWERED if answered(_outcome(events, permission_id)) else EXPIRED


def answered(outcome: str) -> bool:
    """Whether a `permission_done` outcome means the owner answered (not a timer or a stop)."""
    return outcome in _ANSWERED_OUTCOMES


def _outcome(events: list[dict], permission_id: str) -> str:
    for ev in reversed(events):
        if ev.get("type") == "permission_done" and ev.get("id") == permission_id:
            return str(ev.get("outcome") or "")
    return ""


def outcome(chat: Any | None, permission_id: str) -> str:
    """How a question ended ("allowed", "timeout", "cancelled", ...), or "" if not recorded."""
    if chat is None:
        return ""
    with chat.cond:
        events = list(chat.events)
    return _outcome(events, permission_id)
