"""Read-only patch view for a task's pull request (GN-84).

GitHub's compare API (`base...head_sha`) returns the PR's changed files with a
unified-diff `patch` per file, pinned to one commit. These helpers keep that
answer small enough to hold in memory and split a patch into typed lines for
the template; they never touch the file system or run git.
"""

from __future__ import annotations

import json
import re
from typing import Any

# One file's patch is shown only below both limits; past them the page links to GitHub.
PATCH_MAX_LINES = 1500
PATCH_MAX_BYTES = 150_000
# All the patches kept for one commit (GitHub lists at most 300 files).
TOTAL_MAX_BYTES = 2_000_000
# GitHub's compare API stops listing files here.
GITHUB_FILE_LIMIT = 300

SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def valid_sha(value: str | None) -> bool:
    """True for a full lowercase hex commit SHA (the only form the page sends)."""
    return bool(SHA_RE.match(value or ""))


def trim_files(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep what the page needs from GitHub's `files` list, with size limits applied.

    Each entry: path, previous_path, status, additions, deletions, patch (str or
    None), lines (patch line count), and why there is no patch: "" (there is
    one), "too_large" (over our limits), "no_diff" (GitHub sent none: a binary
    file, a rename without changes, or a diff GitHub itself found too big).
    """
    files: list[dict[str, Any]] = []
    kept = 0
    for item in raw:
        path = item.get("filename")
        if not isinstance(path, str) or not path:
            continue
        patch = item.get("patch")
        patch = patch if isinstance(patch, str) else None
        lines = patch.count("\n") + 1 if patch else 0
        missing = ""
        if patch is None:
            missing = "no_diff"
        else:
            size = len(patch.encode("utf-8"))
            if lines > PATCH_MAX_LINES or size > PATCH_MAX_BYTES or kept + size > TOTAL_MAX_BYTES:
                patch, missing = None, "too_large"
            else:
                kept += size
        files.append({
            "path": path,
            "previous_path": item.get("previous_filename") or "",
            "status": item.get("status") or "modified",
            "additions": int(item.get("additions") or 0),
            "deletions": int(item.get("deletions") or 0),
            "patch": patch,
            "lines": lines,
            "missing": missing,
            "kind": changed_file_kind(path),
        })
    return files


HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def patch_lines(patch: str) -> list[tuple[str, str, int | None]]:
    """Split a unified diff into (kind, text, new line number) triples.

    kind is hunk, add, del, meta or ctx. GN-159: added and context lines carry
    their line number in the new file (counted from the hunk header), so a
    review note can name `path:line`; hunk, deleted and meta lines carry None.
    """
    out: list[tuple[str, str, int | None]] = []
    new_no: int | None = None
    for line in patch.split("\n"):
        if line.startswith("@@"):
            kind = "hunk"
            m = HUNK_RE.match(line)
            new_no = int(m.group(1)) if m else None
        elif line.startswith("+"):
            kind = "add"
        elif line.startswith("-"):
            kind = "del"
        elif line.startswith("\\"):
            kind = "meta"     # "\ No newline at end of file"
        else:
            kind = "ctx"
        number = None
        if kind in ("add", "ctx") and new_no is not None:
            number, new_no = new_no, new_no + 1
        out.append((kind, line, number))
    return out


# GN-159: what kind of file a changed path is, judged by its name only.
# Tests and docs are told apart; everything else counts as code.
DOC_EXTS = {"md", "markdown", "rst", "txt", "adoc"}
DOC_NAMES = {"readme", "license", "licence", "changelog", "contributing", "notice", "authors"}
DOC_DIRS = {"docs", "doc"}
TEST_DIRS = {"test", "tests", "__tests__", "spec", "specs", "e2e"}
TEST_FILE_RE = re.compile(r"^test_.+\.py$|_test\.(py|go)$|\.(test|spec)\.[a-z]+$|^conftest\.py$")
KINDS = ("code", "test", "docs")


def changed_file_kind(path: str) -> str:
    """"code", "test" or "docs" for a repository path."""
    parts = [p.lower() for p in path.replace("\\", "/").split("/") if p]
    if not parts:
        return "code"
    name, dirs = parts[-1], set(parts[:-1])
    if dirs & TEST_DIRS or TEST_FILE_RE.search(name):
        return "test"
    stem, dot, ext = name.rpartition(".")
    if dirs & DOC_DIRS or (dot and ext in DOC_EXTS) or (stem if dot else name) in DOC_NAMES:
        return "docs"
    return "code"


# HX-89: files that a program writes, by their name: "only code" folds them with the tests.
MADE_RE = re.compile(
    r"(?:^|/)(?:package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|deno\.lock|poetry\.lock|uv\.lock|pdm\.lock|pipfile\.lock"
    r"|cargo\.lock|composer\.lock|gemfile\.lock|podfile\.lock|pubspec\.lock|packages\.lock\.json|go\.sum|flake\.lock|mix\.lock)$"
    r"|\.min\.(?:js|css|mjs)$|\.(?:js|css|mjs)\.map$|\.snap$|_pb2(?:_grpc)?\.pyi?$|\.pb\.go$|\.(?:generated|gen|g)\.[a-z]+$"
    r"|(?:^|/)(?:node_modules|dist|vendor|__snapshots__|__generated__|generated)/")


def beside_code(path: str) -> bool:
    """A test, or a file no hand writes (a lock, a bundle, what a tool generates)."""
    return changed_file_kind(path) == "test" or bool(MADE_RE.search(path.lower()))


def change_breakdown(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Files and lines added and removed per kind (code, test, docs); empty kinds left out."""
    totals = {k: {"kind": k, "files": 0, "additions": 0, "deletions": 0} for k in KINDS}
    for f in files:
        row = totals[f.get("kind") or changed_file_kind(f.get("path") or "")]
        row["files"] += 1
        row["additions"] += int(f.get("additions") or 0)
        row["deletions"] += int(f.get("deletions") or 0)
    return [row for row in totals.values() if row["files"]]


# GN-159: review notes the owner wrote on the patch, turned into a follow-up's text.
# They arrive as JSON from the page (pr-patch.js, from this browser's notes) and are
# trusted only to be short strings and numbers.
NOTES_MAX = 50
NOTE_MAX_CHARS = 1000
QUOTE_MAX_CHARS = 200
PATH_MAX_CHARS = 300
CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def _clean(value: Any, limit: int, *, one_line: bool = False) -> str:
    if not isinstance(value, str):
        return ""
    text = value.replace("\r\n", "\n").replace("\t", "    ")
    if one_line:
        text = text.replace("\n", " ")
    return CONTROL_RE.sub("", text).strip()[:limit]


def parse_review_notes(raw: str) -> list[dict[str, Any]]:
    """The valid notes in `raw` (a JSON list), sorted by path and line; [] for anything else."""
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    notes: list[dict[str, Any]] = []
    for item in data[:NOTES_MAX]:
        if not isinstance(item, dict):
            continue
        path = _clean(item.get("path"), PATH_MAX_CHARS, one_line=True)
        line = item.get("line")
        note = _clean(item.get("note"), NOTE_MAX_CHARS)
        if not path or not note or type(line) is not int or not 0 < line < 10_000_000:
            continue
        notes.append({"path": path, "line": line, "note": note,
                      "quote": _clean(item.get("quote"), QUOTE_MAX_CHARS, one_line=True)})
    notes.sort(key=lambda n: (n["path"], n["line"]))
    return notes


def review_notes_text(notes: list[dict[str, Any]], sha: str, t: dict[str, str]) -> str:
    """The follow-up text: a heading, then per note `path:line`, the quoted line and the note."""
    if not notes:
        return ""
    head = t["pr_notes_followup_head"].format(sha=sha[:7] if valid_sha(sha) else "?")
    blocks = []
    for i, n in enumerate(notes, 1):
        lines = [f"{i}. `{n['path']}:{n['line']}`"]
        if n["quote"]:
            lines.append(f"   > {n['quote']}")
        lines.extend("   " + part for part in n["note"].split("\n"))
        blocks.append("\n".join(lines))
    return head + "\n\n" + "\n\n".join(blocks) + "\n"
