"""HX-89: the message of a merge without the lines agents sign with, when he asks for it in Settings.

Only the message that GitHub writes for the merge changes: the commits of the branch stay as they are. A line goes when it
is a credit from end to end, `Co-Authored-By:` with the address of a known agent or "Generated with <agent>"; a person, a line
that says something more and what is inside a block of code stay.
"""

from __future__ import annotations

import re

_ADDRESSES = frozenset((
    "noreply@anthropic.com", "claude@anthropic.com", "noreply@openai.com", "codex@openai.com", "cursoragent@cursor.com",
    "copilot@github.com", "noreply@opencode.ai", "gemini-cli@google.com", "noreply@aider.chat"))
_AGENTS = r"(?:claude(?: code)?|(?:openai )?codex|cursor|(?:github )?copilot|opencode|gemini(?: cli)?|antigravity|aider)"
# The accounts of agents on GitHub sign with a numbered address: "198982749+Copilot@users.noreply.github.com".
_BOT = re.compile(r"\d+\+(?:copilot|claude|openai-codex|cursoragent|gemini-code-assist)(?:\[bot\])?@users\.noreply\.github\.com", re.IGNORECASE)
_AUTHOR = re.compile(r"co-authored-by:\s*([^<>]*?)\s*<([^<>\s]+)>", re.IGNORECASE)
_MADE = re.compile(rf"(?:\U0001F916\s*)?(?:generated|made|written) (?:with|by) {_AGENTS}(?: \([^()]{{1,60}}\))?[.!]?", re.IGNORECASE)
_LINK = re.compile(r"\[([^\[\]\n]{1,80})\]\(https?://[^\s()]{1,300}\)")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")


def _credit(line: str) -> bool:
    text = re.sub(r"^[-*]\s+", "", line.strip())
    if len(text) > 400:
        return False
    who = _AUTHOR.fullmatch(text)
    if who:
        name, address = who[1].lower(), who[2].lower()
        # GitHub's own address is of people too: there the name decides.
        return address in _ADDRESSES or bool(_BOT.fullmatch(address)) or address == "noreply@github.com" and name in ("copilot", "github copilot")
    return bool(_MADE.fullmatch(_LINK.sub(r"\1", text)))


def without_credits(message: str) -> str:
    """`message` as it came when no line of it is a credit of an agent."""
    kept, fence, gone = [], "", False
    for line in message.replace("\r\n", "\n").split("\n"):
        mark = _FENCE.match(line)
        if mark and (not fence or mark[1].startswith(fence)):
            fence = "" if fence else mark[1]
        elif not fence and not line.startswith(("    ", "\t")) and _credit(line):
            gone = True
            continue
        kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip() if gone else message
