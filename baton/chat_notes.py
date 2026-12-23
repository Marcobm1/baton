"""Notes that carry over between conversations (CH-09).

Four kinds of note, all plain Markdown files the owner can open in any editor:

    <data dir>/notes/global.md                 for every conversation
    <data dir>/notes/projects/<folder>.md      for conversations in one folder
    <data dir>/notes/profiles/<name>.md        for the conversations he chooses it for (HX-06)
    <data dir>/notes/aides/<id>.md             what one of his helpers remembers (HX-108, `aides.py`)

They are put at the start of a new conversation, so they cost tokens every
time: each file is limited to a few thousand characters.

The rule that shapes this file: **a note only counts once the owner has saved
it himself.** Baton remembers the SHA-256 of each file as he last saved it. A
file that differs (an agent with full permissions wrote to it, or he edited it
by hand) is not sent to anyone until he has read it and accepted it. Memory
that grows by itself becomes text nobody has read and every chat obeys.

An agent cannot write a note. It can *propose* one, by writing a line that
starts with `NOTE-PROPOSAL:`. The page shows that line as a card, and only his
click saves it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .agents import repo_key

_log = logging.getLogger(__name__)

MAX_NOTE_CHARS = 6_000       # one file; about 1,500 tokens at the start of every conversation
MAX_LINE_CHARS = 300         # one proposed note
GLOBAL = "global"
_PROFILE = "profile:"
_AIDE = re.compile(r"aide:([0-9a-f]{12})")
_PROFILE_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])")        # not a file name on Windows
MAX_PROFILES = 20
MAX_ORIGINS = 500
PROPOSAL = "NOTE-PROPOSAL:"
_SLUG = re.compile(r"[^a-z0-9._-]+")

HEADER = "These are notes the owner keeps between conversations. He wrote or approved every line."
HOW_TO_PROPOSE = (
    "If you learn something worth keeping for later conversations (a preference, a command that works, "
    f"a decision), you may suggest it on a line of its own, written as `{PROPOSAL} <one sentence>`. "
    "The owner decides whether to keep it. Nothing is saved unless he accepts it.")


class NoteError(ValueError):
    """A note that cannot be saved. `key` names the reason (a `notes_err_*` string)."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(key)
        self.key, self.detail = key, detail


@dataclass(frozen=True)
class Note:
    scope: str           # "global" or a folder key
    text: str
    sha256: str          # of the file as it is now ("" when there is none)
    accepted: bool       # the owner saved exactly this text

    @property
    def usable(self) -> str:
        """What may be sent to a model: the text, if the owner has accepted it."""
        return self.text if self.accepted else ""


def profile_scope(name: Any) -> str:
    """The scope of a profile ("reviewer" -> "profile:reviewer"), or "" when that is no name."""
    name = str(name or "")
    return _PROFILE + name if len(name) <= 40 and _PROFILE_NAME.fullmatch(name) and not _RESERVED.fullmatch(name) else ""


def profile_name(text: Any) -> str:
    """A name as he types it, as a file name: "Revisión rápida" -> "revision-rapida"."""
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40].strip("-")


def clean_line(text: Any) -> str:
    """One proposed note as a single line of at most MAX_LINE_CHARS."""
    line = " ".join(str(text or "").split()).lstrip("-* ").strip()
    return line[:MAX_LINE_CHARS]


