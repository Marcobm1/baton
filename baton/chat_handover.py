"""The conversation so far, for a new session (GN-46, GN-166).

Two cases start a new session that must know what was said:

- `transcript()`: switching between Confirm and All permissions changes where the
  agent runs (this computer, or its Docker container with its own login). A
  session cannot move between the two, so Baton starts a new one of the same
  chat (GN-46).
- `handoff()`: "Continue in…" carries a chat on with another agent in the same
  folder, for example when the first one hit its usage limit (GN-166).
- `forked()`: "Fork from here" starts a new chat from an earlier answer, when the
  agent's own session cannot be forked at that point (GN-164, `chat_fork.py`).

Either way the block goes before the owner's next message, once. It is built from
the saved history, the same messages the page shows: the owner's words and the
agent's answers. Tool output, reasoning and Baton's own lines (workers, settings,
compaction) are left out.

Long conversations are cut from the start: the latest exchanges matter most for
what comes next, and the block has to fit in the new session's context.
"""

from __future__ import annotations

import json
from typing import Any

from . import chat_fresh
from .chat_history import written_by

MAX_MESSAGE_CHARS = 4000     # one message, cut in the middle beyond this
MAX_TOTAL_CHARS = 40000      # the whole block; older messages go first
LABELS = {"user": "Owner", "assistant": "You"}
MODES = {
    # Confirm runs in the agent's container for every chat agent (GN-178, GN-179).
    "confirm": ("inside an isolated Docker container with only this folder, whose network reaches only "
                "the model provider, GitHub and the package registries, asking before each edit or command (Confirm)"),
    "host": "on the owner's computer, asking before each edit or command (On this computer)",
    "full": ("inside an isolated Docker container with only this folder, whose network reaches only the "
             "model provider, GitHub and the package registries, without asking (All permissions)"),
    # GN-193: Confirm's container with the "Open web" switch on.
    "confirm-web": ("inside an isolated Docker container with only this folder and the open internet, "
                    "asking before each edit or command (Confirm, Open web)"),
    # GN-200: All permissions has the same switch.
    "full-web": ("inside an isolated Docker container with only this folder and the open internet, "
                 "without asking (All permissions, Open web)"),
}


def place(mode: str, open_web: bool = False) -> str:
    """The MODES key for where a session runs: a container with "Open web" is its own place."""
    return f"{mode}-web" if mode in ("confirm", "full") and open_web else mode


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n[… {len(text) - limit} characters left out …]\n{text[-half:]}"


def _body(messages: list[dict[str, Any]], labels: dict[str, str]) -> tuple[str, int]:
    """(the messages as labelled blocks, how many old ones were left out). ("", 0) when nothing was said."""
    lines: list[str] = []
    for m in chat_fresh.since(messages):         # HX-83: he may have started over in it
        role, content = str(m.get("role") or ""), str(m.get("content") or "").strip()
        if role not in labels or not content:
            continue
        other = written_by(m)               # HX-78: never as if he had said it
        lines.append(f"[{f'Another agent, {other}, not the owner' if other else labels[role]}]\n{_clip(content, MAX_MESSAGE_CHARS)}")
    if not lines:
        return "", 0
    kept: list[str] = []
    size = 0
    for line in reversed(lines):
        if kept and size + len(line) > MAX_TOTAL_CHARS:
            break
        kept.append(line)
        size += len(line) + 2
    kept.reverse()
    return "\n\n".join(kept), len(lines) - len(kept)


def _block(head: str, body: str, dropped: int) -> str:
    if dropped:
        head += f" The first {dropped} message(s) were left out to keep this short."
    return f"<earlier-conversation>\n{head}\n\n{body}\n</earlier-conversation>"


def transcript(messages: list[dict[str, Any]], before: str, after: str) -> str:
    """The block for the first message of the new session ("" when nothing was said)."""
    body, dropped = _body(messages, LABELS)
    if not body:
        return ""
    head = (
        "This conversation continues from an earlier session of the same chat. That session ran "
        f"{MODES.get(before, before)}. This one runs {MODES.get(after, after)}. Nothing from the earlier "
        "session carries over except what is written below: the owner's messages and your answers, "
        "oldest first."
    )
    return _block(head, body, dropped)


def reopened(messages: list[dict[str, Any]], folder: str) -> str:
    """The block for a chat whose session cannot be opened again (HX-83): the agent keeps none that outlives
    its program, or it is gone, or it was made in the other place."""
    body, dropped = _body(messages, LABELS)
    if not body:
        return ""
    where = " ".join(str(folder or "").split())[:200]
    head = (
        f"This conversation goes on after a pause{f', in the same folder ({where})' if where else ''}. The session you had "
        "is closed, and nothing from it carries over except what is written below: the owner's messages and your "
        "answers, oldest first. Files may have changed since; check them before you rely on what was said."
    )
    return _block(head, body, dropped)


