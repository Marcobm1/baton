"""Read-only patch view for a task's pull request (GN-84).

GitHub's compare API (`base...head_sha`) returns the PR's changed files with a
unified-diff `patch` per file, pinned to one commit. These helpers keep that
answer small enough to hold in memory and split a patch into typed lines for
the template; they never touch the file system or run git.
"""

from __future__ import annotations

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
        })
    return files


def patch_lines(patch: str) -> list[tuple[str, str]]:
    """Split a unified diff into (kind, text) pairs: hunk, add, del, meta or ctx."""
    out: list[tuple[str, str]] = []
    for line in patch.split("\n"):
        if line.startswith("@@"):
            kind = "hunk"
        elif line.startswith("+"):
            kind = "add"
        elif line.startswith("-"):
            kind = "del"
        elif line.startswith("\\"):
            kind = "meta"     # "\ No newline at end of file"
        else:
            kind = "ctx"
        out.append((kind, line))
    return out
