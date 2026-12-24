"""Run a task with an AI agent on this computer, safely, in its own git worktree.

Flow for one task:
  1. find the local clone of the repository (BATON_LOCAL_ROOT / BATON_LOCAL_PATHS);
  2. `git fetch` and create a *worktree* (a second working folder of the same
     repository) on a new branch `baton/<id>`, so the agent never touches the
     folder you work in;
  3. run the agent there. Claude Code, Codex and Gemini get full permissions
     (the owner's decision, 2026-11-25: they work unattended in the worktree);
     OpenCode and local AI keep Baton's limits;
  4. Baton runs the repository's quick checks (`.baton/preflight.json`, GN-172;
     the same agent fixes a failure, up to two rounds), then commits what
     changed, pushes the branch and opens a pull request;
  5. with auto-merge on (the default), Baton waits for the repository's tests
     on GitHub, reviews OpenCode/local-AI work with Claude Code, and merges;
     if the checks really fail, it queues one fix round from the PR's branch
     with the failing log's tail (GN-176, `baton/fix_round.py`); after a merge it
     checks the task maps the merge touched, repairs two known breakages by a small
     PR or sends one Telegram line (GN-174, `baton/map_guard.py`);
  6. once the task ends, remove its worktree if it contains no local changes.

Modularized responsibilities:
  - `baton/task_store.py`: Task dataclass, queue ordering, TaskStore, exceptions
  - `baton/worktree.py`:   LocalRepos clone discovery, Git helpers, worktree cleanup
  - `baton/agents.py`:     agent configs, prompts, model discovery, CLI command builder
  - `baton/review_merge.py`: CI waiting, AI review execution, PR auto-merge
  - `baton/runner.py`:     Runner orchestrator (queue, dispatch, cancel, execution loop)
"""

from __future__ import annotations

import json
import logging
import os
import shutil as shutil  # re-exported for tests patching runner.shutil.which
import re
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable, Iterable

from .agents import (
    AGENTS as AGENTS,
    ALWAYS_DENIED as ALWAYS_DENIED,
    NEXT_TASK_REQUEST as NEXT_TASK_REQUEST,
    NO_GIT_CHANGES as NO_GIT_CHANGES,
    OPENCODE_CONFIG as OPENCODE_CONFIG,
    OPENCODE_ENV,
    PROMPT as PROMPT,
    READ_RULES as READ_RULES,
    RECOMMEND_REQUEST as RECOMMEND_REQUEST,
    REVIEW_PROMPT as REVIEW_PROMPT,
    FOLDER_AGENTS,
    REVIEWED_AGENTS as REVIEWED_AGENTS,
    SUMMARY_REQUEST as SUMMARY_REQUEST,
    TASK_RULES as TASK_RULES,
    _rule as _rule,
    agy_events as agy_events,
    available_agents,
    build_agent_cmd,
    build_folder_prompt,
    build_prompt,
    build_resume_cmd,
    build_resume_prompt,
    cached_opencode_models as cached_opencode_models,
    extract_summary as extract_summary,
    find_opencode as find_opencode,
    format_model_choices,
    is_folder_task,
    next_task_request as next_task_request,
    opencode_models as opencode_models,
)
from . import (agent_guard, agent_prefs, agent_session, attempt_workspace, commit_text, fix_round, folder_changes,
               guard_stop, inbox_sandbox, map_fit, outbox, places,
               preflight, project_secrets, quota_hold, run_record, run_trail, shift_left, subagents, task_plan, usage_limits)
from .egress import provider_hosts
from .artifacts import collect_worktree_artifacts
from .codex_turns import LogFollower
from .egress import EgressGateway
from .flaky import FlakyLog
from .left_open import LeftOpenWatch
from .map_guard import MapGuard
from .mcp_servers import TaskServers
from .notify_preferences import DEFAULT_ZONE
from .git_lock import GitLockError, GitLockTimeout, run_locked
from .ping import _NO_WINDOW, agent_env, find_agy, find_claude, find_codex
from .sandbox import CONTAINER_WORKSPACE
from .proc import attach_job, close_job, kill_tree
from .ranking import Ranking, review_verdict as review_verdict
from .restart_continue import CANCEL_STEP
from .review_merge import (
    finish_pr, pick_reviewer, resolve_reviewer_model, run_review, tick_in_project, wait_for_tests,
)
from .secret_scrub import scrub
from .status import archived_tasks, uses_archive
from .task_map import execution_items, execution_order
from .task_report import format_gemini_log, format_task_log
from .task_queue import StaleQueue, move_tasks, ordered_queue, queue_version
from .task_models import catalog
from .task_store import (
    INTERRUPTED_MESSAGE,
    INTERRUPTED_PREFIX,
    PREREQUISITE_PREFIX,
    PRIORITIES as PRIORITIES,
    Cancelled as Cancelled,
    ChecksFailed,
    LeftOpen as LeftOpen,
    Task as Task,
    TaskStore as TaskStore,
    UpdateInProgress as UpdateInProgress,
    _slug as _slug,
    is_pr_branch,
    is_task_branch,
    new_id as new_id,
    pr_number as pr_number,
    queue_key as queue_key,
)
from .terminals import shell_line
from .usage import record_gemini
from .workbench import WorkbenchError
from .worktree import (
    LocalRepos as _BaseLocalRepos,
    _remote_repo as _remote_repo,
    branch_published,
    discard_worktree,
    git_run,
    parse_numstat,
    remove_clean_worktree,
    task_worktree_path,
)


_logger = logging.getLogger(__name__)
_RELEASED_BY = {"time": "reset time reached", "quotas": "the quota readings show room",
                "owner": "resumed by the owner"}
_COMMIT_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# TL-09: the step a task gets when a restart caught it after its PR was opened and
# recover() goes on with the checks, review and merge (no agent runs again). After
# RESUME_LIMIT such steps a further restart marks it interrupted, so a restart loop
# cannot keep a task "running" forever.
RESUMED_STEP = "Resumed after a restart: waiting for checks"
RESUME_LIMIT = 2
PREPARE_SECONDS = 1200           # the most one of his commands takes in a new worktree (HX-90)
# TL-09: a dependent of a run a restart interrupted waits instead of being cancelled.
INTERRUPTED_PARENT_WAIT = ("Waiting for a predecessor run that a restart interrupted: "
                           "continue it from its branch, or cancel this task.")


def _interrupted(task: Task) -> bool:
    """A run recover() marked "Interrupted" (GN-153)."""
    return task.status == "failed" and task.message == INTERRUPTED_MESSAGE


class LimitStopped(RuntimeError):
    """GN-226: the agent's run ended on its account's usage limit (`Task.limit_stop` is set)."""


class PlanNotApproved(RuntimeError):
    """AO-07: the plan waited its time without an answer; nothing ran past stage one."""


class GuardStopped(Exception):
    """AO-14: Baton stopped the agent because agent-guard kept refusing its calls."""

    def __init__(self, stop: dict) -> None:
        super().__init__(guard_stop.step_text(stop))
        self.stop = stop


class LocalRepos(_BaseLocalRepos):
    """LocalRepos wired to runner._remote_repo so legacy test patches keep working."""

    def _parse_remote(self, url: str) -> str:
        return _remote_repo(url)


