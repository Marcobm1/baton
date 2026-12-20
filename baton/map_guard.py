"""Map guard: check every project map a merge touched, repair two known shapes, alert otherwise (GN-174).

The queue reads ``## Next`` strictly (``task_map.execution_items``) and waits for
every map run of a project while that fails ("Waiting for a valid checklist").
GN-171 and GN-172 catch a broken map before a PR merges; this is the last net,
for repositories without those checks and for what two merges do together.

After each merge Baton makes, ``MapGuard.after_merge`` reads, on the default
branch, every STATUS.md the merge changed (and the task's own map), and:

- **an unchecked task that the merge deleted** (GN-134, #264) goes back as done
  into ``docs/tasks-done.md``, under its group, with a note line;
- **a bare line in ``## Next``** (GN-142, #272) becomes part of a task: indented
  under the task above, or, right under a group heading, moved into the group's
  first task (as the hand fix #273 did);
- if the map is then valid, the change goes to a small pull request that Baton
  merges once its checks pass; anything else (another parser error, failed
  checks on the repair) is **one Telegram line** with the parser's message.

``repair_map`` is pure text in, text out; the GitHub side is injected.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .github import through_blips
from .status import TASKS_ARCHIVE, archive_path, archived_tasks, uses_archive
from .status_check import _file_lines, vanished_tasks
from .status_compact import TASKS_HEADER, _ensure_newline, _ensure_pointer, _insert_under_group
from .task_map import _GROUP_HEADING, _TOP_CHECKBOX, _find_next_span, execution_items, next_markdown, \
    parse_status_map

_log = logging.getLogger(__name__)

_BARE = re.compile(r"^Line (\d+): expected a group, task, or indented task detail\.$")
_STATUS_PATH = re.compile(r"^(?:projects/([^/]+)/)?(?:STATUS\.md|docs/tasks-done\.md)$")
RESTORED_NOTE = "Removed from STATUS.md without a tick; restored as done by Baton's map guard (GN-174)."
MAX_BARE_LINES = 20


@dataclass
class MapRepair:
    """What ``repair_map`` found. ``status``/``archive`` are None when unchanged."""
    status: str | None = None
    archive: str | None = None
    fixes: list[str] = field(default_factory=list)   # one short line per repair
    problem: str = ""                                # the parser error left, with the file's line

    @property
    def changed(self) -> bool:
        return self.status is not None or self.archive is not None


# ------------------------------------------------------------------ pure text
def _strict_error(source: str, owner_tag: str, archive: str) -> str:
    """The queue's error for this map ("" when it accepts it), as the parser words it."""
    archived = archived_tasks(archive)[0] if uses_archive(source) else frozenset()
    if not parse_status_map(next_markdown(source), owner_tag=owner_tag, archived=archived).enabled:
        return ""                       # a plain checklist: the queue never runs it
    try:
        execution_items(source, owner_tag, archived)
    except ValueError as exc:
        return str(exc)
    return ""


def _file_index(source: str, section_line: int) -> int | None:
    """0-based index in ``source`` of the parser's ``Line N`` (counted from the ``## Next`` heading)."""
    span = _find_next_span(source)
    return None if span is None else span[1] + section_line - 2


def _top_level(raw: str) -> bool:
    return bool(raw.strip()) and raw[:1] not in (" ", "\t")


def _bare(line: str) -> str:
    return line.rstrip("\r\n")


def _entry_end(lines: list[str], task: int, end: int) -> int:
    """Index just after the task line ``task`` and the indented lines under it."""
    k = task + 1
    while k < end and (lines[k][:1] in (" ", "\t") or not lines[k].strip()):
        k += 1
    while k > task + 1 and not lines[k - 1].strip():
        k -= 1
    return k


def _move_bare_line(lines: list[str], at: int, start: int, end: int) -> tuple[list[str], str] | None:
    """Make the bare line ``at`` part of a task: indented in place when it follows a task
    entry of the same group (the task above), or, when it sits right under a group heading,
    moved into the group's first task (GN-142's pointer line, fixed by hand in #273).
    None when there is no such task."""
    above = next((i for i in range(at - 1, start - 1, -1) if _top_level(lines[i])), None)
    if above is not None and _TOP_CHECKBOX.match(_bare(lines[above])):
        out = list(lines)
        out[at] = "  " + lines[at]
        return out, f"indented the bare line {at + 1} into the task above"
    if above is None or not _GROUP_HEADING.match(_bare(lines[above])):
        return None
    first = next((i for i in range(at + 1, end)
                  if _TOP_CHECKBOX.match(_bare(lines[i])) or _GROUP_HEADING.match(_bare(lines[i]))), None)
    if first is None or not _TOP_CHECKBOX.match(_bare(lines[first])):
        return None                     # a group without tasks
    eol = "\r\n" if lines[first].endswith("\r\n") else "\n"
    out = lines[:at] + lines[at + 1:]
    first -= 1
    place = _entry_end(out, first, end - 1)
    # Keep the closing "Recommended:" / "Repo:" lines last, as agents write them.
    while place > first + 1 and re.match(r"^\s+(Recommended|Repo):", out[place - 1]):
        place -= 1
    out.insert(place, "  " + _bare(lines[at]) + eol)
    title = re.sub(r"^[-*+]\s+\[[ xX]\]\s+", "", out[first].strip())[:40]
    return out, f"moved the bare line {at + 1} under its group heading into the group's first task ({title})"


