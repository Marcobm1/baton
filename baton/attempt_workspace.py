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

Publication is all or nothing (HU-09). Each file replacement is atomic, but a
set of them is not, so before changing anything the host writes a journal in
its own data folder: every path with its SHA-256 before and after, and a backup
copy of each file it will overwrite or delete. If a write fails part-way, the
files already changed are put back from the backups and nothing is published.
If that undo fails too, or Baton stops in the middle, the journal stays on disk;
`pending_publications` finds it after a restart and the undo runs again. A path
is restored only while it still holds exactly what this publication wrote:
anything the owner changed since is left alone and reported.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import stat
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

MAX_FILES = 20_000
MAX_BYTES = 512 * 2**20          # 512 MiB copied per attempt at most
NEVER_COPIED = frozenset({".git"})
JOURNAL = "journal.json"


class StagingError(RuntimeError):
    """The attempt cannot be staged or published safely; nothing was changed."""


class PublicationUnresolved(StagingError):
    """A publication stopped part-way and could not be completely undone. Its
    journal and backups stay in Baton's data folder, so a restart tries the undo
    again; until it succeeds, nobody can tell from the folder alone what happened."""

    def __init__(self, message: str, publication: Publication) -> None:
        super().__init__(message)
        self.publication = publication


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


def discard_python_caches(staged: StagedAttempt) -> int:
    """Delete the Python caches a worker's run created, before the write-scope check.

    Running Python or pytest writes `__pycache__/*.pyc` and `.pytest_cache/`; the
    check reported them as writes outside the grant and paused the workflow (HU-05
    pilot, 2026-12-04; the agent did not honour PYTHONDONTWRITEBYTECODE). Only a
    cache folder with no links and nothing that was staged is removed, and a
    `__pycache__` only if every file in it is a `.pyc`; anything else stays and is
    reported as before. The staging copy is never published as a whole, so this
    publishes nothing new. Returns the number of files removed."""
    removed = 0
    for current, dirs, _files in os.walk(staged.root, followlinks=False):
        here = Path(current)
        for name in list(dirs):
            if name not in ("__pycache__", ".pytest_cache"):
                continue
            folder = here / name
            if folder.is_symlink():
                continue
            entries = list(_walk(folder))
            rels = [(folder / rel).relative_to(staged.root).as_posix() for rel, _full, _link in entries]
            if any(link for _rel, _full, link in entries) or any(r in staged.baseline for r in rels):
                continue
            if any(p.is_symlink() for p in folder.rglob("*")):
                continue
            if name == "__pycache__" and not all(rel.endswith(".pyc") and "/" not in rel
                                                 for rel, _full, _link in entries):
                continue
            _rmtree(folder)
            dirs.remove(name)
            removed += len(entries)
    return removed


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


def tree_digest(root: Path) -> str:
    """One SHA-256 for the whole staging folder: every file's path and content hash,
    in a fixed order (links count by name only). Names the content a named check
    ran on (GN-129)."""
    h = hashlib.sha256()
    for rel, full, is_link in _walk(Path(root)):
        h.update(rel.encode("utf-8") + b"\0" + (b"link" if is_link else _sha256(full).encode()) + b"\n")
    return h.hexdigest()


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


def _copy_synced(src: Path, dst: Path) -> str:
    """Copy `src` to `dst`, flush it to disk and return the SHA-256 of the copy."""
    shutil.copyfile(src, dst)
    with open(dst, "rb+") as f:
        os.fsync(f.fileno())
    return _sha256(dst)


@dataclass
class Publication:
    """The durable record of one publication, kept in Baton's data folder (never
    in the target) from before the first change until the last one is done."""

    folder: Path                              # this publication's journal folder
    label: str                                # the attempt's policy key
    target: Path
    entries: list[dict]                       # {"path", "before", "after", "backup"}
    created_dirs: list[str] = field(default_factory=list)

    @property
    def tmp_prefix(self) -> str:
        # Fixed temporary names, so an undo after a crash can remove them too.
        return f".baton-publish-{self.folder.name}-"

    @property
    def paths(self) -> list[str]:
        return [e["path"] for e in self.entries]

    def save(self) -> None:
        """Write the journal atomically and flush it, before any target changes."""
        data = {"version": 1, "label": self.label, "target": str(self.target),
                "created_dirs": self.created_dirs, "entries": self.entries}
        tmp = self.folder / (JOURNAL + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.folder / JOURNAL)

    @classmethod
    def load(cls, folder: Path) -> Publication:
        data = json.loads((folder / JOURNAL).read_text(encoding="utf-8"))
        return cls(folder=folder, label=str(data["label"]), target=Path(data["target"]),
                   entries=list(data["entries"]), created_dirs=list(data.get("created_dirs", [])))

    def rollback(self) -> list[str]:
        """Put every path back to what it held before this publication.

        Returns the paths that could not be restored (empty: fully undone). A path
        that no longer holds what this publication wrote was changed by someone
        else since, and is left as it is. An unavailable target restores nothing:
        a missing file there proves nothing."""
        try:
            available = self.target.is_dir()
        except OSError:
            available = False
        if not available:
            return [f"{e['path']} (the workspace is not available)" for e in self.entries]
        left: list[str] = []
        for idx in reversed(range(len(self.entries))):
            entry = self.entries[idx]
            rel, before, after = entry["path"], entry["before"], entry["after"]
            tgt = self.target / rel
            tmp = tgt.parent / f"{self.tmp_prefix}{idx}"
            try:
                tmp.unlink(missing_ok=True)
                current = _current(tgt)
                if current == before:
                    continue
                if current != after:
                    left.append(f"{rel} (changed since it was published)")
                    continue
                if before is None:
                    tgt.unlink()
                    continue
                backup = self.folder / "backup" / str(entry["backup"])
                if _copy_synced(backup, tmp) != before:
                    tmp.unlink(missing_ok=True)
                    left.append(f"{rel} (its backup is damaged)")
                    continue
                os.replace(tmp, tgt)
            except OSError as exc:
                left.append(f"{rel} ({type(exc).__name__})")
        for rel in reversed(self.created_dirs):
            path = self.target / rel
            try:
                if path.is_dir() and not path.is_symlink() and not any(path.iterdir()):
                    path.rmdir()
            except OSError as exc:
                # An empty folder left behind holds no data; the files are what matter.
                log.warning("Could not remove the empty folder %s: %s", rel, type(exc).__name__)
        return left

    def forget(self) -> None:
        """Delete the journal (first: that is the point of no return), then the backups."""
        (self.folder / JOURNAL).unlink(missing_ok=True)
        try:
            _rmtree(self.folder)
        except OSError as exc:
            log.warning("Could not remove the publication backups %s: %s", self.folder.name, type(exc).__name__)


