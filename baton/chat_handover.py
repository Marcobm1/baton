"""The conversation so far, for a new session of the same chat (GN-46).

Switching between Confirm and All permissions changes where the agent runs: on
this computer, or in its Docker container with its own login. A session cannot
move between the two, so Baton starts a new one and gives it what was said, as a
block before the owner's next message. It is built from the saved history, the
same messages the page shows: the owner's words and the agent's answers. Tool
output, reasoning and Baton's own lines (workers, settings, compaction) are left
out.

Long conversations are cut from the start: the latest exchanges matter most for
what comes next, and the block has to fit in the new session's context.
"""

from __future__ import annotations

from typing import Any

MAX_MESSAGE_CHARS = 4000     # one message, cut in the middle beyond this
MAX_TOTAL_CHARS = 40000      # the whole block; older messages go first
LABELS = {"user": "Owner", "assistant": "You"}
MODES = {
    # Where Confirm runs depends on the agent (GN-178: Claude Code and Codex in their
    # container; Gemini and OpenCode still on the owner's computer until GN-179).
    "confirm": "asking before each edit or command (Confirm)",
    "host": "on the owner's computer, asking before each edit or command (On this computer)",
    "full": "inside an isolated Docker container with only this folder, without asking (All permissions)",
}


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n[… {len(text) - limit} characters left out …]\n{text[-half:]}"


def transcript(messages: list[dict[str, Any]], before: str, after: str) -> str:
    """The block for the first message of the new session ("" when nothing was said)."""
    lines: list[str] = []
    for m in messages:
        role, content = str(m.get("role") or ""), str(m.get("content") or "").strip()
        if role not in LABELS or not content:
            continue
        lines.append(f"[{LABELS[role]}]\n{_clip(content, MAX_MESSAGE_CHARS)}")
    if not lines:
        return ""
    kept: list[str] = []
    size = 0
    for line in reversed(lines):
        if kept and size + len(line) > MAX_TOTAL_CHARS:
            break
        kept.append(line)
        size += len(line) + 2
    kept.reverse()
    dropped = len(lines) - len(kept)
    head = (
        "This conversation continues from an earlier session of the same chat. That session ran "
        f"{MODES.get(before, before)}. This one runs {MODES.get(after, after)}. Nothing from the earlier "
        "session carries over except what is written below: the owner's messages and your answers, "
        "oldest first."
    )
    if dropped:
        head += f" The first {dropped} message(s) were left out to keep this short."
    body = "\n\n".join(kept)
    return f"<earlier-conversation>\n{head}\n\n{body}\n</earlier-conversation>"
