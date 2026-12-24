"""Learn section (LE-22): code he writes in a part, checked by tests he does not see.

A ``python check`` block has a statement, what the box starts with, and tests
(docs/learning.md#python-he-writes-le-22-2026-12-24). He writes, presses Check, and the
page says how many tests pass and, of the first one that does not, what was called, what
came back and what was expected.

Two rules of LE-07 change here, and only for these blocks:

- **The page sends code**: his. It names the block too, which is read from disk now
  (``find_code``) and refused when it is not the one he sees. His code goes with the block's
  tests (``program``) to the same container as a ``python run`` block, with the same limits,
  through the same gate (``LearnRunner.run_program``): no network, no folder of the PC, one at a
  time. It never runs on the host, and nowhere does a page choose what the program is made of.
- **What the content knows and he does not**: the tests stay on the server. Before he passes a
  reply has at most one of them, the first that fails (``Report.failed``); a hint only when he
  asks for it; the explanation when he passes. ``test_le22_his_code.py`` looks in every page,
  export and prompt.

``CodeStore`` keeps what he wrote, so it is there on the phone too: the ``learn_code`` table,
in the progress export.
"""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import db, learn_judge
from .learn_correct import clean
from .learn_progress import iso
from .learn_run import SHA, Refused, RunResult
from .learning import CodeTest, Course, PythonCheck, Topic, read_part

MAX_CODE = 20_000             # characters of his code (the box's maxlength too)


# --- which block, and what runs --------------------------------------------------------

def find_code(course: Course, subject_id: str, topic_id: str, part_id: str, item: str, sha) -> tuple[Topic, PythonCheck]:
    """The block he answers, read from disk now: 404 when there is none, 409 when it is not the one he sees."""
    subject = course.subject(subject_id)
    topic = subject.topic(topic_id) if subject else None
    part = topic.part(part_id) if topic else None
    if topic is None or part is None:
        raise Refused(404, "learn_run_no_block")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise Refused(400, "learn_run_bad_request")
    fresh = read_part(course.root, topic.dir, Path(part.file).name)
    block = next((b for b in fresh.codes if b.id == item), None) if fresh is not None else None
    if block is None:
        raise Refused(404, "learn_run_no_block")
    if not secrets.compare_digest(block.sha, sha):
        raise Refused(409, "learn_run_changed")
    return topic, block


def his_code(raw) -> str:
    """What he wrote, as it is kept and run. ``Refused`` when it is not text or is too long."""
    if not isinstance(raw, str):
        raise Refused(400, "learn_run_bad_request")
    code = clean(raw).encode("utf-8", "replace").decode("utf-8")
    if len(code) > MAX_CODE:
        raise Refused(413, "learn_code_too_long")
    return code


def program(block: PythonCheck, code: str, nonce: str) -> str:
    """What the container's Python reads: ``learn_judge`` and one line that calls it. His code and the tests
    go in as one ASCII string of JSON, so nothing in them is read as part of the program."""
    job = {"code": code, "setup": block.setup, "tests": [{"call": t.call, t.kind: t.want} for t in block.tests]}
    source = Path(learn_judge.__file__).read_text(encoding="utf-8")
    return f"{source}\n\njudge(json.loads({json.dumps(job)!r}), {nonce!r})\n"


# --- what came back ----------------------------------------------------------------------

@dataclass
class Fault:
    """An error of his code: ``NameError``, what it says, and the line of his code it comes from."""
    type: str
    text: str
    line: int | None = None
    code: str = ""


@dataclass
class Failed:
    """The first test that does not pass: the only one he gets to see before he passes."""
    n: int                    # from 1
    test: CodeTest
    got: str = ""
    error: Fault | None = None


@dataclass
class Report:
    total: int
    right: int = 0
    failed: Failed | None = None
    error: Fault | None = None        # his code did not get to the tests
    said: str = ""                    # what it printed: by itself, or in the test that failed
    broken: bool = False              # the block's own ``setup`` fails: not his fault
    stopped: str = ""                 # time | output | died: it did not end by itself

    @property
    def passed(self) -> bool:
        return self.right == self.total and not (self.failed or self.error or self.broken or self.stopped)


def _fault(raw) -> Fault | None:
    if not isinstance(raw, dict):
        return None
    line = raw.get("line")
    return Fault(str(raw.get("type") or "Error"), str(raw.get("text") or ""), line if type(line) is int else None,
                 str(raw.get("code") or ""))


