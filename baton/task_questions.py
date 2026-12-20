"""AO-04: a running task asks the owner a question and waits for the answer.

Standard library only. The agent runs

    baton ask "Use SQLite or JSON?" --option SQLite --option JSON --default JSON --wait 8m

which writes one question file into the AO-03 outbox (`BATON_OUTBOX_DIR`, see
`outbox.py`) and waits. Baton's `Follower` reads it as hostile input (the text is
cleaned like a report: one line, no links, secret-shaped values masked) and hands
it to this task's `Desk`, which stores it in `Task.questions`, tells Huo
(`on_event`: Needs you, the task page, Telegram with one button per option) and
writes the answer back as `<question id>.answer` in the same folder. The command
prints it. With no answer in time it prints the default, or "pending" when the
agent gave none.

An answer is only text for that one task: it changes no permission, approves
nothing and starts nothing. Five questions a task at most; the sixth is refused at
once. Free text comes only from the task page; a Telegram button carries one of the
agent's own options. A question still open when the task ends is closed, and an
answer that comes after that is refused (the task has no outbox any more).
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

KIND = "question"
TASK_MAX = 5              # questions a task may ask
OPTIONS_MAX = 6           # options a question may offer
OPTION_MAX = 60           # bytes of UTF-8 an option keeps
TEXT_MAX = 500            # bytes of UTF-8 the question keeps
ANSWER_MAX = 500          # bytes of UTF-8 a free-text answer keeps
WAIT_DEFAULT = 300.0      # seconds `baton ask` waits when --wait is not given
WAIT_MIN = 5.0
WAIT_MAX = 600.0          # under Claude Code's 10-minute ceiling for one command
GRACE = 3.0               # Baton closes a question this long before the agent stops waiting
POLL = 0.5                # seconds between the agent's looks for the answer
SUFFIX = ".answer"
FILE_MAX = 4096

# A question's state in `Task.questions`.
PENDING, ANSWERED, EXPIRED, ENDED = "pending", "answered", "expired", "ended"
# What `answer()` returns.
OK = "ok"
UNKNOWN = "unknown"       # no such question
CLOSED = "closed"         # already answered, or timed out
GONE = "gone"             # the task is not running here any more
INVALID = "invalid"       # empty, or not one of the options where an option is needed
FAILED = "failed"         # the answer file could not be written

_QID = re.compile(r"[0-9]{1,20}-[0-9a-f]{8}", re.ASCII)
_WAIT = re.compile(r"\s*([0-9]+(?:\.[0-9]+)?)\s*(s|m|)\s*", re.ASCII | re.IGNORECASE)


def valid_id(question_id: str) -> bool:
    return bool(_QID.fullmatch(question_id or ""))


def parse_wait(text: str) -> float:
    """"8m", "90s" or "90" (seconds). Raises ValueError outside 5 s to 10 min."""
    match = _WAIT.fullmatch(str(text or ""))
    if not match:
        raise ValueError("--wait takes seconds or minutes, such as 90s or 8m.")
    seconds = float(match.group(1)) * (60 if match.group(2).lower() == "m" else 1)
    if not WAIT_MIN <= seconds <= WAIT_MAX:
        raise ValueError(f"--wait goes from {WAIT_MIN:g}s to {WAIT_MAX / 60:g}m.")
    return seconds


# ------------------------------------------------------------------ the agent's side

def ask(text: str, options: list[str] | tuple[str, ...] = (), default: str = "", wait: float = WAIT_DEFAULT,
        *, folder: str | None = None, sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic) -> tuple[str, str]:
    """Ask the owner and wait. Returns (how, text):

    ("answered", his answer), ("default", the default), ("pending", ""),
    ("refused", why) or ("ended", ""). Raises ValueError on a bad question."""
    from . import outbox

    text = " ".join(str(text or "").split())
    if not text:
        raise ValueError("Ask something.")
    options = [" ".join(str(o).split()) for o in options]
    if any(not o for o in options):
        raise ValueError("An option cannot be empty.")
    if len(set(options)) != len(options):
        raise ValueError("Each option once.")
    if len(options) > OPTIONS_MAX:
        raise ValueError(f"At most {OPTIONS_MAX} options.")
    default = " ".join(str(default or "").split())
    if default and options and default not in options:
        raise ValueError("--default must be one of the options.")
    if not WAIT_MIN <= wait <= WAIT_MAX:
        raise ValueError(f"--wait goes from {WAIT_MIN:g}s to {WAIT_MAX / 60:g}m.")
    record = {"kind": KIND, "text": outbox._cut(text, TEXT_MAX),
              "options": [outbox._cut(o, OPTION_MAX) for o in options],
              "default": outbox._cut(default, OPTION_MAX if options else ANSWER_MAX), "wait": wait}
    started = clock()
    path = outbox.drop(record, folder)
    reply = path.with_name(path.stem + SUFFIX)
    while True:
        got = _read_reply(reply)
        if got is not None:
            return got
        if clock() - started >= wait:
            break
        sleep(POLL)
    got = _read_reply(reply)       # one last look: Baton closes a little before this
    if got is not None:
        return got
    return ("default", default) if default else ("pending", "")


def _read_reply(path: Path) -> tuple[str, str] | None:
    try:
        with open(path, "rb") as f:
            raw = f.read(FILE_MAX + 1)
    except FileNotFoundError:
        return None
    except OSError as exc:
        log.warning("Could not read the owner's answer: %s", type(exc).__name__)
        return None
    try:
        value = json.loads(raw.decode("utf-8"))
    except ValueError:            # also UnicodeDecodeError: not Baton's file, or not whole yet
        return None
    if not isinstance(value, dict):
        return None
    status = value.get("status")
    if status == ANSWERED and isinstance(value.get("answer"), str):
        return "answered", value["answer"]
    if status == "refused":
        return "refused", str(value.get("reason") or "")
    if status == ENDED:
        return "ended", ""
    return None


# ------------------------------------------------------------------ Baton's side

def parse(value: dict) -> dict:
    """A question from a file's JSON, cleaned; {"kind": "question", "invalid": True} when it is not one."""
    from .outbox import _cut, clean_text

    bad = {"kind": KIND, "invalid": True}
    raw_options = value.get("options", [])
    if not isinstance(value.get("text"), str) or not isinstance(raw_options, list):
        return bad
    text = _cut(clean_text(value["text"]), TEXT_MAX)
    options: list[str] = []
    for item in raw_options:
        if not isinstance(item, str):
            return bad
        option = _cut(clean_text(item), OPTION_MAX)
        if not option or option in options:
            return bad
        options.append(option)
    if not text or len(options) > OPTIONS_MAX:
        return bad
    default = value.get("default", "")
    if not isinstance(default, str):
        return bad
    default = _cut(clean_text(default), OPTION_MAX if options else ANSWER_MAX)
    if default and options and default not in options:
        return bad
    wait = value.get("wait", WAIT_DEFAULT)
    if isinstance(wait, bool) or not isinstance(wait, (int, float)):
        return bad
    wait = min(max(float(wait), WAIT_MIN), WAIT_MAX)
    return {"kind": KIND, "text": text, "options": options, "default": default, "wait": wait}


