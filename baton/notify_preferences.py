"""Saved notification preferences and local-time quiet hours (GN-117)."""

import re
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

META_KEY = "notify_preferences"
TASK_MODES = ("all", "failures", "off")
DEFAULT_ZONE = "Europe/Madrid"
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
_REPO = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class NotificationPreferences:
    task_mode: str = "all"
    quiet_enabled: bool = False
    quiet_start: str = "23:00"
    quiet_end: str = "07:30"
    quiet_zone: str = DEFAULT_ZONE
    quiet_failures: bool = False
    muted_repos: str = ""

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
        if not isinstance(self.quiet_enabled, bool) or not isinstance(self.quiet_failures, bool):
            raise ValueError("ntf_invalid_hours")

    def allows_task(self, status: str, repo: str) -> bool:
        selected = self.task_mode == "all" or (self.task_mode == "failures" and status == "failed")
        return selected and repo.lower() not in self.muted_repos.lower().split()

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
