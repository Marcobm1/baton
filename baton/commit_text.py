"""Commit and pull request text from what the agent did (TL-22).

Before TL-22 a task's commit body was "Task from Baton, done by X" plus the
whole prompt, and its pull request repeated the prompt, although the agent's
own report (``Task.summary``) already existed when Baton committed. Now:

- the commit body is the report's Summary and Changes (at most
  ``COMMIT_REPORT_CHARS`` characters) and one size line such as
  "Code +80 −10 · Tests +120";
- the pull request body is Summary, Changes and Checks, the size line, then
  the prompt folded under ``<details>``.

Several of the owner's repositories are public, so every piece goes through
``public_text`` first: local absolute paths (``C:\\Users\\…``, ``/home/…``)
are removed, paths inside the task's own folders become repository paths,
and anything shaped like a secret is hidden (``secret_scrub``).

This module only builds text; the runner commits and opens the pull request.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from .artifacts import parse_structured_report
from .pr_patch import change_breakdown
from .secret_scrub import scrub

COMMIT_REPORT_CHARS = 1500   # the report's part of a commit body
PROMPT_CHARS = 20_000        # the prompt folded in a pull request body
SECTION_CHARS = 10_000       # each report section in a pull request body
PR_BODY_CHARS = 60_000       # GitHub refuses bodies past 65,536 characters

LOCAL_PATH = "[local path]"
_KIND_LABELS = {"code": "Code", "test": "Tests", "docs": "Docs"}

# A path never ends in the sentence's punctuation ("…\notes.txt, then").
_NO_END_MARK = r"(?<![.,;:!])"
# A path in backticks may hold spaces ("Varios Proyectos"): the whole span goes.
_TICKED_PATH = re.compile(r"`(?:[A-Za-z]:[\\/]|/(?:home|Users)/)[^`\n]*`")
# A bare drive path (`C:\…` or `C:/…`) runs to the first space or quote. The
# look-behind keeps `https://` and words such as `abc:/` out.
_DRIVE_PATH = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^\s`'\"<>|*?)\]]*" + _NO_END_MARK)
# A home folder on Linux or macOS; `/home/` inside a URL follows a letter, so it stays.
_HOME_PATH = re.compile(r"(?<![A-Za-z0-9_.~/-])/(?:home|Users)/[^\s/`'\"<>]+[^\s`'\"<>)\]]*" + _NO_END_MARK)
_UNC_PATH = re.compile(r"(?<![A-Za-z0-9_])\\\\[A-Za-z0-9_.$-]+\\[^\s`'\"<>|*?)\]]*" + _NO_END_MARK)


def _root_pattern(root: str) -> re.Pattern[str] | None:
    """`root` in either slash style and any case, followed by a separator or the end."""
    root = root.rstrip("\\/")
    if len(root) < 3:
        return None
    parts = [re.escape(p) for p in re.split(r"[\\/]+", root) if p]
    if not parts:
        return None
    lead = "" if re.match(r"^[A-Za-z]:", root) else r"[\\/]"
    return re.compile(lead + r"[\\/]+".join(parts) + r"(?:[\\/]+|(?![^\s`'\"<>]))", re.I)


def strip_local_paths(text: str, roots: Iterable[str | Path] = ()) -> str:
    """`text` without local absolute paths.

    A path inside one of `roots` (the task's worktree, its local clone) keeps
    its repository part, with forward slashes: ``C:\\…\\wt\\baton\\runner.py``
    becomes ``baton/runner.py``. Any other absolute path becomes
    ``[local path]``."""
    if not text:
        return ""
    # Longest root first, so a worktree inside the data folder wins.
    for root in sorted({str(r) for r in roots if r}, key=len, reverse=True):
        pattern = _root_pattern(root)
        if pattern is not None:
            text = _rewrite_under(pattern, text)
    text = _TICKED_PATH.sub(f"`{LOCAL_PATH}`", text)
    text = _UNC_PATH.sub(LOCAL_PATH, text)
    text = _DRIVE_PATH.sub(LOCAL_PATH, text)
    return _HOME_PATH.sub(LOCAL_PATH, text)


_REL_TAIL = re.compile(r"[^\s`'\"<>|*?)\]]*")


def _rewrite_under(pattern: re.Pattern[str], text: str) -> str:
    """Replace each `pattern` match and the path after it with that path, slashes forward."""
    out: list[str] = []
    pos = 0
    for match in pattern.finditer(text):
        if match.start() < pos:
            continue
        tail = _REL_TAIL.match(text, match.end())
        rel = tail.group(0) if tail else ""
        out.append(text[pos:match.start()])
        out.append(rel.replace("\\", "/") or ".")
        pos = match.end() + len(rel)
    out.append(text[pos:])
    return "".join(out)


def public_text(text: str, roots: Iterable[str | Path] = ()) -> str:
    """Text fit for a public repository: no local paths, no secret-shaped strings."""
    return scrub(strip_local_paths(text or "", roots))


def _cut(text: str, limit: int) -> str:
    """At most `limit` characters, cut at a line end when one is near, with "…"."""
    text = text.strip()
    if len(text) <= limit:
        return text
    head = text[:limit - 2]
    nl = head.rfind("\n")
    if nl > limit // 2:
        return head[:nl].rstrip() + "\n…"
    return head.rstrip() + "…"


def size_line(numstat: str) -> str:
    """"Code +80 −10 · Tests +120" from `git diff --cached --numstat` ("" if empty).

    Reads every file (``Task.diff_stat`` keeps only the first 50 paths). Binary
    files count as files with no lines; a kind with no lines is left out."""
    files = []
    for raw in (numstat or "").splitlines():
        parts = raw.split("\t", 2)
        if len(parts) != 3 or not parts[2].strip():
            continue
        ins, dels, path = parts
        files.append({"path": path.strip(), "additions": int(ins) if ins.isdigit() else 0,
                      "deletions": int(dels) if dels.isdigit() else 0})
    pieces = []
    for row in change_breakdown(files):
        if not row["additions"] and not row["deletions"]:
            continue
        piece = f"{_KIND_LABELS[row['kind']]} +{row['additions']}"
        if row["deletions"]:
            piece += f" \u2212{row['deletions']}"
        pieces.append(piece)
    return " \u00b7 ".join(pieces)


def _sections(summary: str) -> dict[str, str]:
    """The report's sections; an unstructured report counts as its Summary."""
    summary = (summary or "").strip()
    if not summary:
        return {}
    return parse_structured_report(summary) or {"summary": summary}


def commit_message(title: str, *, summary: str, details: str, agent_name: str,
                   numstat: str = "", roots: Iterable[str | Path] = ()) -> str:
    """The whole commit message: the title, then what was done.

    Without a report the prompt stands in for it, cut to the same length."""
    roots = list(roots)
    sec = _sections(summary)
    report = "\n\n".join(sec[k] for k in ("summary", "changes") if sec.get(k))
    if not report and details.strip():
        report = "Task:\n" + details.strip()
    parts = [_cut(public_text(report, roots), COMMIT_REPORT_CHARS)] if report else []
    if size := size_line(numstat):
        parts.append(size)
    parts.append(f"Task from Baton, done by {agent_name}.")
    return f"{title}\n\n" + "\n\n".join(p for p in parts if p)


def pr_body(*, summary: str, details: str, agent_name: str, after: str,
            numstat: str = "", roots: Iterable[str | Path] = ()) -> str:
    """The pull request body: Summary, Changes, Checks, the size line, the folded prompt."""
    roots = list(roots)
    sec = _sections(summary)
    parts = [f"## {label}\n\n{_cut(public_text(sec[key], roots), SECTION_CHARS)}"
             for key, label in (("summary", "Summary"), ("changes", "Changes"), ("checks", "Checks"))
             if sec.get(key)]
    if size := size_line(numstat):
        parts.append(size)
    prompt = _cut(public_text(details, roots), PROMPT_CHARS)
    if prompt:
        # A `</details>` in the prompt would close the fold early.
        prompt = re.sub(r"(?i)</details\s*>", "&lt;/details&gt;", prompt)
        label = f"The task Baton sent to {agent_name}"
        parts.append(f"<details>\n<summary>{label}</summary>\n\n{prompt}\n\n</details>")
    else:
        parts.append(f"Task sent from Baton to **{agent_name}** on my computer.")
    if after:
        parts.append(after)
    return _cut("\n\n".join(parts), PR_BODY_CHARS)