def pending(questions: list[dict] | None, now: float | None = None) -> dict | None:
    """The oldest question still waiting for the owner, or None."""
    now = time.time() if now is None else now
    for q in questions or []:
        if q.get("state") == PENDING and float(q.get("deadline") or 0) > now:
            return q
    return None


class Desk:
    """One running task's questions: takes them from the follower, answers them.

    `save(task)` stores the task; `note(text)` writes one line to its log, only in
    `close()`, once the agent has ended: on Windows a line written while the agent
    writes to the same log can land on top of its output.
    `on_event(task, question, event)` tells Huo ("asked" or "settled")."""

    def __init__(self, root: Path, task, save: Callable, note: Callable[[str], None] = lambda _t: None,
                 on_event: Callable[[object, dict, str], None] | None = None,
                 *, clock: Callable[[], float] = time.time) -> None:
        self.root = Path(root)
        self._real = os.path.realpath(self.root)
        self._task = task
        self._save = save
        self._note = note
        self._on_event = on_event
        self._clock = clock
        self._lock = threading.Lock()
        self._closing = False
        self._closed = False
        self.invalid = 0
        self.refused = 0

    # -------------------------------------------------- from the follower
    def add(self, question_id: str, question: dict) -> None:
        if question.get("invalid"):
            self._reply(question_id, {"status": "refused", "reason": "Not a valid question."})
            self.invalid += 1
            return
        with self._lock:
            if len(self._task.questions) >= TASK_MAX:
                refused = True
            else:
                refused = False
                now = self._clock()
                record = {"id": question_id, "text": question["text"], "options": question["options"],
                          "default": question["default"], "asked_at": now,
                          "deadline": now + max(question["wait"] - GRACE, question["wait"] / 2),
                          "state": ENDED if self._closing else PENDING,
                          "answer": "", "answered_at": None, "via": ""}
                # A new list, so a save on another thread never sees one half changed.
                self._task.questions = [*self._task.questions, record]
        if refused:
            self._reply(question_id, {"status": "refused", "reason": f"At most {TASK_MAX} questions a task."})
            self.refused += 1
            return
        self._store()
        if record["state"] == PENDING:
            self._event(record, "asked")

    def tick(self) -> None:
        """Close the questions whose time ran out."""
        now = self._clock()
        self._settle(lambda q: q["state"] == PENDING and float(q["deadline"]) <= now, EXPIRED)

    def close(self) -> None:
        """The agent ended: what still waits is closed and no answer is taken any more."""
        with self._lock:
            self._closing = True
            first, self._closed = not self._closed, True
        self._settle(lambda q: q["state"] == PENDING, ENDED)
        if first:
            self._summary()

    def _summary(self) -> None:
        """One line in the task log: how many it asked and how they ended."""
        asked = self._task.questions
        if not (asked or self.invalid or self.refused):
            return
        answered = sum(q.get("state") == ANSWERED for q in asked)
        parts = [f"{len(asked)} asked", f"{answered} answered", f"{len(asked) - answered} without an answer"]
        if self.refused:
            parts.append(f"{self.refused} refused past the limit of {TASK_MAX}")
        if self.invalid:
            parts.append(f"{self.invalid} not valid")
        self._note("== Agent questions: " + ", ".join(parts))

    def closing(self) -> None:
        """The agent ended and the last files are being read: new questions start closed."""
        with self._lock:
            self._closing = True

    # -------------------------------------------------- from the page or Telegram
    def answer(self, question_id: str, text: str, *, free: bool, via: str) -> str:
        from .outbox import _cut, clean_text

        with self._lock:
            if self._closing:
                return GONE
            question = next((q for q in self._task.questions if q.get("id") == question_id), None)
            if question is None:
                return UNKNOWN
            if question["state"] != PENDING or float(question["deadline"]) <= self._clock():
                return CLOSED
            value = " ".join(str(text or "").split())
            if question["options"] and value in question["options"]:
                pass
            elif free:
                value = _cut(clean_text(value), ANSWER_MAX)
            else:
                return INVALID
            if not value:
                return INVALID
            if not self._reply(question_id, {"status": ANSWERED, "answer": value}):
                return FAILED
            done = {**question, "state": ANSWERED, "answer": value, "answered_at": self._clock(), "via": via}
            self._task.questions = [done if q is question else q for q in self._task.questions]
        self._store()
        self._event(done, "settled")
        return OK

    # -------------------------------------------------- inside
    def _settle(self, which: Callable[[dict], bool], state: str) -> None:
        with self._lock:
            changed = [{**q, "state": state} for q in self._task.questions if which(q)]
            if not changed:
                return
            by_id = {q["id"]: q for q in changed}
            self._task.questions = [by_id.get(q.get("id"), q) for q in self._task.questions]
        self._store()
        for q in changed:
            self._event(q, "settled")

    def _store(self) -> None:
        try:
            self._save(self._task)
        except Exception as exc:
            log.warning("Could not save a task's questions: %s", type(exc).__name__)

    def _event(self, question: dict, event: str) -> None:
        if self._on_event is None:
            return
        try:
            self._on_event(self._task, dict(question), event)
        except Exception as exc:
            log.warning("Could not pass on a task's question (%s): %s", event, type(exc).__name__)

    def _reply(self, question_id: str, value: dict) -> bool:
        """Write `<id>.answer` for the agent; never through a link the agent put there."""
        from .outbox import _is_link

        if not valid_id(question_id):
            return False
        if _is_link(self.root) or os.path.realpath(self.root) != self._real:
            log.warning("A task's outbox folder was replaced; its answer was not written")
            return False
        tmp = self.root / f".{question_id}-{secrets.token_hex(4)}{SUFFIX}.tmp"
        try:
            # "x": never opens a file (or a link) that is already there.
            with open(tmp, "x", encoding="utf-8") as f:
                json.dump(value, f, ensure_ascii=False)
            os.replace(tmp, self.root / f"{question_id}{SUFFIX}")   # replaces a link itself, not its target
        except OSError as exc:
            log.warning("Could not write the answer to a task's question: %s", type(exc).__name__)
            try:
                tmp.unlink(missing_ok=True)
            except OSError as exc2:
                log.warning("Could not remove a half-written answer: %s", type(exc2).__name__)
            return False
        return True


