"""AO-03: a running task reports its progress, decisions and milestones.

Standard library only. The agent runs `baton say progress "…" [--pct 40]`,
`baton say decision "…"` or `baton say milestone "…"`; each writes one small JSON
file into the folder named by `BATON_OUTBOX_DIR` and nothing else. Baton makes that
folder inside the task's own worktree (`.baton-outbox-…`, with a `.gitignore` of
`*`, removed when the run ends), the way `Ranking.worktree_env` makes
`.baton-ranking-…`, so it never reaches a commit or the "has changes" check.

While the agent runs, a `Follower` reads new files as hostile input: only plain
files with Baton's own name shape, 4 KB a file, valid JSON with a known kind; the
text becomes one line without control characters or links, secret-shaped values
masked, 2,000 bytes at most; 200 reports a task. They are stored in
`Task.reports` (never in `steps`, so the Telegram notice, which quotes the last
step of a failed task, never carries them). Baton keeps its own clock: the file's
time is ignored.

Only for a plain local task in a worktree: never a work folder, an inbox
(untrusted) task or a sandboxed (managed policy) task.

AO-04: `baton ask` drops a question file in the same folder; the follower hands it
to the task's `task_questions.Desk`, which writes the answer back (`task_questions.py`).
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

from . import task_questions
from .secret_scrub import scrub

log = logging.getLogger(__name__)

ENV = "BATON_OUTBOX_DIR"
PREFIX = ".baton-outbox-"
KINDS = ("progress", "decision", "milestone")
TEXT_MAX = 2000           # bytes of UTF-8 a report keeps
FILE_MAX = 4096           # a bigger file is not read
TASK_MAX = 200            # reports a task keeps
SEEN_MAX = 1000           # files a task may leave before Baton stops looking
INTERVAL = 2.0            # seconds between looks at the folder
LINK = "[link removed]"

# `baton say` names its files `<nanoseconds>-<8 hex>.json`; anything else is ignored.
_NAME = re.compile(r"[0-9]{1,20}-[0-9a-f]{8}\.json", re.ASCII)
_LINKS = re.compile(r"(?i)(?:\b[a-z][a-z0-9+.-]{0,30}://|\bwww\.|\b(?:javascript|data|vbscript|file|mailto):)\S*")


def allowed(task) -> bool:
    """A plain local task in its own worktree; never a work folder, inbox or sandboxed task."""
    from .agents import is_folder_task

    # An inbox task (untrusted) is the one that runs in the Docker sandbox (GN-207).
    return (task.where == "local" and not task.untrusted and not task.policy_key
            and not is_folder_task(task))


def say_command() -> str:
    """How an agent on this computer runs `baton`: the launcher next to Baton's Python."""
    exe = Path(sys.executable)
    for name in ("baton.exe", "baton"):
        launcher = exe.with_name(name)
        if launcher.is_file():
            return _quoted(launcher.as_posix())
    if exe.name.lower() == "pythonw.exe":
        exe = exe.with_name("python.exe")    # pythonw has no console to print to
    return _quoted(exe.as_posix()) + " -m baton"


def _quoted(path: str) -> str:
    return f'"{path}"' if " " in path else path


def prompt_rule(command: str) -> str:
    """What the task prompt gets in place of 'Prefix progress updates…' (AO-03, and AO-04's ask)."""
    return (f'Report progress with `{command} say progress "…" --pct 40`, and each decision or '
            f'milestone with `{command} say decision "…"` or `{command} say milestone "…"`. '
            + task_questions.prompt_rule(command))


# ------------------------------------------------------------------ the agent's side

def write(kind: str, text: str, pct: int | None = None, *, folder: str | None = None) -> Path:
    """Write one report file into the outbox (`BATON_OUTBOX_DIR`). Raises ValueError."""
    folder = os.environ.get(ENV, "") if folder is None else folder
    if not folder:
        raise ValueError(f"{ENV} is not set: `baton say` only works inside a Baton task.")
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"{ENV} does not name a folder.")
    if kind not in KINDS:
        raise ValueError(f"Unknown kind {kind!r}: use {', '.join(KINDS)}.")
    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("Say something.")
    if pct is not None and not 0 <= pct <= 100:
        raise ValueError("--pct goes from 0 to 100.")
    record = {"kind": kind, "text": _cut(text, TEXT_MAX)}
    if pct is not None and kind == "progress":
        record["pct"] = pct
    return drop(record, str(root))