def _told(output: str, nonce: str) -> list[dict]:
    """The lines ``learn_judge`` wrote, in order. What does not read as one of them is his code's own output."""
    out = []
    for line in output.splitlines():
        if not line.startswith(nonce + " "):
            continue
        try:
            told = json.loads(line[len(nonce) + 1:])
        except ValueError:            # cut by the limit of the output
            continue
        if isinstance(told, dict):
            out.append(told)
    return out


def report(block: PythonCheck, result: RunResult, nonce: str) -> Report:
    """What a run says about his code. Whatever is not there did not pass."""
    found = Report(len(block.tests))
    begun, ended, said = -1, False, ""
    for told in _told(result.output, nonce):
        at, n = told.get("at"), told.get("n")
        if at == "code":
            found.error, said = _fault(told.get("error")), str(told.get("said") or "")
        elif at == "setup":
            found.broken = True
        elif at == "begin" and type(n) is int:
            begun = n
        elif at == "test" and n == begun and 0 <= begun < found.total:
            if told.get("ok") is True:
                found.right += 1
            elif found.failed is None:
                found.failed = Failed(n + 1, block.tests[n], str(told.get("got") or ""), _fault(told.get("error")))
                said = str(told.get("said") or "") or said
        elif at == "end":
            ended = True
    found.said = said
    if not (ended or found.error or found.broken):
        found.stopped = "time" if result.timed_out else "output" if result.exit_code is None else "died"
        if found.failed is None and 0 <= begun < found.total and begun == found.right:
            found.failed = Failed(begun + 1, block.tests[begun])
    return found


def check(runner, course: Course, topic: Topic, part_id: str, block: PythonCheck, code: str) -> Report:
    nonce = "huo-" + secrets.token_hex(12)
    name = f"{topic.subject}/{topic.id}/{part_id} code {block.id} ({block.sha[:12]})"
    return report(block, runner.run_program(course, topic, program(block, code, nonce), name), nonce)


# --- what he wrote -------------------------------------------------------------------------

@dataclass
class Tried:
    code: str = ""
    tries: int = 0
    hints: int = 0                    # how many he has asked for
    passed_at: float | None = None    # the first time


@dataclass
class CodeStore:
    """The ``learn_code`` table: his code in each block, on this computer only."""
    data_dir: Path | str
    clock: Callable[[], float] = field(default=time.time)

    def of_part(self, subject: str, topic: str, part: str) -> dict[str, Tried]:
        with db.connect(Path(self.data_dir)) as conn:
            return {r["item"]: Tried(r["code"], r["tries"], r["hints"], r["passed_at"]) for r in conn.execute(
                "SELECT * FROM learn_code WHERE subject=? AND topic=? AND part=?", (subject, topic, part))}

    def _write(self, where: tuple[str, str, str, str], change: str, values: tuple = ()) -> Tried:
        now = self.clock()
        with db.connect(Path(self.data_dir)) as conn:
            conn.execute("INSERT OR IGNORE INTO learn_code(subject, topic, part, item, updated_at) VALUES (?,?,?,?,?)",
                         (*where, now))
            conn.execute(f"UPDATE learn_code SET {change}, updated_at=? WHERE subject=? AND topic=? AND part=? AND item=?",
                         (*values, now, *where))
            r = conn.execute("SELECT * FROM learn_code WHERE subject=? AND topic=? AND part=? AND item=?", where).fetchone()
        return Tried(r["code"], r["tries"], r["hints"], r["passed_at"])

    def keep(self, where: tuple[str, str, str, str], code: str) -> Tried:
        return self._write(where, "code=?", (code,))

    def tried(self, where: tuple[str, str, str, str], code: str, passed: bool) -> Tried:
        return self._write(where, "code=?, tries=tries+1, passed_at=COALESCE(passed_at, ?)",
                           (code, self.clock() if passed else None))

    def hint(self, where: tuple[str, str, str, str], most: int) -> Tried:
        """One more hint, up to the ``most`` the block has."""
        return self._write(where, "hints=MIN(hints+1, ?)", (most,))

    def export(self) -> dict:
        with db.connect(Path(self.data_dir)) as conn:
            return {"code": [{"subject": r["subject"], "topic": r["topic"], "part": r["part"], "id": r["item"], "code": r["code"],
                              "tries": r["tries"], "hints": r["hints"], "passed_at": iso(r["passed_at"]),
                              "updated_at": iso(r["updated_at"])}
                             for r in conn.execute("SELECT * FROM learn_code ORDER BY subject, topic, part, item")]}
