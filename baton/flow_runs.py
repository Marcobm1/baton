"""HX-80: the runs of his workflows (`flows.py` says what one is; docs/workflows.md).

A run keeps the steps it began with, so changing the workflow does not touch it, and one line in `flow_steps` for each
time a step is done. A step that ends and the move to the next one are written together: after Huo stops, a run goes on
from the step it was on, and one that ended is never done again. What was in the middle is said as it is:

- a message to an agent has a mark, written down before it is sent and saved in the conversation with it. If Huo stopped
  while sending it, the conversations are asked for that mark, and only one that nobody has is sent again;
- a command ends with Huo and nobody knows how far it got: the run pauses for him;
- a question, a wait and a step that waits for its turn are only a line, and are still there.

Anything that goes wrong pauses the run with the reason, and he says: try again, skip it or stop. Nothing is tried again
by itself but what passes alone: an agent without quota, two others at work, a container that starts.

`Flows` decides and keeps; what touches a conversation or a terminal is in `routes/flow_steps.py` (`doer`). One thread
looks at the runs while something moves and ends when all of them wait; the minute's tick wakes it for the clocks.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import db, flows, hooks
from .flows import AGENT, ASK, COMMAND, IF, STOP, WAIT
from .recurring import Gone, NoQuota, NotYet, Refused
from .recurring_when import DAYS, HOOK, moment, zone_info

_log = logging.getLogger(__name__)

QUEUED, GOING, ASKING, PAUSED, DONE, STOPPED = "queued", "going", "asking", "paused", "done", "stopped"
ALIVE, HELD = (QUEUED, GOING, ASKING, PAUSED), (GOING, ASKING, PAUSED)       # not ended; and taking a place of `at_once`
NEW, SENDING, SENT, RUNNING, ASKS, WAITS = "new", "sending", "sent", "running", "asks", "waits"      # a step in the middle
OK, FAILED, SKIPPED = "ok", "failed", "skipped"
OTHERS, ALLOWED, FORK = "others", "allowed", "fork"        # somebody else wrote what it began with; and he let its commands run; a fork's
EVERY = 2.0                     # seconds between looks while something moves
AGAIN = 20.0                    # until what could not start yet is tried again
PATIENCE = 2 * 3600.0           # how long something that should pass may take
MAX_WAITING = 20                # runs of one workflow that have not ended
MAX_NOTE, MAX_RESULT = 4000, 20_000
KEPT, KEPT_DAYS, KEPT_MOST = 50, 8, 500      # ended runs of each workflow: these, and those of these days, up to the last number


@dataclass(frozen=True)
class Run:
    id: str
    flow_id: str
    body: dict[str, Any]
    given: dict[str, dict[str, str]]          # {name: {text, who}}
    began: str                                # "" by him, or the id of the recurring template
    about: dict[str, Any]                     # the issue or pull request it began with
    trust: str
    state: str
    at: int
    why: str                                  # a text of the page by its name, with "|" and a word for it, or words
    created_at: float
    changed_at: float
    ended_at: float

    @property
    def name(self) -> str:
        return self.body["name"]

    @property
    def steps(self) -> list[dict[str, Any]]:
        return self.body["steps"]


@dataclass(frozen=True)
class Line:
    """One time a step was done, or is being done."""
    id: int
    run_id: str
    step: int
    state: str
    began_at: float
    ended_at: float
    until: float
    result: str
    thread_id: str
    more: dict[str, Any] = field(default_factory=dict)

    @property
    def mark(self) -> str:
        return f"{self.run_id}.{self.id}"


@dataclass(frozen=True)
class Message:
    """What a step writes in a conversation. It has the names of a recurring template: the same code sends it."""
    id: str
    title: str
    details: str                              # as the page shows it
    given: str                                # as the agent gets it, when somebody else's words are in it
    agent: str
    model: str
    effort: str
    thread_id: str
    folder: str
    asks: str
    copy: bool
    pull: tuple[str, int] | None
    outside: bool                             # it began with words of others: only where the agent asks him this much

    @property
    def timing(self) -> str:
        return HOOK if self.outside else DAYS

    @property
    def look(self) -> bool:
        return False                          # only a helper looks around (HX-110)


def in_words(t: dict[str, str], why: str) -> str:
    """A reason as the page says it: a text by its name, with its word, or words already."""
    key, _, word = why.partition("|")
    return t[key].format(word=word) if key in t else why


def needs_items(svc: Flows, t: dict[str, str]) -> list[dict[str, str]]:
    """What waits for him as "Needs you" items ({key, href, title}). The question itself is not said: a toast over any
    page shows it."""
    try:
        return [{"key": f"{run.id}:{line.id}", "href": f"/tasks/workflows?view=needs&run={run.id}",
                 "title": f"{t['fl_told_asks' if run.state == ASKING else 'fl_told_paused']}: {run.name}"} for run in svc.waiting() if (line := svc.now_at(run))]
    except Exception as exc:                        # the badge must not break a page
        _log.warning("Workflows: could not read what waits for him (%s)", type(exc).__name__)
        return []


def _run(row: Any) -> Run:
    return Run(**{f.name: json.loads(row[f.name]) if f.name in ("body", "given", "about") else row[f.name] for f in fields(Run)})


def _line(row: Any) -> Line:
    return Line(**{f.name: json.loads(row["more"]) if f.name == "more" else row[f.name] for f in fields(Line)})


class Flows:
    """`doer` does what a step says (`routes/flow_steps.Doer`); `on_waits(run, line)` tells him that one waits for him.
    `background=False`: nothing goes by itself, a test calls `look()`."""

    def __init__(self, data_dir: Path, *, zone: Callable[[], str], clock: Callable[[], float] = time.time, background: bool = True):
        self.data_dir, self.zone, self.clock, self.background = Path(data_dir), zone, clock, background
        self.doer: Any = None
        self.on_waits: Callable[[Run, Line], None] | None = None
        self._lock = threading.RLock()          # one decision at a time
        self._busy: set[str] = set()            # runs whose message is being sent by a thread of its own
        self._gate, self._again = threading.Lock(), threading.Event()
        self._thread: threading.Thread | None = None
        self._closed = False

    # ------------------------------------------------------------------ reading
    def get(self, run_id: str) -> Run | None:
        with db.connect(self.data_dir) as conn:
            row = conn.execute("SELECT * FROM flow_runs WHERE id = ?", (run_id,)).fetchone()
        return _run(row) if row else None

    def _where(self, where: str, *args: Any) -> list[Run]:
        with db.connect(self.data_dir) as conn:
            return [_run(r) for r in conn.execute(f"SELECT * FROM flow_runs WHERE {where}", args)]

    def recent(self, limit: int = 100) -> list[Run]:
        """The last ones, and the older ones that have not ended."""
        marks = ", ".join("?" * len(ALIVE))
        return self._where(f"state IN ({marks}) OR id IN (SELECT id FROM flow_runs ORDER BY created_at DESC LIMIT ?) ORDER BY created_at DESC", *ALIVE, limit)

    def waiting(self) -> list[Run]:
        """The ones that wait for him, the oldest first."""
        return self._where("state IN (?, ?) ORDER BY changed_at", ASKING, PAUSED)

    def unfinished(self, flow_id: str) -> int:
        with db.connect(self.data_dir) as conn:
            return self._count(conn, flow_id, ALIVE)

    @staticmethod
    def _count(conn: Any, flow_id: str, states: tuple[str, ...]) -> int:
        return conn.execute(f"SELECT COUNT(*) FROM flow_runs WHERE flow_id = ? AND state IN ({', '.join('?' * len(states))})", (flow_id, *states)).fetchone()[0]

    def lines(self, run_id: str) -> list[Line]:
        with db.connect(self.data_dir) as conn:
            return [_line(r) for r in conn.execute("SELECT * FROM flow_steps WHERE run_id = ? ORDER BY id", (run_id,))]

    def now_at(self, run: Run) -> Line | None:
        """The line of the step it is on: the open one, or the one that failed."""
        return next((x for x in reversed(self.lines(run.id)) if x.step == run.at), None)

    def threads(self) -> set[str]:
        """The conversations of the runs that have not ended: they are not old, however long he takes to answer."""
        with db.connect(self.data_dir) as conn:
            return {r["thread_id"] for r in conn.execute(
                f"SELECT DISTINCT s.thread_id FROM flow_steps s JOIN flow_runs r ON r.id = s.run_id WHERE s.thread_id != '' AND r.state IN ({', '.join('?' * len(ALIVE))})", ALIVE)}

    def running(self) -> bool:
        """A command of one runs now: an update of Huo, which would cut it, waits."""
        with db.connect(self.data_dir) as conn:
            return conn.execute("SELECT 1 FROM flow_steps WHERE state = ? AND ended_at = 0 LIMIT 1", (RUNNING,)).fetchone() is not None

    # ------------------------------------------------------------------ writing
    def _set(self, line: Line, **what: Any) -> None:
        """Change only these columns: the names are this module's. `more` is added to what there is."""
        if "more" in what:
            what["more"] = json.dumps({k: v for k, v in {**line.more, **what["more"]}.items() if v is not None}, ensure_ascii=False)
        with db.connect(self.data_dir) as conn:
            conn.execute(f"UPDATE flow_steps SET {', '.join(f'{k} = ?' for k in what)} WHERE id = ?", (*what.values(), line.id))

    def _add(self, run: Run, thread_id: str = "") -> None:
        with db.connect(self.data_dir) as conn:
            conn.execute("INSERT INTO flow_steps (run_id, step, state, began_at, thread_id) VALUES (?, ?, ?, ?, ?)", (run.id, run.at, NEW, self.clock(), thread_id))

    def _move(self, run: Run, line: Line, state: str, *, to: int | None = None, run_state: str = GOING, why: str = "", result: str | None = None,
              **more: Any) -> None:
        """The step ends so and the run is at `to`: both or none, so it is never done twice."""
        now = self.clock()
        kept = json.dumps({k: v for k, v in {**line.more, "waits": None, **more}.items() if v is not None}, ensure_ascii=False)
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE flow_steps SET state = ?, ended_at = ?, result = ?, more = ? WHERE id = ?",
                         (state, now, (line.result if result is None else result)[:MAX_RESULT], kept, line.id))
            conn.execute("UPDATE flow_runs SET state = ?, at = ?, why = ?, changed_at = ?, ended_at = ? WHERE id = ?",
                         (run_state, run.at if to is None else to, why[:500], now, 0 if run_state in ALIVE else now, run.id))

    def _become(self, run: Run, state: str, why: str = "") -> None:
        now = self.clock()
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE flow_runs SET state = ?, why = ?, changed_at = ?, ended_at = ? WHERE id = ?", (state, why[:500], now, 0 if state in ALIVE else now, run.id))

    def _pause(self, run: Run, line: Line, why: str, **more: Any) -> bool:
        """It cannot go on alone: his word is needed."""
        self._move(run, line, FAILED, run_state=PAUSED, why=why, wrong=why, **more)
        self._tell(run.id)
        return False

    def _tell(self, run_id: str) -> None:
        run = self.get(run_id)
        if self.on_waits is not None and run is not None and (line := self.now_at(run)):
            try:
                self.on_waits(run, line)
            except Exception as exc:                # a notice that fails does not stop the runs
                _log.warning("Workflows: could not tell him that %s waits (%s)", run_id, type(exc).__name__)

    # ------------------------------------------------------------------ beginning one
    def start(self, flow_id: str, values: dict[str, dict[str, str]], *, key: str, began: str = "", about: dict[str, Any] | None = None, trust: str = "") -> Run:
        """Begin a run, or give the one that this `key` began already. Gone: there is no such workflow; NotYet: too
        many of it have not ended."""
        with self._lock:
            flow = flows.get(self.data_dir, flow_id)
            if flow is None:
                raise Gone("fl_why_no_flow")
            given = {v["name"]: values.get(v["name"]) or {"text": v["default"], "who": ""} for v in flow["start"]}
            trust = trust or (OTHERS if any(v["who"] for v in given.values()) else "")
            body, now, run_id = {k: flow[k] for k in ("name", "at_once", "start", "steps")}, self.clock(), f"wf-{secrets.token_hex(4)}"
            with db.connect(self.data_dir) as conn:
                there = conn.execute("SELECT id FROM flow_runs WHERE flow_id = ? AND key = ?", (flow_id, key)).fetchone()
                if there is None:
                    if self._count(conn, flow_id, ALIVE) >= MAX_WAITING:
                        raise NotYet("fl_why_many")
                    conn.execute("INSERT INTO flow_runs (id, flow_id, key, body, given, began, about, trust, state, created_at, changed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 (run_id, flow_id, key, json.dumps(body, ensure_ascii=False), json.dumps(given, ensure_ascii=False), began, json.dumps(about or {}, ensure_ascii=False),
                                  trust, QUEUED, now, now))
            run = self.get(there["id"] if there else run_id)
        self.wake()
        return run  # type: ignore[return-value]

    # ------------------------------------------------------------------ going on
    def wake(self) -> None:
        if not self.background:
            return
        self._again.set()
        with self._gate:
            if self._thread is None and not self._closed:
                self._thread = threading.Thread(target=self._keep_looking, name="workflows", daemon=True)
                self._thread.start()

    def _keep_looking(self) -> None:
        while True:
            self._again.clear()
            moving = self.look()
            if moving:
                self._again.wait(EVERY)
            with self._gate:
                if self._closed or not moving and not self._again.is_set():
                    self._thread = None
                    return

    def tick(self) -> None:
        """The minute: what waited for a time, and the old ones go."""
        self._forget_old()
        self.wake()

    def close(self) -> None:
        """Huo stops. Before its conversations end: that is not how a step ends."""
        with self._gate:
            self._closed = True
            thread = self._thread
        self._again.set()
        if thread is not None:
            thread.join(timeout=5)

    def look(self) -> bool:
        """Take each run as far as it goes now. True while something moves by itself and has to be looked at soon."""
        moving = False
        with self._lock:
            for run in self._where("state IN (?, ?, ?) ORDER BY created_at, rowid", QUEUED, GOING, ASKING):
                if self._closed:
                    return False
                try:
                    moving = self._go(run) or moving
                except Exception as exc:            # one that breaks must not stop the others
                    self._broke(run, exc)
        return moving

    def _broke(self, run: Run, exc: Exception) -> None:
        _log.warning("Workflows: %s broke at its step %s (%s: %s)", run.id, run.at + 1, type(exc).__name__, exc)
        run = self.get(run.id) or run
        line = self.now_at(run)
        if line is not None and run.state in ALIVE:
            self._pause(run, line, "fl_why_broke")
        elif run.state in ALIVE:
            self._become(run, STOPPED, "fl_why_broke")

    def _go(self, run: Run) -> bool:
        if run.id in self._busy:
            return True
        if run.state == QUEUED:
            with db.connect(self.data_dir) as conn:
                if self._count(conn, run.flow_id, HELD) >= run.body["at_once"]:
                    return False
            self._become(run, GOING)
        while True:
            now = self.get(run.id)
            if now is None or now.state not in (GOING, ASKING):
                return False
            run = now
            if run.at >= len(run.steps):
                self._become(run, DONE)
                return False
            line = self.now_at(run)
            if line is None or line.ended_at:       # the second time round something that repeats
                self._add(run)
                line = self.now_at(run)
            step = run.steps[run.at]
            goes = _STEPS[step["do"]](self, run, step, line)
            if goes is not None:
                return goes

    # Each of these does what there is to do now for a step. None: it ended, look at the next one; True: it moves by
    # itself; False: it waits for him or for the clock.

    def _agent(self, run: Run, step: dict[str, Any], line: Line) -> bool | None:
        if line.state == NEW:
            if line.more.get("next", 0) > self.clock():
                return True
            return self._apart(run, lambda: self._send(run, step, line))
        if line.state == SENDING:                   # Huo stopped just then
            found = self.doer.find(line.mark)
            self._set(line, **({"state": SENT, "thread_id": found} if found else {"state": NEW, "more": {"said": "fl_note_again"}}))
            return None
        ended = self.doer.outcome(self._message(run, step, line), line)
        if ended is None:
            if line.until and self.clock() >= line.until:
                return self._pause(run, line, f"fl_why_late|{step['minutes']}", late=True)
            return True
        well, said = ended
        return self._move(run, line, OK, to=run.at + 1, result=said) if well else self._pause(run, line, said)

    def _apart(self, run: Run, work: Callable[[], None]) -> bool | None:
        """Opening a conversation takes minutes: in a thread of its own, and the other runs go on."""
        def go() -> None:
            try:
                work()
            except Exception as exc:                # a background thread must not die in silence
                with self._lock:
                    self._broke(run, exc)
            finally:
                with self._lock:
                    self._busy.discard(run.id)
                self.wake()
        self._busy.add(run.id)
        if self.background:
            threading.Thread(target=go, name=f"workflow-{run.id}", daemon=True).start()
            return True
        go()
        return None

    def _send(self, run: Run, step: dict[str, Any], line: Line) -> None:
        now = self.clock()
        since = line.more.get("since") or now
        self._set(line, state=SENDING)
        try:
            message = self._message(run, step, line)
            thread_id = self.doer.send(message)
        except (NotYet, NoQuota) as exc:
            with self._lock:
                if not self._ended(run):
                    if getattr(exc, "bad", False) and now - since > PATIENCE:
                        self._pause(run, line, str(exc))
                    else:
                        self._set(line, state=NEW, more={"waits": str(exc), "since": since, "next": now + AGAIN})
        except Refused as exc:
            with self._lock:
                if not self._ended(run):
                    self._pause(run, line, str(exc))
        else:
            with self._lock:
                stopped = self._ended(run)
                self._set(line, thread_id=thread_id, **({} if stopped else {"state": SENT, "until": self._limit(step), "more": {"waits": None}}))
            if stopped:                             # he stopped the run while the conversation was opening
                self.doer.halt(message, thread_id, "")

    def _ended(self, run: Run) -> bool:
        now = self.get(run.id)
        return now is None or now.state not in ALIVE

    def _limit(self, step: dict[str, Any]) -> float:
        return self.clock() + step["minutes"] * 60 if step.get("minutes") else 0.0

    def _command(self, run: Run, step: dict[str, Any], line: Line) -> bool | None:
        if line.state == NEW:
            if line.more.get("next", 0) > self.clock():
                return True
            if run.trust in (FORK, OTHERS):         # what somebody else wrote may be in what it runs
                return self._pause(run, line, f"fl_why_{run.trust}")
            self._set(line, state=RUNNING, until=self._limit(step))
            try:
                folder = step.get("project") or self.doer.folder(self._thread_of(run, step["in"]))
                terminal, typed = self.doer.run(folder, step["command"])
            except NotYet as exc:
                self._set(line, state=NEW, more={"waits": str(exc), "next": self.clock() + AGAIN})
                return True
            except Refused as exc:
                return self._pause(run, line, str(exc))
            self._set(line, more={"terminal": terminal, "command": typed, "waits": None})
            return True
        try:
            ended = self.doer.ran(line.more.get("terminal", ""))
        except KeyError:                            # silent: said to him as the reason of the pause
            return self._pause(run, line, "fl_why_cut")
        if ended is None:
            if line.until and self.clock() >= line.until:
                self.doer.halt(None, "", line.more["terminal"])
                return self._pause(run, line, f"fl_why_late_command|{step['minutes']}")
            return True
        code, printed = ended
        if code and not any(s["do"] == IF and s["of"] == step["name"] for s in run.steps):
            return self._pause(run, line, f"fl_why_exit|{code}", result=printed, exit=code)
        return self._move(run, line, OK, to=run.at + 1, result=printed, exit=code)

    def _ask(self, run: Run, step: dict[str, Any], line: Line) -> bool | None:
        if line.state == NEW:
            self._set(line, state=ASKS, until=self._limit(step), more={"text": flows.fill(step["text"], self._value(run))[1]})
            self._become(run, ASKING)
            self._tell(run.id)
            return None
        if line.until and self.clock() >= line.until:
            if step["late"] == STOP:
                return self._move(run, line, OK, run_state=STOPPED, why="fl_why_no_answer", late=True)
            return self._move(run, line, OK, to=run.at + 1, result=step["late"], late=True)
        return False

    def _if(self, run: Run, step: dict[str, Any], line: Line) -> bool | None:
        lines = self.lines(run.id)
        seen = self._last(lines, run, step["of"])
        met = seen is not None and {"choice": seen.result == step["value"], "exit": str(seen.more.get("exit", "")) == step["value"],
                                    "contains": step["value"].casefold() in seen.result.casefold()}[step["is"]]
        way, to, went = step["then" if met else "else"], run.at + 1, {"met": met}
        if way == STOP:
            return self._move(run, line, OK, run_state=STOPPED, why=f"fl_why_condition|{step['name']}", way="stop", **went)
        if isinstance(way, dict) and "to" in way:
            to, went["way"], went["goes"] = flows.index(run.steps, way["to"]), "to", way["to"]
        elif isinstance(way, dict):
            times = sum(1 for x in lines if x.step == run.at and x.more.get("way") == "repeat")
            went |= {"way": "repeat", "goes": way["repeat"], "time": times + 1, "most": way["times"]} if times < way["times"] else {"way": "enough", "most": way["times"]}
            to = flows.index(run.steps, way["repeat"]) if went["way"] == "repeat" else to
        return self._move(run, line, OK, to=to, **{"way": "go", **went})

    def _wait(self, run: Run, step: dict[str, Any], line: Line) -> bool | None:
        if line.state == NEW:
            self._set(line, state=WAITS, until=self._limit(step) or self._hour(step["until"]))
            return None
        return self._move(run, line, OK, to=run.at + 1) if self.clock() >= line.until else False

    def _hour(self, clock: str) -> float:
        zone, now = zone_info(self.zone()), self.clock()
        day = datetime.fromtimestamp(now, zone).date()
        at = moment(day, clock, zone)
        return at if at > now else moment(day + timedelta(days=1), clock, zone)

    def _stop(self, run: Run, step: dict[str, Any], line: Line) -> None:
        self._move(run, line, OK, run_state=STOPPED, why=flows.fill(step["text"], self._value(run))[1])

    # ------------------------------------------------------------------ what the steps say
    @staticmethod
    def _last(lines: list[Line], run: Run, name: str) -> Line | None:
        at = flows.index(run.steps, name)
        return next((x for x in reversed(lines) if x.step == at and x.state in (OK, SKIPPED)), None)

    def _value(self, run: Run) -> Callable[[str], tuple[str, str]]:
        """What a name in a text is, and who wrote it. A step that was not done says nothing."""
        lines = self.lines(run.id)

        def value(name: str) -> tuple[str, str]:
            if name.startswith("start."):
                one = run.given.get(name[6:]) or {"text": "", "who": ""}
                return one["text"], one["who"]
            whose, _, what = name.partition(".")
            seen = self._last(lines, run, whose)
            if seen is None:
                return "", ""
            if what:
                return str(seen.more.get(what, "")), ""         # an exit code, or his own words
            return seen.result, "" if run.steps[seen.step]["do"] == ASK else hooks.AGENT
        return value

    def _thread_of(self, run: Run, name: str) -> str:
        """The conversation of a step, also of one that went on in another's."""
        found = self._last(self.lines(run.id), run, name)
        if found is None or not found.thread_id:
            raise Refused(f"fl_why_no_chat|{name}")
        return found.thread_id

    def _message(self, run: Run, step: dict[str, Any], line: Line) -> Message:
        first = step
        while first.get("go_on"):                   # who it is with is said in the step that began it
            first = run.steps[flows.index(run.steps, first["go_on"])]
        given, shown, others = flows.fill(step["text"], self._value(run))
        about = run.about
        return Message(id=line.mark, title=f"{run.name}: {step['name']}", details=shown, given=given if others else "", agent=first["agent"], model=first.get("model", ""),
                       effort=first.get("effort", ""), thread_id=line.thread_id or (self._thread_of(run, step["go_on"]) if step.get("go_on") else ""),
                       folder=first["project"], asks=first["asks"], copy=bool(first.get("copy")), outside=bool(run.trust),
                       pull=(about["repo"], about["number"]) if about.get("kind") == "pr" and about["repo"] == first["project"] else None)

    # ------------------------------------------------------------------ his presses
    def answer(self, run_id: str, line_id: int, choice: str, note: str = "") -> None:
        """What he answers to the question of that line. One already answered is not answered again."""
        with self._lock:
            run = self.get(run_id)
            line = self.now_at(run) if run else None
            if run is None or run.state != ASKING or line is None or line.id != line_id or line.ended_at:
                raise Refused("fl_err_answered")
            step = run.steps[run.at]
            if choice not in step["choices"] or len(note) > MAX_NOTE:
                raise Refused("fl_err_choice")
            self._move(run, line, OK, to=run.at + 1, result=choice, note=note.strip() or None if step.get("note") else None)
        self.wake()

    def press(self, run_id: str, what: str) -> None:
        """`again`, `skip` or `allow` (its commands may run) for one that is paused; `stop` for any that has not ended."""
        halt: tuple[Any, ...] | None = None
        with self._lock:
            run = self.get(run_id)
            line = self.now_at(run) if run else None
            if run is None or run.state not in ALIVE or what != "stop" and (run.state != PAUSED or line is None):
                raise Refused("fl_err_ended")
            if what == "stop":
                halt = self._halts(run, line)
                if line is not None and not line.ended_at:
                    self._move(run, line, FAILED, run_state=STOPPED, why="fl_why_you")
                else:
                    self._become(run, STOPPED, "fl_why_you")
            elif what == "skip":
                said = self.doer.last(line.thread_id) if line.thread_id else None         # what its conversation says by now
                self._move(run, line, SKIPPED, to=run.at + 1, result=said)
            elif what in ("again", "allow"):
                self._retry(run, line, allow=what == "allow")
            else:
                raise Refused("fl_err_ended")
        if halt:
            self.doer.halt(*halt)
        self.wake()

    def _halts(self, run: Run, line: Line | None) -> tuple[Any, ...] | None:
        if line is None or line.ended_at and not line.more.get("late"):
            return None
        step = run.steps[run.at]
        if step["do"] == AGENT and line.thread_id and line.state in (SENT, FAILED):
            return self._message(run, step, line), line.thread_id, ""
        return (None, "", line.more["terminal"]) if step["do"] == COMMAND and line.more.get("terminal") else None

    def _retry(self, run: Run, line: Line, *, allow: bool) -> None:
        if allow:
            if run.trust != OTHERS:                 # a fork's never run
                raise Refused("fl_err_ended")
            with db.connect(self.data_dir) as conn:
                conn.execute("UPDATE flow_runs SET trust = ? WHERE id = ?", (ALLOWED, run.id))
        if line.more.get("late") and line.thread_id:            # it was sent: wait for it again
            self._set(line, state=SENT, ended_at=0, until=self._limit(run.steps[run.at]), more={"late": None})
        else:
            if line.thread_id:
                self.doer.go_on(line.thread_id)
            self._add(run, "" if run.why == "rt_why_deleted" else line.thread_id)
        self._become(run, GOING)

    # ------------------------------------------------------------------ the old ones
    def _forget_old(self) -> None:
        with self._lock, db.connect(self.data_dir) as conn:
            old = [r["id"] for r in conn.execute(
                "SELECT id FROM (SELECT id, ended_at, ROW_NUMBER() OVER (PARTITION BY flow_id ORDER BY ended_at DESC) AS n FROM flow_runs WHERE ended_at > 0)"
                " WHERE n > ? OR n > ? AND ended_at < ?", (KEPT_MOST, KEPT, self.clock() - KEPT_DAYS * 86400))]
            self._drop(conn, old)

    @staticmethod
    def _drop(conn: Any, ids: list[str]) -> None:
        conn.executemany("DELETE FROM flow_steps WHERE run_id = ?", [(i,) for i in ids])
        conn.executemany("DELETE FROM flow_runs WHERE id = ?", [(i,) for i in ids])

    def forget(self, flow_id: str) -> None:
        """He deleted the workflow: its runs, that have ended, go with it."""
        with self._lock, db.connect(self.data_dir) as conn:
            self._drop(conn, [r["id"] for r in conn.execute("SELECT id FROM flow_runs WHERE flow_id = ?", (flow_id,))])


_STEPS: dict[str, Callable[..., bool | None]] = {AGENT: Flows._agent, COMMAND: Flows._command, ASK: Flows._ask, IF: Flows._if, WAIT: Flows._wait, STOP: Flows._stop}
