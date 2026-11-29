"""What changed in a folder that is not a repository (GN-63).

A task in a repository leaves a diff and a pull request. A task in a work
folder leaves neither, so Baton records the one thing it can without git: which
files appeared, changed or went away while the agent ran. It compares names,
sizes and modification times taken before and after. It never reads a file's
contents and cannot bring anything back.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# Folders whose contents change all the time or are huge, and say nothing about a task.
SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", ".cache", ".baton-artifacts"})
MAX_FILES = 200_000      # beyond this the record is marked incomplete instead of taking minutes
MAX_SECONDS = 30.0
MAX_LISTED = 200         # paths written to the task log; the counts are always complete

Snapshot = dict[str, tuple[int, int]]   # relative path -> (size, modification time in ns)


def snapshot(root: Path, *, max_files: int = MAX_FILES, max_seconds: float = MAX_SECONDS) -> tuple[Snapshot, bool]:
    """Every file under `root` with its size and time. The flag says whether the walk was complete."""
    files: Snapshot = {}
    deadline = time.monotonic() + max_seconds
    base = str(root)
    for folder, dirs, names in os.walk(base, followlinks=False):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            path = os.path.join(folder, name)
            try:
                info = os.stat(path, follow_symlinks=False)
            except OSError:
                continue   # gone or unreadable between listing and stat: not part of the picture
            files[os.path.relpath(path, base).replace(os.sep, "/")] = (info.st_size, info.st_mtime_ns)
            if len(files) >= max_files:
                return files, False
        if time.monotonic() > deadline:
            return files, False
    return files, True


def compare(before: Snapshot, after: Snapshot) -> dict[str, list[str]]:
    return {
        "created": sorted(p for p in after if p not in before),
        "modified": sorted(p for p in after if p in before and after[p] != before[p]),
        "deleted": sorted(p for p in before if p not in after),
    }


def describe(changes: dict[str, list[str]], *, complete: bool) -> tuple[str, list[str]]:
    """One line for the task's message, and the lines for its log."""
    if not complete:
        # Two partial listings stop at different files, so comparing them would
        # report changes that never happened. Say so instead of guessing.
        headline = "not recorded: the folder is too large to list in time"
        return headline, [f"== Files changed in the folder: {headline}"]
    counts = {kind: len(paths) for kind, paths in changes.items()}
    total = sum(counts.values())
    headline = (f"{counts['created']} created, {counts['modified']} modified, {counts['deleted']} deleted"
                if total else "none")
    lines = [f"== Files changed in the folder: {headline}"]
    listed = 0
    for kind, mark in (("created", "+"), ("modified", "~"), ("deleted", "-")):
        for path in changes[kind]:
            if listed >= MAX_LISTED:
                lines.append(f"   … and {total - listed} more")
                return headline, lines
            lines.append(f"   {mark} {path}")
            listed += 1
    return headline, lines
