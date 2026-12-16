"""Parse and validate STATUS.md files.

A STATUS.md is Markdown with a YAML front matter block:

    ---
    name: My project
    status: active        # active | planned | paused | done
    priority: high        # high | medium | low
    summary: One line about what this is.
    next: The very next concrete step.
    updated: 2026-11-23
    updated_by: claude-code
    depends_on: [Other project]   # optional: blocked until these are done
    parent: Bigger project        # optional: this is a subproject of it
    ---

    ## Done recently
    - ...

    ## Next
    - [ ] a task
    - [x] a finished task

Everything after the front matter is free Markdown. Check boxes in the body
are counted to show a progress bar.

Finished tasks may live in an archive next to the file, ``docs/tasks-done.md``
(written by ``baton status compact``). Baton reads it for progress counts and
for ``(after: ...)`` references to archived tasks; agents do not need to.
"""

from __future__ import annotations

import datetime as dt
import re
from functools import cached_property
from dataclasses import dataclass, field
from typing import Any

import yaml

from .project_detail import DEFAULT_OWNER_TAG, normalize_owner_tag, sections

STATUSES = ("active", "planned", "paused", "done")
PRIORITIES = ("high", "medium", "low")
REQUIRED = ("name", "status", "updated")

_FRONT_MATTER = re.compile(r"\A﻿?---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.S)
# Only top-level checkboxes count toward project progress (indented subtasks do not).
_BOX = re.compile(r"^[-*+]\s+\[( |x|X)\]\s", re.M)
_ARCHIVED = re.compile(r"^[-*+]\s+\[[xX]\]\s+(?:\[([A-Z][A-Z0-9]{0,3}-\d{1,4})\])?", re.M)

# Archives written by `baton status compact`, relative to the STATUS.md folder.
TASKS_ARCHIVE = "docs/tasks-done.md"
DECISIONS_ARCHIVE = "docs/decisions.md"
HISTORY_ARCHIVE = "docs/history.md"


def archive_path(status_path: str, name: str = TASKS_ARCHIVE) -> str:
    """``STATUS.md`` -> ``docs/tasks-done.md``; ``projects/x/STATUS.md`` -> ``projects/x/docs/...``."""
    folder = status_path.rsplit("/", 1)[0] if "/" in status_path else ""
    return f"{folder}/{name}" if folder else name


def uses_archive(source: str) -> bool:
    """Baton fetches the archive only when STATUS.md links to it (compact adds the link)."""
    return TASKS_ARCHIVE.rsplit("/", 1)[1] in source


def archived_tasks(archive: str) -> tuple[frozenset[str], int]:
    """IDs and count of the finished top-level tasks in an archive file."""
    found = _ARCHIVED.findall(archive or "")
    return frozenset(i for i in found if i), len(found)


@dataclass
class Status:
    name: str
    status: str = "active"
    priority: str = "medium"
    summary: str = ""
    next: str = ""
    updated: dt.date | None = None
    updated_by: str = ""
    open_source: bool = False
    tags: list[str] = field(default_factory=list)
    links: dict[str, str] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    parent: str = ""
    body: str = ""
    source: str = ""
    tasks_done: int = 0
    tasks_total: int = 0
    problems: list[str] = field(default_factory=list)
    owner_tag: str = DEFAULT_OWNER_TAG
    archive: str = ""                       # text of docs/tasks-done.md, if any
    archived_ids: frozenset[str] = frozenset()
    archived_done: int = 0                  # already included in tasks_done/tasks_total

    @cached_property
    def sections(self):
        return sections(self.body, owner_tag=self.owner_tag)

    @property
    def next_task(self) -> str:
        """First pending agent checklist item, falling back to an agent front-matter title."""
        upcoming = self.sections.upcoming
        text = upcoming[0].title if upcoming else self.next
        if self.owner_tag and text.startswith(self.owner_tag):
            return ""
        text = re.sub(r"[`*_]", "", text).strip()
        return text

    @property
    def tasks_left(self) -> int:
        return self.tasks_total - self.tasks_done

    @property
    def progress(self) -> int | None:
        if not self.tasks_total:
            return None
        return round(100 * self.tasks_done / self.tasks_total)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "priority": self.priority,
            "summary": self.summary,
            "next": self.next,
            "updated": self.updated.isoformat() if self.updated else None,
            "updated_by": self.updated_by,
            "open_source": self.open_source,
            "tags": self.tags,
            "links": self.links,
            "depends_on": self.depends_on,
            "parent": self.parent,
            "tasks_done": self.tasks_done,
            "tasks_total": self.tasks_total,
            "progress": self.progress,
            "next_task": self.next_task,
            "tasks_left": self.tasks_left,
            "problems": self.problems,
            # GN-210: titles only (no description, line or tag) of the unchecked owner tasks.
            "owner_actions": [item.display_title for item in self.sections.owner_actions],
        }


