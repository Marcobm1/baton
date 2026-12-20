"""Named checks from the task page (TL-15, docs/t3code-review-4.md#tl-15).

A finished task whose pull request is still open and whose worktree is still on
disk shows one button per check the owner listed for its repository in
`named-checks.json` (Baton's data folder, the same file as GN-129). A press names
the check; the name is all the page sends. What runs is read from his file at
that moment, so there is no new source of commands.

Where it runs:

- **Docker sandbox** when Docker and the agents' image are ready: the same
  container as an orchestration check (`sandbox.sandbox_check_docker_command`):
  no network, the worktree mounted read-only, no sign-in volume.
- **This computer** otherwise: the argument list in the worktree, never through
  a shell, with the agents' environment (`ping.agent_env`, no Baton or GitHub
  secret). The page says which before the press and the result says where it ran.

Each run has the check's own time limit and keeps the exit code and the last
`named_checks.MAX_TAIL_BYTES` of output in `task-checks/<task id>.json`, the
newest result per check name. One check at a time per task.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shlex
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import named_checks
from .named_checks import CheckRun, ChecksConfigError, NamedCheck
from .ping import agent_env
from .proc import attach_job, close_job, kill_tree
from .sandbox import DEFAULT_AGENTS_SANDBOX_IMAGE, sandbox_check_docker_command, sandbox_setup, stop_container
from .task_filter import pr_open
from .worktree import task_worktree_path

_log = logging.getLogger(__name__)

RESULTS_DIR = "task-checks"
SANDBOX = "sandbox"
HOST = "host"
# A read-only mount: Python and pytest must not try to write caches into it (as GN-129).
QUIET_ENV = {"PYTHONDONTWRITEBYTECODE": "1", "PYTEST_ADDOPTS": "-p no:cacheprovider"}
_DOCKER_ENV_KEYS = ("PATH", "SystemRoot", "COMSPEC", "WINDIR", "TEMP", "TMP", "HOME", "USERPROFILE",
                    "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")
_TASK_ID = re.compile(r"[\w-]+")
READY_TTL = 30.0   # seconds a sandbox probe is reused for the page (each one asks Docker)


class CheckRefused(Exception):
    """A press that runs nothing. `status` is the HTTP status; the message is for the owner."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


Execute = Callable[..., CheckRun]


def _docker_env() -> dict[str, str]:
    """Only what the `docker` client needs on the host."""
    return {k: v for k in _DOCKER_ENV_KEYS if (v := os.environ.get(k))}


