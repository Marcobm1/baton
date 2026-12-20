"""Merge STATUS.md and its archives by re-applying a task's own lines (GN-76).

When a task's branch and the base branch (usually ``main``) both changed
STATUS.md, Git sees two edits at the same place (both add a log line at the
top of ``## Log``) and stops with a conflict. Here the base branch's file wins
and the task's own edits are re-applied on top of it:

- the diff from the merge base to the task's file says what the task did:
  lines it removed (an open task it ticked, log lines it compacted away) and
  lines it added (its tick, new tasks, decision, log line);
- removed lines are removed from main's file only where they are found without
  doubt (same neighbours, or a line that appears once);
- added lines go after the same neighbour line they follow in the task's file,
  or at the top (newest-first sections) or the end of their section;
- front-matter keys the task changed (``updated``, ``updated_by``, ``next``)
  take the task's value, except that ``updated`` never goes back in time;
- a new task ID that main already uses for another task gets the next free
  number, in every line the task added (GN-71's GN-72 clashed with main's).

Then ``compact`` trims the sections to their caps, like ``baton status compact``.
Last, the merged map goes through the queue's strict parser (AO-24): when both
sides passed it and the merge does not, a detail line left without its task
that copies a line of a removed entry is dropped; anything else raises
``MapMergeError`` naming the line, so nothing broken is pushed.
Pure text in, text out: the git side lives in ``review_merge.sync_with_base``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Callable

from .map_guard import _BARE, _file_index, _strict_error
from .status import DECISIONS_ARCHIVE, HISTORY_ARCHIVE, TASKS_ARCHIVE
from .status_check import _file_lines
from .status_compact import compact
from .task_map import DEFAULT_OWNER_TAG

STATUS_FILE = "STATUS.md"
STATUS_FILES = (STATUS_FILE, TASKS_ARCHIVE, DECISIONS_ARCHIVE, HISTORY_ARCHIVE)
_NEWEST_FIRST = {"done recently", "decisions", "log"}

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ENTRY = re.compile(r"^[-*+]\s")
_TASK_LINE = re.compile(r"^\s*[-*+]\s+\[[ xX]\]\s+\[([A-Z][A-Z0-9]{0,3})-(\d{1,4})\]\s*(.*)$")
_BRACKET_ID = re.compile(r"\[([A-Z][A-Z0-9]{0,3}-\d{1,4})\]")
_ANY_ID = re.compile(r"(?<![A-Za-z0-9-])([A-Z][A-Z0-9]{0,3})-(\d{1,4})(?!\d)")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}\s+")
_FM_KEY = re.compile(r"^([A-Za-z_][\w-]*):(.*)$")
_MARK = chr(0)   # starts the placeholders left where deleted lines were; never in a real line
MAX_ORPHANS = 20  # orphan lines the guard drops from one merged map before giving up


class MapMergeError(ValueError):
    """The merged STATUS.md fails the queue's strict parser and cannot be repaired safely."""


@dataclass
class StatusMerge:
    files: dict[str, str] = field(default_factory=dict)    # relative path -> merged text
    renames: dict[str, str] = field(default_factory=dict)  # task ID on the branch -> new ID
    repairs: list[str] = field(default_factory=list)       # what the map guard fixed, one line each


# ------------------------------------------------------------------ task IDs
def _title(rest: str) -> str:
    return _DATE.sub("", rest.strip()).strip().casefold()


def _task_lines(text: str) -> dict[str, set[str]]:
    """Task ID -> titles of the task lines (``- [ ] [GN-1] Title``) that carry it."""
    found: dict[str, set[str]] = {}
    for line in text.splitlines():
        m = _TASK_LINE.match(line)
        if m:
            found.setdefault(f"{m.group(1)}-{m.group(2)}", set()).add(_title(m.group(3)))
    return found


