"""AO-26: Huo makes a task's map fit before it opens the pull request.

An agent writes its Done and Log lines on ``STATUS.md`` and can push it past the
limits of ``baton check`` (``status.size_warnings``); a repository that tests its
own map then fails CI and the PR stays open. Only ``AGENTS.md`` asked agents to
run ``baton status compact``. So Huo does it himself, in the task's worktree,
after the agent ends and before the commit, and again after his own merge of the
base branch into the task's branch:

- a map that fits is never touched (no empty commit, no rewritten archives);
- a map over the limits is compacted (``status_compact.compact_file``): finished
  tasks, old decisions and old log lines move to the archives next to it;
- a map that still does not fit (``Next`` itself is too long, or a line is over
  the limit) is left as it is with one plain line for the task's page: the PR
  still opens, and the owner decides what leaves the map.

Only maps the task changed are looked at: an untouched map is someone else's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .status import DECISIONS_ARCHIVE, HISTORY_ARCHIVE, MAX_BYTES, TASKS_ARCHIVE, size_warnings
from .status_compact import compact_file

# The maps Baton reads in a repository: the root one and the hub's projects/<x>/STATUS.md.
MAP_PATH = re.compile(r"^(?:projects/[^/]+/)?STATUS\.md$")

_WHERE = {"next": TASKS_ARCHIVE, "decisions": DECISIONS_ARCHIVE,
          "done recently": HISTORY_ARCHIVE, "log": HISTORY_ARCHIVE}
_WHAT = {"next": "finished task", "decisions": "decision",
         "done recently": "Done recently line", "log": "log line"}


@dataclass
class Fit:
    path: str                                           # the map, relative to the worktree
    before: int                                         # bytes
    after: int
    moved: dict[str, int] = field(default_factory=dict)  # section -> entries moved
    written: list[str] = field(default_factory=list)    # files changed, relative to the worktree
    left: list[str] = field(default_factory=list)       # warnings compacting could not fix

    @property
    def fits(self) -> bool:
        return not self.left

    def moved_line(self) -> str:
        """``Compacted STATUS.md (10.3 KB -> 8.1 KB): moved 3 finished tasks to docs/tasks-done.md; ...``"""
        folder = self.path.rpartition("/")[0]
        parts = []
        for key in ("next", "decisions", "done recently", "log"):
            n = self.moved.get(key, 0)
            if n:
                where = f"{folder}/{_WHERE[key]}" if folder else _WHERE[key]
                parts.append(f"{n} {_WHAT[key]}{'s' if n != 1 else ''} to {where}")
        return (f"Compacted {self.path} ({_kb(self.before)} -> {_kb(self.after)}): moved "
                + "; ".join(parts))

    def left_line(self) -> str:
        """The one plain line for the task's page when the map still does not fit."""
        size = f"{_kb(self.after)}, limit {MAX_BYTES // 1000} KB"
        # The section warnings without their advice (compacting is what just ran).
        rest = [w.split(": `baton status compact`")[0].split(": put ")[0]
                for w in self.left if " KB (limit " not in w]
        why = f" ({'; '.join(rest)})" if rest else ""
        return (f"{self.path} still does not fit after compacting: {size}{why}. "
                "The pull request opens anyway: you decide what leaves the map.")

    def lines(self) -> list[str]:
        out = [self.moved_line()] if any(self.moved.values()) else []
        if self.left:
            out.append(self.left_line())
        return out


def _kb(size: int) -> str:
    return f"{size / 1000:.1f} KB"


def maps_in(paths: list[str]) -> list[str]:
    """The maps among a task's changed paths (``/`` separators, as Git prints them)."""
    return sorted({p.replace("\\", "/") for p in paths if MAP_PATH.match(p.replace("\\", "/"))})


def fit(root: Path, rel: str, *, today: str | None = None) -> Fit | None:
    """Compact ``root/rel`` when it fails ``size_warnings``; None when it fits (untouched)."""
    path = root / rel
    if not path.is_file():
        return None                     # the task deleted it
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None                     # not a map Baton can read; the agent's business
    if not size_warnings(text):
        return None
    before = len(text.encode("utf-8"))
    result = compact_file(path, today=today)
    folder = rel.rpartition("/")[0]
    written = []
    if result.changed:
        written = [rel] + [f"{folder}/{name}" if folder else name for name in result.files]
    after_text = result.status if result.changed else text
    return Fit(path=rel, before=before, after=len(after_text.encode("utf-8")),
               moved={k: v for k, v in result.moved.items() if v}, written=written,
               left=size_warnings(after_text))


def fit_all(root: Path, changed: list[str], *, today: str | None = None) -> list[Fit]:
    """``fit`` for every map among ``changed``; only the ones that did not fit come back."""
    return [f for f in (fit(root, rel, today=today) for rel in maps_in(changed)) if f is not None]
