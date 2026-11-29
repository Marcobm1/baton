"""What changed in a folder that is not a repository (GN-63).

A task in a repository leaves a diff and a pull request. A task in a work
folder leaves neither, so Baton records the one thing it can without git: which
files appeared, changed or went away while the agent ran. It compares names,
sizes and modification times taken before and after. It never reads a file's
contents and cannot bring anything back.

A work folder can be a whole Desktop (the first real one held 900,000 files),
so two things keep this cheap:

- The listing uses `os.scandir`, whose entries already carry size and time on
  Windows. Asking the disk again for each file made it ten times slower.
- The "before" picture is kept per directory as a short digest plus the
  compressed listing, and the "after" pass is compared while it is walked
  instead of being stored. A directory whose digest is unchanged costs nothing
  more; only the changed ones are unpacked and compared file by file.
"""

from __future__ import annotations

import hashlib
import os
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

# Folders whose contents change all the time or are huge, and say nothing about a task.
SKIP_DIRS = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__", ".cache", ".baton-artifacts"})
# A Unity project (a folder holding both Assets and ProjectSettings) rebuilds
# these by itself; one project's Library was 740,000 files.
UNITY_CACHES = frozenset({"Library", "Temp", "Logs", "obj"})
MAX_FILES = 2_000_000    # beyond this the record says "not recorded" instead of taking minutes
MAX_SECONDS = 60.0
MAX_LISTED = 200         # paths written to the task log; the counts are always complete
MAX_KEPT = 2_000         # paths kept in memory per kind

Entry = tuple[str, int, int]   # file name, size, modification time in ns


class _TooLarge(Exception):
    pass


@dataclass
class Snapshot:
    """A folder at one moment: for each directory, a digest and its packed listing."""

    dirs: dict[str, tuple[bytes, bytes]] = field(default_factory=dict)
    files: int = 0
    complete: bool = True


@dataclass
class Changes:
    created: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=lambda: {"created": 0, "modified": 0, "deleted": 0})
    complete: bool = True

    def add(self, kind: str, path: str) -> None:
        self.counts[kind] += 1
        kept = getattr(self, kind)
        if len(kept) < MAX_KEPT:
            kept.append(path)

    @property
    def any(self) -> bool:
        return any(self.counts.values())


def _listings(root: Path, max_files: int, max_seconds: float) -> Iterator[tuple[str, list[Entry]]]:
    """Each directory under `root` (relative, with /) and its files. Links are not followed."""
    deadline = time.monotonic() + max_seconds
    stack = [""]
    seen = 0
    while stack:
        rel = stack.pop()
        files: list[Entry] = []
        subdirs: list[str] = []
        try:
            with os.scandir(os.path.join(root, rel) if rel else root) as entries:
                for entry in entries:
                    try:
                        junction = getattr(entry, "is_junction", lambda: False)()
                        if entry.is_dir(follow_symlinks=False) and not junction:
                            subdirs.append(entry.name)
                        else:
                            info = entry.stat(follow_symlinks=False)
                            files.append((entry.name, info.st_size, info.st_mtime_ns))
                    except OSError:
                        continue   # gone or unreadable between listing and stat: not part of the picture
        except OSError:
            continue               # a directory that cannot be opened is left out of both pictures
        unity = "Assets" in subdirs and "ProjectSettings" in subdirs
        for name in subdirs:
            if name not in SKIP_DIRS and not (unity and name in UNITY_CACHES):
                stack.append(f"{rel}/{name}" if rel else name)
        files.sort()
        seen += len(files)
        yield rel, files
        if seen > max_files or time.monotonic() > deadline:
            raise _TooLarge


def _pack(files: list[Entry]) -> tuple[bytes, bytes]:
    raw = "\n".join(f"{name}\t{size}\t{mtime}" for name, size, mtime in files).encode("utf-8", "surrogateescape")
    return hashlib.blake2b(raw, digest_size=16).digest(), zlib.compress(raw, 1)


def _unpack(blob: bytes) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for line in zlib.decompress(blob).decode("utf-8", "surrogateescape").split("\n"):
        if line:
            name, size, mtime = line.rsplit("\t", 2)
            out[name] = (int(size), int(mtime))
    return out


def snapshot(root: Path, *, max_files: int = MAX_FILES, max_seconds: float = MAX_SECONDS) -> Snapshot:
    """The folder as it is now. `complete` is False when it was too large to list."""
    snap = Snapshot()
    try:
        for rel, files in _listings(Path(root), max_files, max_seconds):
            snap.dirs[rel] = _pack(files)
            snap.files += len(files)
    except _TooLarge:
        snap.complete = False
    return snap


def changes_since(before: Snapshot, root: Path, *, max_files: int = MAX_FILES,
                  max_seconds: float = MAX_SECONDS) -> Changes:
    """Walk the folder again and say what differs from `before`."""
    changes = Changes(complete=before.complete)
    if not before.complete:
        return changes          # two partial pictures would report changes that never happened
    seen: set[str] = set()

    def path(rel: str, name: str) -> str:
        return f"{rel}/{name}" if rel else name

    try:
        for rel, files in _listings(Path(root), max_files, max_seconds):
            seen.add(rel)
            old = before.dirs.get(rel)
            digest, _ = _pack(files) if old else (b"", b"")
            if old and old[0] == digest:
                continue
            was = _unpack(old[1]) if old else {}
            for name, size, mtime in files:
                if name not in was:
                    changes.add("created", path(rel, name))
                elif was.pop(name) != (size, mtime):
                    changes.add("modified", path(rel, name))
            for name in sorted(was):                # what is left was there before and is not now
                changes.add("deleted", path(rel, name))
    except _TooLarge:
        return Changes(complete=False)
    for rel in sorted(set(before.dirs) - seen):     # whole directories that went away
        for name in _unpack(before.dirs[rel][1]):
            changes.add("deleted", path(rel, name))
    for kind in ("created", "modified", "deleted"):
        getattr(changes, kind).sort()
    return changes


def describe(changes: Changes) -> tuple[str, list[str]]:
    """One line for the task's message, and the lines for its log."""
    if not changes.complete:
        headline = "not recorded: the folder is too large to list in time"
        return headline, [f"== Files changed in the folder: {headline}"]
    counts = changes.counts
    total = sum(counts.values())
    headline = (f"{counts['created']} created, {counts['modified']} modified, {counts['deleted']} deleted"
                if total else "none")
    lines = [f"== Files changed in the folder: {headline}"]
    listed = 0
    for kind, mark in (("created", "+"), ("modified", "~"), ("deleted", "-")):
        for item in getattr(changes, kind):
            if listed >= MAX_LISTED:
                lines.append(f"   … and {total - listed} more")
                return headline, lines
            lines.append(f"   {mark} {item}")
            listed += 1
    if total > listed:
        lines.append(f"   … and {total - listed} more")
    return headline, lines