def _indent_bare_lines(source: str, owner_tag: str, archive: str, fixes: list[str]) -> str:
    for _ in range(MAX_BARE_LINES):
        m = _BARE.match(_strict_error(source, owner_tag, archive))
        if not m:
            return source
        span = _find_next_span(source)
        at = _file_index(source, int(m.group(1)))
        lines = source.splitlines(keepends=True)
        if span is None or at is None or not span[1] <= at < span[2]:
            return source
        moved = _move_bare_line(lines, at, span[1], span[2])
        if moved is None:
            return source               # no task to take it: the alert says so
        lines, fix = moved
        fixes.append(fix)
        source = "".join(lines)
    return source


def _task_line(lines: list[str], tid: str) -> tuple[str, str] | None:
    """The group heading above unchecked task ``tid`` in ``## Next`` and its task line."""
    span = _find_next_span("".join(lines))
    if span is None:
        return None
    heading = ""
    task = re.compile(rf"^[-*+]\s+\[ \]\s+\[{re.escape(tid)}\]")
    for i in range(span[1], span[2]):
        raw = _bare(lines[i])
        if _GROUP_HEADING.match(raw):
            heading = lines[i]
        if task.match(raw):
            return heading, lines[i]
    return None


def _restore(before: str, tid: str, archive: str, today: str) -> str:
    """``archive`` with ``tid`` (its line as it was in ``before``) added as done under its group,
    with a note line saying why. The description stays out, like most archived tasks."""
    found = _task_line(before.splitlines(keepends=True), tid)
    if found is None:
        return archive
    heading, line = found
    eol = "\r\n" if line.endswith("\r\n") else "\n"
    ticked = re.sub(rf"\[ \]\s+(\[{re.escape(tid)}\])\s*", lambda m: f"[x] {m.group(1)} {today} ", line, count=1)
    block = _ensure_newline([ticked]) + [f"  {RESTORED_NOTE}{eol}"]
    lines = _ensure_newline((archive or TASKS_HEADER).splitlines(keepends=True))
    _insert_under_group(lines, heading or "### Other\n", block)
    return "".join(lines)


def repair_map(source: str, archive: str, owner_tag: str, *, before: str = "",
               today: str | None = None) -> MapRepair:
    """Check a STATUS.md as the queue does and repair the two known shapes.

    ``before`` is the file as it was before the merge ("" when unknown): an
    unchecked task in it that is now neither in ``## Next`` nor archived was
    deleted by the merge. The result has new texts only when the map is valid
    after the repairs; otherwise ``problem`` holds the parser's error."""
    day = today or dt.date.today().isoformat()
    result = MapRepair()
    if not parse_status_map(next_markdown(source), owner_tag=owner_tag).enabled \
            and not parse_status_map(next_markdown(before), owner_tag=owner_tag).enabled:
        return result                   # not a task map, before or now
    status, new_archive = source, archive
    for tid in vanished_tasks(before, source, archive) if before else []:
        restored = _restore(before, tid, new_archive, day)
        if restored != new_archive:
            new_archive = restored
            result.fixes.append(f"restored {tid} as done in {TASKS_ARCHIVE} (the merge deleted it unticked)")
    if new_archive != archive:
        status = _ensure_pointer(status, True, False)   # the queue reads the archive only when linked
    status = _indent_bare_lines(status, owner_tag, new_archive, result.fixes)
    error = _strict_error(status, owner_tag, new_archive)
    if error:
        result.problem = _file_lines(error, status)
        return result
    if status != source:
        result.status = status
    if new_archive != archive:
        result.archive = new_archive
    return result


def map_paths(files: list[str]) -> dict[str, str]:
    """STATUS.md paths whose map a change to ``files`` touches, by project folder ("" = the root)."""
    found: dict[str, str] = {}
    for name in files:
        m = _STATUS_PATH.match(name)
        if m:
            slug = m.group(1) or ""
            found[slug] = f"projects/{slug}/STATUS.md" if slug else "STATUS.md"
    return found


