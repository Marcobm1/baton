"""HX-90: the preparation of a copy, seen while it happens: the copy itself and then his commands for a new one.

T3 Code shows a card in the conversation while a thread's worktree is prepared. Here a `Setup` is that work: it goes in
a thread of its own, so the page only asks how it is, and it goes on when he looks at something else. Its stages are
the copy (`chat_copies.create`) and each command he marked for a new copy, in his order. One marked "the agent waits"
(`waits`) goes before what follows it, and the agent starts when all of those ended well; the others start at their turn
and are not waited for. Each runs in a terminal he can open, whose shell ends with the command, so how it ended is known.

- Only lines he saved run (`project_commands`), never something the folder brings; and none without terminals.
- What failed can be tried again: the copy from the start, a command by itself.
- Cancel ends what is running. The copy goes only if `copy_rules` finds nothing that is only there; else it stays.
- How it went is kept with the copy (`chat_copies.setup`), so a failure is still said after Huo starts again.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import db, project_commands
from .terminals import TerminalError, Terminals, ending, printed

_log = logging.getLogger(__name__)
WAIT, GOING, OK, BAD, OFF = "wait", "going", "ok", "bad", "off"
KEPT = 40                       # setups remembered
TAIL, MORE = 4, 60              # lines of what a command printed: on the card, and when he opens it


class Failed(Exception):
    """The copy could not be made; the text is what the page says."""


def _stage(key: str, **more: Any) -> dict[str, Any]:
    return {"key": key, "state": WAIT, "began": 0.0, "ended": 0.0, "why": "", "said": "", "terminal": "", "code": None, **more}


class Setup:
    def __init__(self, repo: str):
        self.id, self.repo, self.made = secrets.token_hex(8), repo, time.time()
        self.stages = [_stage("copy")]
        self.copy: dict[str, Any] | None = None
        self.over = False                        # he cancelled it
        self.hidden = False                      # he put its card away
        self.naming = False                      # a model is writing the name of its branch
        self.make: Callable[[Setup], dict[str, Any]] | None = None

    @property
    def key(self) -> str:
        return self.copy["key"] if self.copy else ""

    @property
    def go(self) -> bool:
        """Whether the agent may start: the copy is there, and what it waits for ended well."""
        return not self.over and self.stages[0]["state"] == OK and all(s["state"] == OK for s in self.stages if s.get("waits"))

    @property
    def phase(self) -> str:
        states = {s["state"] for s in self.stages}
        if self.over:
            return OFF
        if self.stages[0]["state"] == BAD or any(s["state"] == BAD for s in self.stages if s.get("waits")):
            return BAD
        return GOING if states & {GOING, WAIT} else BAD if BAD in states else OK


class Setups:
    def __init__(self, data_dir: Path, terminals: Terminals, ready: Callable[[], bool], undo: Callable[[dict[str, Any]], str]):
        """`ready` says whether he may have terminals here: without them no command runs. `undo` deletes a copy he no
        longer wants, or says why it stays."""
        self.data_dir, self.terminals, self.ready, self.undo = Path(data_dir), terminals, ready, undo
        self._all: dict[str, Setup] = {}
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ what there is
    def get(self, id_: str) -> Setup | None:
        with self._lock:
            return self._all.get(id_)

    def of(self, key: str) -> Setup | None:
        """The one of a copy; after a restart, how it was."""
        with self._lock:
            found = next((s for s in reversed(self._all.values()) if s.key == key), None)
        return found or self._kept(key)

    def at_work(self, key: str) -> bool:
        with self._lock:
            return any(s.key == key and any(x["state"] == GOING for x in s.stages) for s in self._all.values())

    def making(self) -> bool:
        """A copy, or what an agent waits for, is half done: an update of Huo waits."""
        with self._lock:
            return any(s["state"] == GOING and (s["key"] == "copy" or s.get("waits")) for one in self._all.values() for s in one.stages)

    def view(self, one: Setup, more: bool = False) -> dict[str, Any]:
        """For the page. `more`: the last lines of each command instead of a few."""
        now = time.time()
        with self._lock:
            stages = [{"key": s["key"], "id": s.get("id", ""), "name": s.get("name", ""), "waits": bool(s.get("waits")), "state": s["state"], "why": s["why"], "code": s["code"],
                       "terminal": s["terminal"], "seconds": round((s["ended"] or now) - s["began"]) if s["began"] else 0,
                       "said": "\n".join(self._said(s).splitlines()[-(MORE if more else TAIL):])} for s in one.stages]
            return {"id": one.id, "repo": one.repo, "key": one.key, "branch": one.copy["branch"] if one.copy else "", "phase": one.phase, "go": one.go, "naming": one.naming, "stages": stages,
                    "seconds": round(max((s["ended"] for s in one.stages), default=0) - one.made) if one.phase != GOING else round(now - one.made)}

    def _said(self, stage: dict[str, Any]) -> str:
        if stage["state"] != GOING or not stage["terminal"]:
            return stage["said"]
        try:
            terminal = self.terminals.get(stage["terminal"])
        except TerminalError:                    # silent: he closed it, and the thread that follows it says so
            return stage["said"]
        return printed(terminal.since(0, 0)[1], ending(terminal.shell, "").strip())

    # ------------------------------------------------------------------ what it does
    def begin(self, repo: str, make: Callable[[Setup], dict[str, Any]]) -> Setup:
        """Make a copy and prepare it. `make` raises Failed with why it could not."""
        one = Setup(repo)
        one.make = make
        self._add(one)
        self._start(one)
        return one

    def adopt(self, copy: dict[str, Any]) -> Setup:
        """A copy made already: only his commands, all at once, and they are open when this returns."""
        one = Setup(copy["repo"])
        one.copy, one.stages[0]["state"] = copy, OK
        one.stages[0]["began"] = one.stages[0]["ended"] = time.time()
        self._add(one)
        self._plan(one)
        for stage in one.stages[1:]:
            self._open(one, stage)
        if len(one.stages) > 1:
            self._start(one)
        return one

    def _add(self, one: Setup) -> None:
        with self._lock:
            self._all[one.id] = one
            for old in [s.id for s in self._all.values() if s.phase != GOING][:-KEPT]:
                del self._all[old]

    def _start(self, one: Setup) -> None:
        threading.Thread(target=self._run, args=(one,), name="copy-setup", daemon=True).start()

    def _run(self, one: Setup) -> None:
        try:
            if one.copy is None and not self._copy(one):
                return
            self._follow(one)
        except Exception as exc:
            _log.warning("The preparation of a copy broke (%s)", type(exc).__name__)
            with self._lock:
                for stage in one.stages:
                    if stage["state"] in (GOING, WAIT):
                        self._end(stage, BAD, why="broke")
        finally:
            self._keep(one)

    def _copy(self, one: Setup) -> bool:
        stage = one.stages[0]
        with self._lock:
            stage.update(state=GOING, began=time.time(), ended=0.0, why="")
        try:
            copy = one.make(one)
        except Failed as exc:
            with self._lock:
                self._end(stage, OFF if one.over else BAD, why=str(exc))
            return False
        with self._lock:
            one.copy = copy
            self._end(stage, OK)
            over = one.over                      # `cancel` came before there was a copy, so it did not see it
            if not over:
                self._plan(one)
        if over and (why := self.undo(copy)):
            _log.info("The copy of a cancelled preparation stays: %s", why)
        return not over

    def _plan(self, one: Setup) -> None:
        if not self.ready():
            return
        have = {s.get("id") for s in one.stages}
        one.stages += [_stage("command", id=c["id"], name=c["name"], command=c["command"], waits=bool(c.get("waits")))
                       for c in project_commands.of(self.data_dir, one.copy["key"]) if c["on_copy"] and c["id"] not in have]

    def _open(self, one: Setup, stage: dict[str, Any]) -> None:
        try:
            terminal = self.terminals.open(one.copy["key"], one.copy["path"], name=stage["name"], command_id=stage["id"])
            terminal.write(ending(terminal.shell, stage["command"]) + "\r")
        except TerminalError as exc:            # no room for another: the copy is made all the same
            _log.warning("A copy's command did not start (%s)", exc.key)
            with self._lock:
                stage["began"] = time.time()
                self._end(stage, BAD, why=exc.key)
            return
        with self._lock:
            stage.update(state=GOING, began=time.time(), ended=0.0, why="", said="", code=None, terminal=terminal.id)

    def _follow(self, one: Setup) -> None:
        """Start each in his order, not past one the agent waits for, and see how each ends."""
        while not one.over:
            with self._lock:
                held = next((i for i, s in enumerate(one.stages) if s.get("waits") and s["state"] != OK), len(one.stages))
                next_ = [s for s in one.stages[:held + 1] if s["state"] == WAIT]
                going = [s for s in one.stages if s["state"] == GOING]
            if not next_ and not going:
                return
            for stage in next_:
                self._open(one, stage)
            changed = bool(next_)
            for stage in going:
                changed = self._look(stage) or changed
            if changed:
                self._keep(one)
            time.sleep(.15 if time.time() - one.made < 120 else 1)

    def _look(self, stage: dict[str, Any]) -> bool:
        try:
            terminal = self.terminals.get(stage["terminal"])
        except TerminalError:                    # silent: he closed it, which is said on the card
            with self._lock:
                self._end(stage, OFF, why="closed")
            return True
        code = terminal.code if terminal.code is not None else terminal.pty.exit_code() if terminal.ended else None
        if not terminal.ended or code is None:
            return False
        with self._lock:
            stage["said"], stage["code"] = "\n".join(self._said(stage).splitlines()[-MORE:]), code
            self._end(stage, BAD if code else OK, why="code" if code else "")
        return True

    @staticmethod
    def _end(stage: dict[str, Any], state: str, why: str = "") -> None:
        stage.update(state=state, ended=time.time(), why=why)

    # ------------------------------------------------------------------ his presses
    def retry(self, one: Setup) -> None:
        """What failed, again: the copy, or each command that did not end well."""
        with self._lock:
            if one.over or one.phase == GOING:
                return
            for stage in one.stages:
                if stage["state"] in (BAD, OFF):
                    stage.update(state=WAIT, why="", said="", code=None, terminal="")
            one.made += time.time() - max((s["ended"] for s in one.stages), default=one.made)      # what it waited for him is not its time
            self._all[one.id] = one              # one that was read from the disk
        self._start(one)

    def stop(self, one: Setup) -> None:
        """End its commands and leave the copy as it is."""
        with self._lock:
            mine = [s for s in one.stages[1:] if s["state"] in (GOING, WAIT)]
            for stage in mine:
                stage["said"] = "\n".join(self._said(stage).splitlines()[-MORE:])
                self._end(stage, OFF, why="stopped")
        for stage in mine:
            if stage["terminal"]:
                self.terminals.close(stage["terminal"])
        self._keep(one)

    def cancel(self, one: Setup) -> str:
        """He does not want it: what is running ends, and the copy goes unless something is only there. Why it stays."""
        with self._lock:
            again, one.over, made = one.over, True, one.copy
        self.stop(one)
        return self.undo(made) if made and not again else ""

    def dismiss(self, one: Setup) -> None:
        with self._lock:
            one.hidden = True                    # or its thread, which writes once more as it ends, would bring it back
            self._all.pop(one.id, None)
            if one.copy:
                self._write(one.copy["id"], "")

    # ------------------------------------------------------------------ after a restart
    def _keep(self, one: Setup) -> None:
        with self._lock:
            if not one.copy or one.over or one.hidden:
                return
            said = "" if one.phase == OK else json.dumps({"id": one.id, "made": one.made, "stages": one.stages}, ensure_ascii=False)
            self._write(one.copy["id"], said)

    def _write(self, copy_id: str, said: str) -> None:
        with db.connect(self.data_dir) as conn:
            conn.execute("UPDATE chat_copies SET setup = ? WHERE id = ?", (said, copy_id))

    def _kept(self, key: str) -> Setup | None:
        from . import chat_copies
        copy = next((c for c in chat_copies.every(self.data_dir) if c["key"] == key), None)
        if copy is None:
            return None
        with db.connect(self.data_dir) as conn:
            raw = conn.execute("SELECT setup FROM chat_copies WHERE id = ?", (copy["id"],)).fetchone()["setup"]
        try:
            said = json.loads(raw) if raw else None
            if not said:
                return None
            one = Setup(copy["repo"])
            one.id, one.made, one.copy = str(said["id"]), float(said["made"]), copy
            one.stages = [_stage("copy") | s for s in said["stages"]]
        except (ValueError, KeyError, TypeError):   # silent: as if nothing had been said
            return None
        for stage in one.stages:                     # its terminals ended with Huo
            if stage["state"] in (GOING, WAIT):
                self._end(stage, BAD, why="cut")
            stage["terminal"] = ""
        with self._lock:
            self._all[one.id] = one
        return one