def drop(record: dict, folder: str | None = None) -> Path:
    """Write one JSON file into the outbox under Baton's name shape. Raises ValueError."""
    folder = os.environ.get(ENV, "") if folder is None else folder
    if not folder:
        raise ValueError(f"{ENV} is not set: this only works inside a Baton task.")
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"{ENV} does not name a folder.")
    name = f"{time.time_ns()}-{secrets.token_hex(4)}.json"
    tmp = root / f".{name}.tmp"
    # Written under another name first, so Baton never reads half a file.
    with open(tmp, "x", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False)
    final = root / name
    os.replace(tmp, final)
    return final


# ------------------------------------------------------------------ Baton's side

def clean_text(text: str) -> str:
    """One line, no control or format characters, no links, secrets masked, 2,000 bytes."""
    chars = (" " if unicodedata.category(c).startswith("C") else c for c in text)
    out = " ".join("".join(chars).split())
    out = _LINKS.sub(LINK, out)
    return _cut(scrub(out), TEXT_MAX)


def _cut(text: str, limit: int) -> str:
    data = text.encode("utf-8")
    if len(data) <= limit:
        return text
    return data[:limit].decode("utf-8", errors="ignore").rstrip() + "…"


def parse(raw: bytes) -> dict | None:
    """A report from one file's bytes, or None when it is not one."""
    if len(raw) > FILE_MAX:
        return None
    try:
        value = json.loads(raw.decode("utf-8"))
    except ValueError:        # also UnicodeDecodeError
        return None
    if isinstance(value, dict) and value.get("kind") == task_questions.KIND:
        return task_questions.parse(value)       # AO-04
    if not isinstance(value, dict) or value.get("kind") not in KINDS or not isinstance(value.get("text"), str):
        return None
    text = clean_text(value["text"])
    if not text:
        return None
    report = {"kind": value["kind"], "text": text}
    pct = value.get("pct")
    if value["kind"] == "progress" and isinstance(pct, int) and not isinstance(pct, bool) and 0 <= pct <= 100:
        report["pct"] = pct
    return report


def _is_link(path: Path) -> bool:
    isjunction = getattr(os.path, "isjunction", None)     # Python 3.12+
    return path.is_symlink() or bool(isjunction and isjunction(path))


class Follower:
    """Reads the outbox while the agent runs; `finish()` reads what is left.

    `save(task)` stores the task after new reports; `note(text)` writes one line to
    the task log (the limits reached, files ignored)."""

    def __init__(self, root: Path, task, save: Callable, note: Callable[[str], None] = lambda _t: None,
                 *, interval: float = INTERVAL, questions: task_questions.Desk | None = None) -> None:
        self.root = Path(root)
        self._questions = questions     # AO-04: where `baton ask` questions go (None: ignored)
        self._real = os.path.realpath(self.root)
        self._task = task
        self._save = save
        self._note = note
        self._interval = interval
        self._seen: set[str] = set()
        self.ignored = 0
        self._full = False
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="outbox", daemon=True)

    def start(self) -> Follower:
        self._thread.start()
        return self

    def finish(self) -> None:
        self._done.set()
        if self._thread.ident is not None:      # started
            self._thread.join(timeout=10)
        if self._questions is not None:
            self._questions.closing()           # the agent is gone: nobody waits for an answer
        self.read()
        if self._questions is not None:
            self._questions.close()
        if self.ignored:
            self._note(f"== Agent reports: {self.ignored} file(s) in the outbox were not valid and were ignored")

    def _loop(self) -> None:
        while not self._done.wait(self._interval):
            try:
                self.read()
                if self._questions is not None:
                    self._questions.tick()
            except Exception as exc:
                log.warning("Reading a task's outbox failed: %s", type(exc).__name__)

    def read(self) -> int:
        """Take new files; return how many reports were added."""
        with self._lock:
            if self._full:
                return 0
            # The agent may have swapped the folder for a link to somewhere else.
            if _is_link(self.root) or os.path.realpath(self.root) != self._real:
                self._stop("== Agent reports: the outbox folder was replaced; Baton stopped reading it")
                return 0
            try:
                entries = sorted((e for e in os.scandir(self.root) if e.name not in self._seen),
                                 key=lambda e: e.name)
            except OSError as exc:
                if self.root.exists():
                    log.warning("Could not list a task's outbox: %s", type(exc).__name__)
                return 0
            added = 0
            pending = 0
            for entry in entries:
                if entry.name == ".gitignore":
                    continue        # Baton's own file
                if entry.name.endswith(task_questions.SUFFIX + ".tmp"):
                    continue        # an answer Baton is writing (AO-04)
                if entry.name.endswith(task_questions.SUFFIX):
                    self._seen.add(entry.name)      # an answer Baton wrote: for the agent, not a report
                    continue
                if entry.name.startswith(".") and entry.name.endswith(".tmp"):
                    pending += 1    # `baton say` may still be writing it: looked at again next time
                    if len(self._seen) + pending >= SEEN_MAX:
                        self._stop(f"== Agent reports: more than {SEEN_MAX} files in the outbox; "
                                   "Baton stopped reading it")
                        break
                    continue
                self._seen.add(entry.name)
                report = self._take(entry)
                if report is not None and report["kind"] == task_questions.KIND:
                    if self._questions is None:
                        self.ignored += 1
                    else:
                        self._questions.add(entry.name[:-len(".json")], report)
                    continue
                if report is None:
                    self.ignored += 1
                else:
                    report["at"] = time.time()
                    self._task.reports.append(report)
                    added += 1
                if len(self._task.reports) >= TASK_MAX:
                    self._stop(f"== Agent reports: the limit of {TASK_MAX} was reached; later ones are ignored")
                    break
                if len(self._seen) >= SEEN_MAX:
                    self._stop(f"== Agent reports: more than {SEEN_MAX} files in the outbox; Baton stopped reading it")
                    break
            if added:
                try:
                    self._save(self._task)
                except Exception as exc:
                    log.warning("Could not save a task's reports: %s", type(exc).__name__)
            return added

    def _take(self, entry: os.DirEntry) -> dict | None:
        if not _NAME.fullmatch(entry.name):
            return None
        try:
            if not entry.is_file(follow_symlinks=False) or entry.stat(follow_symlinks=False).st_size > FILE_MAX:
                return None
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            fd = os.open(entry.path, flags)
            with os.fdopen(fd, "rb") as f:
                raw = f.read(FILE_MAX + 1)
        except OSError:
            return None     # gone or locked: counted as ignored
        return parse(raw)

    def _stop(self, text: str) -> None:
        self._full = True
        self._note(text)