def clashing_ids(base: dict[str, str], ours: dict[str, str], theirs: dict[str, str]) -> dict[str, str]:
    """New task IDs on the branch that the base branch already gives to another task,
    mapped to the next free ID with the same prefix (same number width)."""
    def known(texts: dict[str, str]) -> set[str]:
        return {tid for name in (STATUS_FILE, TASKS_ARCHIVE)
                for tid in _BRACKET_ID.findall(texts.get(name, ""))}

    in_base = known(base)
    theirs_tasks: dict[str, set[str]] = {}
    for name in (STATUS_FILE, TASKS_ARCHIVE):
        for tid, titles in _task_lines(theirs.get(name, "")).items():
            theirs_tasks.setdefault(tid, set()).update(titles)
    theirs_ids = known(theirs)
    used: dict[str, set[int]] = {}
    for texts in (base, ours, theirs):
        for text in texts.values():
            for prefix, number in _ANY_ID.findall(text):
                used.setdefault(prefix, set()).add(int(number))
    renames: dict[str, str] = {}
    for tid, titles in _task_lines(ours.get(STATUS_FILE, "")).items():
        if tid in in_base or tid not in theirs_ids:
            continue
        if titles & theirs_tasks.get(tid, set()):
            continue                    # the same task: main already has it
        prefix, number = tid.split("-")
        taken = used.setdefault(prefix, set())
        new = max(taken) + 1
        taken.add(new)
        renames[tid] = f"{prefix}-{new:0{len(number)}d}"
    return renames


def _renamer(renames: dict[str, str]) -> Callable[[str], str]:
    if not renames:
        return lambda line: line
    pattern = re.compile(r"(?<![A-Za-z0-9-])(" + "|".join(map(re.escape, renames)) + r")(?!\d)")
    return lambda line: pattern.sub(lambda m: renames[m.group(1)], line)


# ------------------------------------------------------------- line helpers
def _front_matter_end(lines: list[str]) -> int:
    """Index of the closing ``---`` of the front matter, or 0 when there is none."""
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return i
    return 0


def _scalars(lines: list[str]) -> dict[str, int]:
    """Front-matter ``key: value`` lines with a value on the same line -> their index."""
    found = {}
    for i in range(1, _front_matter_end(lines)):
        m = _FM_KEY.match(lines[i])
        if m and m.group(2).strip():
            found[m.group(1)] = i
    return found


def _merge_front_matter(base: list[str], ours: list[str], theirs: list[str],
                        rename: Callable[[str], str]) -> list[str]:
    if not theirs:
        return [rename(line) for line in ours]
    out = list(theirs)
    b, o = _scalars(base), _scalars(ours)
    for key, oi in o.items():
        line = ours[oi]
        if key in b and base[b[key]] == line:
            continue                    # the task did not change it
        t = _scalars(out)
        if key in t:
            if key == "updated" and out[t[key]].split(":", 1)[1].strip() > line.split(":", 1)[1].strip():
                continue                # never go back in time
            out[t[key]] = rename(line)
        else:
            out.insert(len(out) - 1, rename(line))
    return out


def _find(out: list[str], ours: list[str], idx: int, step: int) -> int | None:
    """Where ``ours[idx]`` is in ``out``: the only place, or the only one whose
    neighbours (before when ``step`` is -1, after when +1) match best."""
    line = ours[idx]
    places = [k for k, x in enumerate(out) if x == line]
    if len(places) == 1 and line.strip():
        return places[0]
    if not places:
        return None

    def score(k: int) -> int:
        n = 0
        while n < 5:
            a, b = idx + step * (n + 1), k + step * (n + 1)
            if not (0 <= a < len(ours) and 0 <= b < len(out)) or ours[a] != out[b]:
                break
            n += 1
        return n

    scores = sorted(((score(k), k) for k in places), reverse=True)
    if scores[0][0] > 0 and (len(scores) == 1 or scores[0][0] > scores[1][0]):
        return scores[0][1]
    return None


