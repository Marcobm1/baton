"""GN-164: "Fork from here" and "Ask aside".

**Fork from here.** Under an answer, the owner starts a new chat that knows the
conversation up to that answer and nothing after it. Baton:

1. creates a new thread for the same agent, in the same folder, with the same
   model, effort and mode, titled "<title> (fork)";
2. copies the saved messages up to and including that answer into it, so the page
   shows where it came from;
3. links the two with a line each ("Forked from …" / "Forked into …"), as GN-166's
   "Continue in…" does (`chat_continue.link_text`);
4. when the owner sends the first message in the fork, the agent gets the earlier
   conversation in one of two ways:

   - **natively**, when the answer was the last one of a Claude Code or Codex chat
     with a saved session and no turn was running: Claude starts with
     `--resume <session> --fork-session`, Codex with `thread/fork`. The new
     session has the whole context (tool output included) and the old one is left
     as it was. The session id is kept in a hidden line (`fork-session`);
   - **as text** otherwise (an earlier answer, another agent, no session, or the
     session lives in the other place: container or this computer):
     `chat_handover.forked()` of the copied messages goes before the first message,
     once.

   Checked on this computer (2026-12-08): Claude Code 2.1.331 has `--fork-session`
   (and a hidden `--resume-session-at <message id>` that Baton does not use: it
   would need the CLI's message ids, which Baton does not save); codex-cli 0.171.0
   has `thread/fork` with `lastTurnId` and `ephemeral`.

**Ask aside.** While a turn runs, a quick question goes to a read-only, throwaway
copy of the same Claude Code or Codex session, in a sheet beside the chat:

- Claude: `--resume <session> --fork-session --no-session-persistence
  --permission-mode plan`; Codex: `thread/fork` with `ephemeral: true`. Nothing is
  saved by the CLI, and nothing is written to Baton's history;
- read-only: every permission request is declined at once, without asking the
  owner (`READ_ONLY_REASON`). What the agent does without asking (reading,
  searching) still works. Codex keeps `approvalPolicy: "untrusted"` even where the
  chat runs with All permissions;
- "Add to chat" puts the last answer into the main composer as a quote (never sent
  by itself); "Close" ends the process, which deletes it.
"""

from __future__ import annotations

from typing import Any

from . import chat_continue

FROM_META = "forked-from"
TO_META = "forked-to"
SESSION_META = "fork-session"
BACK_META = "rewound-from"      # HX-22: the chat goes on from before one of his messages
COMPARED_META = "compared"      # HX-06: the chat goes on from an answer he chose (`chat_compare.py`)
METAS = (FROM_META, TO_META, SESSION_META, BACK_META, COMPARED_META)
NATIVE_AGENTS = ("claude-code", "codex")
ASIDE_AGENTS = NATIVE_AGENTS
FORK_SUFFIX = " (fork)"
READ_ONLY_REASON = "This is a read-only side question: Baton declines every action that needs permission."
# Saved lines that belong to the source chat only: its links, its limit card, Baton's own lines.
_LEFT_OUT = frozenset({*METAS, *chat_continue.METAS, "usage-limit", "went-on", "cut", "moved"})


class ForkError(RuntimeError):
    """The chat cannot be forked there. `key` names the translated text."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(key)
        self.key = key
        self.detail = detail


def _answer(m: dict[str, Any]) -> bool:
    return m.get("role") == "assistant" and bool(str(m.get("content") or "").strip())


def point(source: dict[str, Any] | None, message_id: Any, chat_agents: tuple[str, ...]) -> int:
    """The index in `source["messages"]` of the answer to fork from.

    `message_id` is a saved message's id; empty means the last answer (a live answer
    on the page has no id yet). Raises ForkError when it cannot be forked there."""
    if source is None:
        raise ForkError("fork_err_thread")
    if source.get("agent") not in chat_agents or not source.get("folder_key"):
        raise ForkError("fork_err_source")
    messages = source.get("messages") or []
    if message_id in (None, ""):
        for index in range(len(messages) - 1, -1, -1):
            if _answer(messages[index]):
                return index
        raise ForkError("fork_err_empty")
    for index, m in enumerate(messages):
        if str(m.get("id")) == str(message_id):
            if not _answer(m):
                raise ForkError("fork_err_point")
            return index
    raise ForkError("fork_err_point")


def copied(messages: list[dict[str, Any]], until: int) -> list[dict[str, Any]]:
    """The messages the fork starts with: up to and including `until`, without the
    source chat's own links and limit card."""
    return [{k: m.get(k) for k in ("role", "content", "reasoning", "meta", "tools")}
            for m in messages[:until + 1]
            if not (m.get("role") == "system" and m.get("meta") in _LEFT_OUT)]


