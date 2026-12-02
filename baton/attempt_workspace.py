"""Per-attempt staging for policy-governed Town Hall tasks (HU-08).

A managed worker never runs in the registered folder or in the task worktree
itself. The host copies only the files the task's grants cover into a fresh
staging folder, runs the worker there, lists what changed (every file, hashed),
checks it against the mandate, and only then publishes the accepted changes to
the real target. A rejected, failed or cancelled attempt deletes the staging
folder and leaves the registered inputs exactly as they were.

What is never copied: `.git` (metadata, hooks, remotes), symbolic links (they
could point outside the attempt) and files no grant covers. The copy has a size
limit, so a broad grant on a huge folder is refused instead of filling the disk.

Publication checks the target first: every path it writes or deletes must still
hold what was staged (or still be absent). If the owner changed one of those
files while the attempt ran, nothing is published.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

MAX_FILES = 20_000
MAX_BYTES = 512 * 2**20          # 512 MiB copied per attempt at most
NEVER_COPIED = frozenset({".git"})


class StagingError(RuntimeError):
    """The attempt cannot be staged or published safely; nothing was changed."""


@dataclass
class StagedAttempt:
    """A staging folder and what it held when the worker started."""

    root: Path
    source: Path
    baseline: dict[str, str]                 # relative path -> sha256 of the staged copy
    skipped_links: list[str] = field(default_factory=list)
    not_granted: int = 0


@dataclass
class StagedChanges:
    """Every difference between the staging folder and its baseline."""

    created: list[str]
    modified: list[str]
    deleted: list[str]
    refused: list[str]                       # links or `.git` the worker created (never published)

    @property
    def changed(self) -> list[str]:
        return sorted(self.created + self.modified)

    @property
    def any(self) -> bool:
        return bool(self.created or self.modified or self.deleted or self.refused)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _walk(root: Path):
    """Yield `(relative_posix_path, absolute_path, is_link)` for files under `root`.
    Never follows a link and never enters `.git`."""
    for current, dirs, files in os.walk(root, followlinks=False):
        here = Path(current)
        kept = []
        for name in sorted(dirs):
            full = here / name
            if name in NEVER_COPIED and here == root:
                continue
            if full.is_symlink():
                yield full.relative_to(root).as_posix(), full, True
                continue
            kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            full = here / name
            yield full.relative_to(root).as_posix(), full, full.is_symlink()


def stage(source: Path, parent: Path, include: Callable[[str], bool], *,
          max_files: int | None = None, max_bytes: int | None = None) -> StagedAttempt:
    """Copy the granted files of `source` into a new folder under `parent`."""
    max_files = MAX_FILES if max_files is None else max_files
    max_bytes = MAX_BYTES if max_bytes is None else max_bytes
    source = Path(source).resolve()
    if not source.is_dir():
        raise StagingError(f"The workspace {source} is not available.")
    parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="attempt-", dir=parent))
    staged = StagedAttempt(root=root, source=source, baseline={})
    total = 0
    try:
        for rel, full, is_link in _walk(source):
            if is_link:
                staged.skipped_links.append(rel)
                continue
            if not include(rel):
                staged.not_granted += 1
                continue
            size = full.stat().st_size
            total += size
            if len(staged.baseline) >= max_files or total > max_bytes:
                raise StagingError(
                    f"The granted files are too large to copy for one attempt "
                    f"(limit {max_files} files, {max_bytes // 2**20} MiB). Narrow the grants."
                )
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(full, target)
            staged.baseline[rel] = _sha256(target)
    except BaseException:
        discard(staged)
        raise
    return staged


def changes(staged: StagedAttempt) -> StagedChanges:
    """List every file the worker created, modified or deleted in the staging folder."""
    seen: dict[str, str] = {}
    refused: list[str] = []
    for rel, full, is_link in _walk(staged.root):
        if is_link:
            refused.append(rel)
            continue
        seen[rel] = _sha256(full)
    # `.git` is never staged or walked; one the worker creates is still reported.
    git_dir = staged.root / ".git"
    if git_dir.exists() or git_dir.is_symlink():
        refused.append(".git")
    created = sorted(p for p in seen if p not in staged.baseline)
    modified = sorted(p for p in seen if p in staged.baseline and seen[p] != staged.baseline[p])
    deleted = sorted(p for p in staged.baseline if p not in seen)
    return StagedChanges(created=created, modified=modified, deleted=deleted, refused=sorted(refused))


def digest(staged: StagedAttempt, rel: str) -> tuple[str, int] | None:
    """SHA-256 and size of a staged file, or None if it is not a regular file there."""
    path = staged.root / rel
    try:
        path.resolve().relative_to(staged.root.resolve())
    except (OSError, ValueError):
        return None
    if path.is_symlink() or not path.is_file():
        return None
    return _sha256(path), path.stat().st_size


def _current(target: Path) -> str | None:
    if target.is_symlink():
        return "link"
    if not target.exists():
        return None
    if not target.is_file():
        return "not-a-file"
    return _sha256(target)


def publish(staged: StagedAttempt, change: StagedChanges, *, target: Path | None = None) -> None:
    """Apply the staged changes to `target` (the source by default).

    Refuses, writing nothing, when the worker left links or a `.git` entry, or
    when a target path no longer holds what was staged."""
    dest = Path(target or staged.source).resolve()
    if change.refused:
        raise StagingError("The attempt created links or Git metadata: " + ", ".join(change.refused[:10]))
    paths = change.changed + change.deleted
    conflicts = []
    for rel in paths:
        tgt = dest / rel
        try:
            tgt.resolve().relative_to(dest)
            for anc in tgt.relative_to(dest).parents:
                if anc != Path(".") and (dest / anc).is_symlink():
                    raise ValueError(rel)
        except (OSError, ValueError):
            raise StagingError(f"Refusing to publish {rel!r}: it leaves the workspace.") from None
        if _current(tgt) != staged.baseline.get(rel):
            conflicts.append(rel)
    if conflicts:
        raise StagingError(
            "These files changed in the workspace while the attempt ran, so nothing was published: "
            + ", ".join(conflicts[:10])
        )
    for rel in change.changed:
        src = staged.root / rel
        tgt = dest / rel
        tgt.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".baton-publish-", dir=tgt.parent)
        os.close(fd)
        try:
            shutil.copyfile(src, tmp)
            os.replace(tmp, tgt)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    for rel in change.deleted:
        (dest / rel).unlink(missing_ok=True)


def _writable(func, path, _exc) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def clear_leftovers(parent: Path) -> int:
    """Delete staging folders an interrupted run left under `parent` (Baton's own
    data folder, never a registered input). Call only when no attempt is running."""
    removed = 0
    if not parent.is_dir():
        return 0
    for child in parent.iterdir():
        if child.is_dir() and not child.is_symlink() and child.name.startswith("attempt-"):
            if sys.version_info >= (3, 12):
                shutil.rmtree(child, onexc=_writable)
            else:
                shutil.rmtree(child, onerror=_writable)
            removed += 1
    return removed


def discard(staged: StagedAttempt | None) -> None:
    """Delete the staging folder (never the source)."""
    if staged is None or not staged.root.exists():
        return
    if staged.root.resolve() == staged.source.resolve():
        raise StagingError("Refusing to delete the registered workspace.")
    if sys.version_info >= (3, 12):
        shutil.rmtree(staged.root, onexc=_writable)
    else:
        shutil.rmtree(staged.root, onerror=_writable)
