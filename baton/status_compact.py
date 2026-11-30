"""Keep STATUS.md small: per-section caps and ``baton status compact``.

Every agent reads ``STATUS.md`` before it starts, so whatever only grows must
leave it. ``compact`` moves what passes the caps into archives next to the file:

- finished tasks of ``## Next``  -> ``docs/tasks-done.md`` (same lines, same groups;
  Baton reads it for progress counts and ``(after: ...)`` references);
- decisions beyond ``CAPS["decisions"]`` (the bottom, oldest ones) -> ``docs/decisions.md``;
- ``## Done recently`` and ``## Log`` entries beyond their caps -> ``docs/history.md``.

Lines are moved verbatim, never rewritten. Undated entries that link to an
archive ("Earlier work: docs/history.md") are pointers and never count or move.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

from .status import DECISIONS_ARCHIVE, HISTORY_ARCHIVE, TASKS_ARCHIVE

# Entries kept in each section. Finished tasks in Next: compact moves them all;
# `baton check` warns only past the cap, so a few freshly ticked ones are fine.
CAPS = {"done recently": 3, "next": 10, "decisions": 8, "log": 6}
NEXT_MAX_BYTES = 6_000      # open tasks with their descriptions

_SECTION = re.compile(r"^##\s+(.+?)\s*#*\s*$")
_GROUP = re.compile(r"^###\s+\S")
_TOP_DONE = re.compile(r"^[-*+]\s+\[[xX]\]\s")
_TOP_TASK = re.compile(r"^[-*+]\s+\[[ xX]\]\s")
_ENTRY = re.compile(r"^[-*+]\s+")
_DATED = re.compile(r"^[-*+]\s+(?:\[[ xX]\]\s+)?\d{4}-\d{2}-\d{2}")
_ALIASES = {
    "next": "next", "siguiente": "next", "próximo": "next", "próximas tareas": "next",
    "done recently": "done recently", "hecho recientemente": "done recently",
    "blockers": "blockers", "bloqueos": "blockers",
    "decisions": "decisions", "decisiones": "decisions",
    "log": "log", "registro": "log",
}
_POINTER_NAMES = tuple(p.rsplit("/", 1)[1] for p in (TASKS_ARCHIVE, DECISIONS_ARCHIVE, HISTORY_ARCHIVE))


def _key(heading: str) -> str:
    return _ALIASES.get(heading.strip().casefold(), "")


def split_sections(lines: list[str]) -> list[tuple[str, int, int]]:
    """``(key, heading index, end index)`` for each ``## Section`` outside code fences."""
    found: list[tuple[str, int]] = []
    fence = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
            continue
        m = None if fence else _SECTION.match(line.rstrip("\r\n"))
        if m:
            found.append((_key(m.group(1)), i))
    return [(key, start, found[n + 1][1] if n + 1 < len(found) else len(lines))
            for n, (key, start) in enumerate(found)]


def _blocks(lines: list[str]) -> list[list[str]]:
    """Group a section body into items: a top-level line plus its indented or blank continuation."""
    out: list[list[str]] = []
    for line in lines:
        if out and (line[:1] in (" ", "\t") or not line.strip()):
            out[-1].append(line)
        else:
            out.append([line])
    return out


def _is_pointer(block: list[str]) -> bool:
    first = block[0]
    return not _DATED.match(first) and any(name in first for name in _POINTER_NAMES)


def _is_entry(block: list[str]) -> bool:
    return bool(_ENTRY.match(block[0])) and not _is_pointer(block)


def _trim(block: list[str]) -> list[str]:
    block = list(block)
    while len(block) > 1 and not block[-1].strip():
        block.pop()
    return block


def _section_text(lines: list[str], key: str) -> list[str] | None:
    for k, start, end in split_sections(lines):
        if k == key:
            return lines[start + 1:end]
    return None


def section_warnings(text: str) -> list[str]:
    """Per-section advice for ``baton check``: what passed its cap and where it goes."""
    lines = text.splitlines(keepends=True)
    warnings = []
    for key, start, end in split_sections(lines):
        body = lines[start + 1:end]
        blocks = _blocks(body)
        if key == "next":
            done = sum(1 for b in blocks if _TOP_DONE.match(b[0]))
            if done > CAPS["next"]:
                warnings.append(f"Next: {done} finished tasks (cap {CAPS['next']}): "
                                f"`baton status compact` moves them to {TASKS_ARCHIVE}")
            size = len("".join(b for blk in blocks if not _TOP_DONE.match(blk[0]) for b in blk).encode("utf-8"))
            if size > NEXT_MAX_BYTES:
                warnings.append(f"Next: open tasks take {size / 1000:.1f} KB (cap {NEXT_MAX_BYTES // 1000} KB): "
                                "put long descriptions in a doc and link it")
        elif key in ("done recently", "decisions", "log"):
            count = sum(1 for b in blocks if _is_entry(b))
            if count > CAPS[key]:
                where = DECISIONS_ARCHIVE if key == "decisions" else HISTORY_ARCHIVE
                warnings.append(f"{key.capitalize()}: {count} entries (cap {CAPS[key]}): "
                                f"`baton status compact` moves the oldest to {where}")
    return warnings