def pending_publications(journal_dir: Path) -> list[Publication]:
    """Publications an interrupted run left in `journal_dir`. A folder without a
    journal stopped before its first change (the journal is written first), so it
    is removed here. Call only when no attempt is running."""
    found: list[Publication] = []
    if not journal_dir.is_dir():
        return found
    for child in sorted(journal_dir.iterdir()):
        if not child.is_dir() or child.is_symlink() or not child.name.startswith("pub-"):
            continue
        if not (child / JOURNAL).exists():
            try:
                _rmtree(child)
            except OSError as exc:
                log.warning("Could not remove the unused publication folder %s: %s", child.name, type(exc).__name__)
            continue
        try:
            found.append(Publication.load(child))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("Unreadable publication journal %s: %s", child.name, type(exc).__name__)
    return found


def publish(staged: StagedAttempt, change: StagedChanges, *, target: Path | None = None,
            journal_dir: Path | None = None, label: str = "") -> None:
    """Apply the staged changes to `target` (the source by default), all or nothing.

    Refuses, writing nothing, when the worker left links or a `.git` entry, or
    when a target path no longer holds what was staged. The journal and backups
    go to `journal_dir` (by default next to the staging folder). When a change
    fails part-way, the changes already made are undone and `StagingError` says
    so; when the undo is incomplete, `PublicationUnresolved` keeps the journal."""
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
    if not paths:
        return

    # 1. The journal and the backups, before anything in the target changes.
    journal_dir = Path(journal_dir) if journal_dir is not None else staged.root.parent / "publications"
    journal_dir.mkdir(parents=True, exist_ok=True)
    pub = Publication(folder=Path(tempfile.mkdtemp(prefix="pub-", dir=journal_dir)), label=label,
                      target=dest, entries=[])
    try:
        (pub.folder / "backup").mkdir()
        deleted = set(change.deleted)
        for idx, rel in enumerate(paths):
            before = staged.baseline.get(rel)
            after = None if rel in deleted else _sha256(staged.root / rel)
            if before is not None and _copy_synced(dest / rel, pub.folder / "backup" / str(idx)) != before:
                conflicts.append(rel)
            pub.entries.append({"path": rel, "before": before, "after": after,
                                "backup": idx if before is not None else None})
            for anc in reversed(Path(rel).parents[:-1]):
                anc_rel = anc.as_posix()
                if anc_rel not in pub.created_dirs and not (dest / anc).exists():
                    pub.created_dirs.append(anc_rel)
        if conflicts:
            raise StagingError(
                "These files changed in the workspace while the attempt ran, so nothing was published: "
                + ", ".join(conflicts[:10])
            )
        pub.save()
    except BaseException:
        _rmtree(pub.folder)
        raise

    # 2. The changes, one file at a time; each target must still hold what was staged.
    try:
        for idx, entry in enumerate(pub.entries):
            rel, tgt = entry["path"], dest / entry["path"]
            if _current(tgt) != entry["before"]:
                raise StagingError(f"{rel!r} changed in the workspace during publication.")
            if entry["after"] is None:
                tgt.unlink()
                continue
            tgt.parent.mkdir(parents=True, exist_ok=True)
            tmp = tgt.parent / f"{pub.tmp_prefix}{idx}"
            if _copy_synced(staged.root / rel, tmp) != entry["after"]:
                tmp.unlink(missing_ok=True)
                raise StagingError(f"The staged copy of {rel!r} changed during publication.")
            os.replace(tmp, tgt)
    except Exception as exc:
        # Only ordinary errors are undone here. A crash or an interrupt leaves the
        # journal, and the restart undoes the publication (`pending_publications`).
        what = str(exc) if isinstance(exc, StagingError) else f"{type(exc).__name__}: {exc}"
        left = pub.rollback()
        if left:
            raise PublicationUnresolved(
                f"Publishing stopped part-way ({what[:200]}) and these files could not be put back: "
                + "; ".join(left[:10]) + ". Baton keeps their backups until this is resolved.",
                pub,
            ) from exc
        pub.forget()
        raise StagingError(
            f"Publishing stopped part-way ({what[:200]}); every file was put back, so nothing was published."
        ) from exc

    # 3. Done: the journal goes, so a restart never undoes a finished publication.
    try:
        pub.forget()
    except OSError as exc:
        raise PublicationUnresolved(
            f"Every file was published, but the publication record could not be removed "
            f"({type(exc).__name__}), so a restart would undo it.", pub,
        ) from exc


def _writable(func, path, _exc) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _rmtree(path: Path) -> None:
    if not path.exists():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_writable)
    else:
        shutil.rmtree(path, onerror=_writable)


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
