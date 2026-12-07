"""``baton check``: validate a STATUS.md the way the task queue reads it (GN-171).

``status.parse`` is lenient on purpose: the hub must render any hand-edited file.
The queue is not: before it starts a map run it parses ``## Next`` with
``task_map.execution_items`` and, on any error, waits ("Waiting for a valid
checklist") for every map run of the project. So ``baton check`` runs the same
strict parser with the same archive, and a map the queue would refuse fails here
first, in the agent's worktree or in CI.

With a base git ref it also reports an unchecked task on the base that is now
neither in STATUS.md nor in ``docs/tasks-done.md``: a run that deleted its own
line (GN-134) breaks nothing the parser can see when no task waits for it.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .status import TASKS_ARCHIVE, archived_tasks, uses_archive
from .task_map import _find_next_span, execution_items, next_markdown, parse_status_map

_ID = r"[A-Z][A-Z0-9]{0,3}-\d{1,4}"
_OPEN_TASK = re.compile(rf"^[-*+]\s+\[ \]\s+\[({_ID})\]", re.M)
_ANY_TASK = re.compile(rf"^[-*+]\s+\[[ xX]\]\s+\[({_ID})\]", re.M)
_SECTION_LINE = re.compile(r"\bLine (\d+):")


def read_archive(path: Path) -> str:
    """Text of ``docs/tasks-done.md`` next to ``path``, or "" when there is none."""
    archive = path.parent / TASKS_ARCHIVE
    return archive.read_text(encoding="utf-8") if archive.is_file() else ""


def next_section(source: str) -> str:
    """The ``## Next`` body only, so IDs quoted in the log or decisions never count."""
    span = _find_next_span(source)
    if span is None:
        return ""
    _, start, end, _ = span
    return "\n".join(source.splitlines()[start:end])


def _file_lines(message: str, source: str) -> str:
    """The parser counts lines from the ``## Next`` heading; say the file's line instead."""
    span = _find_next_span(source)
    if span is None:
        return message
    body_start = span[1]
    # In the parsed section, line 1 is the heading and line 2 is the file's line body_start + 1.
    return _SECTION_LINE.sub(lambda m: f"Line {body_start + int(m.group(1)) - 1}:", message)


def map_problems(source: str, owner_tag: str, archive: str) -> list[str]:
    """The error the queue would give for this map, if any.

    A plain checklist (no task IDs, groups or ``after:``) is not a task map: the
    queue never runs it, so it is not held to the map's rules."""
    archived: frozenset[str] = frozenset()
    if uses_archive(source):              # the queue reads the archive only when STATUS.md links it
        archived = archived_tasks(archive)[0]
    if not parse_status_map(next_markdown(source), owner_tag=owner_tag, archived=archived).enabled:
        return []
    try:
        execution_items(source, owner_tag, archived)
    except ValueError as exc:
        return [f"task map: {_file_lines(str(exc), source)} The queue waits until this is fixed."]
    return []


def vanished_tasks(base_source: str, source: str, archive: str) -> list[str]:
    """IDs unchecked on the base that are now neither in ``## Next`` nor archived."""
    kept = set(_ANY_TASK.findall(next_section(source))) | set(archived_tasks(archive)[0])
    return [tid for tid in _OPEN_TASK.findall(next_section(base_source)) if tid not in kept]


def base_source(path: Path, ref: str) -> str | None:
    """The file as it is on ``ref``; None when it does not exist there yet.

    Raises ValueError when ``ref`` is not a commit git knows."""
    if not ref or ref.startswith("-"):
        raise ValueError(f"not a git ref: {ref!r}")
    folder = path.resolve().parent

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=folder, capture_output=True, timeout=30,
                              encoding="utf-8", errors="replace")

    if git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode:
        raise ValueError(f"git does not know the ref {ref!r} (fetch it first)")
    shown = git("show", f"{ref}:./{path.name}")
    return shown.stdout if shown.returncode == 0 else None


def base_problems(path: Path, source: str, archive: str, ref: str) -> list[str]:
    try:
        old = base_source(path, ref)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        return [f"--base: {exc}"]
    if old is None:
        return []
    return [f"unchecked task {tid} on {ref} is gone: tick it (`- [x] [{tid}] YYYY-MM-DD Obsolete: reason`) "
            f"instead of deleting it, or archive it in {TASKS_ARCHIVE}"
            for tid in vanished_tasks(old, source, archive)]