class Notes:
    def __init__(self, data_dir: Path) -> None:
        self.dir = Path(data_dir) / "notes"
        self.state_path = self.dir / "accepted.json"
        self._lock = threading.Lock()

    def path(self, scope: str) -> Path:
        if scope == GLOBAL:
            return self.dir / "global.md"
        if scope.startswith(_PROFILE):
            return self.dir / "profiles" / f"{profile_name(scope.removeprefix(_PROFILE)) or 'profile'}.md"
        if aide := _AIDE.fullmatch(scope):
            return self.dir / "aides" / f"{aide[1]}.md"
        slug = _SLUG.sub("_", repo_key(scope).lower()).strip("._")[:80] or "folder"
        return self.dir / "projects" / f"{slug}.md"

    @staticmethod
    def _key(path: Path) -> str:
        """Its name in accepted.json; a profile and a folder may share a file name."""
        return f"{path.parent.name}/{path.name}" if path.parent.name in ("profiles", "aides") else path.name

    def profiles(self) -> list[str]:
        names = [p.stem for p in (self.dir / "profiles").glob("*.md")] if (self.dir / "profiles").is_dir() else []
        return sorted(name for name in names if profile_scope(name))[:MAX_PROFILES]

    def _state(self) -> dict[str, str]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            _log.warning("Could not read %s (%s); every note waits for review", self.state_path.name,
                         type(exc).__name__)
            return {}
        return data if isinstance(data, dict) else {}

    def read(self, scope: str) -> Note:
        path = self.path(scope)
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return Note(scope, "", "", True)
        except OSError as exc:
            _log.warning("Could not read the notes file %s (%s)", path.name, type(exc).__name__)
            return Note(scope, "", "", False)
        digest = hashlib.sha256(raw).hexdigest()
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        # An empty file holds nothing to review.
        accepted = not text.strip() or self._state().get(self._key(path)) == digest
        return Note(scope, text, digest, accepted)

    def save(self, scope: str, text: Any) -> Note:
        """Write the note as the owner typed it. Saving is what accepts it."""
        body = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").strip()
        if len(body) > MAX_NOTE_CHARS:
            raise NoteError("too_long", str(MAX_NOTE_CHARS))
        raw = (body + "\n").encode("utf-8") if body else b""
        with self._lock:
            path = self.path(scope)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(raw)
            os.replace(tmp, path)
            state = self._state()
            state[self._key(path)] = hashlib.sha256(raw).hexdigest()
            self._write_state(state)
        return self.read(scope)

    def _write_state(self, state: dict[str, str]) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def drop_profile(self, name: str) -> bool:
        """Remove a profile he no longer wants; its file goes with it."""
        scope = profile_scope(name)
        return bool(scope) and self.drop(scope)

    def drop(self, scope: str) -> bool:
        path = self.path(scope)
        if not path.is_file():
            return False
        with self._lock:
            path.unlink()
            state = self._state()
            if state.pop(self._key(path), None) is not None:
                self._write_state(state)
        return True

    # Where an accepted line came from: the chat and the agent that proposed it. Kept beside the
    # notes and never inside them, so nothing extra is sent to a model.
    def _origins(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads((self.dir / "origins.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def origins(self, note: Note) -> list[dict[str, Any]]:
        """The lines of a note that an agent proposed, each with its chat, in the note's order."""
        known = self._origins()
        lines = [line.removeprefix("- ").strip() for line in note.text.splitlines()]
        return [{"line": line, **known[line]} for line in lines if isinstance(known.get(line), dict)]

    def append(self, scope: str, line: Any, origin: dict[str, str] | None = None) -> Note:
        """Add one line the owner accepted from a proposal. `origin`: {"thread", "agent", "title"}."""
        entry = clean_line(line)
        if len(entry) < 3:
            raise NoteError("empty")
        current = self.read(scope)
        if not current.accepted:
            raise NoteError("review_first")     # never build on text he has not read
        if entry in current.text:
            return current
        saved = self.save(scope, (current.text.rstrip() + "\n" if current.text.strip() else "") + f"- {entry}")
        if origin and origin.get("thread"):
            with self._lock:
                known = self._origins()
                known[entry] = {k: str(origin.get(k) or "")[:200] for k in ("thread", "agent", "title")} | {"at": time.time()}
                newest = sorted(known.items(), key=lambda one: one[1].get("at") or 0)[-MAX_ORIGINS:]
                tmp = self.dir / "origins.tmp"
                tmp.write_text(json.dumps(dict(newest), indent=2, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.dir / "origins.json")
        return saved

    def block(self, folder_key: str = "", folder_label: str = "", *, skip: tuple[str, ...] = (), profile: str = "") -> str:
        """What goes at the start of a new conversation. Only accepted text is in it,
        and with no notes there is no block at all: a conversation costs nothing extra.
        `skip` leaves out "everywhere" or "here" for this one conversation (HX-06)."""
        parts = [HEADER]
        everywhere = "" if "everywhere" in skip else self.read(GLOBAL).usable.strip()
        if everywhere:
            parts.append("## For every conversation\n" + everywhere)
        here = self.read(folder_key).usable.strip() if folder_key and "here" not in skip else ""
        if here:
            parts.append(f"## For this folder ({folder_label or folder_key})\n" + here)
        chosen = profile_scope(profile)
        role = self.read(chosen).usable.strip() if chosen else ""
        if role:
            parts.append(f"## For this conversation (profile \"{profile}\")\n" + role)
        if not everywhere and not here and not role:
            return ""
        parts.append(HOW_TO_PROPOSE)
        return "<owner-notes>\n" + "\n\n".join(parts) + "\n</owner-notes>"

    def summary(self, folder_key: str = "", folder_label: str = "", *, skip: tuple[str, ...] = (),
                profile: str = "") -> dict[str, Any]:
        """What the chat page needs: sizes, what waits for review, and the block itself."""
        def view(note: Note) -> dict[str, Any]:
            return {"chars": len(note.text.strip()), "accepted": note.accepted, "text": note.usable}

        out: dict[str, Any] = {"global": view(self.read(GLOBAL)), "project": None, "limit": MAX_NOTE_CHARS,
                               "block": self.block(folder_key, folder_label, skip=skip, profile=profile),
                               "marker": PROPOSAL, "profiles": self.profiles()}
        if folder_key:
            out["project"] = {**view(self.read(folder_key)), "key": folder_key, "label": folder_label or folder_key}
        return out
