"""HX-83: `/clear`, a new session of the agent inside the same conversation.

What was said stays on the page, above a line that says so; the agent starts again knowing none of it.
The line is a system message (`META`), and it is the only mark: whoever gathers what was said to hand it
to an agent (`chat_handover._body`) starts after the last one, so nothing from before it comes back when
the mode changes, the conversation goes on in another agent, or it is forked from a later answer.
"""

from __future__ import annotations

from typing import Any

META = "fresh"


def since(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What was said since the last line."""
    for index in range(len(messages) - 1, -1, -1):
        if messages[index].get("role") == "system" and messages[index].get("meta") == META:
            return messages[index + 1:]
    return messages


def _spoken(messages: list[dict[str, Any]]) -> bool:
    return any(m.get("role") in ("user", "assistant") for m in messages)


def waiting(thread: dict[str, Any] | None) -> bool:
    """Whether its line is there and nobody has written after it: what it was going to carry is not carried."""
    messages = (thread or {}).get("messages") or []
    after = since(messages)
    return len(after) < len(messages) and not _spoken(after)


def worth(thread: dict[str, Any] | None) -> bool:
    """Whether there is something to leave behind."""
    return _spoken(since((thread or {}).get("messages") or []))
