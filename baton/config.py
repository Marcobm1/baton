"""Settings, read from environment variables (and an optional .env file)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


def read_dotenv(path: Path) -> dict[str, str]:
    """What a .env file says now: KEY=VALUE lines, the last one of each name."""
    entries: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value and value[0] in "\"'":
            value = value[1:].split(value[0], 1)[0]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key := key.strip():
            entries[key] = value
    return entries


def _load_dotenv(path: Path, only: str | None = None) -> bool:
    """Minimal .env loader: later lines in .env win, real env vars never overridden."""
    if not path.is_file():
        return False
    for key, value in read_dotenv(path).items():
        if only is None or key == only:
            os.environ.setdefault(key, value)
    return True


def configured_data_dir() -> Path:
    _load_dotenv(Path(os.environ.get("BATON_ENV_FILE", ".env")), only="BATON_DATA_DIR")
    return Path(os.environ.get("BATON_DATA_DIR") or Path.home() / ".baton")


def configured_learning_dir() -> str:
    """BATON_LEARNING_DIR (env or .env) without building the whole Settings, which
    would also ask the GitHub CLI for a token. Empty = the Learn section is off."""
    _load_dotenv(Path(os.environ.get("BATON_ENV_FILE", ".env")), only="BATON_LEARNING_DIR")
    return os.environ.get("BATON_LEARNING_DIR", "").strip().strip('"')


def _csv(name: str) -> list[str]:
    return [x.strip() for x in os.environ.get(name, "").split(",") if x.strip()]


def parse_work_folders(raw: str) -> list[tuple[str, str]]:
    """`Name=Path;Name=Path` -> [(name, path)]. Folders outside any repository where
    the owner lets agents work. A bare path takes its last part as the name."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for part in (raw or "").split(";"):
        part = part.strip()
        if not part:
            continue
        # Split on the first "=" only when what is before it is not part of a path.
        name, sep, path = part.partition("=")
        if not sep or any(ch in name for ch in "\\/:"):
            name, path = "", part
        name, path = name.strip(), path.strip().strip('"')
        if not path:
            continue
        name = name or re.split(r"[\\/]", path.rstrip("\\/"))[-1] or path
        slug = work_folder_slug(name)
        if slug and slug not in seen:
            seen.add(slug)
            out.append((name, path))
    return out


def work_folder_slug(name: str) -> str:
    """Lower-case letters, digits and dashes: the part of the key the browser sends."""
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:40]


def _gh_cli_token() -> str:
    """Use the GitHub CLI's login if no token is configured (local use only)."""
    if not shutil.which("gh"):
        return ""
    try:
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def gh_installed() -> bool:
    return bool(shutil.which("gh"))


DEFAULT_TITLE = "Huo"


