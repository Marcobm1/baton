"""HX-09: "Continue in…" with a handoff the owner reviewed, instead of the conversation.

GN-166 carries a chat on by putting the earlier conversation before the owner's first
message in the new chat. That is quick, but the owner never sees what goes. This is the
other way: he edits a short note, sees the exact block the next agent will read, and only
then makes the new chat. Nothing else from the conversation goes with it.

- `facts()` reads the folder with read-only git commands: branch, commit, files not
  committed yet. They are what Baton checked, kept apart from what an agent claims.
- `check_note()` refuses an empty or too long note, and one with something that looks like
  a secret: it returns the masked text for the owner to read again. What he confirms is
  what is sent, so Baton never changes it behind his back.
- the note and the facts are saved in the new thread as one system message
  (`continued-note`); only the server writes it. The page shows it as a card.
- `block()` is the text before the first message. It compares the saved commit with the
  folder at that moment and says so when they differ.

`Once` makes a repeated press (a double tap, a retry after a lost answer) return the chat
the first one made. It lives in memory: a request id only matters for a few minutes.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

from . import secret_scrub, workbench
from .chat_continue import ContinueError

NOTE_META = "continued-note"
MAX_NOTE_CHARS = 20000
MAX_FILES = 40
Git = Callable[[Path, list[str]], "str | None"]


def _git(folder: Path, args: list[str]) -> str | None:
    """GN-234: nothing of the repository's own runs. None when git failed."""
    try:
        if args[0] == "status":
            return workbench.status(folder, "--untracked-files=all")
        return workbench.git(folder, args)
    except workbench.WorkbenchError:
        return None


def facts(folder: Path | None, git: Git = _git) -> dict[str, Any]:
    """{"branch", "sha", "files", "count", "at"} of a git folder; {} when it is not one.

    `files` are the paths not committed yet (at most MAX_FILES), `count` how many there are."""
    if folder is None or not (folder / ".git").exists():
        return {}
    sha = (git(folder, ["rev-parse", "HEAD"]) or "").strip()
    if not sha:
        return {}
    branch = (git(folder, ["branch", "--show-current"]) or "").strip()
    paths = _status_paths(git(folder, ["status", "--porcelain", "-z", "--untracked-files=all"]) or "")
    return {"branch": branch, "sha": sha, "files": paths[:MAX_FILES], "count": len(paths), "at": time.time()}


def _status_paths(status: str) -> list[str]:
    """The paths of `git status --porcelain -z`; a rename's old path is skipped."""
    out: list[str] = []
    records = iter(status.split("\0"))
    for record in records:
        if len(record) < 4:
            continue
        # A file name is outside text: one line, no control characters, not endless.
        out.append("".join(c if c.isprintable() else " " for c in record[3:])[:200])
        if record[0] in "RC":
            next(records, None)
    return out


def check_note(text: Any) -> str:
    """The note as it will be sent. ContinueError when it cannot go; for something that
    looks like a secret, `detail` is the masked text."""
    note = str(text or "").replace("\r\n", "\n").strip()
    if not note:
        raise ContinueError("rev_err_empty")
    if len(note) > MAX_NOTE_CHARS:
        raise ContinueError("rev_err_long")
    masked = secret_scrub.scrub(note)
    if masked != note:
        raise ContinueError("rev_err_secret", masked)
    return note


def stamp(payload: str) -> str:
    """Names the exact text he confirmed; another text has another stamp."""
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def pack(note: str, seen: dict[str, Any]) -> str:
    """The content of the saved `continued-note` message."""
    return json.dumps({"note": note, "facts": seen}, ensure_ascii=False)


def unpack(content: str) -> dict[str, Any] | None:
    """{"note", "facts"} from a saved message, or None when it is not one."""
    try:
        data = json.loads(content or "")
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("note"), str):
        return None
    seen = data.get("facts")
    return {"note": data["note"], "facts": seen if isinstance(seen, dict) else {}}


def saved(thread: dict[str, Any] | None) -> dict[str, Any] | None:
    """The reviewed handoff still to be sent in this thread (None after the first message)."""
    found = None
    for m in (thread or {}).get("messages") or []:
        if m.get("role") == "user":
            return None
        if m.get("role") == "system" and m.get("meta") == NOTE_META:
            found = unpack(str(m.get("content") or ""))
    return found


def moved(before: dict[str, Any], now: dict[str, Any]) -> bool:
    """Whether the folder is on another branch or commit than when the owner reviewed."""
    if not before.get("sha"):
        return False
    return (before.get("branch"), before.get("sha")) != (now.get("branch"), now.get("sha"))


def _place(seen: dict[str, Any]) -> str:
    if not seen.get("sha"):
        return ""
    return f"{seen.get('branch') or 'detached HEAD'} at {str(seen['sha'])[:12]}"


def block(note: str, source: str, folder: str, seen: dict[str, Any], now: dict[str, Any] | None = None) -> str:
    """The text before the first message of the new chat. `now` is the folder as it is when
    that message is sent; without it (the preview) nothing is compared."""
    name = " ".join(str(source or "").split())[:40] or "another agent"
    where = " ".join(str(folder or "").split())[:200]
    lines = [
        f"The owner is moving this work from another coding agent, {name}, to you, in the same folder"
        f"{f' ({where})' if where else ''}. He reviewed the handoff below; the conversation itself is not "
        f"included. What it says {name} did or tested is a claim: check it before you rely on it."
    ]
    if _place(seen):
        count = int(seen.get("count") or 0)
        lines.append(f"Checked by Baton when he reviewed it: {_place(seen)}, "
                     + (f"{count} file(s) not committed." if count else "nothing left to commit."))
        files = [str(f) for f in seen.get("files") or []]
        if files:
            more = f"\n- … and {count - len(files)} more" if count > len(files) else ""
            lines.append("Files not committed:\n" + "\n".join(f"- {f}" for f in files) + more)
    else:
        lines.append("Baton could not check a branch or commit for this folder.")
    if now is not None and moved(seen, now):
        lines.append(f"The folder has moved since then: it is now {_place(now) or 'not readable as a repository'}. "
                     "Look at what changed before you follow the handoff.")
    head = "\n\n".join(lines)
    return f"<reviewed-handoff>\n{head}\n\n[Handoff]\n{note}\n</reviewed-handoff>"


class Once:
    """Answers a repeated request id with the first result, for `keep` seconds."""

    def __init__(self, keep: float = 600.0, limit: int = 100, clock: Callable[[], float] = time.monotonic):
        self._keep, self._limit, self._clock = keep, limit, clock
        self._done: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def run(self, key: str, make: Callable[[], Any]) -> Any:
        """`make()` once per key. The lock is held while it runs, so two at the same time
        cannot both make a chat; an exception is not remembered."""
        if not key:
            return make()
        with self._lock:
            now = self._clock()
            while self._done and (len(self._done) >= self._limit
                                  or now - next(iter(self._done.values()))[0] > self._keep):
                self._done.popitem(last=False)
            if key in self._done:
                return self._done[key][1]
            result = make()
            self._done[key] = (now, result)
            return result
