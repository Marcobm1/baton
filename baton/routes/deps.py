"""Shared per-application context and request helpers for FastAPI route modules."""

from __future__ import annotations

import hashlib
import logging
import asyncio
import re
import secrets
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, Response
from fastapi.templating import Jinja2Templates

from .. import agent_prefs, chat_copies, next_step, own_settings, projects, quotas, tongue, usage
from ..agent_chat import AgentChats
from ..agents import repo_key
from ..alerts import AlertEngine
from ..auth import (COOKIE_NAME, SESSION_MAX_AGE, LoginRateLimiter, Session, make_session_token,
                    read_session_token)
from ..background import Steps
from ..checkpoints import Checkpoints
from ..devices import Devices
from ..git_lines import GitLines
from ..chat_compare import Compares
from ..chat_history import ChatHistory
from ..chat_titles import Namer
from ..chat_reviewed import Once
from ..config import Settings, work_folder_slug
from ..keys import Keys
from ..live_changes import LiveChanges
from ..local_harness import LocalHarnessManager
from ..chat_notes import Notes
from ..reach import Reach
from ..shift_left import ShiftLeftLog
from ..user_tools import UserTools
from ..machines import MachineStore
from ..models import LocalModels
from ..notify import Notifier
from ..ping import Scheduler, fetch_gemini_quota
from ..provider_status import ProviderStatus
from ..ranking import Ranking
from ..task_store import Task, TaskStore
from ..terminals import Terminals
from ..townhall_bridge import TownHallService
from ..web_view import WebViews
from ..worktree_cleanup import WorktreeCleanup

_log = logging.getLogger(__name__)

# The browser's key for the local AI's own folder (BATON_LOCAL_AI_FOLDER).
LOCAL_AI_KEY = "local-ai"


