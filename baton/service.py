"""HX-93: Huo starts by itself with Windows, as a scheduled task that opens when he signs in.

It is the same task his computer already had by hand (docs/self-update.md): no window, no time limit, started
again if it falls, and never two at once. Task Scheduler and nothing else: no administrator, no service account,
no password kept anywhere. The task is known by its name (`BATON_SCHEDULED_TASK`), and by what it runs: one of
that name that starts something else, or the Huo of another folder, is not touched unless he says so.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from .watchdog import _NO_WINDOW, _SAFE_TASK_NAME, answering_build, health_url

SPACE = "{http://schemas.microsoft.com/windows/2004/02/mit/task}"
WAIT = 90.0                 # seconds for Huo to answer after it is started
ROOT = Path(__file__).resolve().parent.parent
_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.3" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{about}</Description></RegistrationInfo>
  <Principals><Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <RestartOnFailure><Count>3</Count><Interval>PT1M</Interval></RestartOnFailure>
    <UseUnifiedSchedulingEngine>true</UseUnifiedSchedulingEngine>
  </Settings>
  <Triggers><LogonTrigger><UserId>{user}</UserId></LogonTrigger></Triggers>
  <Actions Context="Author"><Exec><Command>{command}</Command><Arguments>{arguments}</Arguments><WorkingDirectory>{folder}</WorkingDirectory></Exec></Actions>
</Task>
"""


class ServiceError(RuntimeError):
    """`str()` is for him: it never has what a program printed."""


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["schtasks", *args], capture_output=True, timeout=30, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ServiceError(f"Task Scheduler did not answer ({type(exc).__name__}).") from exc


class Service:
    def __init__(self, name: str = "Baton", *, port: int = 8787, host: str = "127.0.0.1", root: Path = ROOT, python: str = "",
                 run: Callable[..., Any] | None = None, probe: Callable[[str], str] | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
        if not _SAFE_TASK_NAME.fullmatch(name or ""):
            raise ServiceError("BATON_SCHEDULED_TASK is not a name for a scheduled task.")
        self.name, self.port, self.root = name, port, Path(root)
        self.url = health_url(host, port)
        self.python = python or self._python()
        self.run, self.probe, self.sleep, self.clock = run or _schtasks, probe or answering_build, sleep, clock

    def _python(self) -> str:
        """The Python of this installation that opens no window."""
        for folder in (self.root / ".venv" / "Scripts", Path(sys.prefix) / "Scripts", Path(sys.prefix)):
            if (folder / "pythonw.exe").is_file():
                return str(folder / "pythonw.exe")
        raise ServiceError("pythonw.exe is not in this installation. Make its .venv again (README, Quick start).")

    @property
    def arguments(self) -> str:
        return f"-m baton serve --port {self.port}"

    # -------------------------------------------------------------- what there is
    def installed(self) -> dict[str, str] | None:
        """{command, arguments, folder} of the task of that name, or None."""
        done = self.run("/Query", "/TN", self.name, "/XML")
        if done.returncode:
            return None
        raw = done.stdout
        text = raw.decode("utf-16", "replace") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("mbcs" if os.name == "nt" else "utf-8", "replace")
        try:
            action = ET.fromstring(text[text.index("<Task"):]).find(f".//{SPACE}Exec")
        except (ValueError, ET.ParseError) as exc:
            raise ServiceError(f"The scheduled task {self.name} could not be read.") from exc
        said = {key: (action.findtext(SPACE + tag) or "").strip() if action is not None else ""
                for key, tag in (("command", "Command"), ("arguments", "Arguments"), ("folder", "WorkingDirectory"))}
        return said

    def is_ours(self, task: dict[str, str]) -> bool:
        """Whether it starts the Huo of this folder, whatever its port."""
        same = lambda a, b: os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))  # noqa: E731
        return bool(task["folder"]) and same(task["folder"], str(self.root)) and "-m baton serve" in task["arguments"]

    def answers(self) -> str:
        """The build that answers at its address, or ""."""
        return self.probe(self.url)

    def _until(self, up: bool, seconds: float = WAIT) -> bool:
        end = self.clock() + seconds
        while bool(self.answers()) is not up:
            if self.clock() >= end:
                return False
            self.sleep(1)
        return True

    # ------------------------------------------------------------------- orders
    def install(self, *, force: bool = False) -> str:
        """Make it, and start it when nobody answers yet. "same": it was there already."""
        now = self.installed()
        if now and self.is_ours(now) and now["arguments"] == self.arguments and not force:
            return "started" if not self.answers() and self.start() else "same"
        if now and not force:
            raise ServiceError(f"There is already a scheduled task {self.name}, and it runs something else: {now['command']} {now['arguments']} (in {now['folder'] or '?'}). "
                               "Give Huo another name with BATON_SCHEDULED_TASK, or replace that one with --force.")
        user = "\\".join(part for part in (os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")) if part)
        said = _XML.format(about=escape(f"Huo: http://127.0.0.1:{self.port}"), user=escape(user), command=escape(self.python),
                           arguments=escape(self.arguments), folder=escape(str(self.root)))
        handle, path = tempfile.mkstemp(suffix=".xml", prefix="huo-task-")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(said.encode("utf-16"))
            done = self.run("/Create", "/TN", self.name, "/XML", path, "/F")
        finally:
            with contextlib.suppress(OSError):
                os.unlink(path)
        if done.returncode:
            raise ServiceError(f"Task Scheduler did not take the task (exit {done.returncode}). A policy of this computer may not allow it.")
        return "installed" if self.answers() else "started" if self.start() else "silent"

    def start(self) -> bool:
        if self.run("/Run", "/TN", self.name).returncode:
            raise ServiceError(f"The scheduled task {self.name} did not start.")
        return self._until(True)

    def restart(self) -> bool:
        """Stop it and start it. Whoever calls looks first at what is under way."""
        task = self.installed()
        if not task or not self.is_ours(task):
            raise ServiceError(f"Huo is not installed to start with Windows as {self.name}: baton service install")
        self.run("/End", "/TN", self.name)
        if not self._until(False, 30):
            raise ServiceError("Another Huo that this task did not start is answering there. Close that one first.")
        return self.start()

    def uninstall(self) -> bool:
        """Stop it and take it away from the start of Windows. What Huo keeps stays."""
        task = self.installed()
        if not task:
            return False
        if not self.is_ours(task):
            raise ServiceError(f"The scheduled task {self.name} does not start this Huo, so it stays.")
        self.run("/End", "/TN", self.name)
        if self.run("/Delete", "/TN", self.name, "/F").returncode:
            raise ServiceError(f"Task Scheduler did not take {self.name} away.")
        return True
