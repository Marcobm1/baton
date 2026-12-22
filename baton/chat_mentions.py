"""HX-53: what a message can bring from elsewhere in Huo, besides the files of its folder.

- another conversation, as a document: the agent gets its path and reads it if it needs it,
  so a long one does not fill the message;
- a pull request of the folder's repository, as its number, title and address in the text;
- another folder Huo knows, as its path.

A conversation is what was said in it. Steps, reasoning and tool output stay out: they are long,
and another agent does not need them.
"""

from __future__ import annotations

import time
from typing import Any

from .chat_documents import MAX_DOC_CHARS, Document, safe_name
from .chat_history import written_by

ROOM = MAX_DOC_CHARS - 2000         # what the document's own lines leave for the messages
FIRST = 6000                        # the first request always goes, up to this
LISTED = 6
_WHO = {"claude-code": "Claude Code", "codex": "Codex", "gemini": "Gemini", "opencode": "OpenCode", "local": "Local model"}


def _said(message: dict[str, Any], agent: str) -> str:
    other = written_by(message)              # HX-78
    who = f"Another agent ({other})" if other else "Owner" if message.get("role") == "user" else agent
    at = float(message.get("created_at") or 0)
    when = time.strftime(" · %Y-%m-%d %H:%M", time.localtime(at)) if at else ""
    return f"## {who}{when}\n\n{str(message.get('content') or '').strip()}\n"


def as_document(thread: dict[str, Any]) -> Document | None:
    """The conversation as Markdown, or None when nobody has said anything in it. One that does not
    fit keeps its first request and its end, and says how many messages are between them."""
    agent = _WHO.get(str(thread.get("agent")), str(thread.get("agent") or "Agent"))
    said = [_said(m, agent) for m in thread.get("messages") or []
            if m.get("role") in ("user", "assistant") and str(m.get("content") or "").strip()]
    if not said:
        return None
    title = " ".join(str(thread.get("title") or "").split()) or "Conversation"
    first = said[0] if len(said[0]) <= FIRST else said[0][:FIRST].rstrip() + "\n[… the rest of this message is not here]\n"
    room, last = ROOM - len(first), []
    for text in reversed(said[1:]):
        if len(text) > room:
            if not last:                # one answer longer than everything: its end is what counts
                last.append("[… the start of this message is not here]\n" + text[-room:])
            break
        last.append(text)
        room -= len(text)
    left = len(said) - 1 - len(last)
    gap = [f"[… {left} messages are not here]\n"] if left else []
    where = str(thread.get("folder_label") or thread.get("folder_key") or "")
    head = f"# {title}\n\nA conversation with {agent}{f' in {where}' if where else ''}, from Huo.\n"
    text = "\n".join([head, first, *gap, *reversed(last)]).strip()
    return Document(name=safe_name(title)[:60].rstrip(" .") + ".md", kind="text", text=text,
                    size=len(text.encode("utf-8")), truncated=bool(left))


def pulls(found: list[dict[str, Any]], repo: str, query: str) -> list[dict[str, Any]]:
    """The open pull requests that match: digits by number, words by title; the newest first."""
    query = query.strip().lower()
    if query.isdecimal():
        rows = [p for p in found if str(p["number"]).startswith(query)]
    else:
        rows = [p for p in found if all(word in str(p["title"]).lower() for word in query.split())]
    rows = sorted(rows, key=lambda p: p["number"], reverse=True)[:20]
    return [{"number": p["number"], "title": p["title"], "checks": p.get("checks") or "none",
             "url": f"https://github.com/{repo}/pull/{p['number']}"} for p in rows]
