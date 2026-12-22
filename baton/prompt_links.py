"""Prompt links into chat (GN-168): `/chat?agent=…&folder=…&prompt=…` fills the composer.

Standard library only. The link only fills the box: nothing is sent, and the permission
mode is never part of a link. See docs/user/prompt-links.md.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

PROMPT_LIMIT = 2000        # what a link may put in the composer
TELEGRAM_LIMIT = 500       # failure reports keep their link short
AGENTS = ("claude-code", "codex", "gemini", "opencode", "local")


# HX-60: characters nobody sees but an agent reads: zero-width, direction, tags, fillers. An emoji's own
# joiner and variation mark stay.
_HIDDEN = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b\u200c\u200e\u200f\u202a-\u202e\u2060-\u206f\u3164\ufeff\uffa0\ufff9-\ufffb"
                     "\U000e0000-\U000e0fff]|(?<![\u2190-\u2bff\U0001f000-\U0001faff\ufe0f])\u200d")


def hidden_marks(text: str) -> int:
    """How many characters of a link nobody would see."""
    return len(_HIDDEN.findall(text or ""))


def clean_prompt(text: str, limit: int = PROMPT_LIMIT) -> str:
    """Drop control and invisible characters, trim, and cut at `limit` characters."""
    text = _HIDDEN.sub("", text or "")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text).replace("\r\n", "\n").strip()
    return text[:limit].rstrip()


def chat_href(prompt: str, *, agent: str = "", folder: str = "", base: str = "",
              limit: int = PROMPT_LIMIT) -> str:
    """The address of a chat with `prompt` in the composer (only known agents are kept)."""
    query: dict[str, str] = {}
    if agent in AGENTS:
        query["agent"] = agent
    if folder.strip():
        query["folder"] = folder.strip()[:300]
    query["prompt"] = clean_prompt(prompt, limit)
    return f"{base.rstrip('/')}/chat?{urlencode(query)}"
