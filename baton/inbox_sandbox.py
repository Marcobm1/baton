"""Docker sandbox for Claude Code tasks from the GitHub task inbox (GN-207).

An inbox task (`Task.untrusted`, GN-202) run by Claude Code no longer runs on
this computer: it runs in the agents' Docker sandbox, behind the same closed
egress route as a chat in Confirm (GN-193), and still in Claude Code's
restricted `auto` mode (GN-206). There is no policy, mandate or database row
behind it, unlike a Town Hall worker (`PolicyExecutionBridge.build_sandbox_run`).

One run:

1. **Ready or fail.** Docker must answer, the sandbox image must exist and
   Claude Code must be signed in inside its own volume (`sandbox_setup`).
   Otherwise the task fails with the missing steps. It never falls back to
   running on this computer.
2. **A copy, not the worktree.** The worktree's files (never its `.git` file,
   never links) are copied into a fresh folder under Baton's data folder
   (`attempt_workspace.stage`, HU-08). Only that copy is mounted at
   `/workspace`. The worktree's `.git` points at the real repository on this
   computer: if the container could rewrite it, Baton's next `git add` on the
   host would follow it (a `core.fsmonitor` in a planted config runs a command
   as the owner's Windows user).
3. **The egress route.** An internal Docker network and an allowlist proxy:
   Claude's API, GitHub and the package registries only (`confirm_hosts`).
   Closed when the run ends, however it ends.
4. **The container.** `sandbox_policy_docker_command`: dropped capabilities,
   `no-new-privileges`, PID and memory caps, only Claude's own sign-in volume,
   no Baton or GitHub variables. Claude runs `-p --permission-mode auto`
   (`build_agent_cmd` forces it for an untrusted task), and agent-guard's
   hooks are baked into the image as managed settings.
5. **Back to the worktree.** After a clean exit Baton lists what changed in the
   copy. Links, a `.git` entry anywhere, or a path that leaves the worktree:
   nothing is published and the task fails. Otherwise the changes are copied
   into the worktree (all or nothing, `attempt_workspace.publish`), and Baton
   commits and opens the PR as before (never merged, GN-202).

Cancel stops the container (`docker rm -f`) and the process; the copy is
always deleted.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import attempt_workspace
from .egress import EgressError, EgressGateway, EgressRoute, confirm_hosts
from .sandbox import (
    DEFAULT_AGENTS_SANDBOX_IMAGE,
    safe_container_name,
    sandbox_policy_docker_command,
    sandbox_setup,
    stop_container,
)
from .task_store import Task

log = logging.getLogger(__name__)

# Agents whose inbox tasks run in the sandbox. OpenCode and local AI keep their
# limited modes on this computer (their sandbox would need its own sign-in and
# config work); Codex and Gemini never run inbox tasks (GN-202).
SANDBOX_AGENTS = frozenset({"claude-code"})
AGENT = "claude-code"
STAGING = "inbox-sandbox"
PUBLICATIONS = "inbox-publications"
# Keeps Python from writing caches into the copy (they would be published).
QUIET_ENV = {"PYTHONDONTWRITEBYTECODE": "1", "PYTEST_ADDOPTS": "-p no:cacheprovider"}

SANDBOX_NOTE = """