def _section_place(out: list[str], ours: list[str], j1: int) -> int:
    """Fallback place for lines added at ``ours[j1]``: their section in ``out``,
    at the top for newest-first sections, else at its end; the file's end otherwise."""
    for i in range(j1 - 1, -1, -1):
        m = _HEADING.match(ours[i])
        if not m:
            continue
        if ours[i] not in out:
            continue
        at = out.index(ours[i])
        if m.group(2).strip().casefold() in _NEWEST_FIRST:
            return at + 1
        level = len(m.group(1))
        end = len(out)
        for k in range(at + 1, len(out)):
            h = _HEADING.match(out[k])
            if h and len(h.group(1)) <= level:
                end = k
                break
        while end > at + 1 and not out[end - 1].strip():
            end -= 1
        return end
    end = len(out)
    while end > 0 and not out[end - 1].strip():
        end -= 1
    return end


def _delete(out: list[str], fresh: list[bool], base: list[str], i1: int, i2: int, mark: str) -> None:
    """Remove ``base[i1:i2]`` from ``out`` where it is found without doubt, leaving
    ``mark`` where it was so lines that replace it go to the same place."""
    block = base[i1:i2]
    if not any(x.strip() for x in block):
        return
    n = len(block)
    places = [k for k in range(len(out) - n + 1) if out[k:k + n] == block]

    def beside(k: int) -> bool:
        before = i1 > 0 and k > 0 and out[k - 1] == base[i1 - 1]
        after = i2 < len(base) and k + n < len(out) and out[k + n] == base[i2]
        return before or after

    near = [k for k in places if beside(k)]
    unique = any(x.strip() and base.count(x) == 1 for x in block)
    pick = near[0] if len(near) == 1 else places[0] if len(places) == 1 and unique else None
    if pick is not None:
        out[pick:pick + n] = [mark]
        fresh[pick:pick + n] = [False]
        return
    # Main moved things around. A task entry wholly inside the block goes whole,
    # found by its ID: line by line, a detail line that repeats in other entries
    # ("Recommended: claude-code, opus, high") would stay behind without its task
    # line (AO-24, PR #414).
    covered: set[int] = set()
    for tid, (s, e) in _entries(base).items():
        if not (i1 <= s and e <= i2):
            continue
        covered.update(range(s, e))
        span = _entries(out).get(tid)
        if span is not None:
            _cut(out, fresh, span[0], span[1], mark)
    for i in range(i1, i2):             # the rest: only lines without doubt
        line = base[i]
        if i not in covered and line.strip() and base.count(line) == 1 and out.count(line) == 1:
            k = out.index(line)
            _cut(out, fresh, k, k + 1, mark)


def _cut(out: list[str], fresh: list[bool], a: int, b: int, mark: str) -> None:
    """Remove ``out[a:b]``; the first cut for ``mark`` leaves it in their place."""
    keep = [] if mark in out else [mark]
    out[a:b] = keep
    fresh[a:b] = [False] * len(keep)


def _new_lines(block: list[str], out: list[str]) -> list[str]:
    """Drop entries (a list line or heading plus the indented lines under it)
    that ``out`` already has, so a line both sides added appears once."""
    kept, skip = [], False
    for line in block:
        if _ENTRY.match(line) or _HEADING.match(line):
            skip = line in out
        elif not line.strip():
            skip = False
        if not skip:
            kept.append(line)
    return kept if any(x.strip() for x in kept) else []


def _section(lines: list[str], at: int) -> str:
    """Name of the ``##`` section that line ``at`` belongs to ("" before the first)."""
    for i in range(min(at, len(lines)) - 1, -1, -1):
        m = _HEADING.match(lines[i])
        if m and len(m.group(1)) == 2:
            return m.group(2).strip().casefold()
    return ""


