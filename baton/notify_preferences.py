"""Saved notification preferences and local-time quiet hours (GN-117)."""

import re
from dataclasses import dataclass
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

META_KEY = "notify_preferences"
TASK_MODES = ("all", "failures", "off")
DEFAULT_ZONE = "Europe/Madrid"
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_REPO = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")
SUBAGENT_THRESHOLD = 3      # `subagents.DEFAULT_THRESHOLD`; this module stays free of Baton imports
# TL-14: how long a chat approval or question waits for him (minutes); 10 = `PERMISSION_TIMEOUT`.
APPROVAL_MINUTES = (10, 60, 240)


@dataclass(frozen=True)
class NotificationPreferences:
    task_mode: str = "all"
    quiet_enabled: bool = False
    quiet_start: str = "23:00"
    quiet_end: str = "07:30"
    quiet_zone: str = DEFAULT_ZONE
    quiet_failures: bool = False
    muted_repos: str = ""
    chats: bool = True          # one line when a long chat turn, a goal or the usage limit ends (GN-158)
    muted_until: str = ""       # timed mutes, one "owner/repo <unix seconds>" per line (GN-158)
    # GN-228: a second subagent notice when a task runs more than this many at once.
    subagent_threshold: int = SUBAGENT_THRESHOLD
    approval_minutes: int = APPROVAL_MINUTES[0]
    learn: bool = True          # LE-19: once a day, today's session in Learn (only where Learn is set up)
    learn_at: str = "09:00"     # when, in quiet_zone

    def __post_init__(self) -> None:
        if self.task_mode not in TASK_MODES:
            raise ValueError("ntf_invalid_mode")
        if not (_CLOCK.fullmatch(self.quiet_start) and _CLOCK.fullmatch(self.quiet_end)):
            raise ValueError("ntf_invalid_hours")
        if self.quiet_enabled and self.quiet_start == self.quiet_end:
            raise ValueError("ntf_invalid_hours")
        try:
            ZoneInfo(self.quiet_zone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("ntf_invalid_zone") from exc
        if any(not _REPO.fullmatch(repo) for repo in self.muted_repos.split()):
            raise ValueError("ntf_invalid_repos")
        if any(self._timed(line) is None for line in self.muted_until.splitlines() if line.strip()):
            raise ValueError("ntf_invalid_repos")
        if not isinstance(self.chats, bool):
            raise ValueError("ntf_invalid_mode")
        if not isinstance(self.quiet_enabled, bool) or not isinstance(self.quiet_failures, bool):
            raise ValueError("ntf_invalid_hours")
        if (isinstance(self.subagent_threshold, bool) or not isinstance(self.subagent_threshold, int)
                or not 1 <= self.subagent_threshold <= 50):
            raise ValueError("ntf_invalid_threshold")
        if isinstance(self.approval_minutes, bool) or self.approval_minutes not in APPROVAL_MINUTES:
            raise ValueError("ntf_invalid_approval")
        if not isinstance(self.learn, bool) or not _CLOCK.fullmatch(self.learn_at):
            raise ValueError("ntf_invalid_learn")

    @property
    def approval_seconds(self) -> float:
        """How long a new approval waits before it is denied (TL-14)."""
        return float(self.approval_minutes * 60)

    def clock(self, moment: float) -> str:
        """HH:MM of a unix time in his zone, for "Valid until" in a message."""
        return datetime.fromtimestamp(moment, ZoneInfo(self.quiet_zone)).strftime("%H:%M")

    def allows_task(self, status: str, repo: str) -> bool:
        selected = self.task_mode == "all" or (self.task_mode == "failures" and status == "failed")
        return selected and not self.is_muted(repo)

    @staticmethod
    def _timed(line: str) -> tuple[str, float] | None:
        parts = line.split()
        if len(parts) != 2 or not _REPO.fullmatch(parts[0]):
            return None
        try:
            return parts[0].lower(), float(parts[1])
        except ValueError:
            return None

    def timed_mutes(self, now: float | None = None) -> dict[str, float]:
        """Repo -> when its timed mute ends, for the mutes still running."""
        moment = datetime.now().timestamp() if now is None else now
        found = (self._timed(line) for line in self.muted_until.splitlines() if line.strip())
        return {repo: until for repo, until in filter(None, found) if until > moment}

    def is_muted(self, repo: str, now: float | None = None) -> bool:
        repo = repo.lower()
        return repo in self.muted_repos.lower().split() or repo in self.timed_mutes(now)

    def with_mute(self, repo: str, until: float | None, now: float | None = None) -> "NotificationPreferences":
        """A copy with `repo` muted until that time (None lifts it); lapsed mutes are dropped."""
        if not _REPO.fullmatch(repo):
            raise ValueError("ntf_invalid_repos")
        mutes = {r: u for r, u in self.timed_mutes(now).items() if r != repo.lower()}
        if until is not None:
            mutes[repo.lower()] = until
        return replace(self, muted_until="\n".join(f"{r} {u:.0f}" for r, u in sorted(mutes.items())))

    def tomorrow(self, now: datetime | None = None) -> float:
        """Next 08:00 in the quiet-hours zone: "until tomorrow"."""
        zone = ZoneInfo(self.quiet_zone)
        local = datetime.now(zone) if now is None else now.astimezone(zone)
        morning = local.replace(hour=8, minute=0, second=0, microsecond=0)
        if morning <= local:
            morning = (morning.replace(tzinfo=None) + timedelta(days=1)).replace(tzinfo=zone)
        return morning.timestamp()

    def is_quiet(self, now: datetime | None = None) -> bool:
        if not self.quiet_enabled:
            return False
        zone = ZoneInfo(self.quiet_zone)
        local = datetime.now(zone) if now is None else now.astimezone(zone)
        clock = local.strftime("%H:%M")
        # Half-open interval: start is quiet, end is audible. Overnight spans wrap.
        if self.quiet_start > self.quiet_end:
            return clock >= self.quiet_start or clock < self.quiet_end
        return self.quiet_start <= clock < self.quiet_end
