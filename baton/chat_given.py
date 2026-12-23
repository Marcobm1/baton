"""What Huo puts in front of an agent, piece by piece (HX-06).

A conversation's first message may carry more than what he wrote: his notes, a profile, an
earlier conversation, and the fixed lines that explain Huo's own marks. Until now only the
finished text existed. Here each part has a name, a size, where it comes from and whether it
goes, so the page can show it before and keep what went afterwards.

Only what Huo adds is here. The agent's CLI has instructions of its own and reads files of the
folder by itself; Huo does not see that and does not claim to. The files it usually reads are
named when they exist, and nothing more is said about them. OpenCode is the exception: `folder_piece`.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import aides, db, plan_mcp, worker_requests
from .chat_notes import GLOBAL, Note, Notes, profile_scope

_log = logging.getLogger(__name__)

EVERYWHERE, HERE, PROFILE, FOLDER, BEFORE, RULES = "everywhere", "here", "profile", "folder", "before", "rules"
JOB, SKILLS, MEMORY = "job", "skills", "memory"          # of one of his helpers (HX-108, HX-121)
PROJECTS = "projects"                  # what an agent that recommends helpers is told of his projects (HX-120)
SKIPPABLE = (EVERYWHERE, HERE)
MAX_KEPT = 60_000          # characters of one kept piece; what went is longer only for a long handover
# The files each CLI looks for in the folder it works in.
OWN_FILES = {"claude-code": ("CLAUDE.md", ".claude/CLAUDE.md"), "codex": ("AGENTS.md",),
             "gemini": ("GEMINI.md", "AGENTS.md"), "opencode": ()}
FOLDER_FILES = ("AGENTS.md", "CLAUDE.md")          # the first one there, as OpenCode does
MAX_FOLDER = 40_000


@dataclass(frozen=True)
class Choice:
    """What he decided for this one conversation. Leaving everything out is `notes=False`."""
    notes: bool = True
    skip: tuple[str, ...] = ()
    profile: str = ""


def choice(raw: Any) -> Choice:
    """The page's `notes` value: true or false as always, or {"skip": [...], "profile": "name"}."""
    if raw is False:
        return Choice(False)
    if not isinstance(raw, dict):
        return Choice()
    skip = raw.get("skip")
    profile = raw.get("profile")
    return Choice(raw.get("include") is not False,
                  tuple(s for s in SKIPPABLE if isinstance(skip, list) and s in skip),
                  profile if isinstance(profile, str) else "")


@dataclass(frozen=True)
class Piece:
    id: str
    text: str
    on: bool                    # it goes with the first message
    why: str = ""               # why not: "skipped", "review" (changed since he saved it), "empty"
    where: str = ""             # a folder, a file or another chat's title
    kind: str = ""              # of what came before: "conversation", "handoff", "fork"

    def view(self) -> dict[str, Any]:
        return {**asdict(self), "chars": len(self.text)}


def notes_pieces(notes: Notes, folder: str, label: str, chosen: Choice) -> list[Piece]:
    """His notes, one piece each. One that waits for his review says so and never goes."""
    out = []
    for pid, scope, where in ((EVERYWHERE, GLOBAL, ""), (HERE, folder, label or folder),
                              (PROFILE, profile_scope(chosen.profile), chosen.profile)):
        if not scope:
            continue
        note = notes.read(scope)
        text = note.text.strip()
        why = "empty" if not text else "review" if not note.accepted else "skipped" if (
            pid in chosen.skip or not chosen.notes) else ""
        out.append(Piece(pid, "" if why == "review" else text, not why, why, where))
    return out


def aide_pieces(aide: aides.Aide, memory: Note) -> list[Piece]:
    """HX-108: the job of the helper it belongs to, and what that one remembers. They go even without his notes: they are why he chose it."""
    kept = memory.text.strip()
    why = "empty" if not kept else "" if memory.accepted else "review"
    skills = [Piece(SKILLS, aides.skills_text(aide), True, "", aide.name)] if aide.skills else []
    return [Piece(JOB, aide.job, True, "", aide.name), *skills, Piece(MEMORY, "" if why else kept, not why, why, aide.name)]


def folder_piece(folder: Path, agent: str) -> Piece | None:
    """HX-87: OpenCode is started without what the folder has for it, so its instructions go with his first message."""
    if agent != "opencode":
        return None
    for name in FOLDER_FILES:
        path = folder / name
        try:
            if not path.is_file() or not path.resolve().is_relative_to(folder.resolve()):
                continue
            with path.open(encoding="utf-8", errors="replace") as file:
                text = file.read(MAX_FOLDER + 1).strip()
        except OSError as exc:
            _log.info("%s of a folder could not be read (%s)", name, type(exc).__name__)
            continue
        if text:
            more = f"\n\n[… it goes on: read the rest in {name}]" if len(text) > MAX_FOLDER else ""
            return Piece(FOLDER, f"The instructions of this folder, from its {name}:\n\n{text[:MAX_FOLDER]}{more}\n\n"
                                 f"[End of {name}. A folder inside may have its own: read it before you work there.]", True, "", name)
    return None


def rules(agent: str, isolated: bool = False, hint: str = worker_requests.CHAT_HINT) -> str:
    """The fixed lines that explain Huo's own marks to an agent (steps for him, worker requests, what
    it may draw, the plan tool). They go with the message or beside it, depending on what each CLI takes."""
    return "\n\n".join(filter(None, (plan_mcp.HINT if agent == "codex" and not isolated else "", hint)))


def own_files(folder: Path, agent: str) -> list[str]:
    return [name for name in OWN_FILES.get(agent, ()) if (folder / name).is_file()]


def record(data_dir: Path, thread_id: str, pieces: list[Piece]) -> None:
    """Keep what went with the first message of a conversation, once: his notes change later."""
    kept = [{**p.view(), "text": p.text[:MAX_KEPT]} for p in pieces]
    with db.connect(data_dir) as conn:
        conn.execute("INSERT OR IGNORE INTO chat_given (thread_id, at, pieces) VALUES (?, ?, ?)",
                     (thread_id, time.time(), json.dumps(kept, ensure_ascii=False)))


def add(data_dir: Path, thread_id: str, piece: Piece) -> None:
    """HX-120: what went with a later message, beside what went with the first; the last one of its kind."""
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT pieces FROM chat_given WHERE thread_id = ?", (thread_id,)).fetchone()
        if row:
            kept = [p for p in json.loads(row["pieces"]) if p["id"] != piece.id] + [{**piece.view(), "text": piece.text[:MAX_KEPT]}]
            conn.execute("UPDATE chat_given SET pieces = ? WHERE thread_id = ?", (json.dumps(kept, ensure_ascii=False), thread_id))


def forget(data_dir: Path, thread_id: str) -> None:
    """HX-83: he started over, so the next message is a first one again."""
    with db.connect(data_dir) as conn:
        conn.execute("DELETE FROM chat_given WHERE thread_id = ?", (thread_id,))


def recorded(data_dir: Path, thread_id: str) -> dict[str, Any] | None:
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT at, pieces FROM chat_given WHERE thread_id = ?", (thread_id,)).fetchone()
    return {"at": row["at"], "pieces": json.loads(row["pieces"])} if row else None