class Runner:
    def __init__(self, store: TaskStore, repos: _BaseLocalRepos, *, timeout: int, local_model: str,
                 local_provider: str, git_name: str, git_email: str,
                 open_pr: Callable[[str, str, str, str, str], str], github=None,
                 auto_merge: bool = False,
                 quota_left: Callable[[str], float | None] | None = None,
                 max_parallel: int = 3,
                 review_models: dict[str, tuple[str, str]] | None = None,
                 owner_tag: str = "(Owner)",
                 folders: Callable[[], dict[str, Path]] | None = None,
                 policy_bridge=None):
        self.store = store
        # Work folders outside any repository: key ("folder:<slug>") -> path.
        self.folders = folders or dict
        # Optional PolicyExecutionBridge (HU-01) enforcing DS-03 checks 3-6 for managed tasks.
        self.policy_bridge = policy_bridge
        # Reviewer -> (model, effort); "" keeps the CLI's own default.
        self.review_models = review_models or {}
        self.owner_tag = owner_tag
        self.max_parallel = max(1, max_parallel)   # local tasks at once on this computer
        self.repos = repos
        self.timeout = timeout
        self.local_model = local_model
        self.local_provider = local_provider
        self.git_name = git_name
        self.git_email = git_email
        self.open_pr = open_pr        # (repo, branch, base, title, body) -> url
        # Auto-merge: `github` has checks(repo, sha), comment(repo, n, body)
        # and merge(repo, n, sha); quota_left(agent) is the % left in its tightest
        # admission window (5 h; OpenCode Go also week and month).
        self.github = github
        self.auto_merge = auto_merge and github is not None
        self.quota_left = quota_left
        self.ci_poll = 15             # seconds between looks at the tests
        self.ci_grace = 120           # no test at all after this long = no tests
        self.ci_timeout = 30 * 60     # give up waiting after this long
        # GN-173: failed CI jobs are re-run once per commit; a pass records the flake.
        self.flaky = FlakyLog(store.dir)
        self.on_flaky: Callable[[dict], None] | None = None
        # GN-174: after each merge, check the maps it touched; repair or alert (`alert` set by web.py).
        self.map_guard = MapGuard(github, owner_tag, on_repaired=self.dispatch)
        # GN-175: left-open PRs are synced with their base; a queue wait on one is announced.
        self.left_open = LeftOpenWatch(self)
        # Shared between the web thread (cancel) and each task's thread. The
        # lock makes "is it cancelled?" plus "start the agent" (or "start
        # committing") a single step, so a cancel can never slip in between.
        self._lock = threading.Lock()
        self._updating = False
        # Work outside the queue that a self-update or restart must wait for
        # (GN-91: Town Hall sessions); see add_update_guard().
        self._update_guards: list[Callable[[], bool]] = [self.map_guard.busy]
        self._overheated = False
        self._thermal_stops: set[str] = set()
        self.on_finished: Callable[[Task], None] | None = None
        # HX-69: (agent, repository) -> his MCP servers for a task, the ones he switched on for them; set by web.py.
        self.servers_for: Callable[[str, str], TaskServers | None] | None = None
        self.worktree_commands: Callable[[str], list[dict]] | None = None          # HX-90: his, for a repository's new worktrees
        self.secrets: project_secrets.ProjectSecrets | None = None                 # HX-140: the keys of his projects
        self._given: dict[str, project_secrets.Given] = {}                         # task id -> the ones it has
        # The same lock also guards the queue: while a task is "queued" the
        # queue is its only writer (start, priority change, cancel), always
        # under this lock; once "running", its own thread is.
        self._threads: dict[str, threading.Thread] = {}
        self._active: dict[str, Task] = {}          # running tasks by id
        self._procs: dict[str, subprocess.Popen] = {}
        self._containers: dict[str, str] = {}
        self._cancelled: set[str] = set()
        self._cancel_events: dict[str, threading.Event] = {}
        self._committing: set[str] = set()
        # A fix round's prompt (GN-172), used instead of the task's own prompt.
        self._prompt_overrides: dict[str, str] = {}
        self._available_cache: tuple[float, dict[str, str]] | None = None
        # HX-74: the agents he turned off, whether one is being updated, and the models he wants to see.
        self.agents_off: Callable[[], Iterable[str]] = tuple
        self.agent_held: Callable[[str], bool] = lambda agent: False
        self.offered: Callable[[str, dict], dict] = lambda agent, models: models
        # GN-207: Claude Code inbox tasks run in the Docker sandbox, behind an egress
        # route from the same gateway as Town Hall's (one gateway sweeps old routes).
        self._own_egress: EgressGateway | None = None
        self.inbox_sandbox = inbox_sandbox.InboxSandbox(store.dir, gateway=self._egress_gateway)
        # GN-226: a run stopped by a usage limit holds its agent's queue. web.py sets
        # where the readings come from (`quotas.all_windows`) and the owner's time zone.
        self.quota_windows: Callable[[], list[dict]] | None = None
        self.git_lines: Any = None                          # GN-235, set by web.py
        self._lines_wait: dict[str, list[str]] = {}         # repository -> what its tasks wait for
        self.user_zone: Callable[[], str] = lambda: DEFAULT_ZONE
        self._outputs: dict[str, str] = {}          # the tail of each task's last agent run
        # AO-05: what each running task's agent runs have cost so far (`run_record.py`).
        self._tallies: dict[str, run_record.Tally] = {}
        # Agent -> (task id, start time) of the one task that goes first after a hold ends;
        # ("", time) until it starts. Memory only: a restart simply starts without it.
        self._probes: dict[str, tuple[str, float]] = {}
        # TL-09: threads recover() made for tasks it resumes; dispatch() starts them.
        self._resumes: list[threading.Thread] = []
        # GN-228: a notice when a task's agent opens subagents (web.py sends it through
        # notify.py) and the owner's threshold for the second one (Settings > Notifications).
        self.on_subagents: Callable[[Task, dict], None] | None = None
        self.subagent_threshold: Callable[[], int] = lambda: subagents.DEFAULT_THRESHOLD
        self.subagent_poll = 1.0                    # seconds between looks at the log
        self.outbox_poll = outbox.INTERVAL          # AO-03: seconds between looks at the outbox
        # AO-04: (task, question, "asked" | "settled") for Telegram; never raises into the run.
        self.on_question: Callable[[Task, dict, str], None] | None = None
        # AO-07: plans waiting on the owner, and (task, plan event, "waiting" | "settled")
        # for Telegram; the hook never raises into the run.
        self.plans = task_plan.Desk()
        self.plan_wait = task_plan.WAIT_S
        self.plan_poll = task_plan.POLL
        self.on_plan: Callable[[Task, dict, str], None] | None = None
        # AO-14: stop a run agent-guard keeps refusing (`guard_stop.py`); 0 turns a limit off.
        self.guard_in_a_row = guard_stop.IN_A_ROW
        self.guard_in_all = guard_stop.IN_ALL
        self.guard_poll = guard_stop.POLL
        self.guard_wait = guard_stop.WAIT_S
        self.guard_desk = guard_stop.Desk()
        self._guard_stops: dict[str, dict] = {}     # task id -> the stop its follower just made
        self._guard_continued: set[str] = set()     # tasks whose one Continue is used
        # (task, stop) for Telegram, with "can_continue" and "deadline"; never raises into the run.
        self.on_guard_stop: Callable[[Task, dict], None] | None = None

    def _egress_gateway(self) -> EgressGateway:
        bridge_gateway = getattr(self.policy_bridge, "egress_gateway", None)
        if bridge_gateway is not None:
            return bridge_gateway
        if self._own_egress is None:
            self._own_egress = EgressGateway()
        return self._own_egress

    # ---------------------------------------------------------- availability
    # Finding the five CLIs walks every PATH folder x PATHEXT extension: about
    # 2,000 file checks and ~100 ms on Windows. Pages ask on every load, so the
    # answer is kept briefly; a CLI installed meanwhile shows up within this time.
    AVAILABLE_TTL = 30.0

    def agents_available(self) -> dict[str, str]:
        cached = self._available_cache
        if cached and time.monotonic() - cached[0] < self.AVAILABLE_TTL:
            return dict(cached[1])
        found = available_agents(
            local_model=self.local_model,
            claude_bin=find_claude,
            codex_bin=find_codex,
            agy_bin=find_agy,
            opencode_bin=find_opencode,
        )
        for agent in self.agents_off():                 # HX-74: what he turned off is not offered
            found[agent] = found.get(agent) or agent_prefs.OFF
        self._available_cache = (time.monotonic(), found)
        return dict(found)

    def forget_available(self) -> None:
        """HX-74: an agent was turned on or off, or updated: look again the next time."""
        self._available_cache = None

    def at_work(self) -> list[Task]:
        """The tasks running now. Takes no lock: it is also asked from inside `queue_admission()`."""
        return list(self._active.values())

    # ----------------------------------------------------------------- queue
    def queued(self) -> list[Task]:
        """Local tasks waiting to start, in the order they will start."""
        return ordered_queue(self.store.active_local())

    def add_update_guard(self, busy: Callable[[], bool]) -> None:
        """Make updates and restarts also wait while `busy()` is true (GN-91).

        `busy` runs under the queue lock, so it must be quick and must never wait
        for a lock that is held while calling into this runner. Work it guards
        should start inside `queue_admission()` and refuse when that says no, so
        it cannot slip in between the check and the restart."""
        self._update_guards.append(busy)

    def reserve_update(self) -> bool:
        with self._lock:
            if self._updating or self._active or self.store.active_local() or any(
                busy() for busy in self._update_guards
            ):
                return False
            self._updating = True
            return True

    def release_update(self) -> None:
        with self._lock:
            self._updating = False

    @contextmanager
    def queue_admission(self):
        """Serialize managed admission with queue dispatch and update reservation."""
        with self._lock:
            yield not self._updating

    def submit(self, task: Task) -> None:
        """Put a local task in the queue; it starts as soon as its repository
        and one of the `max_parallel` slots are free (maybe right now)."""
        self.submit_batch([task])

    def submit_batch(self, tasks: list[Task], expected_runs: dict[str, str] | None = None, *,
                     start: bool = True) -> None:
        """Queue `tasks`. `start=False` only queues them (TL-13: at start-up, where the
        server's own dispatch() starts work, not building the app)."""
        with self._lock:
            if self._updating:
                raise UpdateInProgress
            history = self.store.all() if any(t.status_task_id for t in tasks) else []
            active = {(t.status_project_id, t.status_task_id) for t in history if t.status in ("running", "queued")}
            if expected_runs and tasks:
                latest = self.store.latest_map_runs(history, tasks[0].status_project_id)
                if any(latest.get(key, "") != value for key, value in expected_runs.items()):
                    raise ValueError("A checklist item has been queued since the preview. Preview again.")
            for task in tasks:
                if task.status_task_id and (task.status_project_id, task.status_task_id) in active:
                    raise ValueError(f"{task.status_task_id} is already queued or running.")
                if task.agent == "local" and not task.model:
                    task.model = self.local_model
                task.status = "queued"
            # TL-09: "Continue from the branch" of an interrupted run takes its place in a
            # chain: the dependents waiting for that run now wait for the continuation.
            moved = []
            for task in tasks:
                if task.start_from.startswith(INTERRUPTED_PREFIX):
                    old_id = task.start_from[len(INTERRUPTED_PREFIX):]
                    history = history or self.store.all()
                    for t in history:
                        if t.status == "queued" and old_id in t.predecessor_runs:
                            t.predecessor_runs = [task.id if r == old_id else r for r in t.predecessor_runs]
                            moved.append(t)
            self.store.save_many([*tasks, *moved])
        if start:
            self.dispatch()

    def refresh_map_merge(self, task: Task) -> None:
        """Discover a manual merge after Baton left a bound task's PR open."""
        if not task.status_task_id or task.status != "done" or task.merged or not task.pr_url:
            return
        try:
            merged = self.github.pr_merged(task.repo, pr_number(task.pr_url))
        except Exception:
            return  # Keep waiting while GitHub is unavailable.
        if merged:
            task.merged = True
            self.store.save(task)
            task.message = (task.message or "") + tick_in_project(self.github, task,
                                                                   lambda text: self._log(task, text))
            self.store.save(task)

    def merged_map_run(self, pid: str, item: str) -> Task | None:
        """The newest run of map task `item` whose PR merged (GN-80): launching it again would
        redo merged work. The newest run is checked on GitHub first (it may have been merged by hand)."""
        runs = self.store.for_project(pid, task_id=item)
        if runs:
            self.refresh_map_merge(runs[0])
            runs[0] = self.store.get(runs[0].id) or runs[0]
        return next((t for t in runs if t.merged), None)

    def dispatch(self) -> None:
        """Start queued tasks while there are free slots. Called when a task
        is submitted, when one finishes and when Baton starts."""
        with self._lock:
            resumes, self._resumes = self._resumes, []
        for thread in resumes:
            thread.start()               # TL-09: tasks recover() resumed
        # Network reads must not hold the lock used to cancel a running agent.
        snapshot = self.store.all()
        candidates = [t for t in snapshot if t.where == "local" and t.status == "queued"]
        required_runs = {run for t in candidates for run in t.predecessor_runs}
        for parent in snapshot:
            if parent.id in required_runs:
                self.refresh_map_merge(parent)
        stopped = []
        maps = {}
        for pid in {t.status_project_id for t in candidates if t.status_project_id}:
            try:
                source = self.github.map_source(pid)
                archived = frozenset()
                if uses_archive(source):
                    archived = archived_tasks(self.github.map_archive(pid))[0]
                maps[pid] = execution_items(source, self.owner_tag, archived)
            except ValueError as exc:
                maps[pid] = f"Waiting for a valid checklist: {exc}"
            except Exception:
                maps[pid] = "Waiting for the current project checklist."
        pools = places.load(self.store.dir)                 # AO-09: places per agent or model
        lines_wait = self._look_at_git_lines(candidates)
        with self._lock:
            busy = {t.repo.casefold() for t in self._active.values()}
            records = {t.id: t for t in self.store.all()}
            now = time.time()
            held = quota_hold.holds(records.values())      # GN-226: agents out of quota
            for task in ordered_queue(records[c.id] for c in candidates if c.id in records):
                if task.status_task_id:
                    parents = [records.get(run) for run in task.predecessor_runs]
                    # A run stopped by a usage limit is not a failure of the chain: it waits for its
                    # retry. Nor is one a restart interrupted (TL-09): it waits to be continued.
                    failed = next((p for p in parents if p and p.status in ("failed", "cancelled")
                                   and not p.limit_stop and not _interrupted(p)), None)
                    if failed:
                        task.status, task.finished_at = "cancelled", time.time()
                        task.message = f"Chain stopped because {failed.status_task_id} was {failed.status}."
                        self.store.save(task)
                        stopped.append(task)
                        continue
                    items = maps[task.status_project_id]
                    if isinstance(items, dict) and task.status_task_id in items and items[task.status_task_id].done:
                        task.status, task.finished_at = "no-changes", time.time()
                        task.message = "Checklist item already completed while queued."
                        self.store.save(task)
                        continue
                    reason = items if isinstance(items, str) else self._map_wait(task, items)
                    if not reason and any(p and p.limit_stop and p.status == "failed" for p in parents):
                        reason = ("Waiting for a predecessor run that stopped on its agent's usage limit: "
                                  "retry it, or cancel this task.")
                    if not reason and any(p and _interrupted(p) for p in parents):
                        reason = INTERRUPTED_PARENT_WAIT
                    if not reason and any(p is None or not p.finished for p in parents):
                        reason = "Waiting for predecessor runs to finish."
                    if not reason and any(p.pr_url and not p.merged for p in parents):
                        reason = "Waiting for predecessor pull requests to merge."
                    if reason:
                        if reason != task.message:
                            task.message = reason
                            self.store.save(task)
                        continue
                    task.message = ""
                if task.start_after and task.start_after > now:
                    continue               # GN-161: waits for its time; the rest of the queue goes on
                if task.agent in held:
                    continue               # GN-226: its agent is out of quota; other agents go on
                if self.agent_held(task.agent):
                    continue               # HX-74: its agent is being updated, or waits to be
                if task.repo.casefold() in lines_wait:
                    continue               # GN-235: until he answers; other repositories go on
                if self._updating or self._overheated or len(self._active) >= self.max_parallel:
                    continue
                repo_key = task.repo.casefold()
                if repo_key in busy:       # one task at a time per repository
                    continue
                if places.full(pools, task, self._active.values(), self.local_model):
                    continue               # AO-09: its pool is full; other agents and models go on
                probe = self._probes.get(task.agent)
                if probe is not None:
                    # GN-226: after a hold, one task of that agent goes first for a while.
                    if probe[0] in self._active and now - probe[1] < quota_hold.PROBE_S:
                        continue
                    if probe[0]:
                        self._probes.pop(task.agent, None)
                    else:
                        self._probes[task.agent] = (task.id, now)
                if task.agent == "local" and not task.model:
                    task.model = self.local_model
                task.status, task.started_at = "running", time.time()
                self.store.save(task)
                thread = threading.Thread(target=self._run, args=(task,), daemon=True)
                self._threads[task.id] = thread
                self._active[task.id] = task
                self._cancel_events[task.id] = threading.Event()
                busy.add(repo_key)
                thread.start()
        if self.on_finished:
            for task in stopped:
                self.on_finished(task)

    def dispatch_due(self) -> bool:
        """The minute tick. GN-161: start tasks whose "run again at reset" time has come.
        GN-226: end the usage-limit holds that are due and let the queue go on.
        True when something was due. Both are saved in SQLite, so a restart keeps the wait."""
        now = time.time()
        released = self.release_holds(now)
        with self._lock:
            # A task that went first after a hold: the others start once its two minutes are up.
            probing = any(pid in self._active for pid, _ in self._probes.values())
        if not released and not probing and not any(t.start_after and t.start_after <= now
                                                    for t in self.queued()):
            return False
        self.dispatch()
        return True

    # ------------------------------------------------------- usage-limit holds (GN-226)
    def _windows(self) -> list[dict]:
        if self.quota_windows is None:
            return []
        try:
            return list(self.quota_windows())
        except Exception as exc:
            _logger.warning("Could not read the quota windows for a usage-limit hold (%s)", type(exc).__name__)
            return []

    def _zone(self) -> str:
        try:
            return self.user_zone() or DEFAULT_ZONE
        except Exception as exc:
            _logger.warning("Could not read the owner's time zone (%s)", type(exc).__name__)
            return DEFAULT_ZONE

    def holds(self) -> dict[str, dict]:
        """Agent -> its usage-limit hold, for Tasks (see `quota_hold.holds`)."""
        now = time.time()
        held = quota_hold.holds(self.store.limit_stops())
        if not held:
            return {}
        waiting: dict[str, int] = {}
        for task in self.queued():
            waiting[task.agent] = waiting.get(task.agent, 0) + 1
        return {agent: quota_hold.view(hold, waiting.get(agent, 0), now) for agent, hold in held.items()}

    def release_holds(self, now: float | None = None) -> list[str]:
        """End the holds that are due (reset time passed, or the readings show room)."""
        now = time.time() if now is None else now
        held = quota_hold.holds(self.store.limit_stops())
        if not held:
            return []
        windows = self._windows() if any(h["until"] is None for h in held.values()) else None
        released = []
        for agent, hold in held.items():
            by = quota_hold.due(hold, windows, now)
            if by and self._release(agent, by, now):
                released.append(agent)
        return released

    def resume(self, agent: str) -> bool:
        """The owner's "Resume now": end `agent`'s hold at once. False if it had none."""
        if not self._release(agent, "owner", time.time()):
            return False
        self.dispatch()
        return True

    def _release(self, agent: str, by: str, now: float) -> bool:
        with self._lock:
            stops = [t for t in self.store.limit_stops()
                     if quota_hold.active(t) and (t.limit_stop.get("agent") or t.agent) == agent]
            for task in stops:
                quota_hold.release(task, by, now)
            if stops:
                self.store.save_many(stops)
                self._probes[agent] = ("", now)
        for task in stops:
            self._log(task, f"== The usage-limit hold on {AGENTS.get(agent, agent)}'s queue ended "
                            f"({_RELEASED_BY.get(by, by)})")
        return bool(stops)

    def retry_limit_stop(self, task_id: str) -> Task | None:
        """One click on a run stopped by a usage limit: the same task, same agent, queued
        again in the original's place. It continues from the run's kept worktree (as
        "Continue from the branch", GN-153) and waits for the hold like the rest of that
        agent's queue. None when the task cannot be retried (or already was)."""
        with self._lock:
            if self._updating:
                raise UpdateInProgress
            old = self.store.get(task_id)
            if (not old or old.where != "local" or old.status != "failed" or not old.limit_stop
                    or old.limit_stop.get("retry") or old.policy_key):
                return None
            records = self.store.all()
            if old.status_task_id and any(
                    t.status in ("queued", "running") and t.status_project_id == old.status_project_id
                    and t.status_task_id == old.status_task_id for t in records):
                raise ValueError(f"{old.status_task_id} is already queued or running.")
            folder = is_folder_task(old)
            new_task_id = new_id(old.title) + ("-" + os.urandom(6).hex() if old.status_task_id else "")
            carried = not folder and is_task_branch(old.branch)
            details = old.details
            if carried:
                details = (details + "\n\n" if details else "") + (
                    "(Baton: an earlier run of this task stopped on the agent's usage limit. What it had "
                    "already done is in this worktree, uncommitted: check it and continue from there.)")
            queue = [t for t in ordered_queue(records) if t.priority == old.priority]
            rank = min((t.queue_rank for t in queue if t.queue_rank is not None), default=0) - 1
            new = Task(id=new_task_id, repo=old.repo, title=old.title, details=details, agent=old.agent,
                       where="local", created_at=time.time(), status="queued",
                       branch="" if folder else f"baton/{new_task_id}", base=old.base,
                       model=old.model, effort=old.effort, priority=old.priority, queue_rank=rank,
                       status_project_id=old.status_project_id, status_task_id=old.status_task_id,
                       predecessor_runs=list(old.predecessor_runs), chat_thread_id=old.chat_thread_id,
                       start_from=INTERRUPTED_PREFIX + old.id if carried else "",
                       fix_of=old.fix_of, untrusted=old.untrusted, race_id=old.race_id)
            old.limit_stop = {**old.limit_stop, "retry": new.id}
            # Its dependents in a chain now wait for the retry instead of the stopped run.
            moved = []
            for t in records:
                if t.status == "queued" and old.id in t.predecessor_runs:
                    t.predecessor_runs = [new.id if r == old.id else r for r in t.predecessor_runs]
                    moved.append(t)
            self.store.save_many([new, old, *moved])
        self._log(old, f"== Retried as task {new.id}")
        self.dispatch()
        return new

    def _raise_if_limit(self, task: Task) -> None:
        """GN-226: after a run that exited with an error, raise LimitStopped (with
        `task.limit_stop` set) when the agent said its usage limit stopped it."""
        output = self._outputs.get(task.id, "")
        if task.agent == "claude-code":
            output = format_task_log(task.agent, output)      # its stream-json (GN-228) as text
        line = usage_limits.detect(task.agent, output)
        if not line and task.agent == "gemini":
            line = usage_limits.detect(task.agent, format_gemini_log(output))
        if not line:
            return
        now = time.time()
        stop = quota_hold.stop_record(task.agent, line, now=now, zone=self._zone(), windows=self._windows())
        with self._lock:
            records = self.store.all()
            stop["first"] = task.agent not in quota_hold.holds(records)
            stop["waiting"] = sum(1 for t in records if t.where == "local" and t.status == "queued"
                                  and t.agent == task.agent)
            task.limit_stop = stop
        name = AGENTS.get(task.agent, task.agent)
        until = (f"until {time.strftime('%H:%M', time.localtime(stop['resets_at'] + quota_hold.MARGIN_S))}"
                 if stop["resets_at"] else "until the Quotas page shows room again")
        raise LimitStopped(f"Stopped by {name}'s usage limit ({line[:200]}). The worktree is kept; "
                           f"{name}'s queued tasks wait {until}. Retry it from this page.")

    def _map_wait(self, task, items):
        try:
            order = execution_order(items, task.status_task_id)
        except ValueError as exc:
            return f"Waiting for a valid checklist: {exc}"
        item = order[-1]
        if item.owner:
            return "Waiting at an owner checkpoint."
        if (item.repo or "/".join(task.status_project_id.split("/")[:2])).casefold() != task.repo.casefold():
            return "Checklist destination changed. Cancel and queue again."
        waiting = [t.id for t in order[:-1] if not t.done]
        if waiting:
            return "Waiting for checklist items: " + ", ".join(waiting)
        return ""

    def set_priority(self, task_id: str, priority: str) -> bool:
        """Change the priority of a queued task. False if it isn't queued."""
        if priority not in PRIORITIES:
            raise ValueError(f"Unknown priority: {priority}")
        with self._lock:
            task = self.store.get(task_id)
            if not task or task.where != "local" or task.status != "queued":
                return False
            task.priority = priority
            self.store.save(task)
            return True

    def edit_queue(self, version, ids, action, target=""):
        """Drag and drop on /tasks: move one queued task before or after `target`."""
        with self._lock:
            queue = self.queued()
            if queue_version(queue) != version:
                raise StaleQueue("The queue changed. Reload and try again.")
            selected = set(ids)
            tasks = [t for t in queue if t.id in selected]
            if len(tasks) != 1 or len(selected) != 1:
                raise ValueError("Move one queued local task at a time.")
            if action not in ("before", "after"):
                raise ValueError("Unknown queue action.")
            self.store.save_many(move_tasks(queue, selected, action, target))
        self.dispatch()

    def recover(self) -> list[Task]:
        """After a restart: a task whose agent was running can't be resumed (its
        processes belonged to the previous run), so it is marked failed with the
        message the pages show as "Interrupted" (GN-153: its next step is
        "Continue from the branch"). TL-09: a task caught after its pull request
        was opened (waiting for checks, the review or the merge) goes on instead:
        a thread of its own runs `finish_pr` from its worktree, with no agent.
        Queued tasks keep their place; dispatch() starts them, and the resumed
        threads too (the server's start-up, not building the app, starts work).
        Returns the interrupted tasks, for one phone notice."""
        interrupted = []
        with self._lock:
            for old in self.store.all():
                if old.status == "running":
                    if old.id in self._active:
                        continue   # running in this process (resumed by an earlier call)
                    if self._resumable(old):
                        self._active[old.id] = old
                        self._cancel_events[old.id] = threading.Event()
                        thread = threading.Thread(target=self._resume_pr, args=(old,), daemon=True)
                        self._threads[old.id] = thread
                        self._resumes.append(thread)   # started by the first dispatch()
                        continue
                    old.status, old.message = "failed", INTERRUPTED_MESSAGE
                    old.finished_at = old.finished_at or time.time()
                    if old.plan.get("state") in (task_plan.DRAFTING, task_plan.WAITING):
                        # AO-07: its plan was never approved; a continuation plans again.
                        old.plan = {**old.plan, "state": task_plan.ENDED}
                    if not old.agent_session and old.agent in agent_session.AGENTS:
                        # AO-02: its run never reached the end, where the id is kept.
                        log = agent_session.read_ends(self.store.log_path(old.id))
                        old.agent_session = agent_session.find(old.agent, log)
                    self.store.save(old)
                    interrupted.append(old)
                else:
                    self.store.record_task(old)
        self.inbox_sandbox.recover()
        return interrupted

    def _resumable(self, task: Task) -> bool:
        """TL-09: a running task whose PR is open, unmerged, and whose worktree is still
        there. Only tasks Baton would merge itself: never an inbox (untrusted) or a
        managed policy task, never a work folder, and not with auto-merge off."""
        if (not self.auto_merge or task.where != "local" or task.policy_key or task.untrusted or task.race_id
                or is_folder_task(task) or not task.open_pr or task.merged or task.pr_closed
                or not task.pr_url or not is_task_branch(task.branch)):
            return False
        steps = [s.split(" ", 1)[-1] for s in task.steps]
        if not any(s.startswith("Pull request: ") for s in steps):
            return False
        if sum(s == RESUMED_STEP for s in steps) >= RESUME_LIMIT:
            return False
        try:
            pr_number(task.pr_url)
        except (ValueError, IndexError):
            return False
        wt = task_worktree_path(self.store.dir, task)
        return wt is not None and wt.is_dir() and self.repos.get(task.repo) is not None

    def _resume_pr(self, task: Task) -> None:
        """TL-09: the end of `_run` for a task a restart caught after its PR was opened:
        tests, review when needed, merge, as if Baton had not stopped. No agent runs."""
        def step(msg: str) -> None:
            task.steps.append(f"{time.strftime('%H:%M:%S')} {msg}")
            self._log(task, f"== {msg}")
            self.store.save(task)

        repo_dir = self.repos.get(task.repo)
        wt = task_worktree_path(self.store.dir, task)
        fix: Task | None = None
        try:
            step(RESUMED_STEP)
            task.message = "Resumed: waiting for checks."
            self.store.save(task)
            merged = False
            try:
                merged = self.github.pr_merged(task.repo, pr_number(task.pr_url))
            except Exception as exc:  # finish_pr asks GitHub again below
                self._log(task, f"!! Could not ask GitHub whether the PR merged ({type(exc).__name__})")
            if merged:
                # Merged by hand while Baton was stopped: nothing left to wait for.
                task.merged = True
                step(f"Merged into {task.base} while Baton was stopped")
                task.message = (f"Done: merged into {task.base}."
                                + tick_in_project(self.github, task, lambda text: self._log(task, text)))
            else:
                ident = []
                if not self._git(wt, "config", "user.email", check=False):
                    ident = ["-c", f"user.name={self.git_name}", "-c", f"user.email={self.git_email}"]
                fix = self._merge_published(task, repo_dir, wt, ident, step)
                if not task.merged:
                    self._check_cancelled(task)
            task.status = "done"
        except Cancelled:
            step("Cancelled: Baton stopped waiting; the pull request stays open on GitHub")
            task.status = "cancelled"
            task.message = "Cancelled. The pull request stays open on GitHub."
        except Exception as exc:  # report every failure on the page; the PR is safe on GitHub
            task.status = "failed"
            task.message = f"Pull request left open for you: {str(exc)[:300]}"
            self._log(task, f"!! {task.message}")
        finally:
            if wt is not None and repo_dir is not None:
                self._cleanup_worktree(task, repo_dir, wt)
            task.finished_at = time.time()
            self.store.save(task)
            if fix is not None:
                self._queue_fix_round(task, fix)
            with self._lock:
                self._cancelled.discard(task.id)
                self._cancel_events.pop(task.id, None)
                self._committing.discard(task.id)
                self._threads.pop(task.id, None)
                self._active.pop(task.id, None)
            try:
                self.dispatch()
                if self.on_finished:
                    self.on_finished(task)
            except Exception as exc:  # a broken queue must not hide this task's result
                self._log(task, f"!! Could not start the next queued task: {exc}")

    def running_count(self) -> int:
        """Local tasks running right now in this process (GN-153 keeps the PC awake for them)."""
        with self._lock:
            return len(self._active)

    def queue_info(self, tasks=None) -> dict[str, dict]:
        """For each queued task: its place in its repository's queue (1 = next)
        and what it waits for: the queued task just ahead of it, else the task
        running in that repository, else (None) a free slot on this computer."""
        tasks = self.store.active_local() if tasks is None else tasks
        queued = ordered_queue(tasks)
        if not queued:
            return {}
        running = {t.repo.casefold(): t for t in tasks if t.where == "local" and t.status == "running"}
        slots = sum(1 for t in tasks if t.where == "local" and t.status == "running")
        info: dict[str, dict] = {}
        ahead: dict[str, Task] = {}
        count: dict[str, int] = {}
        now = time.time()
        held = quota_hold.holds(self.store.limit_stops())
        pools = places.load(self.store.dir)
        active = [t for t in tasks if t.where == "local" and t.status == "running"]
        for task in queued:
            key = task.repo.casefold()
            if task.agent in held:
                # GN-226: its agent is out of quota; it starts after the hold, in this order.
                hold = quota_hold.view(held[task.agent], 0, now)
                info[task.id] = {"position": 0, "waiting_for": None, "running": slots,
                                 "max": self.max_parallel, "held": hold}
                continue
            if task.start_after and task.start_after > now:
                # GN-161: waits for its time and holds nobody back (no place in the line).
                info[task.id] = {"position": 0, "waiting_for": None, "running": slots,
                                 "max": self.max_parallel, "start_after": task.start_after}
                continue
            if key in self._lines_wait:
                info[task.id] = {"position": 0, "waiting_for": None, "running": slots,
                                 "max": self.max_parallel, "lines": self._lines_wait[key]}
                continue
            count[key] = count.get(key, 0) + 1
            info[task.id] = {"position": count[key],
                             "waiting_for": ahead.get(key) or running.get(key),
                             "running": slots, "max": self.max_parallel,
                             "pool": places.view(places.full(pools, task, active, self.local_model))}
            ahead[key] = task
        return info

    # ------------------------------------------------------------ cancelling
    def set_overheated(self, hot: bool) -> None:
        with self._lock:
            was_hot = self._overheated
            self._overheated = hot
            if hot:
                self._thermal_stops.update(self._active)
                self._cancelled.update(self._active)
                for ev in self._cancel_events.values():
                    ev.set()
                processes = list(self._procs.values())
        if hot:
            for proc in processes:
                if proc.poll() is None:
                    kill_tree(proc)
        elif was_hot:
            self.dispatch()

    def can_cancel(self, task_id: str) -> bool:
        with self._lock:
            thread = self._threads.get(task_id)
            if not thread:
                task = self.store.get(task_id)
                return bool(task and task.where == "local" and task.status == "queued")
            return bool(thread.is_alive() and self._active[task_id].status == "running"
                        and task_id not in self._committing
                        and task_id not in self._cancelled)

    @staticmethod
    def _mark_cancelled_while_queued(task):
        task.status, task.finished_at = "cancelled", time.time()
        task.message = "Cancelled while queued: it never started, so no worktree or branch was created."

    def _cancel_queued(self, task_id: str) -> bool:
        """Take a queued task out of the queue. Nothing exists yet for it (no
        worktree, no branch), so there is nothing to clean up."""
        with self._lock:
            task = self.store.get(task_id)
            if not task or task.where != "local" or task.status != "queued":
                return False
            self._mark_cancelled_while_queued(task)
            self.store.save(task)
        self._log(task, f"!! {task.message}")
        return True

    def cancel(self, task_id: str, wait: float = 30) -> bool:
        """Cancel a queued or running local task. False if it isn't queued or
        running here (or is already committing its result, which only takes
        a moment)."""
        if self._cancel_queued(task_id):
            self.dispatch()
            return True
        with self._lock:
            thread = self._threads.get(task_id)
            if (not thread or not thread.is_alive() or self._active[task_id].status != "running"
                    or task_id in self._committing):
                return False
            self._cancelled.add(task_id)
            ev = self._cancel_events.get(task_id)
            if ev is not None:
                ev.set()
            proc = self._procs.get(task_id)
            container = self._containers.get(task_id, "")
            task = self._active[task_id]
            # TL-13: saved now, so a restart before its thread saves "cancelled" does not
            # bring it back as a continuation.
            task.steps.append(f"{time.strftime('%H:%M:%S')} {CANCEL_STEP}")
            self.store.save(task)
        if container:
            self._stop_container(task, container)
        if proc:
            kill_tree(proc)
        # The task's own thread cleans up and saves the "cancelled" status
        # (one writer per task); wait a little so the page shows the result.
        thread.join(wait)
        return True

    def _stop_container(self, task: Task, name: str) -> None:
        """Stop a task's container: Town Hall's through the policy bridge, an inbox
        task's through its sandbox (GN-207)."""
        if not name:
            return
        if task.policy_key:
            if self.policy_bridge is not None:
                self.policy_bridge.stop_container_fn(name)
        else:
            self.inbox_sandbox.stop(name)

    def _check_cancelled(self, task: Task) -> None:
        with self._lock:
            if task.id in self._cancelled:
                raise Cancelled()

    def _branch_published(self, repo_dir: Path, branch: str) -> bool | None:
        return branch_published(repo_dir, branch)

    def _discard(self, task: Task, repo_dir: Path | None, wt: Path | None) -> str:
        if wt is not None and task_worktree_path(self.store.dir, task) != wt:
            return "The worktree path could not be verified and was kept."
        return discard_worktree(
            task,
            repo_dir,
            wt,
            write_git=self._write_git,
            check_published=self._branch_published,
            sleep=time.sleep,
        )

    def _cleanup_worktree(self, task: Task, repo_dir: Path, wt: Path) -> None:
        try:
            if task_worktree_path(self.store.dir, task) != wt:
                self._log(task, "== Worktree kept: its path could not be verified")
                return
            if not wt.exists():
                task.worktree = ""
                return
            reason = remove_clean_worktree(repo_dir, wt, task.branch, git=self._git)
            if reason:
                self._log(task, f"== Worktree kept: {reason}")
                return
            task.worktree = ""
            self._log(task, "== Clean worktree removed")
            if task.status == "no-changes":
                self._write_git(task, repo_dir, "branch", "-d", task.branch, check=False)
            elif task.merged:
                self._write_git(task, repo_dir, "branch", "-D", task.branch, check=False)
                self._write_git(task, repo_dir, "remote", "prune", "origin", check=False)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            self._log(task, f"!! Worktree cleanup did not finish ({type(exc).__name__})")

    # --------------------------------------------------------------- logging
    def _log(self, task: Task, text: str) -> None:
        with open(self.store.log_path(task.id), "a", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")

    @staticmethod
    def _read_output(log_path: Path, start: int, limit: int = 65536) -> str:
        """The tail (last `limit` bytes) of the output written by this agent run."""
        try:
            with open(log_path, "rb") as log:
                end = log.seek(0, 2)
                log.seek(max(start, end - limit))
                return log.read().decode("utf-8", errors="replace")
        except OSError:
            return ""

    # ------------------------------------------------------------ auto-merge
    def _finish_pr(self, task: Task, repo_dir: Path, wt: Path, ident: list[str], step) -> None:
        finish_pr(self, task, repo_dir, wt, ident, step)

    def _merge_published(self, task: Task, repo_dir: Path, wt: Path, ident: list[str], step) -> Task | None:
        """Tests, review and merge of a pushed PR; anything short of a merge leaves it
        open for the owner. Returns the fix round to queue when the checks failed (GN-176)."""
        try:
            self._finish_pr(task, repo_dir, wt, ident, step)
        except (Cancelled, GitLockTimeout):
            raise
        except ChecksFailed as exc:
            task.message = f"Pull request left open for you: {exc}"
            step(f"Not merged: {exc}")
            return self._plan_fix_round(task, exc, step)
        except LeftOpen as exc:
            task.message = f"Pull request left open for you: {exc}"
            step(f"Not merged: {exc}")
        except Exception as exc:  # the PR is safe on GitHub either way
            task.message = f"Pull request left open for you: {str(exc)[:300]}"
            step(f"Not merged: {str(exc)[:300]}")
        return None

    def _wait_for_tests(self, task: Task, sha: str, step, must_exist: bool = False,
                        expects_ci: bool = False) -> str:
        return wait_for_tests(self, task, sha, step, must_exist=must_exist, expects_ci=expects_ci)

    def _pick_reviewer(self, task: Task) -> str:
        return pick_reviewer(self.agents_available(), self.quota_left)

    def reviewer_model(self, reviewer: str) -> tuple[str, str]:
        return resolve_reviewer_model(self.review_models, reviewer, catalog_fn=catalog)

    def _review(self, task: Task, repo_dir: Path, wt: Path, reviewer: str, number: int, ident: list[str],
                step) -> str:
        return run_review(self, task, repo_dir, wt, reviewer, number, ident, step)

    # ------------------------------------------------------------------- git
    def _write_git(self, task: Task, repo_dir: Path, *args: str, cwd: Path | None = None,
                   check: bool = True) -> str:
        if args[0] == "push":
            self._check_keys(task, cwd or repo_dir)
        return run_locked(repo_dir, lambda: self._git(cwd or repo_dir, *args, check=check),
                          lambda n: self._log(task, f"Git lock contention: retrying git {args[0]} (attempt {n}/3)"))

    def _look_at_git_lines(self, tasks: Iterable[Task]) -> dict[str, list[str]]:
        """GN-235: the repositories whose tasks wait: a confined agent may have left something there
        that git would run on this computer, and he has not said what to do with it."""
        waits = {}
        for repo in {t.repo for t in tasks} if self.git_lines is not None else ():
            folder = self.repos.get(repo)
            try:
                names = self.git_lines.stops(folder) if folder else []
            except (WorkbenchError, OSError):
                continue                    # git says what is wrong with this clone when the task starts
            if names:
                waits[repo.casefold()] = names
        self._lines_wait = waits
        return waits

    def _check_git_lines(self, *folders: Path) -> None:
        """The same, just before this task's own git: it can appear after the queue looked."""
        names = []
        for folder in folders if self.git_lines is not None else ():
            try:
                names += self.git_lines.stops(folder)
            except (WorkbenchError, OSError):
                continue
        if names:
            raise RuntimeError("This repository's git has something new that runs a program, and it appeared while an agent "
                               f"worked in its container: {', '.join(sorted(set(names)))}. Open a conversation in this "
                               "repository to remove it or say it is yours, and run the task again.")

    def _git(self, cwd: Path, *args: str, check: bool = True) -> str:
        return git_run(cwd, *args, check=check)

    @staticmethod
    def _git_status_z(cwd: Path) -> str:
        """Raw `git status --porcelain -z -uall` without stripping leading status spaces."""
        r = subprocess.run(
            ["git", "-C", str(cwd), "status", "--porcelain", "-z", "-uall"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=300, **_NO_WINDOW,
        )
        if r.returncode:
            raise RuntimeError(f"git status failed: {r.stderr.strip()[:300]}")
        return r.stdout

    @staticmethod
    def _git_blob(cwd: Path, rev: str, rel: str) -> bytes | None:
        """The exact bytes Git stored for `rel` at `rev`, or None."""
        if not rev or not rel or rel.startswith("-"):
            return None
        r = subprocess.run(
            ["git", "-C", str(cwd), "cat-file", "blob", f"{rev}:{rel}"],
            capture_output=True, timeout=120, **_NO_WINDOW,
        )
        return r.stdout if r.returncode == 0 else None

    # ---------------------------------------------------------------- agents
    def _agent_cmd(self, task: Task, wt: Path, restricted: bool = False) -> list[str]:
        return build_agent_cmd(
            task,
            wt,
            prompt_fn=self._folder_prompt if is_folder_task(task) else self._prompt,
            local_provider=self.local_provider,
            restricted=restricted,
            claude_bin=find_claude,
            codex_bin=find_codex,
            agy_bin=find_agy,
            opencode_bin=find_opencode,
        )

    def model_choices(self) -> str:
        return format_model_choices(
            self.agents_available(),
            catalog_fn=lambda agent: self.offered(agent, catalog(agent)),
            opencode_models_fn=lambda: list(self.offered("opencode", dict.fromkeys(opencode_models()))),
        )

    def _prompt(self, task: Task) -> str:
        override = self._prompt_overrides.get(task.id)
        if override is not None:
            return override
        try:
            choices = self.model_choices()
        except Exception as exc:  # never let model discovery stop a task
            choices = ""
            self._log(task, f"== Could not list models to recommend for the next task ({type(exc).__name__})")
        # AO-03: one sentence on `baton say`, only for a task that gets an outbox.
        say = outbox.say_command() if outbox.allowed(task) else ""
        return build_prompt(task, choices=choices, owner_tag=self.owner_tag, say=say, keys=self._keys_rule(task))

    def _folder_prompt(self, task: Task) -> str:
        return build_folder_prompt(task, self.folders().get(task.repo, ""))

    def _resume_cmd(self, task: Task, wt: Path, session_id: str) -> list[str]:
        """AO-02: the agent's command that resumes `session_id` in `wt` (its process folder)."""
        return build_resume_cmd(task, session_id, claude_bin=find_claude, codex_bin=find_codex)

    def _resume_prompt(self, task: Task, wt: Path) -> str:
        """AO-02: the short prompt of a resumed session: the rules and only the new instruction."""
        try:
            choices = self.model_choices()
        except Exception as exc:  # never let model discovery stop a task
            choices = ""
            self._log(task, f"== Could not list models to recommend for the next task ({type(exc).__name__})")
        say = outbox.say_command() if outbox.allowed(task) else ""
        return build_resume_prompt(task, wt, agent_session.instruction(task.details), choices=choices,
                                   owner_tag=self.owner_tag, say=say, keys=self._keys_rule(task))

    # ------------------------------------------------------------ the project's keys (HX-140)
    def _keys(self, task: Task) -> project_secrets.Given:
        """The ones this task has, the same from its start to its end."""
        given = self._given.get(task.id)
        if given is None:
            given = self.secrets.for_task(task) if self.secrets is not None else project_secrets.NOTHING
            self._given[task.id] = given
            if given.values:
                self._log(task, f"== Keys of the project in its environment: {', '.join(given.values)}")
            if given.closed:
                self._log(task, f"!! Not given, because Windows could not open them: {', '.join(given.closed)}. "
                                "Write them again in the project's settings.")
        return given

    def _keys_rule(self, task: Task) -> str:
        return project_secrets.rule(list(self._keys(task).values))

    def _check_keys(self, task: Task, folder: Path) -> None:
        """Just before a push: none of its commits has the value of a key."""
        given = self._given.get(task.id)
        name = project_secrets.in_push(folder, given.hider) if given is not None and given.values else ""
        if name:
            raise RuntimeError(f"The work has the value of {name}, a key of this project, so nothing was pushed. It is on the local "
                               f"branch {task.branch}. If that commit was ever shared, change the key where it comes from.")

    def _session_to_resume(self, task: Task) -> tuple[Task, str] | None:
        """AO-02: (the earlier task, its agent's session id) when this run may resume it."""
        pid = agent_session.parent_id(task)
        if not pid:
            return None
        try:
            parent = self.store.get(pid)
        except Exception as exc:  # the task runs as before, from its whole prompt
            self._log(task, f"!! Could not read the earlier task's session ({type(exc).__name__})")
            return None
        if not agent_session.can_resume(task, parent):
            return None
        return parent, parent.agent_session

    # ------------------------------------------------------------ plan first (AO-07)
    def _plan_cmd(self, task: Task, wt: Path, session_id: str) -> list[str]:
        """AO-07: stage one's read-only command (resuming `session_id` after a note)."""
        return task_plan.plan_cmd(task, wt, session_id, claude_bin=find_claude, codex_bin=find_codex)

    def plan_decide(self, task_id: str, number: int, action: str, note: str = "", *, via: str = "page",
                    wait: float = 30) -> str:
        """AO-07: the owner's Approve, Change (with a note) or Cancel on plan `number`."""
        if action == task_plan.CANCEL:
            result = self.plans.cancelling(task_id, number, via)
            if result != task_plan.OK:
                return result
            return task_plan.OK if self.cancel(task_id, wait=wait) else task_plan.GONE
        return self.plans.decide(task_id, number, action, note, via)

    def _plan_event(self, task: Task, event: str, how: str = "") -> None:
        """AO-07: Huo's hook (Telegram): a plan waits, or it was decided (`how`)."""
        if self.on_plan is None:
            return
        try:
            self.on_plan(task, {**task_plan.event(task), "how": how}, event)
        except Exception as exc:  # a notice never stops the run
            self._log(task, f"!! Could not send the plan notice ({type(exc).__name__})")

    def _task_servers(self, task: Task, cmd: list[str]) -> TaskServers | None:
        """HX-69: his MCP servers for this run. Only where the agent acts with full permissions anyway: not for a
        task that came from outside, nor while it plans (AO-07), which only reads."""
        full = {"--dangerously-skip-permissions", "--dangerously-bypass-approvals-and-sandbox"} & set(cmd)
        if self.servers_for is None or task.untrusted or not full:
            return None
        servers = self.servers_for(task.agent, task.repo)
        if servers is not None:
            self._log(task, f"== MCP servers: {servers.said()}")
        return servers

    def _run_plan_first(self, task: Task, wt: Path, step) -> subprocess.Popen:
        """AO-07: stage one plans read-only until the owner approves; stage two carries the
        plan out in the same session, with the task's usual permissions (`task_plan.py`)."""
        whole = self._prompt(task)
        session, note = "", ""
        task.plan = {"state": task_plan.DRAFTING, "rounds": []}
        try:
            while True:
                earlier = task_plan.latest(task)
                if note and session:
                    staged = (self._plan_cmd(task, wt, session), task_plan.change_prompt(note))
                elif note:
                    staged = (self._plan_cmd(task, wt, ""),
                              task_plan.change_cold_prompt(whole, str((earlier or {}).get("text") or ""), note))
                else:
                    staged = (self._plan_cmd(task, wt, ""), task_plan.plan_prompt(whole))
                task.plan = {**task.plan, "state": task_plan.DRAFTING}
                step("Planning again with the owner's note (read-only)" if note
                     else "Plan first: planning read-only (stage one)")
                log_path = self.store.log_path(task.id)
                start = log_path.stat().st_size if log_path.exists() else 0
                task.agent_session = ""
                proc = self._launch_agent(task, wt, step, staged=staged)
                self._check_cancelled(task)
                if self._git(wt, "status", "--porcelain"):
                    raise RuntimeError("The plan run changed files in the worktree, so Baton stopped before "
                                       "anything ran with full permissions; nothing is kept. See the log.")
                output = self._read_output(log_path, start, 16 * 2**20)
                if note and session and proc.returncode != 0 and agent_session.refused(task.agent, output):
                    step("The plan's session could not be resumed; planning again from the whole task")
                    session = ""
                    continue
                text = task_plan.extract(task.agent, output)
                if not text:
                    if proc.returncode != 0:
                        self._raise_if_limit(task)
                        raise RuntimeError(f"The agent stopped with exit code {proc.returncode} while "
                                           "planning; see the log.")
                    raise RuntimeError("The agent ended its plan run without a plan; see the log.")
                session = task.agent_session if agent_session.valid(task.agent_session) else ""
                number = len(task_plan.rounds(task)) + 1
                now = time.time()
                task.plan = {**task.plan, "state": task_plan.WAITING, "deadline": now + self.plan_wait,
                             "rounds": [*task_plan.rounds(task), {"text": text, "at": now, "note": note}],
                             "via": "", "decided_at": None}
                self.plans.open(task.id, number, number < task_plan.MAX_ROUNDS)
                try:
                    step(f"Plan {number} ready: waiting for the owner's approval")
                    self._plan_event(task, "waiting")
                    action, note, via = self._wait_for_plan(task)
                finally:
                    self.plans.close(task.id)
                task.plan = {**task.plan, "decided_at": time.time(), "via": via}
                if action == task_plan.APPROVE:
                    task.plan["state"] = task_plan.APPROVED
                    self._plan_event(task, "settled", "approved")
                    break
                task.plan["state"] = task_plan.DRAFTING
                self._plan_event(task, "settled", "changed")
        except BaseException:
            if task.plan.get("state") in (task_plan.DRAFTING, task_plan.WAITING):
                was_waiting = task.plan["state"] == task_plan.WAITING
                task.plan = {**task.plan, "state": task_plan.CANCELLED, "decided_at": time.time(),
                             "via": task.plan.get("via") or ""}
                if was_waiting:
                    self._plan_event(task, "settled", "cancelled")
            raise
        label = AGENTS.get(task.agent, task.agent)
        step(f"{task_plan.APPROVED_STEP}: running {label} with the usual permissions (stage two)")
        self.store.save(task)
        if session:
            staged = (self._resume_cmd(task, wt, session), task_plan.approved_prompt(wt, SUMMARY_REQUEST))
            proc = self._launch_agent(task, wt, step, staged=staged)
            if proc.returncode == 0 or not agent_session.refused(task.agent, self._outputs.get(task.id, "")):
                return proc
            step("The plan's session could not be resumed; running the agent with the whole task and the plan")
            self._check_cancelled(task)
        staged = (self._agent_cmd(task, wt), task_plan.approved_cold_prompt(whole, task_plan.approved_text(task)))
        return self._launch_agent(task, wt, step, staged=staged)

    def _wait_for_plan(self, task: Task) -> tuple[str, str, str]:
        """AO-07: block this run until the owner decides; Cancel and the deadline end it."""
        deadline = float(task.plan.get("deadline") or 0)
        ev = self._cancel_events.get(task.id)
        while True:
            with self._lock:
                if task.id in self._cancelled:
                    via = self.plans.cancel_via(task.id)
                    if via:
                        task.plan = {**task.plan, "via": via}
                    raise Cancelled()
            decided = self.plans.take(task.id)
            if decided is not None:
                return decided
            left = deadline - time.time()
            if left <= 0:
                task.plan = {**task.plan, "state": task_plan.EXPIRED, "decided_at": time.time()}
                self._plan_event(task, "settled", "expired")
                hours = self.plan_wait / 3600
                raise PlanNotApproved(
                    f"The plan waited {hours:g} hours without an answer, so the task stopped; nothing was "
                    "changed. Start it again for a new plan.")
            if ev is not None:
                ev.wait(min(self.plan_poll, left))
            else:
                time.sleep(min(self.plan_poll, left))

    # --------------------------------------------------------- execution loop
    def _run_agent(self, task: Task, cwd: Path, step, prompt: str | None = None) -> subprocess.Popen:
        """`_run_agent_once`, and AO-14's stop when agent-guard keeps refusing the agent:
        the task waits for Continue (once per task: the agent goes on, told why) or Cancel."""
        try:
            return self._run_agent_once(task, cwd, step, prompt)
        except GuardStopped as exc:
            stop = exc.stop
        step(guard_stop.step_text(stop))
        # A plan-first task stopped before its plan was approved never goes on unapproved.
        in_stage_one = prompt is None and task_plan.applies(task) and task.plan.get("state") != task_plan.APPROVED
        if in_stage_one or task.id in self._guard_continued:
            self._guard_event(task, stop, can_continue=False)
            raise RuntimeError(self._guard_failure(stop))
        self._guard_continued.add(task.id)
        via = self._wait_for_guard(task, stop)
        step(guard_stop.CONTINUE_STEP + (" (Telegram)" if via == "telegram" else ""))
        task.message = ""
        note = guard_stop.continue_note(stop)
        try:
            session = task.agent_session if task.agent in agent_session.AGENTS else ""
            if session and agent_session.valid(session):
                staged = (self._resume_cmd(task, cwd, session), note + "\n\n" + SUMMARY_REQUEST)
                proc = self._launch_agent(task, cwd, step, staged=staged)
                if proc.returncode == 0 or not agent_session.refused(task.agent, self._outputs.get(task.id, "")):
                    return proc
                step("The session could not be resumed; running the agent with the whole task and the note")
                self._check_cancelled(task)
            whole = prompt if prompt is not None else self._prompt(task)
            return self._launch_agent(task, cwd, step, whole + "\n\n" + note)
        except GuardStopped as again:
            step(guard_stop.step_text(again.stop))
            self._guard_event(task, again.stop, can_continue=False)
            raise RuntimeError(self._guard_failure(again.stop, again=True)) from None

    @staticmethod
    def _guard_failure(stop: dict, again: bool = False) -> str:
        what = f" Last refused: {stop.get('what')}" if stop.get("what") else ""
        return (("After Continue, agent-guard " if again else "agent-guard ")
                + f"kept refusing the agent's calls ({guard_stop.why(stop)}), "
                + "so Baton stopped it. What it changed stays in the worktree." + what)[:500]

    def _guard_event(self, task: Task, stop: dict, *, can_continue: bool, deadline: float = 0.0) -> None:
        """AO-14: Huo's hook (Telegram) for a stop; a notice never stops the run."""
        if self.on_guard_stop is None:
            return
        try:
            self.on_guard_stop(task, {**stop, "can_continue": can_continue, "deadline": deadline})
        except Exception as exc:
            self._log(task, f"!! Could not send the agent-guard notice ({type(exc).__name__})")

    def _wait_for_guard(self, task: Task, stop: dict) -> str:
        """AO-14: the agent is stopped and the worktree untouched until the owner answers.
        Returns where Continue came from; Cancel raises Cancelled, no answer fails the task."""
        deadline = time.time() + self.guard_wait
        ev = self._cancel_events.get(task.id)
        task.message = "Stopped by agent-guard: waiting for Continue or Cancel."
        self.store.save(task)
        self.guard_desk.open(task.id)
        try:
            self._guard_event(task, stop, can_continue=True, deadline=deadline)
            while True:
                self._check_cancelled(task)
                via = self.guard_desk.take(task.id)
                if via:
                    return via
                left = deadline - time.time()
                if left <= 0:
                    hours = self.guard_wait / 3600
                    raise RuntimeError(self._guard_failure(stop)[:400]
                                       + f" No answer came in {hours:g} hours.")
                if ev is not None:
                    ev.wait(min(self.guard_poll, left))
                else:
                    time.sleep(min(self.guard_poll, left))
        finally:
            self.guard_desk.close(task.id)

    def guard_decide(self, task_id: str, action: str, *, via: str = "page", wait: float = 30) -> str:
        """AO-14: the owner's Continue or Cancel on a task agent-guard stopped."""
        if action not in guard_stop.ACTIONS:
            return guard_stop.INVALID
        if action == guard_stop.CANCEL:
            if not self.guard_desk.waiting(task_id):
                return guard_stop.GONE
            return guard_stop.OK if self.cancel(task_id, wait=wait) else guard_stop.GONE
        return self.guard_desk.decide(task_id, via)

    def _run_agent_once(self, task: Task, cwd: Path, step, prompt: str | None = None) -> subprocess.Popen:
        """Run the task's agent in `cwd` until it ends; its report goes to task.summary.

        `prompt` replaces the task's own prompt (a preflight fix round, GN-172).
        A Claude Code task from the GitHub task inbox runs in the Docker sandbox
        instead (GN-207), on a copy of `cwd` whose changes come back after a clean exit."""
        if not task.policy_key and inbox_sandbox.uses_sandbox(task):
            return self._run_in_inbox_sandbox(task, cwd, step, prompt)
        if prompt is None and task_plan.applies(task):
            return self._run_plan_first(task, cwd, step)
        resume = self._session_to_resume(task) if prompt is None else None
        if resume is not None:
            # AO-02: the same agent goes on in its own session with only the new instruction.
            parent, session_id = resume
            task.resumed_from, task.agent_session = parent.id, session_id
            step(f"Resuming {AGENTS.get(task.agent, task.agent)}'s session of task {parent.id}")
            proc = self._launch_agent(task, cwd, step, resume=session_id)
            if proc.returncode == 0 or not agent_session.refused(task.agent, self._outputs.get(task.id, "")):
                return proc
            task.resumed_from = task.agent_session = ""
            step("The earlier session could not be resumed; running the agent with the whole task")
            self._check_cancelled(task)
        return self._launch_agent(task, cwd, step, prompt)

    def _run_in_inbox_sandbox(self, task: Task, wt: Path, step, prompt: str | None) -> subprocess.Popen:
        """GN-207: the inbox task's agent in its container, never on this computer.
        Docker not ready, the copy or the egress route failing: the task fails."""
        if prompt is not None:
            self._prompt_overrides[task.id] = prompt
        try:
            stdin_text = self._prompt(task) + inbox_sandbox.SANDBOX_NOTE
        finally:
            self._prompt_overrides.pop(task.id, None)
        # `untrusted` makes build_agent_cmd give Claude Code its restricted `auto` mode.
        inner = build_agent_cmd(task, Path(CONTAINER_WORKSPACE), prompt_fn=lambda _t: stdin_text,
                                local_provider=self.local_provider, claude_bin=lambda: "claude")
        if task.agent == "claude-code":
            inner = subagents.claude_stream_cmd(inner)      # GN-228: its subagents show in the stream
        if "--dangerously-skip-permissions" in inner:
            raise RuntimeError("An inbox task never runs with full permissions.")
        self._check_cancelled(task)
        step("Docker sandbox: copying the worktree and opening the egress route")
        run = self.inbox_sandbox.prepare(task, wt, inner)
        try:
            hosts = ", ".join(run.route.hosts) if run.route is not None else "none"
            step(f"Docker sandbox ready: container {run.container_name}, network limited to {hosts}")
            proc = self._launch_agent(task, run.staged.root, step, sandbox=(run, stdin_text))
            with self._lock:
                cancelled = task.id in self._cancelled
            if proc.returncode == 0 and not cancelled:
                changed = self.inbox_sandbox.publish(run, wt)
                step(f"Docker sandbox: {len(changed)} changed file(s) copied back to the worktree")
            return proc
        finally:
            try:
                self.inbox_sandbox.discard(run)
            except (OSError, attempt_workspace.StagingError) as exc:
                self._log(task, f"!! The sandbox copy was not removed ({type(exc).__name__})")

    def _launch_agent(self, task: Task, cwd: Path, step, prompt: str | None = None, *,
                      sandbox: tuple[inbox_sandbox.SandboxRun, str] | None = None,
                      resume: str = "", staged: tuple[list[str], str] | None = None) -> subprocess.Popen:
        """Start the agent's process (or container) in `cwd` and wait for it to end.
        `resume` (AO-02): the session id it goes on with, given only the new instruction.
        `staged` (AO-07): the command and stdin of one plan-first stage, built by the caller."""
        folder = is_folder_task(task)
        managed = bool(task.policy_key)
        if task.agent == "local" and not task.model and self.local_model:
            task.model = self.local_model
        label = AGENTS.get(task.agent, task.agent) + (f" ({task.model})" if task.model else "")
        step(f"Running {label}…")
        container_name = ""
        run_timeout = self.timeout
        turn_counter = None
        journal = run_trail.journal_path(self.store.dir, task.id)
        network: list[str] | None = None        # AO-10: None = this computer's network, not limited
        if managed:
            if self.policy_bridge is None:
                raise RuntimeError("Managed policy task cannot run without a policy bridge.")
            spec = self.policy_bridge.build_sandbox_run(task, cwd)
            cmd = spec.cmd
            stdin_text = spec.stdin_text
            env = spec.env
            run_timeout = spec.timeout
            container_name = spec.container_name
            turn_counter = spec.turn_counter
            # The provider's own API hosts; a mandate's extra hosts are not listed.
            network = list(provider_hosts(task.agent)) if spec.egress_mode == "provider" else []
            # Closes the attempt's egress route (HU-10) when the run ends.
            delegations = self.policy_bridge.sandbox_session(spec)
        elif sandbox is not None:
            run, stdin_text = sandbox
            cmd = run.cmd
            container_name = run.container_name
            network = list(run.route.hosts) if run.route is not None else []
            # Closes the inbox task's egress route (GN-207) when the run ends.
            delegations = self.inbox_sandbox.session(run)
        else:
            env = {**agent_env(), **self._keys(task).env()}
            # AO-10: agent-guard's hook journals each allowed call to the data folder.
            env.update(run_trail.hook_env(journal, cwd))
            if task.agent == "opencode":
                env |= {"OPENCODE_CONFIG_CONTENT": json.dumps(OPENCODE_CONFIG), **OPENCODE_ENV}
            if prompt is not None:
                self._prompt_overrides[task.id] = prompt
            try:
                if staged is not None:
                    cmd, stdin_text = list(staged[0]), staged[1]
                elif resume:
                    # AO-02: Claude and Codex only; the short prompt goes on stdin.
                    stdin_text = self._resume_prompt(task, cwd)
                    cmd = self._resume_cmd(task, cwd, resume)
                else:
                    # Claude and Codex read the prompt from stdin; OpenCode and Gemini get
                    # it as an argument, and their stdin is closed so they never wait.
                    stdin_text = ("" if task.agent in ("opencode", "gemini")
                                  else self._folder_prompt(task) if folder else self._prompt(task))
                    # Built before taking the lock: the prompt lists the models, which may
                    # run `opencode models` / `agy models` when their cache has expired.
                    cmd = self._agent_cmd(task, cwd)
                if task.agent == "claude-code":
                    cmd = subagents.claude_stream_cmd(cmd)   # GN-228: its subagents show in the stream
            finally:
                self._prompt_overrides.pop(task.id, None)
            # A work folder is the owner's own: nothing of Baton's is created in it.
            delegations = nullcontext(env) if folder else Ranking(self.store.dir).worktree_env(env, cwd, task.agent)
            if outbox.allowed(task):
                delegations = self._with_outbox(delegations, task, cwd)
            servers = self._task_servers(task, cmd)
            if servers is not None:
                cmd, delegations = servers.command(cmd), servers.during(delegations)
        in_container = managed or sandbox is not None
        journaled = self._note_allowed(task, cmd, folder=folder, in_container=in_container, network=network,
                                       journal=journal)
        # Popen (not run) so that cancel() can reach the process while it works.
        group = {} if os.name == "nt" else {"start_new_session": True}
        log_path = self.store.log_path(task.id)
        start = log_path.stat().st_size if log_path.exists() else 0
        hider = self._keys(task).hider if self._keys(task).values else None
        with (open(log_path, "a", encoding="utf-8") as log, delegations as env,
              hider.through(log_path) if hider is not None else nullcontext(log) as out):
            with self._lock:
                if task.id in self._cancelled:
                    raise Cancelled()
                fence = self.policy_bridge.launch_fence(task) if managed else nullcontext()
                with fence:
                    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                            stdout=out, stderr=subprocess.STDOUT, text=True,
                                            encoding="utf-8", errors="replace", cwd=str(cwd),
                                            env=env, **group, **_NO_WINDOW)
                if not folder:
                    # The job closes every leftover process when the agent ends. A
                    # folder task may be asked to leave a program open, so it gets
                    # none; cancelling still stops the whole process tree.
                    attach_job(proc)
                self._procs[task.id] = proc
                if container_name:
                    self._containers[task.id] = container_name
            follower = None
            if turn_counter is not None:
                # GN-101: the CLI cannot stop itself at the cap; Baton counts its
                # turns in the log as they arrive and stops the container.
                def at_cap(proc=proc, name=container_name):
                    if self.policy_bridge is not None:
                        self.policy_bridge.stop_container_fn(name)
                    kill_tree(proc)
                follower = LogFollower(log_path, start, turn_counter, at_cap).start()
            guard_follower = None
            if not in_container and (self.guard_in_a_row or self.guard_in_all):
                # AO-14: the refusals agent-guard logs for this folder while the agent runs.
                def guard_stopped(stop: dict, proc=proc) -> None:
                    with self._lock:
                        if task.id in self._cancelled or task.id in self._guard_stops:
                            return
                        self._guard_stops[task.id] = stop
                    kill_tree(proc)
                count = guard_stop.Count(str(cwd), self.guard_in_a_row, self.guard_in_all)
                guard_follower = guard_stop.Follower(agent_guard.guard_home() / agent_guard.EVENTS_FILE, count,
                                                     guard_stopped, interval=self.guard_poll).start()
            watch = sub_follower = None
            if not managed and subagents.detects(task.agent):
                # GN-228: a notice only; it never stops or changes the run.
                watch = subagents.Watch(task, save=self.store.save, notify=self._subagent_notice,
                                        threshold=self.subagent_threshold)
                sub_follower = LogFollower(log_path, start, watch, lambda: None, interval=self.subagent_poll,
                                           on_read=watch.update, name="subagents").start()
            ran_from = time.monotonic()
            try:
                proc.communicate(input=stdin_text, timeout=run_timeout)
            except subprocess.TimeoutExpired:
                self._stop_container(task, container_name)
                kill_tree(proc)
                raise
            except OSError:
                # The pipe broke: the agent was killed while reading its prompt.
                proc.wait()
            finally:
                tally = self._tallies.get(task.id)
                if tally is not None:
                    tally.ran(time.monotonic() - ran_from)
                if hider is not None:
                    out.end(2)          # the last it said is in the log before the followers read it
                if follower is not None:
                    follower.finish()
                if guard_follower is not None:
                    guard_follower.finish()
                if sub_follower is not None:
                    try:
                        sub_follower.finish()
                        watch.finish()
                    except Exception as exc:
                        _logger.warning("Could not finish the subagent count (%s)", type(exc).__name__)
                with self._lock:
                    self._procs.pop(task.id, None)
                    self._containers.pop(task.id, None)
                    cancelled = task.id in self._cancelled
                if cancelled:
                    self._stop_container(task, container_name)
                    # Serialized with cancel(): guarantees full process-tree
                    # teardown finishes before _discard() removes the worktree.
                    kill_tree(proc)
                else:
                    close_job(proc)
        # Only the end of this agent run can contain its final report.
        # agy's JSON lines: the whole run, so the first (`init`) and the
        # last (`result`, with the full answer) lines are both complete.
        output = self._read_output(log_path, start,
                                   16 * 2**20 if task.agent in ("gemini", "claude-code") else 65536)
        self._outputs[task.id] = output[-65536:]       # GN-226: read if the run ends on an error
        self._journal_from_stream(task, journal, journaled, output,
                                  str(CONTAINER_WORKSPACE) if in_container else str(cwd))
        if not managed and sandbox is None and not folder and task.agent in agent_session.AGENTS:
            # AO-02: the id the CLI printed, for a follow-up that resumes this session. Its
            # header (Codex) is at the start of the run, past the tail read above.
            found = agent_session.find(task.agent, agent_session.read_ends(log_path, start) + "\n" + output)
            if found and (prompt is None or resume or staged is not None):
                task.agent_session = found
        self._tally_output(task, output)
        if task.agent == "gemini":
            model, result = agy_events(output)
            if model and not task.model:
                task.model = model
            task.summary = extract_summary(str(result.get("response") or "")) or extract_summary(output)
            self._note_shift_left(task, str(result.get("response") or "") or output)
            if record_gemini(self.store.dir, task.model or model, result.get("usage") or {}, "task"):
                self._log(task, "== Gemini tokens recorded for the Quotas page")
        elif turn_counter is not None:
            # JSON mode escapes the answer's line breaks: the report is read from
            # the decoded text of the last agent message (GN-101).
            task.summary = extract_summary(turn_counter.last_message)
            self._note_shift_left(task, turn_counter.last_message)
            self._log(task, f"== Turns counted by Baton: {turn_counter.turns} of {turn_counter.cap}")
            if turn_counter.over_cap:
                raise RuntimeError(turn_counter.cap_message())
        else:
            # Claude Code's stream-json (GN-228) is read as text; other agents' output is text.
            report_text = format_task_log(task.agent, output)
            task.summary = extract_summary(report_text)
            self._note_shift_left(task, report_text)
        with self._lock:
            stopped = self._guard_stops.pop(task.id, None)
        if stopped is not None:
            raise GuardStopped(stopped)
        return proc

    def _note_shift_left(self, task: Task, output: str) -> None:
        """SL: keep the SHIFT-LEFT lines of the task's final report (`shift_left.py`). Only
        the report counts (from its last BATON_SUMMARY_BEGIN on), never an echoed prompt.
        Nothing is written to any instruction file: a global rule waits for the owner."""
        try:
            found = shift_left.parse(shift_left.report_part(output))
            if not found:
                return
            rows = shift_left.ShiftLeftLog(self.store.dir).record(
                found, source="task", ref=task.id, agent=task.agent, title=task.title, folder=task.repo)
            if rows:
                self._log(task, f"== Shift left: {len(rows)} line(s) kept for the owner")
        except Exception as exc:
            _logger.warning("Could not keep the shift-left lines of task %s (%s)", task.id, type(exc).__name__)

    # ------------------------------------------------------- allowed and did (AO-10)
    def _note_allowed(self, task: Task, cmd: list[str], *, folder: bool, in_container: bool,
                      network: list[str] | None, journal: Path) -> int:
        """Store what this run is allowed; returns the journal's lines before it starts."""
        try:
            where = "sandbox" if in_container else "folder" if folder else "host"
            # The sandbox images bake the hook in for Claude Code and Codex (GN-193).
            guard = (task.agent in ("claude-code", "codex") if in_container
                     else run_trail.guard_installed(task.agent))
            task.allowed = run_trail.allowed(task.agent, cmd, where=where, guard=guard, network=network)
            self.store.save(task)
            return run_trail.count(journal)
        except Exception as exc:  # a record only: the run goes ahead without it
            _logger.warning("Could not store what task %s was allowed (%s)", task.id, type(exc).__name__)
            return 0

    def _journal_from_stream(self, task: Task, journal: Path, before: int, output: str, root: str) -> None:
        """No hook line during this run (sandbox, Gemini, no hook): read the calls from its stream."""
        if task.agent not in run_trail.STREAM_AGENTS:
            return
        try:
            if run_trail.count(journal) == before:
                run_trail.from_stream(journal, task.agent, output, root)
        except Exception as exc:  # a record only: never changes how the run ended
            _logger.warning("Could not journal task %s from its stream (%s)", task.id, type(exc).__name__)

    # ------------------------------------------------------------- run record (AO-05)
    def _tally_start(self, task: Task) -> None:
        """AO-05: the quota readings when the task starts; its agent runs add to the tally."""
        tally = run_record.Tally(started=task.started_at or time.time())
        try:
            provider = run_record.quota_provider(task.agent, task.model)
            if provider:
                tally.quota_start = run_record.quota_snapshot(self._windows(), provider)
        except Exception as exc:  # the quota share is then unknown; the task runs as before
            _logger.warning("Could not read the quota when a task started (%s)", type(exc).__name__)
        self._tallies[task.id] = tally

    def _tally_output(self, task: Task, output: str) -> None:
        tally = self._tallies.get(task.id)
        if tally is None:
            return
        try:
            tally.read(task.agent, output)
        except Exception as exc:  # a cost reading must never change the run
            _logger.warning("Could not read the cost of a task run (%s)", type(exc).__name__)

    def _write_run_record(self, task: Task) -> None:
        """AO-05: one `task_runs` row once the task has ended (never stops the run's end)."""
        tally = self._tallies.pop(task.id, None)
        if tally is None or not task.finished:
            return                      # e.g. a managed task sent back to the queue: not ended
        try:
            provider = run_record.quota_provider(task.agent, task.model)
            end = run_record.quota_snapshot(self._windows(), provider) if provider else {}
            row = run_record.build(task, tally, end)
            with self._lock:
                others = [t for tid, t in self._active.items() if tid != task.id]
            overlapping = bool(provider) and any(
                run_record.quota_provider(t.agent, t.model) == provider for t in others)
            run_record.write(self.store.dir, row, overlapping_now=overlapping)
        except Exception as exc:
            _logger.warning("Could not store what task %s cost (%s)", task.id, type(exc).__name__)

    @contextmanager
    def _with_outbox(self, inner, task: Task, cwd: Path):
        """AO-03: the agent's `baton say` folder in its worktree, read while it runs.
        AO-04: its `baton ask` questions are answerable from the page and Telegram meanwhile."""
        with inner as env, outbox.session(env, cwd, task, self.store.save, lambda text: self._log(task, text),
                                          interval=self.outbox_poll, on_question=self._question_event) as env:
            yield env

    def _question_event(self, task: Task, question: dict, event: str) -> None:
        """AO-04: Huo's hook (Telegram). Nothing goes to the log while the agent writes to it."""
        if self.on_question is not None:
            self.on_question(task, question, event)

    def _subagent_notice(self, task: Task, kind: str, record: dict) -> None:
        """GN-228: hand a subagent notice to notify.py, with the agent's quota readings."""
        if self.on_subagents is None:
            return
        info = {**record, "kind": kind, "quota": subagents.quota_reading(task.agent, self._windows())}
        self.on_subagents(task, info)

    # ------------------------------------------------------------- preflight
    def _preflight(self, task: Task, repo_dir: Path, wt: Path, step) -> None:
        """GN-172: run the repository's quick checks in the worktree before the
        commit; on failure the same agent fixes them, up to two rounds. Then the
        work is committed and pushed whatever the result: CI still decides."""
        base = f"origin/{task.base}"
        # From the base, never the worktree: the agent must not choose what runs here.
        blob = self._git_blob(repo_dir, base, preflight.PREFLIGHT_FILE)
        if blob is None:
            return
        try:
            checks = preflight.parse_config(blob.decode("utf-8"))
        except (UnicodeDecodeError, preflight.PreflightConfigError) as exc:
            step(f"Preflight skipped: {preflight.PREFLIGHT_FILE} on {base} is not valid ({exc})")
            return
        if not checks:
            return
        values = {"python": sys.executable, "base": base, "owner_tag": self.owner_tag}
        report = task.summary
        try:
            for round_no in range(preflight.MAX_ROUNDS + 1):
                self._check_cancelled(task)
                step("Preflight: running the repository's quick checks" if not round_no
                     else f"Preflight: checking again after fix round {round_no}")
                outcome = preflight.run_checks(checks, wt, values, lambda argv, t: self._check_cmd(task, wt, argv, t))
                for note in outcome.notes:
                    self._log(task, f"== Preflight: {note}")
                self._check_cancelled(task)
                if not outcome.failures:
                    step("Preflight passed" + (f" after {round_no} fix round(s)" if round_no else ""))
                    if round_no:
                        report = (report + "\n\n" if report else "") + (
                            f"Preflight: Baton's quick checks failed and {AGENTS.get(task.agent, task.agent)} "
                            f"fixed them in {round_no} round(s).")
                    return
                names = ", ".join(f.name for f in outcome.failures)
                for f in outcome.failures:
                    self._log(task, f"-- Preflight {f.name} failed:\n{f.output}")
                if round_no == preflight.MAX_ROUNDS:
                    step(f"Preflight still fails after {round_no} fix rounds ({names}); "
                         "pushing anyway, the repository's CI decides")
                    report = (report + "\n\n" if report else "") + (
                        f"Preflight: Baton's quick checks still fail ({names}) after {round_no} fix rounds.")
                    return
                step(f"Preflight failed ({names}): fix round {round_no + 1} of {preflight.MAX_ROUNDS} "
                     f"by the same agent")
                prompt = preflight.fix_prompt(
                    repo=task.repo, branch=task.branch, base=base, title=task.title, details=task.details,
                    failures=outcome.failures, round_no=round_no + 1)
                try:
                    proc = self._run_agent(task, wt, step, prompt=prompt)
                except subprocess.TimeoutExpired:
                    step("The fix round took too long and was stopped; pushing what is there")
                    return
                self._check_cancelled(task)
                if proc.returncode != 0:
                    step(f"The fix round stopped with exit code {proc.returncode}; pushing what is there")
                    return
        finally:
            # The task's report stays the agent's first one; a fix round only adds a line.
            task.summary = report

    def _fit_maps(self, task: Task, wt: Path, step) -> None:
        """AO-26: compact a map the task left over the limits, so it goes in the task's commit.

        Never stops the task: a map that cannot be made to fit gets one line on the page,
        and a failure to compact is logged and the work is pushed as the agent left it."""
        from .workflow_bridge import parse_git_porcelain_z
        try:
            changed, _ = parse_git_porcelain_z(self._git_status_z(wt))
            for fitted in map_fit.fit_all(wt, changed):
                for line in fitted.lines():
                    step(line)
        except Exception as exc:  # the PR still opens; CI decides
            self._log(task, f"!! Could not check the size of STATUS.md ({type(exc).__name__}): {str(exc)[:200]}")

    def _prepare_worktree(self, task: Task, wt: Path, start: str, step) -> None:
        """HX-90: his commands marked for it (`npm install`) in the task's new worktree, before its agent starts.

        They are lines he saved for this repository, never one that the folder brings. They would still run what the
        folder has (its install scripts), so only for a task that starts from the base he merged: not one from the
        inbox, nor one that goes on from another branch. A failure is written in the log and the agent starts."""
        if self.worktree_commands is None or task.policy_key or task.untrusted or start != f"origin/{task.base}":
            return
        for one in self.worktree_commands(task.repo):
            self._check_cancelled(task)
            step(f"Preparing the worktree: {one['name']}")
            try:
                code, said = self._check_cmd(task, wt, shell_line(one["command"]), PREPARE_SECONDS)
            except preflight.CheckSkipped as exc:
                code, said = -1, str(exc)
            self._check_cancelled(task)
            if code:
                self._log(task, f"!! {one['name']} did not end well (exit code {code}); the agent starts all the same:\n{scrub(said)}")
        changed = [line for line in self._git(wt, "status", "--porcelain").splitlines() if line]
        if changed:
            self._log(task, f"!! The preparation changed files that Git follows ({len(changed)}): they go with the task's work")

    def _check_cmd(self, task: Task, wt: Path, argv: list[str], timeout: int) -> tuple[int, str]:
        """One preflight command, registered like the agent so a cancel stops it."""
        def started(proc: subprocess.Popen) -> None:
            attach_job(proc)
            with self._lock:
                self._procs[task.id] = proc
                cancelled = task.id in self._cancelled
            if cancelled:
                kill_tree(proc)

        def ended(proc: subprocess.Popen) -> None:
            with self._lock:
                if self._procs.get(task.id) is proc:
                    self._procs.pop(task.id, None)
            close_job(proc)

        group = {} if os.name == "nt" else {"start_new_session": True}
        given = self._keys(task)
        code, said = preflight.run_command(argv, wt, timeout, {**agent_env(), **given.env()}, started, ended, kill_tree,
                                           extra={**group, **_NO_WINDOW})
        return code, given.hider.text(said)

    def _run_in_folder(self, task: Task, step) -> None:
        """A task in a work folder: the agent works in the folder itself.

        There is no branch, commit or pull request, and nothing to undo with.
        What Baton adds is a record: it lists the folder before and after, and
        writes down which files were created, changed or deleted.
        """
        if task.policy_key:
            if self.policy_bridge is None:
                raise RuntimeError("Managed policy task cannot run without a policy bridge.")
            allowed, q_status, reason = self.policy_bridge.before_start(task)
            if not allowed:
                task.status = q_status
                task.message = reason
                self._log(task, f"!! {reason}")
                return
        folder = self.folders().get(task.repo)
        if not folder or not Path(folder).is_dir():
            raise RuntimeError("This work folder is not available (check BATON_WORK_FOLDERS).")
        if task.policy_key:
            self._run_managed_in_folder(task, Path(folder), step)
            return
        if task.agent not in FOLDER_AGENTS:
            raise RuntimeError("Only Claude Code, Codex and Gemini can work in a folder without a repository.")
        folder = Path(folder)
        step(f"Work folder: {folder} (no repository: changes cannot be undone)")
        before = folder_changes.snapshot(folder)
        self._log(task, f"== Listed {before.files} files before starting" if before.complete
                  else "== The folder is too large to list: file changes will not be recorded")
        self._check_cancelled(task)

        def record() -> tuple[str, bool, folder_changes.Changes]:
            """Log what changed. The flag is False only when it is certain nothing did."""
            changes = folder_changes.changes_since(before, folder)
            headline, lines = folder_changes.describe(changes)
            for line in lines:
                self._log(task, line)
            return f"Files changed: {headline}.", not changes.complete or changes.any, changes

        try:
            proc = self._run_agent(task, folder, step)
            self._check_cancelled(task)
        except (Cancelled, subprocess.TimeoutExpired) as exc:
            cancelled = isinstance(exc, Cancelled)
            stopped = "Cancelled" if cancelled else f"Stopped after {self.timeout // 60} minutes"
            step(f"{stopped}: the agent and its subprocesses were stopped")
            task.status = "cancelled" if cancelled else "failed"
            task.message = f"{stopped}. What the agent had already done stays in the folder. {record()[0]}"
            self._log(task, f"!! {task.message}")
            return
        step(f"Agent finished (exit code {proc.returncode})")
        files, changed, changes = record()
        if proc.returncode != 0:
            try:
                self._raise_if_limit(task)
            except LimitStopped as exc:
                raise LimitStopped(f"{exc} {files}") from None
            raise RuntimeError(f"The agent stopped with exit code {proc.returncode}; see the log. {files}")
        task.status = "done" if changed else "no-changes"
        task.message = f"Done in the folder itself: no branch or pull request. {files}"

    def _stage_attempt(self, task: Task, source: Path, step) -> attempt_workspace.StagedAttempt:
        """HU-08: copy only the granted files into a fresh folder for this attempt."""
        assert self.policy_bridge is not None
        staged = attempt_workspace.stage(source, self.policy_bridge.staging_dir(),
                                         self.policy_bridge.granted_input(task))
        step(f"Attempt workspace: {len(staged.baseline)} granted file(s) copied; "
             f"{staged.not_granted} not granted and {len(staged.skipped_links)} link(s) left out")
        return staged

    def _check_staged(self, task: Task, staged: attempt_workspace.StagedAttempt
                      ) -> tuple[bool, str, attempt_workspace.StagedChanges]:
        """DS-03 Check 6 on the staging folder, before anything is published."""
        assert self.policy_bridge is not None
        cached = attempt_workspace.discard_python_caches(staged)
        if cached:
            self._log(task, f"== Discarded {cached} Python cache file(s) the run created "
                            "(__pycache__, .pytest_cache); they are never published")
        change = attempt_workspace.changes(staged)
        ok, reason = self.policy_bridge.verify_completion(
            task, changed_paths=change.changed, deleted_paths=change.deleted, complete=True,
            root=staged.root, refused=change.refused, report=task.summary,
        )
        if ok:
            self._run_named_checks(task, staged)
        return ok, reason, change

    def _run_named_checks(self, task: Task, staged: attempt_workspace.StagedAttempt) -> None:
        """GN-129: the host runs the task's named checks on the checked staging copy,
        before publication; their results become evidence for the reviewer. Each
        check's container is the task's current one, so Cancel stops it. A failing
        check fails nothing here: the reviewer rejects a result whose check failed."""
        assert self.policy_bridge is not None

        def started(container: str, proc: subprocess.Popen) -> None:
            with self._lock:
                self._procs[task.id] = proc
                self._containers[task.id] = container

        try:
            entries = self.policy_bridge.run_named_checks(task, staged.root, on_start=started)
        finally:
            with self._lock:
                self._procs.pop(task.id, None)
                self._containers.pop(task.id, None)
        for entry in entries:
            code = entry.get("exit_code")
            self._log(task, f"== Named check {entry['check_name']}: {entry['observed_outcome']}"
                            + (f" (exit code {code})" if code is not None else ""))

    def _publish_staged(self, task: Task, staged: attempt_workspace.StagedAttempt,
                        change: attempt_workspace.StagedChanges, target: Path) -> str:
        """Copy checked changes to `target` under the host's authority fence, so a
        Stop, a revocation or an expired approval during the run publishes nothing.
        Returns why nothing was published, or "". A publication that stopped
        part-way and could not be undone raises `PublicationUnresolved` (HU-09)."""
        assert self.policy_bridge is not None
        try:
            with self.policy_bridge.publication_fence(task):
                attempt_workspace.publish(staged, change, target=target,
                                          journal_dir=self.policy_bridge.publication_dir(),
                                          label=task.policy_key)
        except attempt_workspace.PublicationUnresolved:
            raise
        except (attempt_workspace.StagingError, RuntimeError) as exc:
            # StagingError: the target changed meanwhile; RuntimeError: PolicyViolationError.
            return str(exc)
        return ""

    def _run_managed_in_folder(self, task: Task, folder: Path, step) -> None:
        """A policy-governed folder task (HU-08). The worker runs in a staging copy;
        the folder only receives changes that passed Check 6, so a refused,
        failed or cancelled attempt leaves it exactly as it was."""
        untouched = "Nothing was copied to the work folder."
        staged = None
        try:
            staged = self._stage_attempt(task, folder, step)
            self._check_cancelled(task)
            try:
                proc = self._run_agent(task, staged.root, step)
                self._check_cancelled(task)
            except (Cancelled, subprocess.TimeoutExpired) as exc:
                cancelled = isinstance(exc, Cancelled)
                stopped = "Cancelled" if cancelled else f"Stopped after {self.timeout // 60} minutes"
                step(f"{stopped}: the agent and its subprocesses were stopped")
                task.status = "cancelled" if cancelled else "failed"
                task.message = f"{stopped}. {untouched}"
                self._log(task, f"!! {task.message}")
                return
            step(f"Agent finished (exit code {proc.returncode})")
            if proc.returncode != 0:
                raise RuntimeError(f"The agent stopped with exit code {proc.returncode}; see the log. {untouched}")
            ok, reason, change = self._check_staged(task, staged)
            if not ok:
                task.status = "failed"
                task.message = f"{reason} {untouched}"
                self._log(task, f"!! {task.message}")
                return
            with self._lock:
                if task.id in self._cancelled:
                    task.status = "cancelled"
                    task.message = f"Cancelled. {untouched}"
                    self._log(task, f"!! {task.message}")
                    return
                self._committing.add(task.id)   # publication is short and not interrupted
            try:
                refused = self._publish_staged(task, staged, change, folder)
            except attempt_workspace.PublicationUnresolved as exc:
                # Some files may hold the attempt's version: the attempt is neither
                # failed (a retry could repeat it) nor done. Restart retries the undo.
                task.status = "failed"
                task.message = str(exc)[:500]
                self._log(task, f"!! {task.message}")
                self.policy_bridge.mark_unresolved(task, str(exc))
                return
            finally:
                with self._lock:
                    self._committing.discard(task.id)
            if refused:
                task.status = "failed"
                task.message = f"{refused[:400]} {untouched}"
                self._log(task, f"!! {task.message}")
                return
            for rel in change.changed:
                self._log(task, f"   written: {rel}")
            for rel in change.deleted:
                self._log(task, f"   deleted: {rel}")
            task.status = "done" if change.any else "no-changes"
            task.message = (f"Checked, then copied to the work folder: {len(change.changed)} written, "
                            f"{len(change.deleted)} deleted.")
        except attempt_workspace.StagingError as exc:
            task.status = "failed"
            task.message = f"{str(exc)[:400]} {untouched}"
            self._log(task, f"!! {task.message}")
        finally:
            try:
                attempt_workspace.discard(staged)
            except (OSError, attempt_workspace.StagingError) as exc:
                self._log(task, f"!! The attempt workspace was not removed ({type(exc).__name__})")

    def _prerequisite_ref(self, task: Task, repo_dir: Path) -> str:
        """A managed task that follows other tasks starts from their commits (HU-05
        pilot): the one that contains all the others. Commits that went separate
        ways cannot be combined here, so the attempt fails instead of silently
        dropping one task's work."""
        shas = task.start_from[len(PREREQUISITE_PREFIX):].split(",")
        if not shas or any(not _COMMIT_SHA.fullmatch(sha) for sha in shas):
            raise RuntimeError("The prerequisite commits recorded for this task are not valid.")
        for sha in shas:
            try:
                self._git(repo_dir, "rev-parse", "--verify", f"{sha}^{{commit}}")
            except RuntimeError as exc:
                raise RuntimeError(f"A prerequisite commit ({sha[:12]}) is no longer in the clone.") from exc
        for tip in shas:
            if all(other == tip or self._git(repo_dir, "merge-base", other, tip, check=False) == other
                   for other in shas):
                self._log(task, f"== Starting from the prerequisite commit {tip[:12]}")
                return tip
        raise RuntimeError("The prerequisite tasks changed the repository on separate lines of work; "
                           "Baton cannot combine them for this task yet.")

    def _start_ref(self, task: Task, repo_dir: Path) -> str:
        """Where the task's worktree starts: `origin/<base>`, or for a follow-up of a
        task whose PR was open when it was created, that PR's branch (GN-86), or the
        head branch of an open PR the owner chose to work on (GN-162).

        The PR may have been merged or closed while the follow-up waited in the
        queue. A deleted branch, or one already contained in the base (Baton merges
        with merge commits), falls back to the base and clears `start_from`, so the
        prompt and the review describe what the worktree really holds."""
        base_ref = f"origin/{task.base}"
        pr_branch = task.start_from
        if not pr_branch:
            return base_ref
        if task.policy_key and pr_branch.startswith(PREREQUISITE_PREFIX):
            return self._prerequisite_ref(task, repo_dir)
        if not is_pr_branch(pr_branch) or task.policy_key:
            task.start_from = ""
            self._log(task, f"!! Not a branch a task may start from, starting from {base_ref}")
            return base_ref
        pr_ref = f"origin/{pr_branch}"
        try:
            # An explicit refspec updates refs/remotes/origin/<branch> even in clones
            # whose fetch configuration would not, and fails if the branch is gone.
            self._write_git(task, repo_dir, "fetch", "origin",
                            f"+refs/heads/{pr_branch}:refs/remotes/{pr_ref}")
        except (GitLockError, GitLockTimeout):
            raise  # the clone is busy: not a reason to drop the PR's work
        except RuntimeError as exc:
            task.start_from = ""
            self._log(task, f"!! The open PR's branch {pr_branch} could not be fetched "
                            f"({str(exc)[:200]}); starting from {base_ref}")
            return base_ref
        if self._git(repo_dir, "rev-list", "--count", f"{base_ref}..{pr_ref}", check=False) == "0":
            task.start_from = ""
            self._log(task, f"== {pr_branch} is already in {base_ref} (merged); starting from it")
            return base_ref
        return pr_ref

    def _plan_fix_round(self, task: Task, failure: ChecksFailed, step) -> Task | None:
        """GN-176: the one automatic fix round for a PR whose checks failed on GitHub.

        Returns the follow-up to queue once this task is saved as finished (a map
        item cannot be queued while its own run still counts as running), or None,
        with the reason added to the task's message. Never a second round: a fix
        round's own failure only says so (``fix_round.FIX_FAILED``)."""
        read_logs = getattr(self.github, "failed_logs", None)
        if not callable(read_logs):
            return None
        try:
            already = any(t.fix_of == task.id for t in self.store.all())
            available = self.agents_available() if not task.fix_of else {}
            left = self.quota_left(task.agent) if self.quota_left and not task.fix_of else None
        except Exception as exc:  # no round; the PR is left open as before
            self._log(task, f"!! Could not check for an automatic fix round ({type(exc).__name__})")
            return None
        why = fix_round.skip_reason(task, available=available, quota_left=left, already=already)
        if why:
            task.message += f"; {why}."
            step(why[:1].upper() + why[1:])
            return None
        try:
            logs = read_logs(task.repo, failure.sha)
        except Exception as exc:  # the round still runs; the agent reproduces the failure
            self._log(task, f"!! Could not read the failing jobs' logs ({type(exc).__name__}): "
                            f"{str(exc)[:200]}")
            logs = []
        fix = fix_round.fix_task(task, failure.names, logs)
        task.message += f" Baton queued one automatic fix round: task {fix.id}."
        step(f"Queued one automatic fix round from {task.branch}: {fix.id}")
        return fix

    def _queue_fix_round(self, task: Task, fix: Task) -> None:
        """Queue the round _plan_fix_round planned. If the queue refuses it (an update
        under way, the map item queued meanwhile), the finished task says so."""
        try:
            self.submit(fix)
        except Exception as exc:  # the PR stays open for the owner, as before GN-176
            why = str(exc)[:200] or type(exc).__name__
            self._log(task, f"!! Could not queue the automatic fix round ({type(exc).__name__}): {why}")
            task.message = task.message.replace(
                f" Baton queued one automatic fix round: task {fix.id}.",
                f" The automatic fix round could not be queued: {why}")
            self.store.save(task)

    def _interrupted_start(self, task: Task, repo_dir: Path) -> tuple[str, str]:
        """GN-153: "Continue from the branch" of a task a restart interrupted.

        Returns (start ref, tree): the interrupted task's head commit, and a Git tree
        of its worktree's files as the run left them (uncommitted: Baton commits
        only when an agent finishes). The tree is made in that dead worktree's own
        index (`git add -A`, which skips ignored files such as `.env`, then
        `git write-tree`), so no commit, branch or stash is touched. Anything
        missing (worktree cleaned up, branch changed) falls back to the base."""
        base_ref = f"origin/{task.base}"

        def fallback(why: str) -> tuple[str, str]:
            task.start_from = ""
            self._log(task, f"!! {why}; starting from {base_ref}")
            return base_ref, ""

        original = self.store.get(task.start_from[len(INTERRUPTED_PREFIX):])
        if (not original or original.repo.casefold() != task.repo.casefold()
                or not is_task_branch(original.branch)):
            return fallback("The interrupted task is not recorded in this repository")
        old = task_worktree_path(self.store.dir, original)
        if old is None or not old.is_dir():
            return fallback("The interrupted task's worktree is gone")
        try:
            if self._git(old, "symbolic-ref", "HEAD") != f"refs/heads/{original.branch}":
                return fallback("The interrupted task's worktree is on another branch")
            self._write_git(task, repo_dir, "add", "-A", cwd=old)
            tree = self._git(old, "write-tree")
            head = self._git(old, "rev-parse", "HEAD")
        except (GitLockError, GitLockTimeout):
            raise  # the clone is busy: not a reason to drop the unfinished work
        except RuntimeError as exc:
            return fallback(f"The interrupted run's work could not be read ({str(exc)[:200]})")
        self._log(task, f"== Continuing from {original.branch} and the work its run left")
        return head, tree

    def _run(self, task: Task) -> None:
        def step(msg: str) -> None:
            task.steps.append(f"{time.strftime('%H:%M:%S')} {msg}")
            self._log(task, f"== {msg}")
            self.store.save(task)

        task.status = "running"         # dispatch() already saved it so
        task.started_at = task.started_at or time.time()
        self._tally_start(task)
        repo_dir: Path | None = None
        wt: Path | None = None          # candidate path, even if Git add fails
        staged: attempt_workspace.StagedAttempt | None = None
        head_sha = ""
        fix: Task | None = None         # GN-176: the fix round queued once this task is saved
        try:
            if is_folder_task(task):
                # Its folder is the owner's own, never a worktree: no git command
                # runs and no clean-up code is ever given that path.
                self._run_in_folder(task, step)
                return
            if task.policy_key:
                if self.policy_bridge is None:
                    raise RuntimeError("Managed policy task cannot run without a policy bridge.")
                allowed, q_status, reason = self.policy_bridge.before_start(task)
                if not allowed:
                    task.status = q_status
                    task.message = reason
                    self._log(task, f"!! {reason}")
                    return
            repo_dir = self.repos.get(task.repo)
            if not repo_dir:
                raise RuntimeError("No local clone of this repository (check BATON_LOCAL_ROOT).")
            step(f"Local clone: {repo_dir}")
            self._check_git_lines(repo_dir)
            self._write_git(task, repo_dir, "fetch", "origin", task.base)
            carried = ""
            if task.start_from.startswith(INTERRUPTED_PREFIX):
                start, carried = self._interrupted_start(task, repo_dir)
            else:
                start = self._start_ref(task, repo_dir)
            self._check_cancelled(task)
            wt = task_worktree_path(self.store.dir, task)
            if wt is None:
                raise RuntimeError("The task worktree path could not be verified.")
            wt.parent.mkdir(parents=True, exist_ok=True)
            self._write_git(task, repo_dir, "worktree", "add", "-b", task.branch, str(wt), start)
            self._check_git_lines(wt)           # and what is there now is known
            task.worktree = str(wt)
            step(f"Worktree on branch {task.branch} (from {start})")
            if carried and carried != self._git(wt, "rev-parse", "HEAD^{tree}"):
                # The interrupted run's files, uncommitted, exactly as it left them
                # (deleted files deleted too); Baton commits them with this task's work.
                self._git(wt, "read-tree", "-u", "--reset", carried)
                step("Carried over the interrupted run's unfinished work")

            self._prepare_worktree(task, wt, start, step)
            starting_head = self._git(wt, "rev-parse", "HEAD") if task.policy_key else ""
            if task.policy_key:
                # HU-08: the worker sees only its granted files, in a copy of the
                # worktree; the worktree itself (and its .git) is never mounted.
                staged = self._stage_attempt(task, wt, step)
                self._check_cancelled(task)
                proc = self._run_agent(task, staged.root, step)
            else:
                proc = self._run_agent(task, wt, step)
            self._check_cancelled(task)
            task.artifacts = collect_worktree_artifacts(wt, self.store.dir, task.id, task.summary)
            if task.artifacts:
                self._log(task, f"== Collected {len(task.artifacts)} image artifact(s)")
            step(f"Agent finished (exit code {proc.returncode})")
            if proc.returncode != 0:
                self._raise_if_limit(task)
                raise RuntimeError(f"The agent stopped with exit code {proc.returncode}; see the log.")

            if task.policy_key and self.policy_bridge is not None and staged is not None:
                from .workflow_bridge import parse_git_porcelain_z
                branch = self._git(wt, "symbolic-ref", "--short", "HEAD")
                if branch != task.branch or self._git(wt, "rev-parse", "HEAD") != starting_head:
                    raise RuntimeError("Managed worker changed its assigned Git branch or commit.")
                ok, reason, change = self._check_staged(task, staged)
                if ok:
                    try:
                        refused = self._publish_staged(task, staged, change, wt)
                    except attempt_workspace.PublicationUnresolved as exc:
                        # The worktree is Baton's own and is discarded just below,
                        # uncommitted: no partial state survives, so no undo is owed.
                        exc.publication.forget()
                        refused = str(exc)
                    if refused:
                        ok, reason = False, refused
                if ok:
                    # Belt and braces: Git must see exactly the published paths.
                    changed, deleted = parse_git_porcelain_z(self._git_status_z(wt))
                    extra = sorted(set(changed + deleted) - set(change.changed + change.deleted))
                    if extra:
                        ok, reason = False, "Policy violation: unexpected worktree changes: " + ", ".join(extra[:10])
                if not ok:
                    self._discard(task, repo_dir, wt)
                    wt = None
                    task.status = "failed"
                    task.message = reason
                    self._log(task, f"!! {reason}")
                    return

            if not self._git(wt, "status", "--porcelain"):
                task.status = "no-changes"
                task.message = "The agent finished without changing anything."
                return
            if not task.policy_key:
                self._preflight(task, repo_dir, wt, step)
                if not self._git(wt, "status", "--porcelain"):
                    task.status = "no-changes"
                    task.message = "The agent's fix round left nothing changed."
                    return
                self._fit_maps(task, wt, step)
            # A managed task commits only on its own local branch, checked just above
            # (HU-06). It never pushes or opens a PR, even from a queue row admitted
            # before HU-06 with open_pr set: publishing needs the owner's current,
            # exact approval of repository, commit and destination, which no
            # attempt approval can give.
            publish = task.open_pr and not task.policy_key
            with self._lock:
                if task.id in self._cancelled:
                    raise Cancelled()
                self._committing.add(task.id)  # only while committing, pushing, and opening the PR
            try:
                self._check_git_lines(repo_dir, wt)
                self._write_git(task, repo_dir, "add", "-A", cwd=wt)
                numstat = self._git(wt, "diff", "--cached", "--numstat", check=False)
                task.diff_stat = parse_numstat(numstat)
                plan_text = task_plan.approved_text(task)
                if plan_text:
                    # AO-07: the changed files the approved plan never names, for the task page.
                    names = self._git(wt, "-c", "core.quotepath=off", "diff", "--cached", "--name-only",
                                      check=False)
                    task.plan = {**task.plan, "outside": task_plan.outside(plan_text, names.splitlines())}
                agent_name = AGENTS.get(task.agent, task.agent)
                # TL-22: the text says what was done, without this computer's paths.
                text_roots = [wt, repo_dir, self.store.dir]
                ident = []
                if not self._git(wt, "config", "user.email", check=False):
                    ident = ["-c", f"user.name={self.git_name}", "-c", f"user.email={self.git_email}"]
                message = commit_text.commit_message(
                    task.title, summary=task.summary, details=task.details, agent_name=agent_name,
                    numstat=numstat, roots=text_roots)
                self._write_git(task, repo_dir, *ident, "commit", "-m", message, cwd=wt)
                head_sha = self._git(wt, "rev-parse", "HEAD", check=False)
                if task.policy_key and self.policy_bridge is not None:
                    commit = head_sha
                    self.policy_bridge.attest_commit(task, lambda rel: self._git_blob(wt, commit, rel), commit)
                step("Changes committed")
                self._check_cancelled(task)

                if publish:
                    self._write_git(task, repo_dir, "push", "-u", "origin", task.branch, cwd=wt)
                    step("Branch pushed to GitHub")
                    self._check_cancelled(task)
                    if task.untrusted:
                        after = ("It came from the GitHub task inbox, so Baton never merges it: "
                                 "review it before merging.")
                    elif task.race_id:
                        after = ("It runs in a race against other agents with the same task, so Baton never "
                                 "merges it by itself: the owner picks one and the others are closed.")
                    elif not self.auto_merge or task.policy_key:
                        after = "Review it before merging."
                    elif task.agent in REVIEWED_AGENTS:
                        after = ("Baton merges it when the repository's tests pass, after a review "
                                 "by Claude Code.")
                    else:
                        after = "Baton merges it when the repository's tests pass, without a review."
                    pr_body = commit_text.pr_body(
                        summary=task.summary, details=task.details, agent_name=agent_name,
                        after=after, numstat=numstat, roots=text_roots)
                    task.pr_url = self.open_pr(task.repo, task.branch, task.base, task.title, pr_body)
                    step(f"Pull request: {task.pr_url}")
                    task.message = "Done: review the pull request."
            finally:
                with self._lock:
                    self._committing.discard(task.id)

            if publish:
                # Policy-governed tasks (HU-01) NEVER auto-merge regardless of host defaults,
                # and neither do tasks from the GitHub task inbox (GN-202) or in a race (AO-15).
                if self.auto_merge and not task.policy_key and not task.untrusted and not task.race_id:
                    fix = self._merge_published(task, repo_dir, wt, ident, step)
                if not task.merged:
                    self._check_cancelled(task)
            elif task.policy_key:
                task.message = (f"Done: the changes are committed on the local branch {task.branch}. "
                                 "Managed tasks never push or open a pull request.")
            else:
                task.message = f"Done: the changes are on the local branch {task.branch}."
            task.status = "done"
        except Cancelled:
            if task.id in self._thermal_stops:
                task.status = "cancelled"
                task.message = "Stopped because GPU temperature exceeded 85 °C. Existing work was preserved."
                self._log(task, task.message)
                return
            step("Cancelled: the agent and its subprocesses were stopped")
            task.status = "cancelled"
            try:
                task.message = "Cancelled. " + self._discard(task, repo_dir, wt)
            except Exception as exc:  # the cancel itself already happened
                task.message = f"Cancelled, but the clean-up failed: {str(exc)[:300]}"
            self._log(task, f"!! {task.message}")
        except subprocess.TimeoutExpired:
            task.status = "failed"
            task.message = f"The agent took longer than {self.timeout // 60} minutes and was stopped."
        except PlanNotApproved as exc:
            # AO-07: stage one changed nothing, and nothing else ran.
            task.status = "cancelled"
            task.message = str(exc)
            self._log(task, f"!! {task.message}")
        except LimitStopped as exc:
            # GN-226: stopped by quota, not a plain failure: its worktree stays for the retry.
            task.status = "failed"
            task.message = str(exc)[:700]
            self._log(task, f"!! {task.message}")
        except Exception as exc:  # report every failure on the page
            task.status = "failed"
            task.message = str(exc)[:500]
            self._log(task, f"!! {task.message}")
        finally:
            if staged is not None:
                try:
                    attempt_workspace.discard(staged)
                except (OSError, attempt_workspace.StagingError) as exc:
                    self._log(task, f"!! The attempt workspace was not removed ({type(exc).__name__})")
            if task.finished and wt is not None and repo_dir is not None and not task.limit_stop:
                self._cleanup_worktree(task, repo_dir, wt)
            elif task.limit_stop and wt is not None:
                self._log(task, "== Worktree kept for the retry after the usage limit")
            task.finished_at = time.time()
            self.store.save(task)
            if fix is not None:
                self._queue_fix_round(task, fix)
            if task.policy_key and self.policy_bridge is not None:
                try:
                    self.policy_bridge.reconcile_task(task, commit_sha=head_sha)
                except Exception as exc:
                    self._log(task, f"!! Could not reconcile policy attempt ({type(exc).__name__})")
            self._write_run_record(task)
            with self._lock:
                self._outputs.pop(task.id, None)
                self._given.pop(task.id, None)
                self._guard_stops.pop(task.id, None)
                self._guard_continued.discard(task.id)
                self._cancelled.discard(task.id)
                self._cancel_events.pop(task.id, None)
                self._thermal_stops.discard(task.id)
                self._committing.discard(task.id)
                self._containers.pop(task.id, None)
                self._threads.pop(task.id, None)
                self._active.pop(task.id, None)
            # Only now (tests, review and merge all done) is the repository
            # free: the next queued task fetches the merged result.
            try:
                self.dispatch()
                if self.on_finished:
                    self.on_finished(task)
            except Exception as exc:  # a broken queue must not hide this task's result
                self._log(task, f"!! Could not start the next queued task: {exc}")