def _insert(out: list[str], fresh: list[bool], ours: list[str], j1: int, j2: int,
            rename: Callable[[str], str], mark: str) -> None:
    block = _new_lines([rename(x) for x in ours[j1:j2]], out)
    if not block:
        return
    at = out.index(mark) if mark in out else None   # where the lines it replaces were
    if at is None and j1 > 0:
        k = _find(out, ours, j1 - 1, -1)
        if k is not None:
            at = k + 1
    if at is None and j2 < len(ours):
        at = _find(out, ours, j2, +1)
    if at is None:
        at = _section_place(out, ours, j1)
    elif mark not in out and _section(ours, j1) not in _NEWEST_FIRST:
        # Main merged first: lines it added at the same place stay before the task's.
        while at < len(out) and fresh[at] and not _HEADING.match(out[at]):
            at += 1
    out[at:at] = block
    fresh[at:at] = [False] * len(block)


def _entries(lines: list[str]) -> dict[str, tuple[int, int]]:
    """Task ID -> (start, end) of its entry: the task line and the indented
    description lines under it (subtasks are entries of their own)."""
    found: dict[str, tuple[int, int]] = {}
    for i, line in enumerate(lines):
        m = _TASK_LINE.match(line)
        if not m:
            continue
        end = i + 1
        while end < len(lines) and lines[end][:1].isspace() and lines[end].strip()                 and not _TASK_LINE.match(lines[end]):
            end += 1
        found.setdefault(f"{m.group(1)}-{m.group(2)}", (i, end))
    return found


def _touched_entries_win(base: list[str], ours: list[str], theirs: list[str]) -> list[str]:
    """A task entry the task changed (its tick, its description) is taken whole from
    the task: main's own edits to that entry are put back to the merge base first,
    so the task's diff lands on lines that are really there."""
    b, o, t = _entries(base), _entries(ours), _entries(theirs)
    out = list(theirs)
    for tid in sorted(set(b) & set(o) & set(t), key=lambda x: t[x][0], reverse=True):
        old = base[b[tid][0]:b[tid][1]]
        if ours[o[tid][0]:o[tid][1]] != old:
            out[t[tid][0]:t[tid][1]] = old
    return out


def _reapply(base: list[str], ours: list[str], theirs: list[str], rename: Callable[[str], str]) -> list[str]:
    out = _touched_entries_win(base, ours, theirs)
    fresh = [False] * len(out)          # lines main added since the merge base
    for tag, _i1, _i2, j1, j2 in SequenceMatcher(None, base, out, autojunk=False).get_opcodes():
        if tag in ("insert", "replace"):
            fresh[j1:j2] = [True] * (j2 - j1)
    ops = SequenceMatcher(None, base, ours, autojunk=False).get_opcodes()
    marks = [f"{_MARK}{n}" for n in range(len(ops))]
    for n, (tag, i1, i2, _j1, _j2) in enumerate(ops):
        if tag in ("delete", "replace"):
            _delete(out, fresh, base, i1, i2, marks[n])
    for n, (tag, _i1, _i2, j1, j2) in enumerate(ops):
        if tag in ("insert", "replace"):
            _insert(out, fresh, ours, j1, j2, rename, marks[n])
    return [line for line in out if not line.startswith(_MARK)]


def merge_text(base: str, ours: str, theirs: str, rename: Callable[[str], str] = lambda x: x,
               *, front_matter: bool = False) -> str:
    """``theirs`` with the edits from ``base`` to ``ours`` re-applied."""
    sample = theirs or ours
    newline = "\r\n" if "\r\n" in sample else "\n"
    trailing = sample.endswith("\n")
    b, o, t = base.splitlines(), ours.splitlines(), theirs.splitlines()
    head: list[str] = []
    if front_matter:
        def split(lines: list[str]) -> tuple[list[str], list[str]]:
            c = _front_matter_end(lines)
            return (lines[:c + 1], lines[c + 1:]) if c else ([], lines)
        (bf, b), (of, o), (tf, t) = split(b), split(o), split(t)
        head = _merge_front_matter(bf, of, tf, rename) if (of or tf) else []
    lines = head + _reapply(b, o, t, rename)
    return newline.join(lines) + (newline if trailing and lines else "")