class TaskChecks:
    """The task page's named checks: what may run, running one, and its last results."""

    def __init__(
        self,
        data_dir: Path,
        *,
        image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
        sandbox_missing: Callable[[], list[dict[str, str]]] | None = None,
        execute: Execute = named_checks.execute,
        command_builder: Callable[..., list[str]] = sandbox_check_docker_command,
        stop_container_fn: Callable[[str], None] = stop_container,
        clock: Callable[[], float] = time.time,
        background: bool = True,
    ) -> None:
        self.dir = Path(data_dir)
        self.image = image or DEFAULT_AGENTS_SANDBOX_IMAGE
        self.sandbox_missing = sandbox_missing or (lambda: sandbox_setup("claude-code", self.image, signin=False))
        self.execute = execute
        self.command_builder = command_builder
        self.stop_container_fn = stop_container_fn
        self.clock = clock
        self.background = background   # tests run the check in the request to read its result at once
        self._lock = threading.Lock()
        self._running: dict[str, dict[str, Any]] = {}
        self._ready: tuple[float, bool] | None = None

    # ------------------------------------------------------------- what may run
    def checks_path(self) -> Path:
        return self.dir / named_checks.CHECKS_FILE

    def worktree(self, task) -> Path | None:
        """The task's worktree when a check may run there: a finished task with an open
        pull request whose linked worktree is still on disk; otherwise None."""
        if task is None or task.status != "done" or not pr_open(task):
            return None
        wt = task_worktree_path(self.dir, task)
        if wt is None or not wt.is_dir() or not (wt / ".git").is_file():
            return None
        return wt

    def listed(self, task) -> dict[str, NamedCheck]:
        """The owner's checks for the task's repository. Raises ChecksConfigError."""
        return named_checks.for_workspace(named_checks.load(self.checks_path()), task.repo)

    def sandbox_ready(self, *, fresh: bool = False) -> bool:
        now = time.monotonic()
        if not fresh and self._ready is not None and now - self._ready[0] < READY_TTL:
            return self._ready[1]
        try:
            ready = not self.sandbox_missing()
        except Exception as exc:   # a broken Docker probe means "not ready", never a 500
            _log.warning("Sandbox probe for a task check failed (%s)", type(exc).__name__)
            ready = False
        self._ready = (now, ready)
        return ready

    def view(self, task) -> dict[str, Any] | None:
        """What the task page shows, or None when there is nothing to show."""
        results = self.results(task.id) if task is not None else {}
        wt = self.worktree(task)
        if wt is None:
            return {"checks": [], "error": "", "where": "", "running": None, "results": results} if results else None
        try:
            checks = self.listed(task)
            error = ""
        except ChecksConfigError as exc:
            checks, error = {}, str(exc)
        if not checks and not error and not results:
            return None
        return {
            "checks": [{"name": c.name, "command": c.command_text, "timeout": c.timeout} for c in checks.values()],
            "error": error,
            "where": (SANDBOX if self.sandbox_ready() else HOST) if checks else "",
            "running": self.running(task.id),
            "results": results,
        }

    # ----------------------------------------------------------------- results
    def _results_path(self, task_id: str) -> Path | None:
        if not _TASK_ID.fullmatch(task_id or ""):
            return None
        return self.dir / RESULTS_DIR / f"{task_id}.json"

    def results(self, task_id: str) -> dict[str, dict[str, Any]]:
        """The newest result of each check run from this task's page, newest first."""
        path = self._results_path(task_id)
        if path is None:
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            _log.warning("Task check results for %s cannot be read (%s)", task_id, type(exc).__name__)
            return {}
        if not isinstance(data, dict):
            return {}
        items = [v for v in data.values() if isinstance(v, dict) and isinstance(v.get("name"), str)]
        items.sort(key=lambda r: r.get("finished_at") or 0, reverse=True)
        return {r["name"]: r for r in items}

    def _store(self, task_id: str, result: dict[str, Any]) -> None:
        path = self._results_path(task_id)
        if path is None:
            return
        with self._lock:
            current = self.results(task_id)
            current[result["name"]] = result
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{secrets.token_hex(4)}.tmp")
            tmp.write_text(json.dumps(current, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, path)

    def running(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            run = self._running.get(task_id)
            return dict(run) if run else None

    # ------------------------------------------------------------------ a press
    def start(self, task, name: str) -> str:
        """Run check `name` in the task's worktree. Returns where it runs (`sandbox` or `host`).

        Raises CheckRefused when the task has no worktree or open pull request, when
        the owner did not list `name` for its repository, or when a check is running."""
        if task is None:
            raise CheckRefused(404, "Unknown task")
        if not named_checks.CHECK_NAME.fullmatch(name or ""):
            raise CheckRefused(400, "Not a check name.")
        wt = self.worktree(task)
        if wt is None:
            raise CheckRefused(409, "Checks run only for a finished task with an open pull request "
                                    "and its worktree still on this computer.")
        try:
            check = self.listed(task).get(name)
        except ChecksConfigError as exc:
            raise CheckRefused(409, f"Named checks cannot be used: {exc}") from exc
        if check is None:
            raise CheckRefused(404, f"Unknown check {name!r}: {named_checks.CHECKS_FILE} does not list it "
                                    f"for {task.repo}.")
        where = SANDBOX if self.sandbox_ready(fresh=True) else HOST
        with self._lock:
            if task.id in self._running:
                raise CheckRefused(409, "A check is already running for this task.")
            self._running[task.id] = {"name": name, "where": where, "started_at": self.clock()}
        if self.background:
            threading.Thread(target=self._run, args=(task.id, check, wt, where),
                             name=f"task-check-{task.id}", daemon=True).start()
        else:
            self._run(task.id, check, wt, where)
        return where

    def run_in_folder(self, check: NamedCheck, folder: Path) -> tuple[str, CheckRun]:
        """Run `check` in `folder` now and wait for it (TL-17: a recurring template's
        condition, in the repository's local clone). The same rule as a press: the Docker
        sandbox when ready (read-only, no network), otherwise this computer. Returns where
        it ran and the result; never raises for a check that fails or cannot start."""
        where = SANDBOX if self.sandbox_ready(fresh=True) else HOST
        try:
            return where, self._execute(check, Path(folder), where)
        except Exception as exc:   # the caller records it as "could not run"; logged here
            _log.warning("Condition check %s failed to run (%s)", check.name, type(exc).__name__)
            return where, CheckRun(check.name, check.command, "error",
                                   note=f"The check failed to run ({type(exc).__name__}).")

    def _run(self, task_id: str, check: NamedCheck, wt: Path, where: str) -> None:
        started = self.clock()
        try:
            run = self._execute(check, wt, where)
        except Exception as exc:   # the record says it failed; the thread must not die in silence
            _log.warning("Task check %s for %s failed (%s)", check.name, task_id, type(exc).__name__)
            run = CheckRun(check.name, check.command, "error", note=f"The check failed to run ({type(exc).__name__}).")
        try:
            self._store(task_id, {
                "name": check.name, "command": shlex.join(check.command), "where": where,
                "outcome": run.outcome, "exit_code": run.exit_code, "seconds": round(run.seconds, 1),
                "output_bytes": run.output_bytes, "tail": run.tail.decode("utf-8", "replace"),
                "note": run.note, "started_at": started, "finished_at": self.clock(),
            })
        except OSError as exc:
            _log.warning("Task check result for %s not saved (%s)", task_id, type(exc).__name__)
        finally:
            with self._lock:
                self._running.pop(task_id, None)

    def _execute(self, check: NamedCheck, wt: Path, where: str) -> CheckRun:
        if where == SANDBOX:
            container = f"baton-check-{secrets.token_hex(6)}"
            try:
                cmd = self.command_builder(wt, list(check.command), container_name=container,
                                           image=self.image, extra_env=dict(QUIET_ENV))
            except ValueError as exc:   # hard links in the worktree: refused before mounting
                return CheckRun(check.name, check.command, "error",
                                note=f"The check container was not started: {exc}")
            return self.execute(check, cmd, cwd=wt, env=_docker_env(),
                                stop=lambda: self.stop_container_fn(container))
        started: list[subprocess.Popen] = []

        def on_start(proc: subprocess.Popen) -> None:
            attach_job(proc)   # on Windows its children die with it
            started.append(proc)

        def stop() -> None:
            for proc in started:
                kill_tree(proc)

        try:
            return self.execute(check, list(check.command), cwd=wt, env=agent_env(), stop=stop, on_start=on_start)
        finally:
            for proc in started:
                close_job(proc)
