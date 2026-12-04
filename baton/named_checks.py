"""Named checks the owner set up for each workspace, and how Huo runs one (GN-129).

A plan may ask for `run_check <name>`; the name is all it chooses. What the name
runs comes from the owner's `named-checks.json` in Baton's data folder:

    {"version": 1, "workspaces": {"owner/repo": {
        "unit-tests": {"command": ["python", "-m", "pytest", "-q"], "timeout_seconds": 300}}}}

The command is an argument list and never goes through a shell. Huo runs it in
the attempt's staging copy, in a container with no network (see
`sandbox.sandbox_check_docker_command`), and keeps a bounded record of the
result as evidence for the reviewer (`docs/named-checks.md`).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .ping import _NO_WINDOW

CHECKS_FILE = "named-checks.json"
# Town Hall's rule for a check name (`workflow_policy._CHECK_NAME`).
CHECK_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*")
DEFAULT_TIMEOUT = 300
MAX_TIMEOUT = 3600
MAX_ARGS = 64
MAX_ARG_CHARS = 1000
MAX_TAIL_BYTES = 8 * 1024
# Its own process group on POSIX, so Cancel (`proc.kill_tree`) reaches it like a worker.
_GROUP: dict[str, bool] = {} if os.name == "nt" else {"start_new_session": True}


class ChecksConfigError(ValueError):
    """`named-checks.json` exists but breaks the format; nothing in it is used."""


@dataclass(frozen=True)
class NamedCheck:
    name: str
    command: tuple[str, ...]
    timeout: int = DEFAULT_TIMEOUT

    @property
    def command_text(self) -> str:
        """For people to read only: the command never runs through a shell."""
        return shlex.join(self.command)


@dataclass(frozen=True)
class CheckRun:
    name: str
    command: tuple[str, ...]
    outcome: str                  # "pass", "fail" or "error" (Town Hall's EvidenceItem outcomes)
    exit_code: int | None = None
    seconds: float = 0.0
    output_bytes: int = 0
    tail: bytes = b""
    note: str = ""


def workspace_key(key: str) -> str:
    """Repositories compare without case, like GitHub; folder keys keep their slug."""
    return key.casefold()


def _check(name: str, raw: object, where: str) -> NamedCheck:
    if not isinstance(name, str) or not CHECK_NAME.fullmatch(name):
        raise ChecksConfigError(f"{where}: {name!r} is not a check name (letters, digits, '-' or '_').")
    if not isinstance(raw, dict):
        raise ChecksConfigError(f"{where}.{name}: expected an object with \"command\".")
    unknown = set(raw) - {"command", "timeout_seconds"}
    if unknown:
        raise ChecksConfigError(f"{where}.{name}: unknown field(s) {', '.join(sorted(unknown))}.")
    command = raw.get("command")
    if (not isinstance(command, list) or not command or len(command) > MAX_ARGS
            or any(not isinstance(a, str) or not a or len(a) > MAX_ARG_CHARS or "\x00" in a for a in command)):
        raise ChecksConfigError(f"{where}.{name}: \"command\" must be a list of 1-{MAX_ARGS} non-empty strings.")
    timeout = raw.get("timeout_seconds", DEFAULT_TIMEOUT)
    if type(timeout) is not int or not 1 <= timeout <= MAX_TIMEOUT:
        raise ChecksConfigError(f"{where}.{name}: \"timeout_seconds\" must be a whole number from 1 to {MAX_TIMEOUT}.")
    return NamedCheck(name, tuple(command), timeout)


def parse(text: str) -> dict[str, dict[str, NamedCheck]]:
    """The owner's table, by workspace key (folded) and check name. Raises ChecksConfigError."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ChecksConfigError(f"{CHECKS_FILE} is not valid JSON ({exc.msg}, line {getattr(exc, 'lineno', '?')}).") from exc
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("workspaces"), dict):
        raise ChecksConfigError(f"{CHECKS_FILE} needs {{\"version\": 1, \"workspaces\": {{...}}}}.")
    out: dict[str, dict[str, NamedCheck]] = {}
    for key, checks in data["workspaces"].items():
        if not isinstance(key, str) or not key.strip() or not isinstance(checks, dict):
            raise ChecksConfigError(f"workspaces.{key!r}: expected a workspace key and an object of checks.")
        folded = workspace_key(key)
        if folded in out:
            raise ChecksConfigError(f"workspaces: {key!r} appears twice.")
        out[folded] = {name: _check(name, raw, f"workspaces.{key}") for name, raw in checks.items()}
    return out


def load(path: Path) -> dict[str, dict[str, NamedCheck]]:
    """Read the table now (the owner may edit it while Huo runs). No file: no checks."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise ChecksConfigError(f"{CHECKS_FILE} cannot be read ({type(exc).__name__}).") from exc
    return parse(text)


def for_workspace(table: dict[str, dict[str, NamedCheck]], key: str) -> dict[str, NamedCheck]:
    return table.get(workspace_key(key), {})


def execute(
    check: NamedCheck,
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    stop: Callable[[], None],
    on_start: Callable[[subprocess.Popen], None] | None = None,
) -> CheckRun:
    """Run `cmd` (the check wrapped in its container) with the check's time limit.

    The combined output goes to a temporary file, so a noisy check never fills
    memory; only its last `MAX_TAIL_BYTES` are kept. On timeout the container is
    stopped with `stop()` and the client killed: the outcome is "error"."""
    start = time.monotonic()
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                    cwd=str(cwd), env=env, **_GROUP, **_NO_WINDOW)
        except OSError as exc:
            return CheckRun(check.name, check.command, "error",
                            note=f"The check could not start ({type(exc).__name__}).")
        if on_start is not None:
            on_start(proc)
        timed_out = False
        try:
            code: int | None = proc.wait(timeout=check.timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            stop()
            proc.kill()
            proc.wait()
            code = None
        seconds = time.monotonic() - start
        out.seek(0, 2)
        size = out.tell()
        out.seek(max(0, size - MAX_TAIL_BYTES))
        tail = out.read()
    if timed_out:
        return CheckRun(check.name, check.command, "error", None, seconds, size, tail,
                        note=f"Stopped after the time limit of {check.timeout} s.")
    return CheckRun(check.name, check.command, "pass" if code == 0 else "fail", code, seconds, size, tail)


def record(run: CheckRun) -> bytes:
    """The text the host stores and the reviewer reads; its SHA-256 is the evidence digest."""
    shown = len(run.tail)
    lines = [
        f"Check: {run.name}",
        f"Command: {shlex.join(run.command) if run.command else '(none)'}",
        "Ran by: Huo, in the attempt's staging copy (only the task's granted files), "
        "read-only, with no network",
        f"Exit code: {run.exit_code if run.exit_code is not None else 'none'}",
        f"Outcome: {run.outcome}",
        f"Duration: {run.seconds:.1f} s",
    ]
    if run.note:
        lines.append(f"Note: {run.note}")
    if run.output_bytes > shown:
        lines.append(f"Output: {run.output_bytes} bytes; the last {shown} follow")
    else:
        lines.append(f"Output: {run.output_bytes} bytes")
    lines.append("----")
    return ("\n".join(lines) + "\n").encode("utf-8") + run.tail