# ------------------------------------------------------------------ the running tasks

_desks: dict[str, Desk] = {}
_desks_lock = threading.Lock()


def register(task_id: str, desk: Desk) -> None:
    with _desks_lock:
        _desks[task_id] = desk


def unregister(task_id: str, desk: Desk) -> None:
    with _desks_lock:
        if _desks.get(task_id) is desk:
            del _desks[task_id]


def answer(task_id: str, question_id: str, text: str, *, free: bool = False, via: str = "page") -> str:
    """Answer one question of a running task. `free` allows text that is not an option (the page only)."""
    if not valid_id(question_id):
        return UNKNOWN
    with _desks_lock:
        desk = _desks.get(task_id)
    if desk is None:
        return GONE
    return desk.answer(question_id, text, free=free, via=via)


# ------------------------------------------------------------------ the page

def view(questions: list[dict] | None, running: bool, now: float | None = None) -> list[dict]:
    """What the task page draws for each question, oldest first."""
    now = time.time() if now is None else now
    out = []
    for q in questions or []:
        state = q.get("state")
        if state == PENDING and (not running or float(q.get("deadline") or 0) <= now):
            state = EXPIRED if running else ENDED
        out.append({"id": str(q.get("id", "")), "text": str(q.get("text", "")),
                    "options": [str(o) for o in q.get("options") or []], "default": str(q.get("default") or ""),
                    "state": state, "answer": str(q.get("answer") or ""), "via": str(q.get("via") or ""),
                    "at": time.strftime("%H:%M", time.localtime(float(q.get("asked_at") or 0))),
                    "until": time.strftime("%H:%M", time.localtime(float(q.get("deadline") or 0)))})
    return out


def signature(questions: list[dict] | None) -> str:
    """Changes when a question is asked or settled, so the open page knows to redraw."""
    return " ".join(f"{q.get('id')}:{q.get('state')}" for q in questions or [])


def prompt_rule(command: str) -> str:
    """The sentence the task prompt gets after the AO-03 one."""
    return (f'If you need the owner to decide something you cannot, ask with `{command} ask "…" '
            f'--option A --option B --default B --wait 8m` (give that command a longer timeout than '
            f'--wait); it prints the answer. At most {TASK_MAX} questions; never for a permission.')