@contextmanager
def session(env: dict, worktree: Path, task, save: Callable, note: Callable[[str], None] = lambda _t: None,
            *, interval: float = INTERVAL,
            on_question: Callable[[object, dict, str], None] | None = None) -> Iterator[dict]:
    """Make the outbox in `worktree`, follow it while the caller runs the agent, remove it.

    AO-04: the task's questions are answerable (`task_questions.answer`) while it runs."""
    root = Path(tempfile.mkdtemp(prefix=PREFIX, dir=worktree)).absolute()
    (root / ".gitignore").write_text("*\n", encoding="ascii")
    desk = task_questions.Desk(root, task, save, note, on_question)
    task_questions.register(task.id, desk)
    follower = Follower(root, task, save, note, interval=interval, questions=desk).start()
    try:
        yield {**env, ENV: str(root)}
    finally:
        try:
            try:
                follower.finish()
            finally:
                task_questions.unregister(task.id, desk)
                desk.close()
        finally:
            remove(root)


def remove(root: Path) -> None:
    """Remove the outbox; whatever cannot go keeps a `.gitignore`, so it stays out of a commit."""
    if _is_link(root):
        try:
            os.unlink(root) if root.is_symlink() else os.rmdir(root)   # the link only, never its target
        except OSError as exc:
            log.warning("Could not remove a replaced outbox link: %s", type(exc).__name__)
        return
    shutil.rmtree(root, ignore_errors=True)
    if root.exists():
        log.warning("A task's outbox folder could not be removed")
        try:
            (root / ".gitignore").write_text("*\n", encoding="ascii")
        except OSError as exc:
            log.warning("Could not keep a task's outbox out of its commit: %s", type(exc).__name__)


# ------------------------------------------------------------------ the page

def progress_line(reports: list[dict]) -> str:
    """The latest progress or milestone, as "40 % · text"."""
    for report in reversed(reports or []):
        if report.get("kind") in ("progress", "milestone"):
            pct = report.get("pct")
            return (f"{pct} % · " if isinstance(pct, int) else "") + str(report.get("text", ""))
    return ""


def decisions(reports: list[dict]) -> list[dict]:
    """The decisions, oldest first: {"at": "14:05", "text": …}."""
    return [{"at": time.strftime("%H:%M", time.localtime(float(r.get("at") or 0))), "text": str(r.get("text", ""))}
            for r in reports or [] if r.get("kind") == "decision"]