@dataclass
class Compacted:
    status: str
    files: dict[str, str] = field(default_factory=dict)   # relative path -> new text
    moved: dict[str, int] = field(default_factory=dict)   # section -> entries moved

    @property
    def changed(self) -> bool:
        return any(self.moved.values())


def _insert_under_group(archive: list[str], heading: str, block: list[str]) -> None:
    """Append ``block`` at the end of ``heading``'s group in the archive (adding the group if new)."""
    key = heading.strip()
    idx = next((i for i, line in enumerate(archive) if line.strip() == key), None)
    if idx is None:
        while archive and not archive[-1].strip():
            archive.pop()
        archive.extend(["\n", heading if heading.endswith("\n") else heading + "\n"])
        archive.extend(block)
        return
    end = idx + 1
    while end < len(archive) and not archive[end].startswith(("### ", "## ")):
        end += 1
    while end > idx + 1 and not archive[end - 1].strip():
        end -= 1
    archive[end:end] = block


def _ensure_newline(block: list[str]) -> list[str]:
    if block and not block[-1].endswith("\n"):
        block = block[:-1] + [block[-1] + "\n"]
    return block


TASKS_HEADER = """# Finished tasks

Finished tasks moved out of `STATUS.md` by `baton status compact`, grouped as on
the map. Baton reads this file for progress counts and for `(after: …)` references
to these IDs; agents do not need to read it.
"""

DECISIONS_HEADER = """# Decisions

Decisions moved out of `STATUS.md` by `baton status compact`, newest first. The
ones that still shape daily work stay in `STATUS.md`; the detail lives in the
linked topic docs.

"""

HISTORY_HEADER = """# History

Entries moved out of `STATUS.md`.
"""


