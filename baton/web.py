"""FastAPI application factory, middleware, background loops, and template wiring.

Route handlers live in focused `APIRouter` modules under `baton/routes/`:
  - `auth.py`     (/login, /logout)
  - `projects.py` (/, /p/...)
  - `quotas.py`   (/quotas, /self-update)
  - `ranking.py`  (/ranking, /ranking/{job})
  - `tasks.py`    (/tasks, /tasks/new, /tasks/{id}, priority, cancel, create)
  - `models.py`   (/models, /models/{id}/{action})
  - `chat.py`     (/chat, /api/agents/*, /api/chat/{model_id})
  - `api.py`      (/api/projects, /api/quotas, /api/models, /healthz)
  - `learn.py`    (/learn, a subject, a topic and its parts; LE-02)
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import mimetypes
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import BytecodeCache
from markdown_it import MarkdownIt
from townhall.workflow import ResourceKind

from . import (__version__, agent_guard, agent_prefs, alert_snooze, api_tokens, chat_approvals, chat_copies, chat_kept, chat_quota, chat_resend, chat_visuals, chat_workers, db, error_pages, hooks, keys, marks, maths, model_lists, next_step, old_files, outside, own_settings, project_commands, project_secrets, project_sources, projects, pull_watch, pwa, quotas,
               restart_continue, stored_text, task_card, task_plan, task_questions, usage, worker_requests)
from .agent_chat import AgentChats
from .agent_health import AgentHealth
from .agent_updates import AgentUpdates
from .agents import begin_opencode_models
from .app_feed import AppFeed
from .alerts import AlertEngine, local_gpu_busy
from .devices import Devices, may_look, only_looks
from .docker_watch import DockerWatch
from .elsewhere import Elsewhere
from .flow_runs import Flows, needs_items
from .git_lines import GitLines
from .guard_watch import GuardWatch, default_roots
from .background import Steps, secret_values
from .auth import (
    COOKIE_NAME,
    CSRF_TOKEN_FILE,
    LOGIN_CSRF_TOKEN_FILE,
    LoginRateLimiter,
    SessionGeneration,
    push_seal,
    renew_session_token,
    safe_next_path,
    stable_token,
)
from .checkpoints import Checkpoints
from .chat_history import ChatHistory
from .chat_titles import Namer
from .config import Settings, work_folder_slug
from .github import Hub
from .i18n import ordinal, strings
from .local_harness import TOOLS as HARNESS_TOOLS, CommandSandbox, LocalHarnessManager
from .chat_notes import Notes
from .closing import EndsStreams, Streams
from .shift_left import ShiftLeftLog
from .user_tools import UserTools
from .machines import MachineStore
from .mcp_servers import McpServers
from .models import LocalModels
from .notify import LOCAL_URL, Notifier
from .plain_report import PlainReports
from .project_secrets import ProjectSecrets
from .pulls import Pulls
from .ping import Scheduler, find_agy, find_claude, find_codex, refresh as refresh_quota_reading
from .reach import Reach
from .routes import AppContext, register_routes
from .routes import flow_steps as flow_steps_routes
from .voice import Voice
from .routes import chat as chat_routes, chat_list as chat_list_routes
from .routes import inbox as inbox_routes
from .routes.telegram_write import Sends as TelegramSends
from .routes import pull_watch as pull_watch_routes
from .routes import recurring_chat as recurring_chat_routes
from .routes import agent_tools as agent_tools_routes
from .routes import cleaning as cleaning_routes
from .routes import copies as copies_routes
from .routes import learn_session as learn_session_routes, chat_projects as chat_projects_routes
from .routes import race as race_routes
from .routes import shift_left as shift_left_routes
from .routes import terminals as terminals_routes
from .routes import workers as workers_routes
from .runner import (
    AGENTS as AGENTS,
    NEXT_TASK_REQUEST as NEXT_TASK_REQUEST,
    LocalRepos,
    Runner,
    TaskStore,
    find_opencode,
    opencode_models,
)
from .self_update import SelfUpdate
from .task_inbox import TaskInbox
from .task_models import begin as begin_catalogs, catalog
from .telegram_approvals import TelegramApprovals
from .telegram_write import Writer
from .terminals import Terminals
from .update_view import UpdateView, tell as tell_update
from .web_push import WebPush
from .web_view import WebViews
from .web_view import sweep as sweep_visits
from .tongue import Language, PerDevice, Words, now, under
from .townhall_bridge import TownHallService
from .colleague_transport import contained_adapters
from .orchestration import OrchestrationService, Workspace
from .workflow_bridge import PolicyExecutionBridge
from .worktree_cleanup import WorktreeCleanup
from .keep_awake import KeepAwake
from .learn_code import CodeStore
from .learn_correct import Corrector
from .learn_help import Helper
from .learn_log import LogReader
from .learn_order import OptionOrder
from .learn_pages import CourseCache
from .learn_reminder import LearnReminder
from .learn_run import LearnRunner
from .task_checks import TaskChecks
from .aide_looks import Looks
from .race import Judging, checks as race_checks
from .recurring import RecurringTasks

ADMISSION_MAX_QUOTA_AGE_SECONDS = 15 * 60
# Quota windows orchestration admission must find fresh and above the floor; others: 5 h only.
ADMISSION_WINDOWS = {"opencode": ("5h", "week", "month")}
# How often the GPU temperature is checked; read on every round so a test can shorten it.
THERMAL_CHECK_SECONDS = 5
TICK_AT_START = True         # the minute's round begins with Huo; a test that wants one asks for it (HX-137)
_STATIC_V: str | None = None


def build_id(commit: str, static_version: str) -> str:
    """`<commit7>-<css_v>`; "dev" stands in for the commit outside a git checkout."""
    short = commit[:7] if re.fullmatch(r"[0-9a-f]{7,40}", commit or "") else "dev"
    return f"{short}-{static_version}"


def _static_version() -> str:
    """Hash static CSS/JS/icons once per process for cache-busting query strings."""
    global _STATIC_V
    if _STATIC_V is None:
        _STATIC_V = hashlib.sha256(b"".join(
            f.read_bytes() for f in sorted((HERE / "static").glob("*")) if f.suffix in (".css", ".js", ".svg", ".png")
        )).hexdigest()[:10]
    return _STATIC_V

HERE = Path(__file__).parent
_md = maths.enable(MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table"))
_relative_link = re.compile(r"\]\((?![a-zA-Z][a-zA-Z0-9+.-]*:|#|/)([^)\s]+)\)")


def _render_repo_md(text: str, p) -> str:
    """Markdown from a STATUS.md: relative links point to the file on GitHub."""
    base = f"https://github.com/{p.repo}/blob/{p.branch}/"
    folder = p.path.rsplit("/", 1)[0] + "/" if "/" in p.path else ""
    return _render_md(_relative_link.sub(lambda m: f"]({base}{folder}{m[1]})", text or ""))


def _render_md(text: str) -> str:
    text = text.replace("- [x] ", "- ☑ ").replace("- [X] ", "- ☑ ").replace("- [ ] ", "- ☐ ")
    return _md.render(text)


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    s = int(max(0, seconds))
    d, rem = divmod(s, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}m"
    return f"{m}m"


class _CompiledTemplates(BytecodeCache):
    """Compiled templates kept for this process, keyed by name and source checksum.

    Compiling the ~20 page templates is most of ``create_app``'s time (~0.35 s).
    Baton itself builds one app per process, but the test suite builds hundreds
    (GN-122). Jinja still reads every template's source at startup and only reuses
    code compiled from the very same text, so nothing changes for a running app.
    Every app gets the same Environment options from ``create_app``, so the code
    is the same whichever app compiled it first.
    """

    def __init__(self):
        self._code = {}

    def load_bytecode(self, bucket):
        bucket.code = self._code.get((bucket.key, bucket.checksum))

    def dump_bytecode(self, bucket):
        self._code[(bucket.key, bucket.checksum)] = bucket.code


_compiled_templates = _CompiledTemplates()


def next_in_chain(store: TaskStore, task):
    """The chain task that starts after `task` (it lists `task` as a predecessor), if any."""
    if not getattr(task, "status_task_id", ""):
        return None
    after = [t for t in store.all() if task.id in t.predecessor_runs and t.status in ("running", "queued")]
    return min(after, key=lambda t: (t.status != "running", t.created_at), default=None)


def create_app(settings: Settings | None = None, *, restart=None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.lang = own_settings.get(settings.data_dir, "language") or settings.lang      # HX-75: chosen on /settings
    hub = Hub(settings)
    scheduler = Scheduler(
        settings.data_dir, settings.ping_claude_minutes,
        settings.ping_codex_minutes, settings.ping_hours, settings.ping_model,
        codex_home=settings.codex_home,
    )
    store = TaskStore(settings.data_dir)
    known = model_lists.begin(settings.data_dir)         # HX-102: no page after a start waits for the agents' programs
    begin_catalogs(known)
    begin_opencode_models(known.get("opencode", []))
    models = LocalModels(settings.data_dir)
    machines = MachineStore(settings.data_dir)
    notifier = Notifier(
        telegram_bot_token=settings.telegram_bot_token,
        telegram_chat_id=settings.telegram_chat_id,
        webhook_url=settings.alert_webhook_url,
        notify_tasks=settings.notify_tasks,
        data_dir=settings.data_dir,
        lang=settings.lang,
        app_name=settings.title,
        public_url=settings.public_url,
        next_in_chain=lambda task: next_in_chain(store, task),
    )
    alerts = AlertEngine(settings.data_dir, on_opened=notifier.notify_alert,
                         on_resolved=notifier.notify_alert_resolved, app_name=settings.title)
    docker_watch = DockerWatch(alerts, lang=settings.lang, app_name=settings.title,
                               enabled=settings.docker_watch)
    guard_watch = GuardWatch(alerts, settings.data_dir, roots=lambda: [*default_roots(settings), *projects.paths(settings)],
                             lang=settings.lang, app_name=settings.title, enabled=settings.guard_watch,
                             lines=lambda: lines.watch(agent_guard.find_repos([*default_roots(settings), *projects.paths(settings)])))
    # GN-235: what is new in a repository and would make git run a program.
    lines = GitLines(settings.data_dir, tell=guard_watch.config_added, confined=lambda: [
        Path(c.folder) for c in agent_chats.open_chats() if getattr(c, "isolated", False)])

    def chat_quota_left(agent: str, model: str) -> float | None:
        """The least % left among the agent's quota windows, if any is known (for chat goals)."""
        provider = chat_quota.provider(agent, model)   # a local model through OpenCode uses no quota
        left = [v["left"] for v in quotas.all_windows(settings.data_dir, settings.codex_home)
                if provider and v["provider"] == provider]
        return min(left, default=None)

    # GN-99: a small model rewrites each Telegram task report in plain language.
    notifier.plain = PlainReports(settings.data_dir, quota_left=chat_quota_left)

    agent_chats = AgentChats(
        data_dir=settings.data_dir,
        sandbox_image=settings.sandbox_image,
        agents_sandbox_image=settings.agents_sandbox_image,
        on_permission_wait=notifier.notify_permission,
        on_chat_event=notifier.notify_chat,
        # TL-19: an answered, expired or cancelled approval closes its Telegram message.
        on_permission_done=notifier.permission_settled,
        quota_left=chat_quota_left,
    )
    # The owner's own tools: off until he enables each one on /tools.
    user_tools = UserTools(settings.data_dir, builtin=HARNESS_TOOLS.names())
    local_harness = LocalHarnessManager(
        on_permission_wait=lambda agent_label, folder, title, expires=None: notifier.notify_permission({
            "agent_label": agent_label,
            "folder": folder,
            "title": title,
            "expires": expires,
        }),
        owner_tools=user_tools.enabled,
        # GN-181: approved commands run in a no-network container from this image.
        command_sandbox=CommandSandbox(settings.agents_sandbox_image),
        search_url=settings.search_url,
        brave_api_key=settings.brave_api_key,
        tavily_api_key=settings.tavily_api_key,
    )
    # TL-14: how long an approval waits is his setting beside the notification settings.
    approval_seconds = notifier.preferences.approval_seconds
    agent_chats.set_permission_timeout(approval_seconds)
    local_harness.set_permission_timeout(approval_seconds)
    chat_history = ChatHistory(settings.data_dir)
    # HX-22: how a chat's folder was before and after each turn, to go back to one.
    checkpoints = agent_chats.checkpoints = Checkpoints(settings.data_dir)
    agent_chats.git_lines = lines           # GN-235
    terminals = Terminals()
    web_views = WebViews()
    # GN-139: Allow once / Deny from the Telegram reminder (outbound long polling only).
    telegram_approvals = None
    if settings.telegram_approvals and notifier.telegram_ready:
        telegram_approvals = TelegramApprovals(
            bot_token=settings.telegram_bot_token, chat_id=settings.telegram_chat_id,
            find_chat=agent_chats.get, lang=settings.lang,
            # TL-19: "Allowed once, 14:03" in his zone.
            clock_text=lambda moment: notifier.preferences.clock(moment),
            # GN-189: the Snooze buttons on machine alerts share this poller.
            on_snooze=lambda machine_id, machine_name, kind, choice: alert_snooze.apply(
                alerts, notifier.preferences, machine_id=machine_id, kind=kind, choice=choice,
                machine_name=machine_name)[1],
            # AO-04: an option of a task's question, written back to that task only.
            on_answer=lambda task_id, question_id, choice: task_questions.answer(
                task_id, question_id, choice, free=False, via="telegram"),
            # AO-07: Approve or Cancel under one round of a task's plan.
            on_plan=lambda task_id, round_id, action: runner.plan_decide(
                task_id, task_plan.parse_round(round_id), action, via="telegram", wait=10),
            # AO-08: Approve or Deny under a worker a chat's agent asked for.
            on_worker=lambda thread_id, round_id, action: workers_routes.telegram_answer(
                ctx, thread_id, round_id, action),
            # AO-14: Continue or Cancel under a task agent-guard stopped.
            on_guard=lambda task_id, action: runner.guard_decide(task_id, action, via="telegram", wait=10),
        )
        notifier.approvals = telegram_approvals
    townhall_svc = TownHallService(
        settings.data_dir,
        on_finished=notifier.notify_townhall,
        find_claude=lambda: find_claude(),
        find_codex=lambda: find_codex(),
        find_agy=lambda: find_agy(),
        find_opencode=lambda: find_opencode(),
    )
    ranking = store.ranking

    def admission_windows(agent: str) -> list[dict] | None:
        """The quota windows admission reads for `agent`, or None while one is missing.
        OpenCode Go's week and month allowances run out too, so all three count (GN-134)."""
        provider = {"claude-code": "claude", "codex": "codex", "opencode": "opencode"}.get(agent)
        kinds = ADMISSION_WINDOWS.get(agent, ("5h",))
        found = {v["kind"]: v for v in quotas.all_windows(settings.data_dir, settings.codex_home)
                 if v["provider"] == provider and v["kind"] in kinds}
        if provider is None or len(found) != len(kinds):
            return None
        return [found[kind] for kind in kinds]

    def quota_staleness(agent: str) -> tuple[str, int] | None:
        """GN-126: ("reset" | "stale", age in seconds) when admission cannot use a reading."""
        for v in admission_windows(agent) or ():
            age = max(0, int(v["age_s"]))
            if v["expired_reading"]:
                return "reset", age
            if not 0 <= v["age_s"] <= ADMISSION_MAX_QUOTA_AGE_SECONDS:
                return "stale", age
        return None

    def lowest_window(agent: str) -> dict | None:
        """The admission window with the least % left, if every one is known and fresh."""
        views = admission_windows(agent)
        if views is None or quota_staleness(agent) is not None:
            return None
        return min(views, key=lambda v: v["left"])

    def quota_left(agent: str) -> float | None:
        """% left in the agent's tightest admission window (5 h; for OpenCode Go also week and month)."""
        v = lowest_window(agent)
        return None if v is None else v["left"]

    def quota_window(agent: str) -> str | None:
        """Which window `quota_left` comes from ("5h", "week" or "month"), for refusal reasons."""
        v = lowest_window(agent)
        return None if v is None else v["kind"]

    runner = Runner(
        store, LocalRepos(settings.local_root, settings.local_paths),
        timeout=settings.task_timeout_minutes * 60, local_model=settings.local_model,
        local_provider=settings.local_provider, git_name=settings.git_name,
        git_email=settings.git_email,
        # With auto-merge the PR can't be a draft: GitHub won't merge drafts.
        open_pr=lambda *a: hub.open_pr(*a, draft=not settings.auto_merge),
        github=hub, auto_merge=settings.auto_merge, quota_left=quota_left,
        max_parallel=settings.max_parallel,
        review_models={"claude-code": (settings.review_claude_model, settings.review_claude_effort)},
        owner_tag=settings.owner_tag,
        folders=lambda: {"folder:" + work_folder_slug(name): Path(raw).expanduser()
                         for name, raw in settings.work_folders},
    )
    runner.repos.added = lambda: projects.clones(settings)       # HX-68
    runner.add_update_guard(terminals.in_use)     # HX-23: an update ends them
    runner.add_update_guard(agent_chats.working)  # HX-76: and a turn under way in a chat
    runner.git_lines = lines                # GN-235
    worktree_cleanup = WorktreeCleanup(store, runner.repos, list(runner.folders().values()))
    runner.inbox_sandbox.image = settings.agents_sandbox_image   # GN-207
    # GN-202: issues from the GitHub task inbox start only after Allow on Telegram.
    task_inbox = None
    if settings.inbox_repo:
        if telegram_approvals is None:
            logging.getLogger(__name__).warning(
                "BATON_INBOX_REPO is set but Telegram approvals are off: the task inbox stays closed")
        elif not settings.github_token:
            logging.getLogger(__name__).warning("The task inbox needs a GitHub token: it stays closed")
        else:
            task_inbox = TaskInbox(
                repo=settings.inbox_repo, label=settings.inbox_label, data_dir=settings.data_dir,
                github=hub, runner=runner, approvals=telegram_approvals,
                send=lambda title, body, markup: notifier.send_sync(title, body, reply_markup=markup)[0],
                task_url=lambda task_id: f"{settings.public_url or LOCAL_URL}/tasks/{task_id}",
                authors=settings.inbox_authors, target=settings.inbox_target,
                agent=settings.inbox_agent, model=settings.inbox_model, effort=settings.inbox_effort,
                opencode_models=lambda: opencode_models(), lang=settings.lang, app_name=settings.title,
            )
            telegram_approvals.on_decision = task_inbox.decide
    # Town Hall orchestration (HU-03): objectives run on this same queue through
    # the policy bridge (HU-01), which only governs tasks carrying a policy_key.
    policy_bridge = PolicyExecutionBridge(
        runner, quota_floor=settings.orchestration_quota_floor,
        quota_staleness=quota_staleness, quota_window=quota_window,
        quota_max_age=ADMISSION_MAX_QUOTA_AGE_SECONDS,
        quota_per_turn=settings.orchestration_quota_per_turn,
    )

    def orchestration_workspaces():
        out = [Workspace(ResourceKind.REPOSITORY, repo, repo, path)
               for repo, path in sorted(runner.repos.all().items()) if path.is_dir()]
        for name, raw in settings.work_folders:
            path = Path(raw).expanduser()
            if path.is_dir():
                out.append(Workspace(ResourceKind.WORK_FOLDER, "folder:" + work_folder_slug(name),
                                     f"{name} ({path})", path))
        return out

    orchestration = OrchestrationService(
        settings.data_dir, policy_bridge,
        workspaces=orchestration_workspaces,
        # HU-08: leads and reviewers answer from inside the policy sandbox, on an
        # empty folder (Town Hall refuses colleague turns with host files or tools).
        # HU-10: each turn is admitted against the same quota as the workers, holds
        # its quote while it runs, and reaches only its provider's API hosts.
        lead_adapters=lambda: contained_adapters(
            policy_bridge.admit_colleague, settings.data_dir / "colleague-scratch",
            image=policy_bridge.sandbox_image, opencode_image=policy_bridge.opencode_sandbox_image,
            egress=policy_bridge.egress_gateway,
        ),
        allow_writes=settings.orchestration_writes,
    )
    orchestration.on_amendment = notifier.notify_plan_amendment   # AO-12
    worker_finished = chat_workers.on_task_finished(chat_history)

    def task_finished(task):
        """Everything that follows the end of a task: the phone notice, and the
        result of a worker in the chat conversation that launched it (CH-07).
        The worker's hook goes first: it never raises, so the notice always follows."""
        worker_finished(task)
        if getattr(task, "chat_thread_id", ""):
            try:
                # AO-08: "Give it the result when it ends" on an approved request.
                workers_routes.hand_back(ctx, task)
            except Exception as exc:
                logging.getLogger(__name__).warning(
                    "Could not give worker %s's result to its chat (%s)", task.id, type(exc).__name__)
        orchestration.on_task_finished(task)
        notifier.notify_task(task)

    runner.on_finished = task_finished
    # GN-226: a usage-limit hold reads the Quotas windows and the owner's time zone.
    runner.quota_windows = lambda: quotas.all_windows(settings.data_dir, settings.codex_home)
    runner.user_zone = lambda: notifier.preferences.quiet_zone
    # TL-16: the owner's recurring templates queue normal tasks from the minute tick.
    # TL-17: a template's "only if" check runs like a task page check (sandbox when ready).
    task_checks = TaskChecks(settings.data_dir, image=settings.agents_sandbox_image)
    recurring = RecurringTasks(settings.data_dir, runner, zone=lambda: runner.user_zone(),
                               condition=task_checks.run_in_folder)
    # HX-80: his workflows. A template above says when one begins by itself; this goes on with the runs that began.
    flows = recurring.flows = Flows(settings.data_dir, zone=recurring.zone)
    runner.add_update_guard(flows.running)
    runner.on_flaky = notifier.notify_flaky   # GN-173
    # GN-228: a notice when a task opens subagents; the threshold for the second one.
    runner.on_subagents = notifier.notify_subagents
    # AO-04: a task's question goes to Telegram with one button per option.
    runner.on_question = notifier.on_task_question
    # AO-07: a plan to approve goes to Telegram with Approve and Cancel.
    runner.on_plan = notifier.on_task_plan
    # AO-14: a task agent-guard kept refusing; Continue and Cancel on Telegram.
    runner.on_guard_stop = notifier.notify_guard_stop
    runner.guard_in_a_row, runner.guard_in_all = settings.guard_stop_in_a_row, settings.guard_stop_in_all
    runner.subagent_threshold = lambda: notifier.preferences.subagent_threshold
    runner.map_guard.alert = notifier.notify_map_guard   # GN-174
    runner.left_open.alert = notifier.notify_left_open_wait   # GN-175

    # Tasks whose agent was running when Baton stopped can't be resumed: mark them
    # failed ("Interrupted", GN-153), in one phone line. One caught waiting on its
    # open pull request goes on with checks, review and merge (TL-09). Queued and
    # resumed tasks start when the server is up (the lifespan's dispatch()).
    # TL-13: with the /machines switch on (default), each interrupted run that may go on
    # unattended gets its "Continue from the branch" follow-up queued, in the same line.
    interrupted = runner.recover()
    continued = restart_continue.queue(runner, interrupted, t=strings(settings.lang, settings.title))
    notifier.notify_interrupted(interrupted, continued)
    # GN-153: the /machines switch that keeps the PC awake while tasks run.
    # HX-59: and while an agent works in a chat, or on its goal between two turns.
    keep_awake = KeepAwake(settings.data_dir, lambda: runner.running_count() > 0 or agent_chats.working()
                           or own_settings.get(settings.data_dir, "awake_pulls") and pull_watch.watching(settings.data_dir))
    # Town Hall sessions cut the same way say so instead of "running" forever (GN-91),
    # and from now on updates and restarts wait for running ones.
    townhall_svc.recover_interrupted()
    townhall_svc.bind_updates(runner)
    policy_bridge.recover()
    orchestration.recover_stops()
    updater = SelfUpdate(HERE.resolve().parent, runner, settings.self_update, restart)
    updater.at_work = agent_chats.working        # HX-76: one that began during the last checks gets a moment to end
    update_requested = asyncio.Event()

    templates = Jinja2Templates(directory=HERE / "templates")
    # Anti-CSRF: a random value that only pages served by Baton know. A form
    # posted from any other website can't include it, so it is rejected. Kept in
    # the data folder so a restart (every self-update) does not break open pages.
    csrf_token = stable_token(settings.data_dir, CSRF_TOKEN_FILE)
    # Separate token for /login so an unauthenticated page never exposes csrf_token.
    login_csrf = stable_token(settings.data_dir, LOGIN_CSRF_TOKEN_FILE)
    access_key = settings.access_key
    auth_enabled = bool(access_key)
    # GN-154: "Sign out every other device" on /machines bumps this number.
    session_generation = SessionGeneration(settings.data_dir)
    # HX-59: Huo's own notices. A device gets them while the session it was added with holds.
    notifier.push = WebPush(settings.data_dir, lambda: push_seal(settings.access_key, session_generation.value))
    notifier.apps = AppFeed(settings.data_dir)                            # HX-95: and in his apps, while they ask
    notifier.chat_title = lambda thread_id: chat_history.titles([thread_id]).get(thread_id, "")
    agent_chats.on_permission_unseen = notifier.notify_unseen
    if telegram_approvals is not None:                                    # HX-128: what he writes there; off until he says so
        telegram_approvals.writer = Writer(
            data_dir=settings.data_dir, bot_token=settings.telegram_bot_token, chat_id=settings.telegram_chat_id,
            on=lambda: own_settings.get(settings.data_dir, "telegram_write"), sends=TelegramSends(lambda: ctx), words=lambda: ctx.t,
            post=telegram_approvals.call, asks=telegram_approvals.asks, fetch=telegram_approvals.fetch)
    # GN-205, HX-78: Bearer tokens that may only GET the status endpoints, or only use the conversations.
    read_tokens = api_tokens.ApiTokenStore(settings.data_dir)
    t = Words(settings.lang, settings.title)                              # HX-93: in the language of who asks
    devices = Devices(settings.data_dir)
    devices.on_end = notifier.push.end_session

    templates.env.globals.update(
        t=t, title=settings.title, version=__version__, lang=Language(lambda: settings.lang), csrf=csrf_token,
        agents=AGENTS, auth_enabled=auth_enabled, active_alerts_count=alerts.active_count,
        # DS-02: the browser bar's colour in Paper and in Night (static/paper-night.css).
        theme_colors=pwa.theme_colours(),
        # Changes whenever any stylesheet, script or icon changes, so browsers (and
        # phones, which cache hard) never keep an old copy after an update.
        css_v=_static_version(),
    )

    def agent_words() -> dict[str, str]:
        return under(t, "agv_", 0) | under(t, "agm_", 0) | under(t, "agh_", 0)

    def speak(lang: str) -> None:
        """Change the language of everything that is running (HX-75), but for the devices that chose theirs
        (HX-93). Whoever holds the words speaks the new language from its next sentence."""
        settings.lang = lang
        t.change_to(lang)
        for part in (notifier, docker_watch, guard_watch, telegram_approvals, task_inbox):
            if part is not None and hasattr(part, "lang"):
                part.lang = lang
            if part is not None and isinstance(getattr(part, "t", None), dict):
                part.t.update(strings(lang, settings.title))

    templates.env.filters["md"] = _render_md
    templates.env.filters["repo_md"] = _render_repo_md
    templates.env.filters["dur"] = _duration
    templates.env.filters["short_dur"] = task_card.short_duration   # "45s", "4m", "1h 05m" (GN-110)
    templates.env.filters["ordinal"] = lambda n: ordinal(n, now(settings.lang))
    templates.env.filters["tok"] = usage.human
    # Task messages and quota errors are stored in English; show them in the page's language.
    templates.env.filters["stored"] = lambda text: stored_text.localize(text, now(settings.lang), settings.title)
    # {**a, **b} for query strings: a None value drops that parameter.
    templates.env.filters["combine"] = lambda base, changes: {**base, **changes}
    # A task in a work folder stores "folder:<slug>" where others store owner/repo.
    folder_names = {"folder:" + work_folder_slug(name): name for name, _ in settings.work_folders}
    templates.env.filters["repo_label"] = lambda repo: folder_names.get(
        repo, repo.removeprefix("folder:") if isinstance(repo, str) else repo)
    templates.env.filters["soon"] = lambda ts: next_step.soon(ts, t)
    templates.env.filters["here"] = lambda iso, form="%Y-%m-%d %H:%M": datetime.fromisoformat(iso).astimezone().strftime(form)   # the core writes UTC (HX-103)
    templates.env.filters["when"] = lambda ts: time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "—"
    # Load every template now and never re-read them. Python code and strings
    # stay in memory until a restart; templates re-read from disk after a
    # `git pull` asked for strings this process did not have and pages returned
    # 500 (/machines, where the Restart button lives, among them).
    templates.env.auto_reload = False
    templates.env.bytecode_cache = _compiled_templates
    for name in templates.env.list_templates(extensions=["html"]):
        templates.env.get_template(name)
    # HX-95: while a new version is being checked the folder has it already, and there is nothing to restart.
    templates.env.globals["code_stale"] = lambda: updater.reason != "moving" and not updater.restarting and updater.stale()
    update_view = UpdateView(updater)
    templates.env.globals["update_words"] = lambda: {k: v for k, v in under(t, "upd_").items() if not k.startswith("note_") and "_note_" not in k} | {"now": update_view.state(notes=False)}
    shortcuts = keys.Keys(settings.data_dir)                               # HX-81
    templates.env.globals["keys_now"] = shortcuts.page
    list_words: dict[str, dict] = {}

    def words_of_the_list() -> dict:
        """HX-126: on every page, and always the same ones in a language, so they are picked once (HX-135)."""
        lang = now(settings.lang)
        if lang not in list_words:
            list_words[lang] = chat_routes.list_words(t, lang)
        return list_words[lang]

    templates.env.globals["list_words"] = words_of_the_list
    templates.env.globals["once"] = lambda: secrets.token_urlsafe(16)      # GN-238: the mark of a page's form
    # TL-03: the build this process serves, <commit7>-<css_v>. Pages carry it in
    # <meta name="huo-build"> and every answer in X-Huo-Build, so a page left open
    # across a self-update sees that the server moved on (static/live.js).
    templates.env.globals["build_id"] = build_id(updater.running, templates.env.globals["css_v"])
    # GN-112 / GN-155: "Needs you" badge + "Next for you" share one DB read per request.
    from jinja2 import pass_context

    def _waiting_for(ctx) -> list:
        req = ctx.get("request")
        state = getattr(req, "state", None)
        if state is not None:
            cached = getattr(state, "_needs_you_waiting", None)
            if cached is not None:
                return cached
        waiting = store.maybe_waiting_on_owner()
        if state is not None:
            state._needs_you_waiting = waiting
        return waiting

    def _requests_for(ctx) -> list:
        """AO-08, HX-12: what waits on him in the chats, read once per request like the tasks."""
        req = ctx.get("request")
        state = getattr(req, "state", None)
        cached = getattr(state, "_needs_you_requests", None) if state is not None else None
        if cached is not None:
            return cached
        # HX-12: a chat's approval or question runs out, so it goes first.
        labels = {"approval": t["needs_ask_approval"], "question": t["needs_ask_question"]}
        items = (chat_approvals.needs_items(agent_chats.open_chats(), chat_history.titles, labels)
                 + worker_requests.needs_items(settings.data_dir, t["wreq_needs"]) + needs_items(flows, t))
        if state is not None:
            state._needs_you_requests = items
        return items

    templates.env.globals["needs_you_keys"] = pass_context(
        lambda ctx: task_card.needs_owner_keys(_waiting_for(ctx)) + [x["key"] for x in _requests_for(ctx)])
    templates.env.globals["needs_owner_key"] = task_card.needs_owner_key
    templates.env.globals["needs_you_next"] = pass_context(
        lambda ctx, exclude_id="": _requests_for(ctx)[:3] + task_card.next_for_you(_waiting_for(ctx), exclude_id))
    templates.env.globals["needs_flows"] = pass_context(lambda ctx: [x for x in _requests_for(ctx) if x["key"].startswith("wf-")])      # HX-80
    static_v = templates.env.globals["css_v"]
    # LE-02: the Learn section, only when BATON_LEARNING_DIR is set and its course loads.
    learning = CourseCache(settings.learning_dir)
    # LE-08: answers corrected by Claude Code with the reviews' model and effort, no tools.
    learn_corrector = Corrector(
        settings.data_dir, model=settings.review_claude_model, effort=settings.review_claude_effort,
        quota_left=lambda: chat_quota_left("claude-code", settings.review_claude_model))
    # LE-24: the helper on a part's page, with its own model and effort; no tools either.
    learn_helper = Helper(settings.data_dir, model=settings.learn_help_model, effort=settings.learn_help_effort,
                          quota_left=lambda: chat_quota_left("claude-code", settings.learn_help_model))
    # LE-26: his readings, explained with the model he chooses; its only tool is the web search.
    learn_log = LogReader(settings.data_dir, model=settings.learn_read_model, effort=settings.learn_read_effort,
                          quota_left=lambda model: chat_quota_left("claude-code", model))
    templates.env.globals["learn_in_nav"] = learning.in_nav
    steps = Steps(logging.getLogger(__name__), secret_values(settings))

    looks = Looks(settings.data_dir, agent_chats.close)          # HX-110: helpers that look around

    # AO-15: when the runs of a race have all ended, an agent that did not run compares them.
    race_judge = Judging(
        store, agent_chats, quota_left=quota_left,
        available=lambda: {a: "" if finders[a]() and a not in prefs()["off"] else "missing" for a in ("claude-code", "codex")},
        model_for=runner.reviewer_model,
        label=lambda agent, model: race_routes.label(ctx, agent, model),
        clone=lambda task: runner.repos.get(task.repo),
        checks=lambda task: race_checks(hub, runner.repos.get(task.repo), task),
        on_verdict=notifier.notify_race)

    # HX-74: what he decided about each agent, and the version of each one's program.
    def prefs():
        return agent_prefs.load(settings.data_dir)

    templates.env.globals["agents_off"] = lambda: prefs()["off"]
    templates.env.globals["agent_words"] = agent_words
    finders = {"claude-code": lambda: find_claude(), "codex": lambda: find_codex(),
               "gemini": lambda: find_agy(), "opencode": lambda: find_opencode()}
    agent_versions = AgentUpdates(settings.data_dir, finders, admission=runner.queue_admission)
    runner.agents_off = lambda: prefs()["off"]
    runner.agent_held = agent_versions.holds
    runner.offered = lambda agent, models: _offer(agent, models)
    runner.add_update_guard(agent_versions.running)        # a restart would leave half an installation
    agent_chats.updating = agent_versions.at_work

    def _offer(agent, models, keep=()):
        kept = prefs()
        models = agent_prefs.with_own(kept, agent, models)
        return {m: models[m] for m in agent_prefs.offered(kept, agent, models, keep)}

    ctx = AppContext(
        settings=settings,
        hub=hub,
        pulls=Pulls(hub),
        scheduler=scheduler,
        store=store,
        models=models,
        machines=machines,
        alerts=alerts,
        guard_watch=guard_watch,
        notifier=notifier,
        agent_chats=agent_chats,
        local_harness=local_harness,
        user_tools=user_tools,
        notes=Notes(settings.data_dir),
        shift_left=ShiftLeftLog(settings.data_dir),
        chat_history=chat_history,
        namer=Namer(chat_history, settings.data_dir, lambda: notifier.plain.queue, notifier.plain.skip_reason),
        checkpoints=checkpoints,
        git_lines=lines,
        elsewhere=Elsewhere(settings.data_dir),
        terminals=terminals,
        web_views=web_views,
        townhall=townhall_svc,
        orchestration=orchestration,
        ranking=ranking,
        runner=runner,
        worktree_cleanup=worktree_cleanup,
        keep_awake=keep_awake,
        updater=updater,
        update_view=update_view,
        background_steps=steps,
        update_requested=update_requested,
        templates=templates,
        t=t,
        speak=speak,
        devices=devices,
        reach=Reach(settings.public_url, 0),
        shortcuts=shortcuts,
        csrf_token=csrf_token,
        login_csrf=login_csrf,
        access_key=access_key,
        auth_enabled=auth_enabled,
        login_limiter=LoginRateLimiter(),
        sessions=session_generation,
        api_tokens=read_tokens,
        outside=outside.Outside(settings.data_dir),
        learning=learning,
        learn_corrector=learn_corrector,
        learn_helper=learn_helper,
        learn_log=learn_log,
        # LE-07: python run blocks in a Docker container with no network; never on the host.
        learn_runner=LearnRunner(settings.data_dir),
        learn_code=CodeStore(settings.data_dir),      # LE-22: the code he writes in a part
        # LE-18: the shown order of every question's options, keyed by this install's salt.
        learn_order=OptionOrder(settings.data_dir),
        # TL-15: the owner's named checks from the task page, in the Docker sandbox when ready.
        task_checks=task_checks,
        recurring=recurring,
        flows=flows,
        race_judge=race_judge,
        looks=looks,
        # Resolved through module globals at call time so tests patching web.* work cleanly.
        catalog_fn=lambda agent: agent_prefs.with_own(prefs(), agent, catalog(agent)),
        opencode_models_fn=lambda: list(agent_prefs.with_own(prefs(), "opencode", dict.fromkeys(opencode_models(), {}))),
        offer_fn=_offer,
        agent_versions=agent_versions,
        agent_health=AgentHealth(agent_versions),
        find_opencode_fn=finders["opencode"],
        find_agy_fn=finders["gemini"],
        find_claude_fn=finders["claude-code"],
        find_codex_fn=finders["codex"],
        refresh_quota_fn=lambda name: refresh_quota_reading(name, settings.data_dir, settings.ping_model),
    )
    recurring.chats = recurring_chat_routes.Chats(ctx)       # HX-79: the messages it sends to conversations
    flows.doer, flows.on_waits = flow_steps_routes.Doer(ctx), notifier.notify_flow
    recurring.on_paused = notifier.notify_paused
    looks.on_news = notifier.notify_aide
    ctx.setups = copies_routes.setups(ctx)                   # HX-90
    chat_history.on_away = lambda folder: terminals_routes.put_away(ctx, folder)
    runner.worktree_commands = lambda repo: [c for c in project_commands.of(settings.data_dir, repo) if c["on_copy"] and c.get("on_task")] if ctx.terminal_ready else []
    ctx.project_secrets = runner.secrets = ProjectSecrets(settings.data_dir, project_secrets.windows())       # HX-140
    runner.add_update_guard(ctx.setups.making)
    ctx.cleaner = cleaning_routes.cleaner(ctx)
    # HX-68: clones from the page, and the projects that keep up with GitHub by themselves.
    ctx.clones = project_sources.Clones(lambda clone: chat_projects_routes.cloned(ctx, clone))
    ctx.following = project_sources.Following(lambda folder: chat_projects_routes.brought(ctx, folder))
    runner.add_update_guard(ctx.clones.running)
    ctx.voice = Voice(settings.data_dir, models.gpus)
    runner.add_update_guard(lambda: bool(ctx.voice.models.now))        # HX-64: a model half got
    # HX-69: his MCP servers. What a task left of them when the computer stopped goes now.
    ctx.mcp = McpServers(settings.data_dir, settings.env_file)
    ctx.mcp.sweep()
    agent_chats.servers, runner.servers_for = ctx.mcp.give, ctx.mcp.for_task
    # HX-76: what each chat is in the middle of, to go on with it after a restart.
    keeper = ctx.chat_keeper = agent_chats.keeper = chat_kept.Keeper(ctx)
    agent_chats.compact_at = lambda: int({"never": "0"}.get(own := own_settings.get(settings.data_dir, "chat_compact"), own))
    agent_chats.chat_hint = lambda: chat_visuals.hint(settings.data_dir)       # HX-63
    agent_versions.blocked = lambda agent: agent_tools_routes.at_work(ctx, agent)
    agent_versions.prepare = agent_chats.let_go
    agent_versions.updated = lambda agent, ran: agent_tools_routes.changed(ctx, agent, ran)
    # AO-08: the worker requests in each chat answer, read when its turn ends.
    agent_chats.on_answer = lambda chat, text: workers_routes.answered(ctx, chat, text)
    # SL: the SHIFT-LEFT lines of each answer, kept and drawn as cards; nothing is written.
    agent_chats.on_shift_left = lambda chat, text: shift_left_routes.answered(ctx, chat, text)

    agent_chats.on_named = lambda chat, text: ctx.namer.answered(chat, text)      # HX-57

    # LE-19: once a day, what today's session in Learn has for him.
    ctx.learn_reminder = LearnReminder(notifier, settings.data_dir, lambda: learn_session_routes.waiting(ctx),
                                       clock=lambda: ctx.learn_clock())

    # HX-95: a new version goes in by itself or when he says so, and one notice tells what happened to it.
    updater.asks = lambda: own_settings.get(settings.data_dir, "updates_when") == "ask"

    def _update_news(kind):
        if own_settings.get(settings.data_dir, "updates_tell"):
            tell_update(update_view, kind, settings.data_dir, t, notifier.notify_update)

    updater.on_news = _update_news

    async def update_loop():
        while not updater.restarting:
            update_requested.clear()
            await asyncio.to_thread(updater.check)
            if not updater.restarting:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(update_requested.wait(), 300)

    def _dispatch_map_tasks():
        if any(t.status_project_id for t in runner.queued()):
            runner.dispatch()

    def _machines_and_alerts():
        alerts.evaluate(
            machines.list_machines(refresh_local=True),
            local_gpu_busy=local_gpu_busy(models, settings.lang),
            recent_samples_fn=lambda mid: machines.recent_samples(mid, hours=24.0, limit=120),
        )

    def _tidy_chats():
        days = own_settings.get(settings.data_dir, "chat_tidy")
        if days != "never":
            busy = {str(getattr(c, "_thread_id", "")) for c in agent_chats.open_chats() if c.busy or c.pending}
            chat_history.tidy(int(days), busy | recurring.threads() | flows.threads())

    pruned = {"at": -86400.0}

    ticking = threading.Lock()
    ended = chat_list_routes.Ended(ctx)

    def _quota_tick():
        with ticking:       # one at a time: a slow one is over before the next begins
            _minute()

    def _minute():
        # Once a minute. Each step runs on its own: a failed usage refresh must
        # not skip the scheduler or the Town Hall schedules, and it is logged.
        steps.run("map tasks", _dispatch_map_tasks)
        steps.run("recurring tasks", recurring.tick)
        steps.run("workflows", flows.tick)
        steps.run("issues and pull requests that begin a workflow", lambda: flow_steps_routes.opened(ctx))
        steps.run("tasks run again at reset and usage-limit holds", runner.dispatch_due)
        steps.run("left-open pull requests", runner.left_open.tick)
        steps.run("races", race_judge.tick)
        steps.run("looks of the helpers", looks.settle)
        steps.run("token usage", ctx.refresh_usage)
        steps.run("machines and alerts", _machines_and_alerts)
        steps.run("Docker engine", docker_watch.tick)
        steps.run("agent-guard", guard_watch.tick)
        steps.run("worktree cleanup", worktree_cleanup.tick)
        steps.run("copies cleanup", lambda: ctx.cleaner.tick(apart=True))
        steps.run("old logs", lambda: old_files.tick(settings.data_dir, cleaning_routes.unfinished(ctx)))
        steps.run("old chats", _tidy_chats)
        steps.run("Learn reminder", ctx.learn_reminder.tick)
        if time.monotonic() - pruned["at"] > 86400:
            pruned["at"] = time.monotonic()
            steps.run("chat checkpoints", lambda: checkpoints.prune([Path(f["path"]) for f in ctx.chat_folders()]))
        if task_inbox is not None:
            steps.run("task inbox", task_inbox.tick)
        if scheduler.enabled:
            steps.run("scheduler", scheduler.tick)
        steps.run("Town Hall schedules", townhall_svc.tick_schedules)
        steps.run("chat sends at reset", lambda: chat_resend.run_due(ctx))
        steps.run("followed pull requests", lambda: pull_watch_routes.tick(ctx))       # HX-67
        steps.run("conversations whose pull request ended", ended.tick)                  # HX-91
        steps.run("dictation", ctx.voice.tidy)                                           # HX-64
        steps.run("projects that follow GitHub", lambda: chat_projects_routes.tick(ctx))
        steps.run("Town Hall orchestration", orchestration.tick)
        # OpenCode Go's usage endpoint and agy's /usage are free to ask: keep
        # those cards fresh even when nobody has the page open (every 5 minutes).
        if settings.opencode_go_key:
            steps.run("OpenCode Go quota", ctx.refresh_go)
        if find_agy():
            steps.run("Gemini quota", ctx.refresh_gemini)

    async def _loop(stopping: asyncio.Event):
        # Check once a minute whether usage or quota refreshes are due; work runs
        # in a thread so HTTP handlers stay responsive.
        first = True
        while not stopping.is_set():
            try:
                if TICK_AT_START or not first:
                    await asyncio.to_thread(_quota_tick)
            except Exception:  # never let the loop die
                logging.getLogger(__name__).exception("Background tick failed")
            first = False
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stopping.wait(), 60)

    def thermal_check():
        hot = models.check_temperature()
        try:
            runner.set_overheated(hot)
        finally:
            if hot:
                models.stop_overheated_models()

    async def thermal_loop(stopping):
        while not stopping.is_set():
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stopping.wait(), THERMAL_CHECK_SECONDS)
            if not stopping.is_set():
                try:
                    await asyncio.to_thread(thermal_check)
                except Exception:
                    logging.getLogger(__name__).exception("GPU temperature check failed")

    @contextlib.asynccontextmanager
    async def serving(_app):
        await asyncio.to_thread(chat_copies.sweep, settings.data_dir)       # HX-39
        await asyncio.to_thread(lambda: project_sources.sweep([r["path"] for r in projects.roots(settings)]))
        ctx.loop = asyncio.get_running_loop()        # AO-08: chat turns and Telegram reach the routes
        await asyncio.to_thread(thermal_check)
        await asyncio.to_thread(runner.dispatch)   # the queue left by the last run
        if telegram_approvals is not None:
            telegram_approvals.start()               # idle until a reminder carries buttons
        keep_awake.start()                           # holds nothing while the switch is off
        keeper.start()                               # HX-76: first, the chats the last stop cut
        threading.Thread(target=sweep_visits, name="web-view-sweep", daemon=True).start()      # HX-119
        stopping = asyncio.Event()
        monitor = asyncio.create_task(thermal_loop(stopping))
        # Background loop keeps token usage and quota cards fresh without blocking pages.
        loop_task = asyncio.create_task(_loop(stopping))
        update_task = None
        if updater.came:
            await asyncio.to_thread(_update_news, "updated")
        if updater.enabled:
            loop = asyncio.get_running_loop()

            def finished(task):
                task_finished(task)
                if updater.reason == "busy" or (task.merged and task.repo.lower() == updater.repo):
                    loop.call_soon_threadsafe(update_requested.set)

            runner.on_finished = finished

            def townhall_ended():
                if updater.reason == "busy":
                    loop.call_soon_threadsafe(update_requested.set)

            townhall_svc.on_session_end = townhall_ended
            keeper.on_quiet = townhall_ended             # HX-76: nor does it wait five minutes after a chat
            update_task = asyncio.create_task(update_loop())
        try:
            yield
        finally:
            stopping.set()
            await monitor
            loop_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await loop_task
        if telegram_approvals is not None:
            await asyncio.to_thread(telegram_approvals.stop)
        await asyncio.to_thread(keep_awake.stop)     # lets the PC sleep again
        await asyncio.to_thread(flows.close)             # HX-80: before what its steps wait for ends
        await asyncio.to_thread(ctx.clones.close_all)    # a clone half made goes
        await asyncio.to_thread(ctx.voice.close)
        await asyncio.to_thread(terminals.close_all)     # nor a dev server of a terminal
        await asyncio.to_thread(web_views.close_all)     # nor the browser behind the web view
        await asyncio.to_thread(keeper.closing)          # HX-76: what each was in the middle of, before they end
        await asyncio.to_thread(agent_chats.close_all)   # no OpenCode left behind
        await asyncio.to_thread(local_harness.close_all)
        await asyncio.to_thread(townhall_svc.stop_all)
        runner.on_finished = task_finished
        townhall_svc.on_session_end = None
        if update_task:
            update_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await update_task

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        with db.held_open(settings.data_dir):        # HX-98
            async with serving(_app):
                yield

    app = FastAPI(title="Baton", version=__version__, docs_url=None, redoc_url=None,
                  lifespan=lifespan)
    app.state.ctx = ctx
    templates.env.globals["inbox_new"] = lambda: inbox_routes.fresh(ctx)      # HX-127: the dot of its place
    templates.env.globals["is_new"] = lambda key, at: marks.seen(settings.data_dir).new(key, at or 0)
    app.state.quota_tick = _quota_tick   # the minute tick, so tests can run it once
    app.state.agent_chats = agent_chats
    app.state.local_harness = local_harness
    app.state.task_inbox = task_inbox
    # TL-01: a browser that meets a refusal gets a page of Huo's, not {"detail": ...}.
    error_pages.install(app)
    mimetypes.add_type("text/javascript", ".mjs")    # Windows' registry may say otherwise
    mimetypes.add_type("image/webp", ".webp")
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    # Text responses travel compressed (CSS and JS shrink ~4x); compresslevel=5 cuts CPU
    # ~3x vs level 9 with <2% size difference. Starlette leaves SSE streams uncompressed.
    app.state.streams = Streams()               # HX-131: `__main__._server` ends them
    app.add_middleware(EndsStreams, streams=app.state.streams)
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)

    _version_q = f"v={static_v}".encode("ascii")
    _build = templates.env.globals["build_id"].encode("ascii")

    # The style sheets ask for the agents' marks with no version, on every page: a day without asking again (HX-135).
    _AGENT_MARKS = {f"/static/{name}.svg" for name in ("anthropic", "gemini", "openai", "opencode")}

    class _StaticCacheAndMarkerMiddleware:
        """Pure-ASGI middleware: adds X-Huo: 1 (GN-118), X-Huo-Build (TL-03) and immutable Cache-Control on
        versioned static assets and self-hosted fonts without BaseHTTPMiddleware overhead."""

        def __init__(self, asgi_app):
            self.app = asgi_app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return
            path = scope.get("path", "")
            is_static = path.startswith("/static/")
            is_font = path.startswith("/static/fonts/")
            qs = scope.get("query_string", b"")
            is_versioned = is_font or (_version_q in qs.split(b"&") if is_static and qs else False)
            is_mark = path in _AGENT_MARKS

            async def _send(message):
                if message["type"] == "http.response.start":
                    headers = list(message.get("headers") or [])
                    headers.append((b"x-huo", b"1"))
                    headers.append((b"x-huo-build", _build))   # TL-03
                    if not is_static:
                        # GN-214: no other site may show Huo in a frame, where a press could be
                        # stolen. An answer with a policy of its own (a Learn widget) keeps it.
                        headers.append((b"x-frame-options", b"SAMEORIGIN"))
                        if not any(h[0].lower() == b"content-security-policy" for h in headers):
                            headers.append((b"content-security-policy", b"frame-ancestors 'self'"))
                    if is_static and message.get("status") in (200, 304):       # 304 renews what the browser keeps
                        cc = (b"public, max-age=31536000, immutable" if is_versioned
                              else b"public, max-age=86400" if is_mark else b"no-cache")
                        headers = [h for h in headers if h[0].lower() != b"cache-control"]
                        headers.append((b"cache-control", cc))
                    message = {**message, "headers": headers}
                await send(message)

            await self.app(scope, receive, _send)

    app.add_middleware(_StaticCacheAndMarkerMiddleware)

    @app.middleware("http")
    async def require_auth(request: Request, answer):
        async def call_next(request: Request) -> Response:
            try:
                return await answer(request)
            except RuntimeError:           # Starlette's "No response returned."
                if await request.is_disconnected():
                    return Response(status_code=499)       # a page that was reloaded or closed: nobody is there, nothing failed
                raise
        if not auth_enabled:
            return await call_next(request)
        path = request.url.path
        # Machine heartbeats authenticate strictly with their own per-machine Bearer token.
        if path == "/api/machines/heartbeat" and request.method == "POST":
            return await call_next(request)
        # HX-79: the address of a recurring template asks for the secret of that one (routes/hooks.py).
        if request.method == "POST" and hooks.ADDRESS.fullmatch(path):
            return await call_next(request)
        # GN-205: anything else that carries a Bearer token is judged by the API tokens
        # alone: GET on the status endpoints, or the conversations for another agent (HX-78),
        # each with its own kind of token, and 401 for every other request (public pages
        # included, never the login redirect: it is a program).
        bearer_scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
        if bearer_scheme.lower() == "bearer":
            scopes = api_tokens.scopes_for(request.method, path)
            if scopes and await asyncio.to_thread(read_tokens.verify, bearer.strip(), scopes):
                return await call_next(request)
            return JSONResponse({"detail": "Authentication required."}, status_code=401)
        if (path in ("/healthz", "/manifest.webmanifest", "/sw.js") or path.startswith("/static/")) and request.method in ("GET", "HEAD"):
            return await call_next(request)
        if path == "/login" and request.method in ("GET", "HEAD", "POST"):
            return await call_next(request)
        if path == "/pair" and request.method in ("GET", "HEAD", "POST"):        # HX-77: it asks for a code of its own
            return await call_next(request)
        session = ctx.read_session(request)
        if session is not None:
            if only_looks(session.device):          # HX-93
                if not may_look(request.method, path):
                    return error_pages.refused(request, 403, t["dv_looks_no"])
                request.state.looks = True
            response = await call_next(request)
            # TL-06: a used cookie with under 15 days left gets a fresh one (same
            # generation and first sign-in). Public paths and Bearer requests
            # returned above, so they never renew a session. Not when the route
            # itself set or deleted the cookie (/logout, "Sign out every other
            # device"), nor when the generation changed meanwhile: renewing then
            # would undo the sign-out.
            cookie_prefix = f"{COOKIE_NAME}=".encode("ascii")
            route_set_cookie = any(
                name.lower() == b"set-cookie" and value.lstrip().startswith(cookie_prefix)
                for name, value in response.raw_headers)
            renewed = None
            if not route_set_cookie and session.generation == session_generation.value:
                renewed = renew_session_token(session, access_key)
            if renewed is not None:
                ctx.set_session_cookie(request, response, token=renewed[0], max_age=renewed[1])
            return response
        if request.method in ("GET", "HEAD") and not path.startswith("/api/"):
            target = path + (f"?{request.url.query}" if request.url.query else "")
            return RedirectResponse(f"/login?next={quote(safe_next_path(target), safe='/?=&')}", status_code=303)
        return JSONResponse({"detail": "Authentication required."}, status_code=401)

    register_routes(app)
    app.add_middleware(PerDevice)      # HX-93: the last one is the first to see a request
    return app
