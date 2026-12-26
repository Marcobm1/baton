"""HX-25: the commands and skills an agent says it has, for the "/" menu of the message box.

Each agent lists its own, so Huo keeps no table of them: Claude Code in the answer to
`initialize`, Codex with `skills/list` and the ACP agents (OpenCode, Gemini) in
`available_commands_update`. The last list of each agent in each folder is kept, so the menu has
it before a conversation starts. A name and a line of help are kept, nothing else.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import db
from .agents import repo_key

log = logging.getLogger(__name__)

NAME = re.compile(r"^[A-Za-z0-9][\w:./-]{0,79}$")
MAX = 200
ABOUT = 160
# Huo has its own for these, and the agent's would leave the page out of step with the session.
OWN = {"clear", "compact", "debate", "exit", "login", "logout", "model", "quit", "resume"}


def clean(items: Any) -> list[dict[str, str]]:
    """[{"name", "about"}] from what an agent sent; anything odd is left out."""
    out: dict[str, dict[str, str]] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("enabled") is False:
            continue
        name = str(item.get("name") or "").lstrip("/$")
        if not NAME.match(name) or name.lower() in OWN:
            continue
        about = " ".join(str(item.get("shortDescription") or item.get("description") or "").split())
        out.setdefault(name, {"name": name, "about": about[:ABOUT - 1] + "…" if len(about) > ABOUT else about})
        if len(out) >= MAX:
            break
    return sorted(out.values(), key=lambda c: c["name"].lower())


class OfferedCommands:
    """What a conversation's agent offers. `on_commands` keeps it for the next ones."""

    offered: list[dict[str, str]] = []
    on_commands: Callable[[list[dict[str, str]]], None] | None = None

    def offer_commands(self, items: Any) -> None:
        self.offered = clean(items)
        if self.on_commands is not None:
            self.on_commands(self.offered)

    def is_command(self, text: str) -> bool:
        """`text` starts with one of its commands: it only works at the very start of a message."""
        name = text[1:].split(None, 1)[0] if text.startswith("/") and len(text) > 1 and not text[1].isspace() else ""
        return bool(name) and any(c["name"] == name for c in self.offered)


def _key(agent: str, folder_key: str) -> str:
    return f"chat-commands:{agent}:{repo_key(folder_key)}"


def keep(data_dir: Path, agent: str, folder_key: str, items: list[dict[str, str]]) -> None:
    db.set_meta_value(data_dir, _key(agent, folder_key), json.dumps(items, ensure_ascii=False))


def kept(data_dir: Path, agent: str, folder_key: str) -> list[dict[str, str]]:
    try:
        return clean([{"name": c["name"], "description": c["about"]}
                      for c in json.loads(db.meta_value(data_dir, _key(agent, folder_key), "[]"))])
    except (ValueError, TypeError, KeyError) as exc:
        log.warning("The kept commands of %s could not be read (%s)", agent, type(exc).__name__)
        return []