@dataclass
class AppContext:
    """All per-app services, caches, security tokens, and injectable lookups.

    Stored on ``app.state.ctx`` so every ``create_app()`` instance stays
    completely isolated (no module-level singletons).
    """

    settings: Settings
    hub: Any
    scheduler: Scheduler
    store: TaskStore
    models: LocalModels
    machines: MachineStore
    alerts: AlertEngine
    notifier: Notifier
    agent_chats: AgentChats
    local_harness: LocalHarnessManager
    user_tools: UserTools
    notes: Notes
    shift_left: ShiftLeftLog   # SL: every SHIFT-LEFT line read, in <data dir>/shift-left.json
    chat_history: ChatHistory
    namer: Namer
    checkpoints: Checkpoints
    git_lines: GitLines
    terminals: Terminals
    web_views: WebViews
    townhall: TownHallService
    ranking: Ranking
    runner: Any
    worktree_cleanup: WorktreeCleanup
    updater: Any
    update_view: Any
    background_steps: Steps
    update_requested: asyncio.Event
    templates: Jinja2Templates
    t: Mapping[str, str]                  # the words, in the language of who asks (HX-93)
    devices: Devices                      # signed in, and one more with a QR (HX-77)
    reach: Reach                          # the address the others use
    speak: Callable[[str], None]          # change the language of all of it (HX-75)
    shortcuts: Keys                       # which press is for what (HX-81)
    csrf_token: str
    login_csrf: str
    access_key: str
    auth_enabled: bool
    login_limiter: LoginRateLimiter
    catalog_fn: Callable[[str], dict]
    opencode_models_fn: Callable[[], list[str]]
    find_opencode_fn: Callable[[], str | None]
    find_agy_fn: Callable[[], str | None]
    find_claude_fn: Callable[[], str | None] = lambda: None
    find_codex_fn: Callable[[], str | None] = lambda: None
    # HX-74: a list of models as it is offered: his favourites first, without the hidden ones (but `keep`).
    offer_fn: Callable[..., dict] = lambda agent, models, keep=(): models
    chat_keeper: Any = None      # HX-76: chat_kept.Keeper
    agent_versions: Any = None   # AgentUpdates
    agent_health: Any = None     # AgentHealth (HX-93)
    # GN-126: the same refresh as `baton ping claude|codex`: name -> (ok, message).
    refresh_quota_fn: Callable[[str], tuple[bool, str]] = lambda name: (False, "not available")
    townhall_catalog: tuple | None = None
    orchestration: Any = None   # OrchestrationService (HU-03)
    keep_awake: Any = None      # KeepAwake (GN-153)
    sessions: Any = None        # SessionGeneration (GN-154)
    guard_watch: Any = None     # GuardWatch (GN-194)
    api_tokens: Any = None      # ApiTokenStore (GN-205)
    outside: Any = None         # outside.Outside (HX-78): the limits of what other agents do with the conversations
    learning: Any = None        # learn_pages.CourseCache (LE-02); off when BATON_LEARNING_DIR is unset
    learn_corrector: Any = None  # learn_correct.Corrector (LE-08)
    learn_helper: Any = None     # learn_help.Helper (LE-24): questions about the part he is reading
    learn_log: Any = None        # learn_log.LogReader (LE-26): his readings, explained and kept
    learn_runner: Any = None     # learn_run.LearnRunner (LE-07): python run blocks in the Docker sandbox
    learn_code: Any = None       # learn_code.CodeStore (LE-22): what he wrote in the python check blocks
    learn_order: Any = None      # learn_order.OptionOrder (LE-18): options shown shuffled, stable
    task_checks: Any = None      # task_checks.TaskChecks (TL-15): named checks from the task page
    race_judge: Any = None       # race.Judging (AO-15)
    looks: Any = None            # aide_looks.Looks (HX-110)
    inbox_kept: tuple | None = None      # what `routes/inbox.fresh` counted last (HX-127)
    recurring: Any = None        # recurring.RecurringTasks (TL-16): templates on Tasks > Recurring
    flows: Any = None            # flow_runs.Flows (HX-80): the runs of his workflows
    continue_once: Once = field(default_factory=Once)   # HX-09: one new chat per press of Continue in
    provider_status: ProviderStatus = field(default_factory=ProviderStatus)     # HX-08
    observers: dict = field(default_factory=dict)     # HX-07: task id -> the observer reading its record now
    compares: Compares = field(default_factory=Compares)     # HX-06: two answers, before he chooses
    elsewhere: Any = None       # elsewhere.Elsewhere (HX-92): the files outside the folder he opened to read
    pulls: Any = None           # pulls.Pulls (HX-66): pull requests and issues of every repository
    setups: Any = None          # copy_setup.Setups (HX-90): the copies being prepared
    cleaner: Any = None         # copy_rules.Cleaner (HX-90): the copies that go by themselves
    clones: Any = None          # project_sources.Clones (HX-68)
    voice: Any = None           # voice.Voice (HX-64)
    project_secrets: Any = None     # project_secrets.ProjectSecrets (HX-140): the keys of his projects, for their tasks
    mcp: Any = None             # mcp_servers.McpServers (HX-69): his MCP servers, for the agents of the chats and tasks
    following: Any = None       # project_sources.Following: the projects that keep up with GitHub by themselves
    # AO-08: the server's event loop, so a chat turn or Telegram's poller can run a route's coroutine.
    loop: Any = None
    # LE-09: the one clock of the Learn section (answers, marks, the review queue's "today");
    # tests replace it to move time.
    learn_reminder: Any = None   # learn_reminder.LearnReminder (LE-19): one message a day about the session
    learn_clock: Callable[[], float] = time.time
    usage_at: float = 0.0   # when the last reading of the logs into the history ended (HX-73)
    usage_error: str = ""   # type of the last failure reading token usage; empty when it worked
    usage_ttl: float = 300.0
    _usage_lock: threading.Lock = field(default_factory=threading.Lock)
    _usage_refreshing: bool = False
    task_sse_poll: float = 1.0
    task_sse_keepalive: float = 15.0
    # TL-21: "4 files · +60 −9 so far", read from a running task's worktree while a page watches.
    live_changes: LiveChanges = field(default_factory=LiveChanges)
    go_state: dict = field(default_factory=lambda: {"at": 0.0, "msg": ""})
    _go_lock: threading.Lock = field(default_factory=threading.Lock)
    _go_refreshing: bool = False
    gemini_state: dict = field(default_factory=lambda: {"at": 0.0, "msg": ""})
    _gemini_lock: threading.Lock = field(default_factory=threading.Lock)
    _gemini_refreshing: bool = False

    @property
    def lang(self) -> str:
        """The language of who asks (HX-93). `settings.lang` is Huo's own: that of what it writes by itself."""
        return tongue.now(self.settings.lang)

    @property
    def agent_prefs(self) -> dict[str, Any]:
        """HX-74: what he decided about the agents and their models, read now."""
        return agent_prefs.load(self.settings.data_dir)

    def offered(self, agent: str, *keep: str) -> dict:
        """The models of `agent` for a list, in his order. It may run the agent's program."""
        return self.offer_fn(agent, self.catalog_fn(agent), keep)

    def offered_opencode(self, *keep: str) -> list[str]:
        return list(self.offer_fn("opencode", dict.fromkeys(self.opencode_models_fn(), {}), keep))

    def page(self, request: Request, name: str, nav: str, *, status_code: int = 200, **ctx):
        partial = name in ("tasks.html", "projects.html") and request.headers.get("X-Huo-Live") == "1"
        response = self.templates.TemplateResponse(
            request, name, {"nav": nav, "live_only": partial, **ctx}, status_code=status_code)
        if name in ("tasks.html", "projects.html"):
            response.headers.add_vary_header("X-Huo-Live")
        if partial and status_code == 200:
            # The age in seconds moves by itself and the page counts on from it (ago.js): not a change.
            tag = '"' + hashlib.sha256(re.sub(rb' data-ago="\d+"', b"", response.body)).hexdigest() + '"'
            response.headers["ETag"] = tag
            response.headers["Cache-Control"] = "private, no-store"
            if request.headers.get("If-None-Match") == tag:
                return Response(status_code=304, headers={
                    "ETag": tag, "Vary": "X-Huo-Live", "Cache-Control": "private, no-store"})
        return response

    @staticmethod
    def check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin:
            hosts = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
            if urlparse(origin).netloc not in hosts:
                raise HTTPException(403, "Cross-site request refused.")

    @staticmethod
    def is_https(request: Request) -> bool:
        proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        return request.url.scheme == "https" or proto == "https"

    @property
    def session_generation(self) -> int:
        return self.sessions.value if self.sessions is not None else 0

    def read_session(self, request: Request) -> Session | None:
        """The valid session in this request's cookie, or None. One he signed out is not (HX-77)."""
        session = read_session_token(request.cookies.get(COOKIE_NAME), self.access_key,
                                     generation=self.session_generation)
        if session is None or not self.devices.allows(session.device, request.headers.get("user-agent", ""), issued=session.issued):
            return None
        return session

    def set_session_cookie(self, request: Request, response, *, issued: int | None = None, device: str = "",
                           token: str | None = None, max_age: int = SESSION_MAX_AGE) -> None:
        """Sign this browser in under the current generation.

        By default a new session (first sign-in now, SESSION_MAX_AGE); `issued`
        keeps an earlier first sign-in, and `token` sets a token made elsewhere
        (TL-06 renewal) with its own `max_age`."""
        if token is None:
            token = make_session_token(self.access_key, generation=self.session_generation, issued=issued, device=device)
            max_age = max(1, int(token.split(".")[3]) - int(time.time()))
        response.set_cookie(
            COOKIE_NAME,
            token,
            max_age=max_age,
            httponly=True,
            samesite="strict",
            secure=self.is_https(request),
            path="/",
        )

    @property
    def terminal_ready(self) -> bool:
        """HX-23: a terminal is a shell of this computer, so it needs the access key."""
        return self.auth_enabled and self.settings.terminal

    def check_post(self, request: Request, token: str) -> None:
        if not secrets.compare_digest(token or "", self.csrf_token):
            raise HTTPException(403, self.t["err_token"])
        self.check_origin(request)

    def refresh_usage(self, *, force: bool = False) -> None:
        """Bring the history of tokens up to date with the logs, if it was not a moment ago."""
        if self._start_usage(force):
            self._read_usage()

    def _start_usage(self, force: bool = False) -> bool:
        with self._usage_lock:
            if self._usage_refreshing or not force and time.time() - self.usage_at <= self.usage_ttl:
                return False
            self._usage_refreshing = True
            return True

    def _read_usage(self) -> None:
        """Read what is new, and remember whether it worked, for the Quotas page."""
        try:
            keep = own_settings.get(self.settings.data_dir, "usage_keep")
            usage.collect(self.settings.claude_home, self.settings.codex_home, self.settings.opencode_db,
                          data_dir=self.settings.data_dir, keep_days=None if keep == "always" else int(keep))
            self.usage_error = ""
            self.usage_at = time.time()
        except Exception as exc:
            self.usage_error = type(exc).__name__
            raise
        finally:
            with self._usage_lock:
                self._usage_refreshing = False

    def schedule_usage_refresh(self) -> None:
        """The same behind the page, which never waits for the logs."""
        if not self._start_usage():
            return

        def _worker() -> None:
            try:
                self._read_usage()
            except Exception as exc:
                # The page keeps the last good figures; usage_error says they are old.
                _log.warning("Token usage refresh failed (%s)", type(exc).__name__)

        threading.Thread(target=_worker, daemon=True).start()

    def refresh_go(self) -> str:
        # OpenCode Go's usage endpoint costs nothing: ask at most every 5 minutes in the background.
        with self._go_lock:
            msg = self.go_state["msg"]
            if not self.settings.opencode_go_key or time.time() - self.go_state["at"] <= 300 or self._go_refreshing:
                return msg
            self._go_refreshing = True

        def _worker() -> None:
            try:
                ok, err = quotas.fetch_opencode_go(self.settings.opencode_go_key, self.settings.data_dir)
                with self._go_lock:
                    self.go_state.update(at=time.time(), msg="" if ok else err)
            except Exception as exc:
                _log.warning("OpenCode Go quota refresh failed (%s)", type(exc).__name__)
                with self._go_lock:
                    self.go_state.update(at=time.time(), msg=f"no answer ({type(exc).__name__})")
            finally:
                with self._go_lock:
                    self._go_refreshing = False

        threading.Thread(target=_worker, daemon=True).start()
        return msg

    def refresh_gemini(self) -> str:
        # `agy -p /usage` asks no model (0 tokens): at most every 5 minutes.
        with self._gemini_lock:
            if time.time() - self.gemini_state["at"] <= 300 or self._gemini_refreshing:
                return self.gemini_state["msg"]
            if not self.find_agy_fn():
                return self.gemini_state["msg"]
            self._gemini_refreshing = True
        try:
            ok, msg = fetch_gemini_quota(self.settings.data_dir)
            with self._gemini_lock:
                self.gemini_state.update(at=time.time(), msg="" if ok else msg)
                return self.gemini_state["msg"]
        except Exception as exc:
            with self._gemini_lock:
                self.gemini_state.update(at=time.time(), msg=f"no answer ({type(exc).__name__})")
            raise
        finally:
            with self._gemini_lock:
                self._gemini_refreshing = False

    def schedule_gemini_refresh(self) -> None:
        """Kick off a background Gemini quota refresh if stale and not already running."""
        with self._gemini_lock:
            if time.time() - self.gemini_state["at"] <= 300 or self._gemini_refreshing:
                return
            if not self.find_agy_fn():
                return
            self._gemini_refreshing = True

        def _worker() -> None:
            try:
                ok, msg = fetch_gemini_quota(self.settings.data_dir)
                with self._gemini_lock:
                    self.gemini_state.update(at=time.time(), msg="" if ok else msg)
            except Exception as exc:
                with self._gemini_lock:
                    self.gemini_state.update(at=time.time(), msg=f"no answer ({type(exc).__name__})")
                _log.warning("Gemini quota refresh failed (%s)", type(exc).__name__)
            finally:
                with self._gemini_lock:
                    self._gemini_refreshing = False

        threading.Thread(target=_worker, daemon=True).start()

    def gemini_error(self) -> str:
        """Return cached Gemini quota error immediately without blocking HTTP requests."""
        self.schedule_gemini_refresh()
        with self._gemini_lock:
            return self.gemini_state["msg"]

    def followup_context(self, task: Task) -> str:
        return next_step.followup_context(task, self.store, self.t)

    def work_folders(self) -> list[dict]:
        """Folders outside any repository that the owner listed in BATON_WORK_FOLDERS
        (his Desktop, for example). Only the ones that exist; the key is what the
        browser sends, never a path."""
        out = []
        for name, raw in self.settings.work_folders:
            path = Path(raw).expanduser()
            if path.is_dir():
                out.append({"key": "folder:" + work_folder_slug(name), "name": name, "path": path,
                            "label": f"{name} ({path})", "branch": "", "kind": "folder"})
        return out

    def copy_label(self, repo: str) -> str:
        return f"{repo.removeprefix(projects.LOCAL)} ({self.t['wb_copy_name']})"

    def chat_folders(self) -> list[dict]:
        """Where an agent conversation may work: Baton's local clones, the projects
        he added (HX-68), the scratch folder and the owner's work folders. The browser
        only ever sends one of these keys. One he took out of the lists is `hidden`: it
        is still here, for the conversations that are in it."""
        kept = projects.rows(self.settings.data_dir)
        mine = projects.local(self.settings, kept)
        # One of this computer that got an address on GitHub is one project, not two.
        twice = {str(f["path"]) for f in mine}
        out = [
            {"key": repo, "label": repo, "path": path, "branch": _git_branch(path)}
            for repo, path in sorted(self.runner.repos.all().items())
            if path.is_dir() and str(path) not in twice
        ]
        out.extend({**f, "branch": _git_branch(f["path"])} for f in mine)
        # HX-39: the copies where one conversation works apart, after the folders they came from.
        out.extend({"key": c["key"], "label": self.copy_label(c["repo"]), "path": c["path"],
                    "branch": _git_branch(c["path"]), "kind": "copy", "fork": c["fork"]} for c in chat_copies.every(self.settings.data_dir))
        out.extend(self.work_folders())
        if self.settings.local_ai_folder:
            # The local AI's own folder: a local model writes and runs commands
            # there without asking (the chat harness checks the kind).
            local_ai = Path(self.settings.local_ai_folder).expanduser()
            if local_ai.is_dir():
                out.append({"key": LOCAL_AI_KEY, "label": f"{self.t['lh_local_ai']} ({local_ai})",
                            "path": local_ai, "branch": _git_branch(local_ai), "kind": "local-ai"})
        if self.settings.chat_scratch:
            scratch = Path(self.settings.chat_scratch)
            out.append({
                "key": "scratch",
                "label": f"{self.settings.chat_scratch} ({self.t['ag_scratch']})",
                "path": scratch,
                "branch": _git_branch(scratch) if scratch.is_dir() else "",
            })
        for folder in out:
            own = kept.get(repo_key(folder["key"]))
            if own:
                folder |= {k: own[k] for k in ("name", "hidden") if own[k]}
        return out

    def folder_choices(self) -> list[dict]:
        """The same for a list to choose from: the projects he pinned go first."""
        return projects.arrange(self.chat_folders(), projects.pinned(self.settings.data_dir))


def _git_branch(path: Path) -> str:
    """Read the current git branch (or short detached HEAD SHA) directly from .git/HEAD."""
    dot_git = path / ".git"
    try:
        if dot_git.is_file():
            text = dot_git.read_text(encoding="utf-8", errors="ignore").strip()
            if not text.lower().startswith("gitdir:"):
                return ""
            raw = text.split(":", 1)[1].strip()
            git_dir = Path(raw)
            if not git_dir.is_absolute():
                git_dir = (path / git_dir).resolve()
        elif dot_git.is_dir():
            git_dir = dot_git
        else:
            return ""
        head = (git_dir / "HEAD").read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""
    if head.startswith("ref: refs/heads/"):
        return head[len("ref: refs/heads/"):].strip()
    if head.startswith("ref:"):
        return head.rsplit("/", 1)[-1].strip()
    if len(head) >= 7 and all(c in "0123456789abcdefABCDEF" for c in head[:7]):
        return head[:7]
    return ""


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


CTX = Depends(get_ctx)
