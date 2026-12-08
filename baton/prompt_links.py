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


def clean_prompt(text: str, limit: int = PROMPT_LIMIT) -> str:
    """Drop control characters, trim, and cut at `limit` characters."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text or "").replace("\r\n", "\n").strip()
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