Where you run (GN-207): inside Baton's Docker sandbox, not on the owner's computer.
`/workspace` holds a copy of the worktree's files without Git metadata, so `git`
commands do not work there; Baton copies your changes back to the worktree when you
finish, then commits them. The network reaches only Claude's API, GitHub and the
package registries. Do not create symbolic links or any `.git` file or folder: the
whole run would be refused.
"""

# What `sandbox_setup` reports, as one line each for the task's message.
_STEP_TEXT = {
    "install": "Docker is not installed on this computer.",
    "start": "Docker is not running: start it with `schtasks /run /tn \"Docker Desktop\"` "
             "(never Docker Desktop.exe directly) and wait for `docker version`.",
    "image": "The sandbox image is missing: run `{command}`.",
    "login": "Claude Code is not signed in inside the sandbox: run `{command}` once.",
    "signin_check": "Could not ask Claude Code inside the sandbox whether it is signed in; "
                    "if it is not, run `{command}`.",
    "unsupported": "This agent has no sandbox.",
}


class SandboxNotReady(RuntimeError):
    """The sandbox cannot start now; the task fails instead of running on the PC."""


def uses_sandbox(task: Task) -> bool:
    """True for an inbox task (never a Town Hall one) by an agent that runs in the sandbox."""
    return bool(task.untrusted) and not task.policy_key and task.agent in SANDBOX_AGENTS


def _is_git_name(part: str) -> bool:
    # NTFS ignores trailing dots and spaces and knows `.git` by its short name too.
    name = part.rstrip(". ").lower()
    return name == ".git" or name == "git~1"


def unsafe_paths(paths: list[str]) -> list[str]:
    """Changed paths that may never reach the worktree: a `.git` at any depth, or
    a path that is absolute or climbs out (`..`)."""
    bad = []
    for rel in paths:
        parts = PurePosixPath(rel.replace("\\", "/")).parts
        if (not parts or rel.startswith(("/", "\\")) or ":" in parts[0]
                or any(p == ".." or _is_git_name(p) for p in parts)):
            bad.append(rel)
    return bad


@dataclass
class SandboxRun:
    """One prepared run: its copy of the worktree, command and egress route."""

    staged: attempt_workspace.StagedAttempt
    cmd: list[str]
    env: dict[str, str]
    container_name: str
    route: EgressRoute | None


class InboxSandbox:
    """Prepares, runs around and cleans up one inbox task's container.

    Every outside effect is injectable so the tests never touch Docker:
    `setup` (what is missing, as `sandbox_setup`), `gateway` (the egress
    gateway, shared with Town Hall so only one gateway sweeps old routes),
    `command_builder` and `stop_container_fn`.
    """

    def __init__(self, data_dir: Path, *, image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
                 gateway: Callable[[], EgressGateway] | None = None,
                 setup: Callable[[str, str], list[dict[str, str]]] | None = None,
                 command_builder: Callable[..., list[str]] = sandbox_policy_docker_command,
                 stop_container_fn: Callable[[str], None] = stop_container,
                 docker_env: Callable[[], dict[str, str]] | None = None) -> None:
        self.data_dir = Path(data_dir)
        self.image = image
        self._own_gateway: EgressGateway | None = None
        self.gateway = gateway or self._default_gateway
        self.setup = setup or (lambda agent, image: sandbox_setup(agent, image))
        self.command_builder = command_builder
        self.stop_container_fn = stop_container_fn
        self.docker_env = docker_env or _docker_env

    def _default_gateway(self) -> EgressGateway:
        if self._own_gateway is None:
            self._own_gateway = EgressGateway()
        return self._own_gateway

    def staging_dir(self) -> Path:
        return self.data_dir / STAGING

    def publication_dir(self) -> Path:
        return self.data_dir / PUBLICATIONS

    def recover(self) -> None:
        """After a restart, before any run: delete the copies a crash left behind
        and undo a publication it cut half-way (the task itself is marked
        interrupted). Never raises: a leftover only costs disk space."""
        try:
            removed = attempt_workspace.clear_leftovers(self.staging_dir())
            if removed:
                log.info("Inbox sandbox: removed %d leftover copy folder(s)", removed)
            for pub in attempt_workspace.pending_publications(self.publication_dir()):
                left = pub.rollback()
                if left:
                    log.warning("Inbox sandbox: %d file(s) of an interrupted publication could not be "
                                "put back; its journal is kept", len(left))
                else:
                    pub.forget()
        except OSError as exc:
            log.warning("Inbox sandbox: leftovers not cleaned (%s)", type(exc).__name__)

    def check_ready(self) -> None:
        steps = self.setup(AGENT, self.image)
        if not steps:
            return
        lines = [_STEP_TEXT.get(s.get("step", ""), s.get("step", "")).replace("{command}", s.get("command") or "")
                 for s in steps]
        raise SandboxNotReady("The Docker sandbox for inbox tasks is not ready, so the task did not run "
                              "(it never runs on this computer instead). " + " ".join(lines))

    def prepare(self, task: Task, worktree: Path, inner_cmd: list[str]) -> SandboxRun:
        """Check Docker, copy the worktree, open the egress route and build the
        `docker run` argv. Raises (with nothing left behind) if any part fails."""
        self.check_ready()
        # The worktree's own `.git` file (and any nested one) is never copied.
        try:
            staged = attempt_workspace.stage(worktree, self.staging_dir(), lambda rel: not unsafe_paths([rel]))
        except attempt_workspace.StagingError as exc:
            raise SandboxNotReady(f"The worktree could not be copied for the sandbox: {exc}") from exc
        route: EgressRoute | None = None
        try:
            name = safe_container_name(f"inbox-{task.id[:26]}-{secrets.token_hex(3)}")
            try:
                route = self.gateway().open(AGENT, name, self.image, extra_hosts=confirm_hosts())
            except EgressError as exc:
                raise SandboxNotReady(f"The sandbox's egress route could not be opened: {exc}") from exc
            cmd = self.command_builder(
                AGENT, staged.root, inner_cmd, container_name=name, read_only=False,
                egress_mode="provider", image=self.image, extra_env=dict(QUIET_ENV), egress_route=route,
            )
        except BaseException:
            self.close_route(route)
            attempt_workspace.discard(staged)
            raise
        return SandboxRun(staged=staged, cmd=cmd, env=self.docker_env(), container_name=name, route=route)

    def close_route(self, route: EgressRoute | None) -> None:
        if route is None:
            return
        try:
            self.gateway().close(route)
        except Exception as exc:
            log.warning("Could not remove an inbox task's egress route (%s)", type(exc).__name__)

    @contextmanager
    def session(self, run: SandboxRun) -> Iterator[dict[str, str]]:
        """The docker client's environment while the container runs; the egress
        route closes when the run ends, however it ends."""
        try:
            yield run.env
        finally:
            self.close_route(run.route)
            run.route = None

    def stop(self, container_name: str) -> None:
        if container_name:
            self.stop_container_fn(container_name)

    def publish(self, run: SandboxRun, worktree: Path) -> list[str]:
        """Copy the run's changes into the worktree. Returns the changed paths.
        Raises RuntimeError, publishing nothing, for links, Git metadata or a path
        that would leave the worktree."""
        staged = run.staged
        cleared = attempt_workspace.discard_python_caches(staged)
        if cleared:
            log.info("Inbox sandbox: discarded %d Python cache file(s)", cleared)
        change = attempt_workspace.changes(staged)
        refused = sorted(set(change.refused) | set(unsafe_paths(change.changed + change.deleted)))
        if refused:
            raise RuntimeError("The agent left links or Git metadata in the sandbox, so nothing was "
                               "copied back to the worktree: " + ", ".join(refused[:10]))
        try:
            attempt_workspace.publish(staged, change, target=worktree, journal_dir=self.publication_dir(),
                                      label=run.container_name)
        except attempt_workspace.PublicationUnresolved as exc:
            # The worktree is Baton's own and the failed task keeps it as it is: no
            # undo is owed on a restart, so the journal goes.
            exc.publication.forget()
            raise RuntimeError(str(exc)) from exc
        except attempt_workspace.StagingError as exc:
            raise RuntimeError(f"The sandbox's changes could not be copied back: {exc}") from exc
        return change.changed + change.deleted

    def discard(self, run: SandboxRun) -> None:
        attempt_workspace.discard(run.staged)


def _docker_env() -> dict[str, str]:
    from .workflow_bridge import _minimal_docker_host_env
    return _minimal_docker_host_env()