def native_session(source: dict[str, Any], until: int, busy: bool) -> str:
    """The session to fork natively, or "" when the fork carries the conversation as text.

    Only from the last answer of a Claude Code or Codex chat whose session is saved and
    not in the middle of a turn: the CLI forks a whole session, never part of it."""
    if source.get("agent") not in NATIVE_AGENTS or busy:
        return ""
    messages = source.get("messages") or []
    if any(m.get("role") in ("user", "assistant") for m in messages[until + 1:]):
        return ""
    return str(source.get("session_id") or "")


def before_message(source: dict[str, Any] | None, message_id: Any, chat_agents: tuple[str, ...]) -> int:
    """HX-22: the index of one of his own messages, to go back to before it."""
    if source is None:
        raise ForkError("fork_err_thread")
    if source.get("agent") not in chat_agents or not source.get("folder_key"):
        raise ForkError("fork_err_source")
    for index, m in enumerate(source.get("messages") or []):
        if str(m.get("id")) == str(message_id) and m.get("role") == "user" and m.get("meta") in ("", "goal"):
            return index
    raise ForkError("rw_err_message")


def title(source_title: str) -> str:
    base = " ".join(str(source_title or "").split())
    base = base[:chat_continue.MAX_TITLE - len(FORK_SUFFIX)]
    return f"{base}{FORK_SUFFIX}" if base else FORK_SUFFIX.strip(" ()").capitalize()


def pending(thread: dict[str, Any] | None) -> dict[str, str] | None:
    """{"agent", "thread", "title", "session"} while a fork waits for its first message.

    The copied messages come before the link line; once the owner writes after it,
    the earlier conversation went with that message."""
    if not thread:
        return None
    link = None
    session = ""
    for m in thread.get("messages") or []:
        if m.get("role") == "system" and m.get("meta") == SESSION_META:
            session = str(m.get("content") or "").strip()
        elif m.get("role") == "system" and m.get("meta") in (FROM_META, BACK_META):
            link = chat_continue.parse_link(str(m.get("content") or ""))
        elif m.get("role") == "system" and m.get("meta") == COMPARED_META:
            # Asked in a new conversation, there is no chat it came from.
            link = link or {"agent": "", "thread": "", "title": ""}
        elif link is not None and m.get("role") == "user":
            return None
    if link is None:
        return None
    return {**link, "session": session}


def before_link(thread: dict[str, Any]) -> list[dict[str, Any]]:
    """The copied messages of a fork: what comes before its link line."""
    out: list[dict[str, Any]] = []
    for m in thread.get("messages") or []:
        if m.get("role") == "system" and m.get("meta") in (FROM_META, BACK_META, COMPARED_META):
            break
        out.append(m)
    return out


def check_aside(chat: Any) -> str:
    """The session an aside forks, or raise ForkError."""
    if chat is None:
        raise ForkError("fork_err_thread")
    if getattr(chat, "agent", "") not in ASIDE_AGENTS:
        raise ForkError("aside_err_agent")
    if getattr(chat, "read_only", False):
        raise ForkError("aside_err_nested")
    sid = str(getattr(chat, "session_id", "") or "")
    if not sid or not getattr(chat, "alive", False):
        raise ForkError("aside_err_session")
    return sid