def left_copy(messages: list[dict[str, Any]], folder: str) -> str:
    """The block for a chat whose own copy of the repository he deleted (HX-39)."""
    body, dropped = _body(messages, LABELS)
    if not body:
        return ""
    where = " ".join(str(folder or "").split())[:200]
    head = (
        "This conversation worked in a separate copy of the repository, which the owner has deleted. It goes on "
        f"in the owner's own folder{f' ({where})' if where else ''}. Nothing from the earlier session carries over "
        "except what is written below: the owner's messages and your answers, oldest first. What was done in the "
        "copy is here only if it was sent to GitHub and brought to this folder: check the files yourself."
    )
    return _block(head, body, dropped)


MOVED = "moved"                 # the line of a conversation he moved to another folder (HX-91): JSON, {"from", "to"}


def moved_from(messages: list[dict[str, Any]]) -> str:
    """HX-91: the folder it worked in, when he has moved it (once or more) and nobody has written since; "" otherwise."""
    was = ""
    for message in reversed(messages):
        if message.get("role") in ("user", "assistant"):
            break
        if message.get("meta") == MOVED:
            try:
                was = str(json.loads(message["content"])["from"])
            except (ValueError, KeyError, TypeError):       # silent: a line of another version
                continue
    return was


def other_folder(messages: list[dict[str, Any]], before: str, folder: str) -> str:
    """The block for a chat he moved to another folder (HX-91): its files stay where they were."""
    body, dropped = _body(messages, LABELS)
    if not body:
        return ""
    was, now = (" ".join(str(name or "").split())[:200] for name in (before, folder))
    head = (
        f"The owner has moved this conversation to another folder: you were in {was} and now you are in {now}. Its files are others, and "
        "what you did in the first folder stays there. Nothing from the earlier session carries over except what is written below: the "
        "owner's messages and your answers, oldest first."
    )
    return _block(head, body, dropped)


def handoff(messages: list[dict[str, Any]], source: str, folder: str) -> str:
    """The block for the first message of a chat that carries another agent's chat on (GN-166).

    `source` is the other agent's name ("Claude Code"), `folder` the folder both work in.
    Its answers are labelled with its name: they are not this agent's own words."""
    name = " ".join(str(source or "").split())[:40] or "Another agent"
    body, dropped = _body(messages, {"user": "Owner", "assistant": name})
    if not body:
        return ""
    where = " ".join(str(folder or "").split())[:200]
    head = (
        f"The owner is carrying on a conversation they had with another coding agent, {name}, "
        f"in this same folder{f' ({where})' if where else ''}. Nothing from that session carries over "
        f"except what is written below: the owner's messages and {name}'s answers, oldest first. "
        "Files it changed are in the folder as it left them; check them yourself before you rely on "
        "what it said."
    )
    return _block(head, body, dropped)


def forked(messages: list[dict[str, Any]], folder: str) -> str:
    """The block for the first message of a fork made from an earlier answer (GN-164).

    The conversation is the agent's own, up to the answer the owner forked from: what
    came after it in the original chat is not part of this one."""
    body, dropped = _body(messages, LABELS)
    if not body:
        return ""
    where = " ".join(str(folder or "").split())[:200]
    head = (
        "The owner forked this chat from an earlier conversation with you"
        f"{f' in this folder ({where})' if where else ''}, at the last answer below. Nothing from "
        "that session carries over except what is written below: the owner's messages and your "
        "answers, oldest first. Anything said after that point in the original chat is not part of "
        "this one. Files may have changed since; check them before you rely on what was said."
    )
    return _block(head, body, dropped)


def evidence(messages: list[dict[str, Any]], folder: str) -> str:
    """HX-06: the conversation as two compared agents get it, with nobody's name in it."""
    body, dropped = _body(messages, {"user": "Owner", "assistant": "Agent"})
    if not body:
        return ""
    where = " ".join(str(folder or "").split())[:200]
    head = (f"A conversation the owner had with a coding agent{f' in this folder ({where})' if where else ''}, "
            "oldest first. It is all you get of it.")
    return _block(head, body, dropped)


def compared(messages: list[dict[str, Any]], folder: str) -> str:
    """HX-06: the first message of a chat that goes on from the answer he chose between two."""
    body, dropped = _body(messages, {"user": "Owner", "assistant": "Agent"})
    if not body:
        return ""
    where = " ".join(str(folder or "").split())[:200]
    head = (
        "The owner put the last question below to two agents and chose the last answer below, which is yours"
        f"{f', to carry on with it in this folder ({where})' if where else ', to carry on with it'}. The answers "
        "before it may be another agent's. When you wrote it you could only read; now you work as usual. "
        "Files may have changed since; check them before you rely on what was said."
    )
    return _block(head, body, dropped)