@dataclass
class Settings:
    github_token: str = ""
    token_source: str = "none"
    owner: str = ""
    repos: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    include_forks: bool = False
    cache_seconds: int = 300
    stale_days: int = 1
    data_dir: Path = Path.home() / ".baton"
    codex_home: Path = Path.home() / ".codex"
    lang: str = "en"
    title: str = DEFAULT_TITLE
    ping_claude_minutes: int = 0
    ping_codex_minutes: int = 0
    ping_hours: str = ""
    ping_model: str = "haiku"
    local_root: str = ""
    local_paths: str = ""
    task_timeout_minutes: int = 60
    # AO-14: stop a local task's agent after this many agent-guard refusals of the
    # same rule in a row, or in all during one run (0 = that limit is off).
    guard_stop_in_a_row: int = 3
    guard_stop_in_all: int = 10
    local_model: str = ""
    local_provider: str = "ollama"
    git_name: str = "Baton"
    git_email: str = "baton@localhost"
    cloud_tasks: bool = True
    self_update: bool = True
    auto_merge: bool = True          # local tasks: merge the PR when tests pass / review allows
    max_parallel: int = 3            # local tasks running at once on this computer
    # Model and reasoning effort Claude Code uses when it reviews OpenCode and
    # local-AI work before merging (empty = the CLI's own default).
    review_claude_model: str = "opus"
    review_claude_effort: str = "medium"
    # LE-24: model and effort of the helper on a part's page in Learn (empty model = no helper).
    learn_help_model: str = "claude-sonnet-5-6"
    learn_help_effort: str = "low"
    # LE-26: model and effort his readings are explained with, until he chooses others on the page.
    learn_read_model: str = "opus"
    learn_read_effort: str = "high"
    # Checklist prefix for owner-only actions in STATUS.md (e.g. "(Owner)").
    owner_tag: str = "(Owner)"
    # Scratch folder offered by the Agents chat next to the local repositories.
    chat_scratch: str = ""
    # Folders outside any repository where agents may work (BATON_WORK_FOLDERS), as (name, path).
    work_folders: list[tuple[str, str]] = field(default_factory=list)
    # The local AI's own folder (BATON_LOCAL_AI_FOLDER): there a local model's
    # write_file and run_command run without asking. Empty = no such folder.
    local_ai_folder: str = ""
    # Learn section (LE-01): course folder Baton only reads. Empty = no Learn section.
    learning_dir: str = ""
    # Windows Task Scheduler name restarted after native self-updates.
    scheduled_task: str = "Baton"
    claude_home: Path = Path.home() / ".claude"
    opencode_db: Path = Path.home() / ".local" / "share" / "opencode" / "opencode.db"
    # Optional, typed by you in .env. Used only to read your OpenCode Go usage
    # from opencode.ai; never shown, logged or stored anywhere else.
    opencode_go_key: str = field(default="", repr=False)
    # Optional access key to protect the web UI and API against local privilege
    # escalation on 127.0.0.1. Stripped from all agent subprocesses by agent_env().
    access_key: str = field(default="", repr=False)
    terminal: bool = True        # HX-23: terminals in the chat; they also need access_key
    # Docker image used for isolated Agents chat ("All permissions" mode).
    sandbox_image: str = "baton-opencode-sandbox:latest"
    agents_sandbox_image: str = "baton-agents-sandbox:latest"
    # Optional mobile notifications (Telegram Bot and/or generic Webhook/ntfy).
    # All BATON_* vars are stripped from agent subprocesses by agent_env().
    telegram_bot_token: str = field(default="", repr=False)
    telegram_chat_id: str = ""
    alert_webhook_url: str = field(default="", repr=False)
    notify_tasks: bool = True
    # Allow once / Deny buttons on Telegram approval reminders, read by long polling (GN-139).
    telegram_approvals: bool = True
    # Alert (on /machines and Telegram) when Docker Desktop is down or crashed (GN-103).
    docker_watch: bool = True
    # Run `baton guard audit` every 10 minutes and alert on what agent-guard refused (GN-194).
    guard_watch: bool = True
    # GN-202 task inbox: open issues of this repository carrying `inbox_label` become
    # tasks once the owner presses Allow on Telegram. Empty = off.
    inbox_repo: str = ""
    inbox_label: str = "huo-task"
    # GitHub logins whose issues are read (lower case); empty = the inbox repo's owner.
    inbox_authors: list[str] = field(default_factory=list)
    # Repository a task goes to when its issue names none ("" = the inbox repo itself).
    inbox_target: str = ""
    # Agent, model and effort for inbox tasks: opencode, local, or claude-code (only
    # in its restricted `auto` mode, GN-206). The effort is used by Claude Code only.
    inbox_agent: str = "opencode"
    inbox_model: str = ""
    inbox_effort: str = "medium"
    # Address that opens Baton from the phone (e.g. the Tailscale Serve HTTPS
    # URL), used for links in notifications. Empty = http://127.0.0.1:8787.
    public_url: str = ""
    # Optional SearXNG-compatible JSON search URL or API keys for local chat harness
    # (all BATON_* vars are stripped from agent subprocesses by agent_env()).
    search_url: str = ""
    brave_api_key: str = field(default="", repr=False)
    tavily_api_key: str = field(default="", repr=False)
    # Optional comma-separated OpenCode model IDs excluded from Town Hall consensus guest voting
    # (e.g. region-restricted OpenCode Go models such as opencode-go/deepseek-v4-pro).
    townhall_guest_exclude: list[str] = field(default_factory=list)
    # Town Hall orchestration (HU-03): mandates that change files (write, delete,
    # commit, PR) stay locked until the HU-04 audit; BATON_ORCHESTRATION_WRITES=1 unlocks them.
    orchestration_writes: bool = False
    # HU-08 quota rules for orchestration attempts, in % of the provider's 5-hour
    # window: never start one that would leave less than the floor, and reserve
    # this much per allowed turn (the declared worst case of one turn).
    orchestration_quota_floor: int = 25
    orchestration_quota_per_turn: int = 1
    env_file: str = ""

    def look_again(self) -> None:
        """HX-89: the login of the GitHub CLI as it is now: he may have signed in since Huo started. A token he
        gave by name stays."""
        if self.token_source != "GITHUB_TOKEN" and os.environ.get("BATON_USE_GH_CLI", "1") != "0":
            self.github_token = _gh_cli_token()
            self.token_source = "gh auth token" if self.github_token else "none"

    @classmethod
    def from_env(cls) -> "Settings":
        from .project_detail import normalize_owner_tag

        env_path = Path(os.environ.get("BATON_ENV_FILE", ".env"))
        loaded_env = str(env_path.resolve()) if _load_dotenv(env_path) else ""
        token = os.environ.get("GITHUB_TOKEN", "").strip()
        source = "GITHUB_TOKEN" if token else "none"
        if not token and os.environ.get("BATON_USE_GH_CLI", "1") != "0":
            token = _gh_cli_token()
            source = "gh auth token" if token else "none"
        codex_home = os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
        return cls(
            github_token=token,
            token_source=source,
            owner=os.environ.get("BATON_OWNER", "").strip(),
            repos=_csv("BATON_REPOS"),
            exclude=[x.lower() for x in _csv("BATON_EXCLUDE")],
            include_forks=os.environ.get("BATON_INCLUDE_FORKS", "0") == "1",
            cache_seconds=int(os.environ.get("BATON_CACHE_SECONDS", "300")),
            stale_days=int(os.environ.get("BATON_STALE_DAYS", "1")),
            data_dir=Path(os.environ.get("BATON_DATA_DIR") or Path.home() / ".baton"),
            codex_home=Path(codex_home),
            lang=os.environ.get("BATON_LANG", "en").strip().lower()[:2] or "en",
            title=os.environ.get("BATON_TITLE", DEFAULT_TITLE).strip() or DEFAULT_TITLE,
            ping_claude_minutes=int(os.environ.get("BATON_PING_CLAUDE_MINUTES", "0") or 0),
            ping_codex_minutes=int(os.environ.get("BATON_PING_CODEX_MINUTES", "0") or 0),
            ping_hours=os.environ.get("BATON_PING_HOURS", ""),
            ping_model=os.environ.get("BATON_PING_MODEL", "haiku"),
            local_root=os.environ.get("BATON_LOCAL_ROOT", ""),
            local_paths=os.environ.get("BATON_LOCAL_PATHS", ""),
            task_timeout_minutes=int(os.environ.get("BATON_TASK_TIMEOUT_MINUTES", "60") or 60),
            guard_stop_in_a_row=max(0, int(os.environ.get("BATON_GUARD_STOP_IN_A_ROW", "3") or 3)),
            guard_stop_in_all=max(0, int(os.environ.get("BATON_GUARD_STOP_IN_ALL", "10") or 10)),
            local_model=os.environ.get("BATON_LOCAL_MODEL", ""),
            local_provider=os.environ.get("BATON_LOCAL_PROVIDER", "ollama"),
            git_name=os.environ.get("BATON_GIT_NAME", "Baton"),
            git_email=os.environ.get("BATON_GIT_EMAIL", "baton@localhost"),
            cloud_tasks=os.environ.get("BATON_CLOUD_TASKS", "1") != "0",
            self_update=os.environ.get("BATON_SELF_UPDATE", "1") != "0",
            auto_merge=os.environ.get("BATON_AUTO_MERGE", "1") != "0",
            max_parallel=max(1, int(os.environ.get("BATON_MAX_PARALLEL", "3") or 3)),
            review_claude_model=os.environ.get("BATON_REVIEW_CLAUDE_MODEL", "opus").strip(),
            review_claude_effort=os.environ.get("BATON_REVIEW_CLAUDE_EFFORT", "medium").strip().lower(),
            learn_help_model=os.environ.get("BATON_LEARN_HELP_MODEL", "claude-sonnet-5-6").strip(),
            learn_help_effort=os.environ.get("BATON_LEARN_HELP_EFFORT", "low").strip().lower(),
            learn_read_model=os.environ.get("BATON_LEARN_READ_MODEL", "opus").strip(),
            learn_read_effort=os.environ.get("BATON_LEARN_READ_EFFORT", "high").strip().lower(),
            owner_tag=normalize_owner_tag(os.environ.get("BATON_OWNER_TAG", "")),
            chat_scratch=os.environ.get("BATON_CHAT_SCRATCH", "").strip(),
            work_folders=parse_work_folders(os.environ.get("BATON_WORK_FOLDERS", "")),
            local_ai_folder=os.environ.get("BATON_LOCAL_AI_FOLDER", "").strip().strip('"'),
            learning_dir=os.environ.get("BATON_LEARNING_DIR", "").strip().strip('"'),
            scheduled_task=os.environ.get("BATON_SCHEDULED_TASK", "Baton").strip() or "Baton",
            claude_home=Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"),
            opencode_db=Path(os.environ.get("BATON_OPENCODE_DB")
                             or Path.home() / ".local" / "share" / "opencode" / "opencode.db"),
            opencode_go_key=os.environ.get("BATON_OPENCODE_GO_KEY", "").strip(),
            access_key=os.environ.get("BATON_ACCESS_KEY", "").strip(),
            terminal=os.environ.get("BATON_TERMINAL", "1") != "0",
            sandbox_image=os.environ.get("BATON_SANDBOX_IMAGE", "baton-opencode-sandbox:latest").strip(),
            agents_sandbox_image=os.environ.get("BATON_AGENTS_SANDBOX_IMAGE", "baton-agents-sandbox:latest").strip(),
            telegram_bot_token=os.environ.get("BATON_TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.environ.get("BATON_TELEGRAM_CHAT_ID", "").strip(),
            alert_webhook_url=os.environ.get("BATON_ALERT_WEBHOOK_URL", "").strip(),
            notify_tasks=os.environ.get("BATON_NOTIFY_TASKS", "1") != "0",
            telegram_approvals=os.environ.get("BATON_TELEGRAM_APPROVALS", "1") != "0",
            docker_watch=os.environ.get("BATON_DOCKER_WATCH", "1") != "0",
            guard_watch=os.environ.get("BATON_GUARD_WATCH", "1") != "0",
            inbox_repo=os.environ.get("BATON_INBOX_REPO", "").strip(),
            inbox_label=os.environ.get("BATON_INBOX_LABEL", "").strip() or "huo-task",
            inbox_authors=[x.lower() for x in _csv("BATON_INBOX_AUTHORS")],
            inbox_target=os.environ.get("BATON_INBOX_TARGET_REPO", "").strip(),
            inbox_agent=os.environ.get("BATON_INBOX_AGENT", "").strip().lower() or "opencode",
            inbox_model=os.environ.get("BATON_INBOX_MODEL", "").strip(),
            inbox_effort=os.environ.get("BATON_INBOX_EFFORT", "").strip().lower() or "medium",
            public_url=os.environ.get("BATON_PUBLIC_URL", "").strip(),
            search_url=os.environ.get("BATON_SEARCH_URL", "").strip(),
            brave_api_key=os.environ.get("BATON_BRAVE_API_KEY", "").strip(),
            tavily_api_key=os.environ.get("BATON_TAVILY_API_KEY", "").strip(),
            townhall_guest_exclude=[x.lower() for x in _csv("BATON_TOWNHALL_GUEST_EXCLUDE")],
            orchestration_writes=os.environ.get("BATON_ORCHESTRATION_WRITES", "0") == "1",
            orchestration_quota_floor=int(os.environ.get("BATON_ORCHESTRATION_QUOTA_FLOOR", "25") or 25),
            orchestration_quota_per_turn=int(os.environ.get("BATON_ORCHESTRATION_QUOTA_PER_TURN", "1") or 1),
            env_file=loaded_env,
        )