def _as_date(value: Any) -> dt.date | None:
    if value is None or value == "":
        return None
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        return None


def parse(text: str, fallback_name: str = "", *, owner_tag: str = DEFAULT_OWNER_TAG,
          archive: str = "") -> Status:
    """Parse a STATUS.md. Never raises: problems are collected in .problems.

    ``archive`` is the text of ``docs/tasks-done.md``: its finished tasks count
    toward progress, and its IDs satisfy ``(after: ...)`` dependencies."""
    problems: list[str] = []
    meta: dict[str, Any] = {}
    body = text
    match = _FRONT_MATTER.match(text)
    if not match:
        problems.append("missing YAML front matter (--- ... ---) at the top")
    else:
        body = text[match.end():]
        try:
            loaded = yaml.load(match.group(1), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
            if isinstance(loaded, dict):
                meta = loaded
            else:
                problems.append("front matter is not a key: value mapping")
        except yaml.YAMLError as exc:
            problems.append(f"front matter is not valid YAML: {exc.__class__.__name__}")

    for key in REQUIRED:
        if meta.get(key) in (None, ""):
            problems.append(f"missing required field '{key}'")

    status = str(meta.get("status", "active")).strip().lower()
    if status not in STATUSES:
        problems.append(f"status '{status}' is not one of {', '.join(STATUSES)}")
        status = "active"
    priority = str(meta.get("priority", "medium")).strip().lower()
    if priority not in PRIORITIES:
        problems.append(f"priority '{priority}' is not one of {', '.join(PRIORITIES)}")
        priority = "medium"

    updated = _as_date(meta.get("updated"))
    if meta.get("updated") not in (None, "") and updated is None:
        problems.append("'updated' must be a date like 2026-11-23")

    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    links = meta.get("links") or {}
    if not isinstance(links, dict):
        problems.append("'links' must be a mapping of label: url")
        links = {}

    depends_on = meta.get("depends_on") or []
    if isinstance(depends_on, str):
        depends_on = [d.strip() for d in depends_on.split(",") if d.strip()]
    if not isinstance(depends_on, list):
        problems.append("'depends_on' must be a list of project names")
        depends_on = []

    boxes = _BOX.findall(body)
    archived_ids, archived_done = archived_tasks(archive)
    return Status(
        name=str(meta.get("name") or fallback_name or "Unnamed project"),
        status=status,
        priority=priority,
        summary=str(meta.get("summary") or "").strip(),
        next=str(meta.get("next") or "").strip(),
        updated=updated,
        updated_by=str(meta.get("updated_by") or "").strip(),
        open_source=bool(meta.get("open_source", False)),
        tags=[str(t) for t in tags],
        links={str(k): str(v) for k, v in links.items()},
        depends_on=[str(d).strip() for d in depends_on if str(d).strip()],
        parent=str(meta.get("parent") or "").strip(),
        body=body,
        source=text,
        tasks_done=sum(1 for b in boxes if b.lower() == "x") + archived_done,
        tasks_total=len(boxes) + archived_done,
        problems=problems,
        owner_tag=normalize_owner_tag(owner_tag),
        archive=archive or "",
        archived_ids=archived_ids,
        archived_done=archived_done,
    )


# Every agent reads STATUS.md before it starts, so its size is paid on every task.
# Archived sections (`baton status compact`) leave about 6-8 KB.
MAX_BYTES = 10_000
MAX_LINE = 300


def size_warnings(text: str) -> list[str]:
    """Advice on a STATUS.md that is growing into a diary. Never an error."""
    from .status_compact import section_warnings

    warnings = []
    size = len(text.encode("utf-8"))
    if size > MAX_BYTES:
        warnings.append(
            f"{size / 1000:.1f} KB (limit {MAX_BYTES // 1000} KB): run `baton status compact`, "
            "keep one line per finished entry and link the detail in docs/")
    warnings.extend(section_warnings(text))
    long = [i for i, line in enumerate(text.splitlines(), 1) if len(line) > MAX_LINE]
    if long:
        where = ", ".join(str(i) for i in long[:5]) + (", ..." if len(long) > 5 else "")
        noun = "line" if len(long) == 1 else "lines"
        warnings.append(f"{len(long)} {noun} over {MAX_LINE} characters ({noun} {where}): "
                        "put the detail in a doc and link it")
    return warnings


TEMPLATE = """---
name: {name}
status: active        # active | planned | paused | done
priority: medium      # high | medium | low
summary: One line about what this project is.
next: The very next concrete step.
updated: {today}
updated_by: {who}
open_source: false
---

## Done recently
- {today}: created this STATUS.md

## Next
- [ ] First task
  Describe the work, prerequisites and how to check the result here.

## Blockers
- None

## Decisions
-

## Log
- {today} ({who}): STATUS.md created.
"""


def template(name: str, who: str = "human") -> str:
    return TEMPLATE.format(name=name, today=dt.date.today().isoformat(), who=who)
