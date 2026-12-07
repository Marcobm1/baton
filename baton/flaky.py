"""Flaky CI tests: the commits whose failed jobs Baton re-ran, and the flakes found (GN-173).

When GitHub's checks fail on a task's commit, Baton re-runs the failed jobs once.
A real failure fails again; a chance failure passes, and is recorded here (with
the test names from the job log's ``FAILED`` lines, else the job name) so that
someone fixes it. The file is ``<data dir>/flaky.json`` (``~/.baton/flaky.json``).
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)

MAX_FLAKES = 100        # newest kept
MAX_RETRIED = 300       # commits remembered as already re-run
MAX_NAMES = 10          # test names kept per flake

# pytest's short summary: "FAILED tests/test_x.py::test_y - AssertionError: ...".
# GitHub prefixes each log line with a timestamp, so the word may not start the line.
_FAILED = re.compile(r"(?:^|\s)FAILED\s+(\S+)")


def failed_tests(log_text: str) -> list[str]:
    """Test names from a job log's ``FAILED`` lines, in order, without repeats."""
    out: list[str] = []
    for line in (log_text or "").splitlines():
        m = _FAILED.search(line)
        if m and m.group(1) not in out:
            out.append(m.group(1)[:200])
            if len(out) >= MAX_NAMES:
                break
    return out


class FlakyLog:
    """``flaky.json``: {"flakes": [newest first], "retried": {"repo@sha": time}}."""

    def __init__(self, data_dir: Path | str):
        self.path = Path(data_dir) / "flaky.json"
        self._lock = threading.Lock()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as exc:
            _log.warning("Could not read %s (%s); starting a new one", self.path.name, type(exc).__name__)
            data = {}
        if not isinstance(data, dict):
            data = {}
        flakes = data.get("flakes")
        retried = data.get("retried")
        return {"flakes": flakes if isinstance(flakes, list) else [],
                "retried": retried if isinstance(retried, dict) else {}}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def _key(repo: str, sha: str) -> str:
        return f"{repo}@{sha}"

    def retried(self, repo: str, sha: str) -> bool:
        """True when Baton already asked GitHub to re-run this commit's failed jobs."""
        with self._lock:
            return self._key(repo, sha) in self._load()["retried"]

    def mark_retried(self, repo: str, sha: str) -> None:
        with self._lock:
            data = self._load()
            data["retried"][self._key(repo, sha)] = time.time()
            if len(data["retried"]) > MAX_RETRIED:
                newest = sorted(data["retried"].items(), key=lambda kv: kv[1], reverse=True)
                data["retried"] = dict(newest[:MAX_RETRIED])
            self._save(data)

    def record(self, repo: str, sha: str, names: list[str], *, task_id: str = "",
               pr_url: str = "") -> dict[str, Any]:
        """Add one flake (the tests or jobs that failed, then passed on the re-run)."""
        entry = {"at": time.time(), "repo": repo, "sha": sha, "names": list(names)[:MAX_NAMES],
                 "task_id": task_id, "pr_url": pr_url}
        with self._lock:
            data = self._load()
            data["flakes"] = [entry, *data["flakes"]][:MAX_FLAKES]
            self._save(data)
        return entry

    def latest(self, n: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            flakes = self._load()["flakes"]
        return [f for f in flakes if isinstance(f, dict)][:n]