def project_id(repo: str, path: str) -> str:
    """``x/demo`` + ``projects/web/STATUS.md`` -> ``x/demo/web`` (the hub's project ids)."""
    m = re.match(r"^projects/([^/]+)/STATUS\.md$", path)
    return f"{repo}/{m.group(1)}" if m else repo


def status_path(pid: str) -> tuple[str, str]:
    owner, repo, *project = pid.split("/")
    return f"{owner}/{repo}", (f"projects/{project[0]}/STATUS.md" if project else "STATUS.md")


# ------------------------------------------------------------------- GitHub
class MapGuard:
    """Runs the check after a merge, in its own thread, and lands or reports the repair.

    ``github`` needs ``merge_changes``, ``map_files``, ``file_at``,
    ``open_map_repair``, ``checks``, ``merge`` and ``delete_branch`` (``baton.github.Hub``).
    ``alert(entry)`` sends one Telegram line; ``on_repaired()`` re-runs the queue."""

    def __init__(self, github, owner_tag: str, *, alert: Callable[[dict], None] | None = None,
                 on_repaired: Callable[[], None] | None = None):
        self.github = github
        self.owner_tag = owner_tag
        self.alert = alert
        self.on_repaired = on_repaired
        self.ci_poll, self.ci_grace, self.ci_timeout = 15, 120, 30 * 60
        self._lock = threading.Lock()
        self._repairing: set[str] = set()      # projects with a repair PR in flight
        self._alerted: dict[str, str] = {}     # project -> the last problem sent

    def busy(self) -> bool:
        """A repair PR is waiting for its checks: an update or restart would leave it open."""
        return bool(self._repairing)

    @classmethod
    def supported(cls, github) -> bool:
        needed = ("merge_changes", "map_files", "file_at", "open_map_repair", "checks", "merge")
        return github is not None and all(callable(getattr(github, n, None)) for n in needed)

    def start(self, repo: str, merge_sha: str, *, also: str = "", expects_ci: bool = True,
              log: Callable[[str], None] = lambda _text: None) -> threading.Thread | None:
        if not self.supported(self.github):
            return None
        thread = threading.Thread(target=self.after_merge, args=(repo, merge_sha),
                                  kwargs={"also": also, "expects_ci": expects_ci, "log": log}, daemon=True)
        thread.start()
        return thread

    def after_merge(self, repo: str, merge_sha: str, *, also: str = "", expects_ci: bool = True,
                    log: Callable[[str], None] = lambda _text: None) -> list[dict]:
        """Check each map the merge ``merge_sha`` in ``repo`` changed, plus project ``also``.
        Returns one dict per map checked (for the log and the tests)."""
        targets: dict[str, tuple[str, str]] = {}          # pid -> (path, parent commit or "")
        parent = ""
        if merge_sha:
            try:
                parent, files = self.github.merge_changes(repo, merge_sha)
                for path in map_paths(files).values():
                    targets[project_id(repo, path)] = (path, parent)
            except Exception as exc:  # still check the task's own map below
                log(f"!! Map guard: could not read what the merge changed ({type(exc).__name__})")
        if also and also not in targets:
            targets[also] = (status_path(also)[1], parent if status_path(also)[0].casefold()
                             == repo.casefold() else "")
        results = []
        for pid, (path, before_ref) in targets.items():
            try:
                # The worktree's workflows say nothing about another repository: wait for its checks.
                same = status_path(pid)[0].casefold() == repo.casefold()
                results.append(self._check(pid, path, before_ref, expects_ci or not same, log))
            except Exception as exc:  # one project's failure must not hide the others
                log(f"!! Map guard: could not check {pid} ({type(exc).__name__}): {str(exc)[:200]}")
                results.append({"pid": pid, "outcome": "error"})
        return results

    def _check(self, pid: str, path: str, before_ref: str, expects_ci: bool,
               log: Callable[[str], None]) -> dict:
        with self._lock:
            if pid in self._repairing:
                log(f"== Map guard: {pid} already has a repair under way")
                return {"pid": pid, "outcome": "busy"}
        repo = status_path(pid)[0]
        files = self.github.map_files(repo, path)
        if files is None:
            return {"pid": pid, "outcome": "missing"}
        before = ""
        if before_ref:
            before = self.github.file_at(repo, path, before_ref) or ""
        repair = repair_map(files["status"], files["archive"], self.owner_tag, before=before)
        if repair.problem:
            log(f"!! Map guard: {pid} is not a valid map: {repair.problem}")
            self._send(pid, {"kind": "invalid", "problem": repair.problem})
            return {"pid": pid, "outcome": "invalid", "problem": repair.problem}
        if not repair.changed:
            with self._lock:
                self._alerted.pop(pid, None)
            log(f"== Map guard: the task map of {pid} is valid")
            return {"pid": pid, "outcome": "ok"}
        changes = {}
        if repair.status is not None:
            changes[path] = repair.status
        if repair.archive is not None:
            changes[archive_path(path)] = repair.archive
        with self._lock:
            if pid in self._repairing:
                return {"pid": pid, "outcome": "busy"}
            self._repairing.add(pid)
        try:
            what = "; ".join(repair.fixes)
            body = (f"Baton's map guard (GN-174) found the task map of `{pid}` broken after a merge "
                    f"and repaired it:\n\n" + "\n".join(f"- {f}" for f in repair.fixes)
                    + "\n\nOnly STATUS.md and its archive change. Baton merges this when the checks pass.")
            pr = self.github.open_map_repair(repo, files["branch"], files["head"], changes,
                                             f"Map guard: repair the task map of {pid}", body)
            log(f"== Map guard: {pid}: {what}; repair PR {pr['url']}")
            merged = self._land(repo, pr, expects_ci, log)
        finally:
            with self._lock:
                self._repairing.discard(pid)
        if not merged[0]:
            self._send(pid, {"kind": "repair_open", "problem": merged[1], "pr_url": pr["url"], "fixes": repair.fixes})
            return {"pid": pid, "outcome": "repair_open", "pr_url": pr["url"], "why": merged[1]}
        with self._lock:
            self._alerted.pop(pid, None)
        if self.on_repaired is not None:
            try:
                self.on_repaired()
            except Exception as exc:  # the repair is merged; the next dispatch picks it up
                log(f"!! Map guard: could not restart the queue ({type(exc).__name__})")
        return {"pid": pid, "outcome": "repaired", "pr_url": pr["url"], "fixes": repair.fixes}

    def _land(self, repo: str, pr: dict, expects_ci: bool, log: Callable[[str], None]) -> tuple[bool, str]:
        """Merge the repair PR once its checks pass. (merged, why not)."""
        start = time.monotonic()
        while True:
            try:   # TL-05: a blip (a 502, a rate limit) is retried before it gives up
                c, paused = through_blips(lambda: self.github.checks(repo, pr["sha"]), time.sleep,
                                          self.ci_poll, note=lambda text: log(f"== Map guard: {text}"),
                                          rate=getattr(self.github, "rate", None))
            except Exception as exc:  # left open; the alert names the PR
                log(f"!! Map guard: could not read the checks of {pr['url']} ({type(exc).__name__})")
                return False, f"GitHub did not show its checks: {str(exc)[:200]}"
            start += paused
            waited = time.monotonic() - start
            if c["failed"]:
                return False, "its checks failed on GitHub: " + ", ".join(sorted(set(c["failed"]))[:5])
            if not c["pending"] and (c["passed"] or (not expects_ci and waited >= self.ci_grace)):
                break
            if waited >= self.ci_timeout:
                return False, f"its checks had not finished after {self.ci_timeout // 60} minutes"
            time.sleep(self.ci_poll)
        try:
            self.github.merge(repo, pr["number"], pr["sha"])
        except Exception as exc:  # left open; the alert names the PR
            log(f"!! Map guard: could not merge {pr['url']} ({type(exc).__name__})")
            return False, f"GitHub did not merge it: {str(exc)[:200]}"
        delete = getattr(self.github, "delete_branch", None)
        if callable(delete):
            try:
                delete(repo, pr["branch"])
            except Exception as exc:  # the repair is merged either way
                log(f"== Map guard: could not delete {pr['branch']} ({type(exc).__name__})")
        invalidate = getattr(self.github, "invalidate", None)
        if callable(invalidate):
            invalidate()
        log(f"== Map guard: merged the repair {pr['url']}")
        return True, ""

    def _send(self, pid: str, entry: dict[str, Any]) -> None:
        """One line per new problem: the same broken map after the next merge stays quiet."""
        key = f"{entry['kind']}:" + re.sub(r"\bLine \d+", "Line", entry["problem"])   # lines shift
        with self._lock:
            if self._alerted.get(pid) == key:
                return
            self._alerted[pid] = key
        if self.alert is None:
            return
        try:
            self.alert({"pid": pid, **entry})
        except Exception as exc:  # the task log already has the problem
            _log.warning("Could not send the map guard notice (%s)", type(exc).__name__)
