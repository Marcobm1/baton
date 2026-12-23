"""HX-102: the last list of models each agent gave, kept in the data folder.

A list comes from the agent's own program, and that takes seconds: four for Claude Code, three for OpenCode. It lived in
memory only, so the first page after every start waited for all of them (8 s for "New task" on the owner's PC), and Huo
starts again with each update. Now a start begins with the lists of the last time: a page shows them at once, and they
are read again behind it (`task_models.catalog`, `agents.opencode_models`). They hold names of models and nothing else.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

from . import db

KEY = "model_lists"
CLIS = ("claude-code", "codex", "gemini")       # {model: {"label", "efforts", "fast"}}; OpenCode's is a plain list
_NAME = re.compile(r"[A-Za-z0-9][\w./:-]{0,199}")
_where: Path | None = None
_kept: dict[str, Any] = {}
_lock = threading.Lock()


def _clean(raw: Any) -> dict[str, Any]:
    """What was kept, with only what has the shape of a list."""
    if not isinstance(raw, dict):
        return {}
    found: dict[str, Any] = {}
    for agent in CLIS:
        models = raw.get(agent)
        good = {name: {"label": str(m.get("label") or name), "efforts": [e for e in m.get("efforts") or [] if isinstance(e, str)],
                       **({"fast": True} if m.get("fast") is True else {})}
                for name, m in models.items() if _NAME.fullmatch(name) and isinstance(m, dict)} if isinstance(models, dict) else {}
        if good:
            found[agent] = good
    names = raw.get("opencode")
    if isinstance(names, list) and (good_names := [n for n in names if isinstance(n, str) and _NAME.fullmatch(n)]):
        found["opencode"] = good_names
    return found


def begin(data_dir: Path) -> dict[str, Any]:
    """The lists of the last time, and from now on the new ones are kept there."""
    global _where, _kept
    try:
        raw = json.loads(db.meta_value(data_dir, KEY) or "{}")
    except ValueError:
        raw = {}                                 # silent: they are read again, as the first time
    with _lock:
        _where, _kept = Path(data_dir), _clean(raw)
        return dict(_kept)


def keep(agent: str, models: Any) -> None:
    """The list `agent` has just given. An empty one is a program that did not answer, and keeps the one before."""
    with _lock:
        if _where is None or not models or _kept.get(agent) == models:
            return
        _kept[agent] = models
        try:
            db.set_meta_value(_where, KEY, json.dumps(_kept, ensure_ascii=False))
        except (OSError, sqlite3.Error) as error:
            logging.getLogger(__name__).warning("Could not keep the list of models of %s (%s)", agent, type(error).__name__)