def _removed_details(merged: list[str], *sides: str) -> set[str]:
    """Detail lines of task entries that some side has and the merged map no longer has."""
    kept = set(_entries(merged))
    found: set[str] = set()
    for text in sides:
        lines = text.splitlines()
        for tid, (s, e) in _entries(lines).items():
            if tid not in kept:
                found.update(x.strip() for x in lines[s + 1:e] if x.strip())
    return found


def guard_map(merged: str, archive: str, base: str, ours: str, theirs: str, *,
              ours_archive: str = "", theirs_archive: str = "",
              owner_tag: str = DEFAULT_OWNER_TAG) -> tuple[str, list[str]]:
    """``merged`` as the queue's strict parser accepts it, and the repairs made.

    Only a merge that broke the map is touched: when either side already fails
    the parser, ``merged`` comes back as it is. An indented line the parser finds
    without its task, that copies a detail line of an entry the merge removed, is
    dropped; any other failure raises ``MapMergeError`` with the file's line."""
    if not _strict_error(merged, owner_tag, archive):
        return merged, []
    if _strict_error(ours, owner_tag, ours_archive) or _strict_error(theirs, owner_tag, theirs_archive):
        return merged, []               # not the merge's fault: the checks say so as before
    removed = _removed_details(merged.splitlines(), base, ours, theirs)
    repairs: list[str] = []
    for _ in range(MAX_ORPHANS):
        error = _strict_error(merged, owner_tag, archive)
        if not error:
            return merged, repairs
        m = _BARE.match(error)
        lines = merged.splitlines(keepends=True)
        at = _file_index(merged, int(m.group(1))) if m else None
        if at is None or not 0 <= at < len(lines):
            break
        line = lines[at]
        if not (line[:1].isspace() and line.strip() in removed):
            break
        del lines[at]
        merged = "".join(lines)
        repairs.append(f"dropped line {at + 1} ({line.strip()[:60]}), left without its task "
                       "from an entry the merge removed")
    error = _strict_error(merged, owner_tag, archive)
    raise MapMergeError(f"the merged STATUS.md map is not valid: {_file_lines(error, merged)}")


def merge_status(base: dict[str, str], ours: dict[str, str], theirs: dict[str, str],
                 *, today: str | None = None, owner_tag: str = DEFAULT_OWNER_TAG) -> StatusMerge:
    """Merge STATUS.md and its archives. Each dict maps names from ``STATUS_FILES`` to
    their text at the merge base, on the task's branch and on the base branch
    ("" or missing when the file does not exist there).

    Raises ``MapMergeError`` when the merged map fails the strict parser, both
    sides passed it, and ``guard_map`` cannot repair it."""
    renames = clashing_ids(base, ours, theirs)
    rename = _renamer(renames)
    result = StatusMerge(renames=renames)
    for name in STATUS_FILES:
        b, o, t = base.get(name, ""), ours.get(name, ""), theirs.get(name, "")
        if not (o or t):
            continue
        if o == b:
            text = t                    # the task did not touch it: main's file as it is
        elif t == b and not renames:
            text = o                    # only the task changed it
        else:
            text = merge_text(b, o, t, rename, front_matter=name == STATUS_FILE)
        result.files[name] = text
    status = result.files.get(STATUS_FILE, "")
    if status.strip():
        archives = {name: result.files.get(name, "") for name in STATUS_FILES[1:]}
        done = compact(status, archives, today=today)
        if done.changed:
            result.files[STATUS_FILE] = done.status
            result.files.update(done.files)
        status = result.files[STATUS_FILE]
        guarded, result.repairs = guard_map(
            status, result.files.get(TASKS_ARCHIVE, ""), base.get(STATUS_FILE, ""),
            ours.get(STATUS_FILE, ""), theirs.get(STATUS_FILE, ""),
            ours_archive=ours.get(TASKS_ARCHIVE, ""), theirs_archive=theirs.get(TASKS_ARCHIVE, ""),
            owner_tag=owner_tag)
        if guarded != status:
            result.files[STATUS_FILE] = guarded
    return result
