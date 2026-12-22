"""HX-92: a skill as text in the message box (":review" writes what that skill says).

"/" and "$" ask the agent to use one of its skills, at the start of a message. This is the other
way: the words of the skill go into his draft, in the middle of a sentence if he likes, where he
reads them, cuts what he does not want and sends them as his own. Any agent takes them.

They are files of the folder or of his own agents' folders, read when he chooses one. Nothing of a
skill runs here, and nothing goes to an agent that he has not seen in the box.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

PLACES = (".claude/skills", ".agents/skills", ".codex/skills", ".opencode/skill", ".opencode/skills", ".gemini/skills")
OWN_PLACES = (*PLACES[:3], ".config/opencode/skill", ".config/opencode/skills", ".gemini/skills")
NAME = re.compile(r"^[A-Za-z0-9][\w.-]{0,63}$")
MAX_BYTES = 60_000                   # half of what a message takes
MAX_LOOKED = 400                     # folders looked at in each place
LISTED, ABOUT = 12, 160
home = Path.home


def _files(place: Path) -> list[Path]:
    """The SKILL.md of a folder of skills, and of the folders of skills inside it. A link out of it does not count."""
    try:
        root, found, looked = place.resolve(), [], 0
        for folder in sorted(p for p in place.iterdir() if p.is_dir()):
            for one in (folder, *([] if (folder / "SKILL.md").is_file() else sorted(p for p in folder.iterdir() if p.is_dir()))):
                looked += 1
                file = one / "SKILL.md"
                if looked <= MAX_LOOKED and file.is_file() and file.resolve().is_relative_to(root):
                    found.append(file)
        return found
    except OSError as exc:
        if place.exists():
            log.warning("A folder of skills could not be read (%s)", type(exc).__name__)
        return []


def _parts(file: Path) -> tuple[dict[str, Any], str] | None:
    """(what its header says, its text), or None for one that is too long or is not text."""
    try:
        if file.stat().st_size > MAX_BYTES:
            return None
        text = file.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError) as exc:
        log.info("A skill could not be read (%s)", type(exc).__name__)
        return None
    head, body = {}, text
    if match := re.match(r"---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, re.DOTALL):
        body = text[match.end():]
        try:
            read = yaml.safe_load(match[1])
            head = read if isinstance(read, dict) else {}
        except (yaml.YAMLError, ValueError):
            head = {}                # many have a ":" in the description that is not YAML; the name is the folder's
    return head, body.strip()


def listed(folder: Path, query: str = "") -> list[dict[str, str]]:
    """The skills whose name has `query`: the folder's first, then his. One of each name."""
    out: dict[str, dict[str, str]] = {}
    wanted = query.casefold()
    for base, places in ((folder, PLACES), (home(), OWN_PLACES)):
        for place in places:
            for file in _files(base / place):
                name = file.parent.name
                if NAME.match(name) and wanted in name.casefold() and name not in out:
                    out[name] = {"name": name, "file": str(file), "where": "folder" if base == folder else "own"}
    found = sorted(out.values(), key=lambda s: (not s["name"].casefold().startswith(wanted), s["name"].casefold()))[:LISTED]
    kept = []
    for skill in found:
        parts = _parts(Path(skill.pop("file")))
        if parts and parts[1]:
            about = " ".join(str(parts[0].get("description") or "").split())
            kept.append({**skill, "about": about[:ABOUT - 1] + "…" if len(about) > ABOUT else about})
    return kept


def text(folder: Path, name: str) -> str:
    """What the skill `name` says, without its header. "" when there is none that can be read."""
    if not NAME.match(name):
        return ""
    for base, places in ((folder, PLACES), (home(), OWN_PLACES)):
        for file in (f for place in places for f in _files(base / place)):
            if file.parent.name == name:
                parts = _parts(file)
                return parts[1] if parts else ""
    return ""