def compact(status: str, archives: dict[str, str], *, today: str | None = None) -> Compacted:
    """Move what passes the caps out of ``status``.

    ``archives`` maps ``TASKS_ARCHIVE`` / ``DECISIONS_ARCHIVE`` / ``HISTORY_ARCHIVE``
    to their current text ("" when the file does not exist yet)."""
    day = today or dt.date.today().isoformat()
    lines = status.splitlines(keepends=True)
    result = Compacted(status=status)
    out = list(lines)
    history: dict[str, list[str]] = {}
    moved_tasks: list[tuple[str, list[str]]] = []
    moved_decisions: list[str] = []

    # Work bottom-up so earlier indices stay valid.
    for key, start, end in reversed(split_sections(lines)):
        body = lines[start + 1:end]
        blocks = _blocks(body)
        keep: list[list[str]] = []
        if key == "next":
            group = None
            lost: set[int] = set()      # groups that had a task moved
            group_at: dict[int, list[str]] = {}
            for blk in blocks:
                if _GROUP.match(blk[0]):
                    group = len(keep)
                    group_at[group] = blk
                    keep.append(blk)
                elif _TOP_DONE.match(blk[0]):
                    heading = group_at[group][0] if group is not None else "### Other\n"
                    moved_tasks.append((heading, _ensure_newline(_trim(blk))))
                    if group is not None:
                        lost.add(group)
                else:
                    keep.append(blk)
            # Drop groups left without tasks by this run.
            final: list[list[str]] = []
            for i, blk in enumerate(keep):
                if i in lost:
                    nxt = next((k for k in range(i + 1, len(keep)) if _GROUP.match(keep[k][0])), len(keep))
                    if not any(_TOP_TASK.match(b[0]) for b in keep[i + 1:nxt]):
                        continue
                final.append(blk)
            result.moved["next"] = len(moved_tasks)
            keep = final
        elif key in ("done recently", "decisions", "log"):
            count = 0
            gone: list[str] = []
            for blk in blocks:
                if _is_entry(blk):
                    count += 1
                    if count > CAPS[key]:
                        gone.extend(_ensure_newline(_trim(blk)))
                        continue
                keep.append(blk)
            result.moved[key] = sum(1 for g in gone if _ENTRY.match(g))
            if key == "decisions":
                moved_decisions = gone
            elif gone:
                history[key] = gone
        else:
            continue
        new_body = [line for blk in keep for line in blk]
        if new_body and new_body[-1].strip():
            new_body = _ensure_newline(new_body)
        # Keep one blank line before the next section.
        if end < len(lines) and (not new_body or new_body[-1].strip()):
            new_body.append("\n")
        out[start + 1:end] = new_body

    if moved_tasks:
        archive = (archives.get(TASKS_ARCHIVE) or TASKS_HEADER).splitlines(keepends=True)
        archive = _ensure_newline(archive)
        for heading, block in moved_tasks:
            _insert_under_group(archive, heading, block)
        result.files[TASKS_ARCHIVE] = "".join(archive)

    if moved_decisions:
        archive = (archives.get(DECISIONS_ARCHIVE) or DECISIONS_HEADER).splitlines(keepends=True)
        archive = _ensure_newline(archive)
        at = next((i for i, line in enumerate(archive) if _ENTRY.match(line)), None)
        if at is None:
            while archive and not archive[-1].strip():
                archive.pop()
            archive.append("\n")
            at = len(archive)
        archive[at:at] = moved_decisions    # newer than what is already archived
        result.files[DECISIONS_ARCHIVE] = "".join(archive)

    if history:
        archive = (archives.get(HISTORY_ARCHIVE) or HISTORY_HEADER).splitlines(keepends=True)
        archive = _ensure_newline(archive)
        while archive and not archive[-1].strip():
            archive.pop()
        heading = f"## Archived from STATUS.md on {day} (baton status compact)"
        part = max((i for i, line in enumerate(archive) if line.startswith("## ")), default=-1)
        if part < 0 or archive[part].strip() != heading:
            archive.append(f"\n{heading}\n")
            part = len(archive) - 1
        for key, title in (("done recently", "Done recently"), ("log", "Log")):
            if not history.get(key):
                continue
            # A second run on the same day adds to the same part, newest entries first.
            sub = next((i for i in range(part, len(archive)) if archive[i].strip() == f"### {title}"), None)
            if sub is None:
                archive.extend([f"\n### {title}\n"] + history[key])
            else:
                archive[sub + 1:sub + 1] = history[key]
        result.files[HISTORY_ARCHIVE] = "".join(archive)

    text = "".join(out)
    if moved_tasks or moved_decisions:
        text = _ensure_pointer(text, bool(moved_tasks), bool(moved_decisions))
    result.status = text
    return result


def _ensure_pointer(text: str, tasks: bool, decisions: bool) -> str:
    """Link the archives from STATUS.md. The tasks link also tells Baton to read the archive."""
    lines = text.splitlines(keepends=True)
    eol = "\r\n" if "\r\n" in text else "\n"

    def linked(path: str) -> bool:
        # Only an undated pointer line counts: a decision that mentions the file may move away.
        name = path.rsplit("/", 1)[1]
        return any(_ENTRY.match(line) and not _DATED.match(line) and name in line for line in lines)

    wanted = []
    if tasks and not linked(TASKS_ARCHIVE):
        wanted.append(f"finished tasks: [{TASKS_ARCHIVE}]({TASKS_ARCHIVE})")
    if decisions and not linked(DECISIONS_ARCHIVE):
        wanted.append(f"older decisions: [{DECISIONS_ARCHIVE}]({DECISIONS_ARCHIVE})")
    if not wanted:
        return text
    line = "- Archived " + "; ".join(wanted) + "." + eol
    # Not in Next: the task map accepts only groups and tasks there.
    sections = split_sections(lines)
    target = next((s for key in ("done recently", "decisions", "log") for s in sections if s[0] == key), None)
    if target is None:
        return text.rstrip("\r\n") + eol + eol + line
    _, start, end = target
    at = end
    while at > start + 1 and not lines[at - 1].strip():
        at -= 1
    lines[at:at] = [line]
    return "".join(lines)


def compact_file(path: Path, *, dry_run: bool = False, today: str | None = None) -> Compacted:
    """Run ``compact`` on a STATUS.md and write it and its archives (unless ``dry_run``)."""
    folder = path.parent
    archives = {}
    for name in (TASKS_ARCHIVE, DECISIONS_ARCHIVE, HISTORY_ARCHIVE):
        target = folder / name
        archives[name] = target.read_text(encoding="utf-8") if target.exists() else ""
    status = path.read_text(encoding="utf-8")
    result = compact(status, archives, today=today)
    if result.changed and not dry_run:
        # Archives first: if writing STATUS.md failed, nothing would be lost, only duplicated.
        for name, text in result.files.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="")
        path.write_text(result.status, encoding="utf-8", newline="")
    return result
