"""Notes that carry over between conversations (CH-09).

Two kinds of note, both plain Markdown files the owner can open in any editor:

    <data dir>/notes/global.md                 for every conversation
    <data dir>/notes/projects/<folder>.md      for conversations in one folder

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
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)

MAX_NOTE_CHARS = 6_000       # one file; about 1,500 tokens at the start of every conversation
MAX_LINE_CHARS = 300         # one proposed note
GLOBAL = "global"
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
        slug = _SLUG.sub("_", scope.lower()).strip("._")[:80] or "folder"
        return self.dir / "projects" / f"{slug}.md"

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
        accepted = not text.strip() or self._state().get(path.name) == digest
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
            state[path.name] = hashlib.sha256(raw).hexdigest()
            stmp = self.state_path.with_suffix(".tmp")
            stmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(stmp, self.state_path)
        return self.read(scope)

    def append(self, scope: str, line: Any) -> Note:
        """Add one line the owner accepted from a proposal."""
        entry = clean_line(line)
        if len(entry) < 3:
            raise NoteError("empty")
        current = self.read(scope)
        if not current.accepted:
            raise NoteError("review_first")     # never build on text he has not read
        if entry in current.text:
            return current
        return self.save(scope, (current.text.rstrip() + "\n" if current.text.strip() else "") + f"- {entry}")

    def block(self, folder_key: str = "", folder_label: str = "") -> str:
        """What goes at the start of a new conversation. Only accepted text is in it,
        and with no notes there is no block at all: a conversation costs nothing extra."""
        parts = [HEADER]
        everywhere = self.read(GLOBAL).usable.strip()
        if everywhere:
            parts.append("## For every conversation\n" + everywhere)
        here = self.read(folder_key).usable.strip() if folder_key else ""
        if here:
            parts.append(f"## For this folder ({folder_label or folder_key})\n" + here)
        if not everywhere and not here:
            return ""
        parts.append(HOW_TO_PROPOSE)
        return "<owner-notes>\n" + "\n\n".join(parts) + "\n</owner-notes>"

    def summary(self, folder_key: str = "", folder_label: str = "") -> dict[str, Any]:
        """What the chat page needs: sizes, what waits for review, and the block itself."""
        def view(note: Note) -> dict[str, Any]:
            return {"chars": len(note.text.strip()), "accepted": note.accepted, "text": note.usable}

        out: dict[str, Any] = {"global": view(self.read(GLOBAL)), "project": None, "limit": MAX_NOTE_CHARS,
                               "block": self.block(folder_key, folder_label), "marker": PROPOSAL}
        if folder_key:
            out["project"] = {**view(self.read(folder_key)), "key": folder_key, "label": folder_label or folder_key}
        return out
