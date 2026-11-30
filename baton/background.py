"""Run background work as independent steps that report their failures.

The minute tick refreshes usage, evaluates alerts, runs the scheduler and the
Town Hall schedules. They used to share one ``try`` whose ``except`` did
nothing, so one failing step skipped the rest and left no trace.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import traceback
from typing import Callable, Iterable


def secret_values(settings) -> list[str]:
    """Configured secrets, so they can be removed from anything that is logged."""
    values = [getattr(settings, f.name, "") for f in dataclasses.fields(settings) if not f.repr]
    # The GitHub token is shown (repr) as a field on purpose elsewhere, but it is a
    # secret too, and it may come from `gh auth token` rather than the environment.
    values.append(getattr(settings, "github_token", ""))
    values += [os.environ.get(name, "") for name in ("GITHUB_TOKEN", "GH_TOKEN", "GITHUB_PAT")]
    return [v for v in values if isinstance(v, str) and len(v) >= 6]


class Steps:
    """Run named steps one by one; a failure is logged and the next step still runs."""

    def __init__(self, log: logging.Logger, secrets: Iterable[str] = ()):
        self._log = log
        self._secrets = [s for s in secrets if s]
        self._failing: dict[str, str] = {}

    def _clean(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    def run(self, name: str, step: Callable[[], object]) -> bool:
        try:
            step()
        except Exception as exc:
            seen = f"{type(exc).__name__}: {exc}"
            # The tick repeats every minute: write the same failure once, not 1,440 times a day.
            if self._failing.get(name) != seen:
                self._failing[name] = seen
                self._log.error("Background step '%s' failed\n%s", name,
                                self._clean("".join(traceback.format_exception(exc))).rstrip())
            return False
        if self._failing.pop(name, None) is not None:
            self._log.info("Background step '%s' works again", name)
        return True

    def failing(self) -> dict[str, str]:
        """Steps whose last run failed, with the error (secrets removed)."""
        return {name: self._clean(seen) for name, seen in self._failing.items()}
