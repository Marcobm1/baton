"""What Claude Code takes from his own settings, and from the folder of a conversation.

His own (`~/.claude`) count as in his terminal: his CLAUDE.md, his skills, what he denies, his hooks (the agents' guard is one).
Of the folder only what is written for an agent to read: its CLAUDE.md with what it imports, and `.claude/rules`. Never its
settings, because a folder can come from anybody and `-p` asks nobody whether to trust it. Checked on 2.1.355 (2026-12-22): from a
`.claude/settings.local.json` it ran hooks and a key helper, sent the requests to another address, and let commands go on.

There is no option for that, but a folder given with `--add-dir` is read for its instructions and not for its settings. So the
folder's own skills, subagents and commands stay out too, and so does CLAUDE.local.md.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

_log = logging.getLogger(__name__)

# Without it, `--add-dir` gives the files of a folder and not its instructions.
ENV = {"CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD": "1"}
MAX_RULES = 500
_READS = ("Read", "Glob", "Grep", "LS")         # to ask for these would be to ask for each file of the folder


def sources(isolated: bool) -> list[str]:
    """The part of the command that says it. In its container `~/.claude` is a volume that every conversation there can
    write in, so nothing of it counts: what one left would be an order for the next."""
    return ["--setting-sources", "" if isolated else "user", "--add-dir", "."]


def allowed() -> list[str]:
    """What his settings let go on without a question. It is what is left of each "do not ask again" of his terminal
    ("git push origin main", once), and "ask me everything" means that too."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        rules = json.loads((home / "settings.json").read_text(encoding="utf-8-sig"))["permissions"]["allow"]
    except (FileNotFoundError, KeyError):       # silent: he has none
        return []
    except (OSError, ValueError, TypeError) as exc:
        _log.warning("What Claude Code's own settings allow could not be read (%s)", type(exc).__name__)
        return []
    return [r for r in rules if isinstance(r, str) and r and r.split("(")[0] not in _READS][:MAX_RULES] if isinstance(rules, list) else []
