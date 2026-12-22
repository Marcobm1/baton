"""GN-166: "Continue in…" carries a chat on with another agent in the same folder.

Until now the usage-limit card's "Switch to Codex" opened an empty Codex chat with
the owner's last message as a draft: the new agent knew nothing of what came before.
Now the owner picks another agent (from the ⋯ menu or that card) and Baton:

1. creates a new thread for that agent, in the same folder, with the same title;
2. writes a line in each thread linking to the other, so either one leads back
   ("Continued in Codex →" / "Continued from Claude Code →");
3. when the owner sends the first message in the new thread, puts
   `chat_handover.handoff()` before it: the earlier conversation, built from the
   source thread's saved messages at that moment, once.

Nothing is sent to an agent by Baton itself: the owner still writes and sends the
first message, and picks the model, effort and permission mode as for any chat.
The targets are ranked by quota left (`next_step.rank_agents`), and one whose quota
is used up is left out, as on the usage-limit card.

The links are system messages with a meta (`continued-from` / `continued-to`) and
"<agent> <thread id> <title>" as content, so no new column is needed and a deleted
thread simply leaves a link that opens nothing. Only the server writes them.
"""

from __future__ import annotations

import re
from typing import Any

from . import chat_fresh, next_step
from .agents import AGENTS, FOLDER_AGENTS, FOLDER_PREFIX

FROM_META = "continued-from"
TO_META = "continued-to"
METAS = (FROM_META, TO_META)
_THREAD_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_TITLE = 120


class ContinueError(RuntimeError):
    """The chat cannot be carried on there. `key` names the translated text."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(key)
        self.key = key
        self.detail = detail


def link_text(agent: str, thread_id: str, title: str) -> str:
    """The content of a link line: "<agent> <thread id> <title>"."""
    clean = " ".join(str(title or "").split())[:MAX_TITLE]
    return f"{agent} {thread_id} {clean}".strip()


def parse_link(content: str) -> dict[str, str] | None:
    """{"agent", "thread", "title"} from a link line, or None when it is not one."""
    parts = str(content or "").split(" ", 2)
    if len(parts) < 2 or parts[0] not in AGENTS or not _THREAD_ID.match(parts[1]):
        return None
    return {"agent": parts[0], "thread": parts[1], "title": parts[2] if len(parts) > 2 else ""}


def source_link(thread: dict[str, Any] | None) -> dict[str, str] | None:
    """The thread this one carries on, while the handoff is still to be sent.

    Only before the owner's first message here: once something was said in this
    thread, the earlier conversation went with it (or the owner moved on)."""
    if not thread:
        return None
    link = None
    for m in thread.get("messages") or []:
        if m.get("role") == "user":
            return None
        if m.get("role") == "system" and m.get("meta") == FROM_META:
            link = parse_link(str(m.get("content") or ""))
    return link


def origin(thread: dict[str, Any] | None) -> dict[str, str] | None:
    """The thread this one carries on, whatever was said since (HX-83): one that has to be told again what
    was said is told that too. Not after he started over."""
    return next((parse_link(str(m.get("content") or "")) for m in chat_fresh.since((thread or {}).get("messages") or [])
                 if m.get("role") == "system" and m.get("meta") == FROM_META), None)


def allowed_agents(folder_key: str) -> tuple[str, ...]:
    """The chat agents that may work in this folder: a work folder takes only the agents
    that may run there without a review (as for workers and tasks)."""
    if str(folder_key or "").startswith(FOLDER_PREFIX):
        return FOLDER_AGENTS
    return tuple(next_step.QUOTA_PROVIDER)


def targets(source_agent: str, folder_key: str, available: dict[str, str],
            windows: list[dict], prefs: dict | None = None) -> list[dict[str, Any]]:
    """Where this chat can go on, most quota left first: [{"agent", "label", "left"}].

    `available` is {agent: "" when installed, else why not}; `windows` are
    `quotas.all_windows()` views. An agent whose quota is used up is left out."""
    allowed = allowed_agents(folder_key)
    return [{**a, "label": AGENTS.get(a["agent"], a["agent"])}
            for a in next_step.rank_agents(source_agent, available, windows, prefs) if a["agent"] in allowed]


def check(source: dict[str, Any] | None, target_agent: str, chat_agents: tuple[str, ...]) -> None:
    """Raise ContinueError when `source` cannot be carried on with `target_agent`."""
    if source is None:
        raise ContinueError("cont_err_thread")
    if source.get("agent") not in chat_agents or not source.get("folder_key"):
        raise ContinueError("cont_err_source")
    if target_agent not in chat_agents or target_agent == source.get("agent"):
        raise ContinueError("cont_err_agent")
    if target_agent not in allowed_agents(str(source.get("folder_key") or "")):
        raise ContinueError("cont_err_folder")
    if not any(m.get("role") in ("user", "assistant") and str(m.get("content") or "").strip()
               for m in chat_fresh.since(source.get("messages") or [])):
        raise ContinueError("cont_err_empty")
