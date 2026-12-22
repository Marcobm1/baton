"""HX-56: what the side panel does with a file besides showing its text: say how it is best seen
(Markdown, a page, a table, a PDF, sound, video), read the words of an Office document or the
names in a zip, serve it whole, and save what he changed.

Nothing here runs what a file holds. A page is drawn in a closed frame by the browser; Office
files and zips are only read, with limits on what they grow to.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from .workbench import MAX_TEXT, WorkbenchError, clean, inside, secret

MAX_FULL = 5_000_000            # bytes of a long text he asks to see whole
MAX_SAVE = 2_000_000            # bytes of one he edits
MAX_PART = 20_000_000           # what one part of an Office file may grow to
MAX_NAMES = 2000                # listed of a zip
MAX_TABLE = 2000                # rows of a sheet
SHOWN = {".md": "markdown", ".markdown": "markdown", ".mdx": "markdown", ".html": "page", ".htm": "page",
         ".csv": "table", ".tsv": "table", ".svg": "drawing", ".ipynb": "notebook"}
PLAYED = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg", ".m4a": "audio/mp4", ".flac": "audio/flac",
          ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".m4v": "video/mp4"}
OFFICE = (".docx", ".pptx", ".xlsx", ".odt", ".ods", ".odp", ".epub")
ZIPS = (".zip", ".jar", ".whl", ".apk", ".vsix")
RAW = {".pdf": "application/pdf", ".svg": "image/svg+xml", **PLAYED}


def how(name: str) -> str:
    """How a text file is also seen, or ""."""
    return SHOWN.get(Path(name).suffix.lower(), "")


def is_media(name: str) -> bool:
    return Path(name).suffix.lower() in (".pdf", *PLAYED)


def binary(target: Path) -> dict[str, Any]:
    """What can be shown of a file that is not text."""
    end = target.suffix.lower()
    if end == ".pdf":
        return {"kind": "pdf"}
    if end in PLAYED:
        return {"kind": "sound" if PLAYED[end].startswith("audio") else "video"}
    try:
        if end in OFFICE:
            return office(target)
        if end in ZIPS:
            with zipfile.ZipFile(target) as z:
                names = z.infolist()
                return {"kind": "zip", "count": len(names), "names": [[i.filename[:300], i.file_size] for i in names[:MAX_NAMES]]}
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, ValueError, OSError, RuntimeError, NotImplementedError):
        return {"kind": "binary"}
    return {"kind": "binary"}


# ------------------------------------------------------------------ Office
def _part(z: zipfile.ZipFile, name: str) -> ElementTree.Element:
    info = z.getinfo(name)
    if info.file_size > MAX_PART:
        raise ValueError("too big")
    with z.open(info) as f:
        data = f.read(MAX_PART + 1)
    if len(data) > MAX_PART or b"<!DOCTYPE" in data[:2000].upper() and b"<!ENTITY" in data.upper():
        raise ValueError("not read")
    return ElementTree.fromstring(data)


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _paragraphs(root: ElementTree.Element, tags: tuple[str, ...] = ("p", "h")) -> list[str]:
    out = []
    for node in root.iter():
        if _name(node.tag) in tags and not any(_name(n.tag) in tags for n in node.iter() if n is not node):
            text = " ".join("".join(node.itertext()).split())
            if text:
                out.append(text)
    return out


def _numbered(z: zipfile.ZipFile, pattern: str) -> list[str]:
    found = [(int(m.group(1)), n) for n in z.namelist() if (m := re.fullmatch(pattern, n))]
    return [n for _i, n in sorted(found)]


def office(target: Path) -> dict[str, Any]:
    """The words of the document, without its looks."""
    end = target.suffix.lower()
    with zipfile.ZipFile(target) as z:
        if end == ".xlsx":
            return {"kind": "sheets", "sheets": _sheets(z)}
        if end == ".docx":
            parts = [_paragraphs(_part(z, "word/document.xml"), ("p",))]
        elif end == ".pptx":
            parts = [_paragraphs(_part(z, n), ("p",)) for n in _numbered(z, r"ppt/slides/slide(\d+)\.xml")]
        elif end == ".epub":
            pages = sorted(n for n in z.namelist() if n.lower().endswith((".xhtml", ".html", ".htm")))
            parts = [_paragraphs(_part(z, n), ("p", "h1", "h2", "h3", "li")) for n in pages[:400]]
        else:
            parts = [_paragraphs(_part(z, "content.xml"))]
    text = "\n\n———\n\n".join("\n\n".join(p) for p in parts if p)
    return {"kind": "words", "text": text[:MAX_TEXT], "cut": len(text) > MAX_TEXT}


def _sheets(z: zipfile.ZipFile) -> list[dict[str, Any]]:
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter() if _name(t.tag) == "t") for si in _part(z, "xl/sharedStrings.xml")]
    titles = [s.get("name") or "" for s in _part(z, "xl/workbook.xml").iter() if _name(s.tag) == "sheet"]
    out = []
    for n, part in enumerate(_numbered(z, r"xl/worksheets/sheet(\d+)\.xml")[:20]):
        rows: list[list[str]] = []
        for row in (r for r in _part(z, part).iter() if _name(r.tag) == "row"):
            cells: list[str] = []
            for cell in row:
                column = 0
                for ch in re.match(r"[A-Z]*", cell.get("r") or "").group(0):    # type: ignore[union-attr]
                    column = column * 26 + ord(ch) - 64
                while column and len(cells) < min(column, 200) - 1:
                    cells.append("")
                value = next((c.text or "" for c in cell if _name(c.tag) == "v"), "")
                if cell.get("t") == "s" and value.isdigit() and int(value) < len(shared):
                    value = shared[int(value)]
                elif cell.get("t") == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iter() if _name(t.tag) == "t")
                cells.append(value[:2000])
            rows.append(cells[:200])
            if len(rows) >= MAX_TABLE:
                break
        out.append({"name": titles[n] if n < len(titles) else str(n + 1), "rows": rows})
    return out


# --------------------------------------------------------------- whole and saved
def raw(folder: Path, rel: str) -> tuple[Path, str]:
    """(file, type) to serve as it is. What a browser would run as a page of Huo is a download."""
    target = inside(folder, rel)
    if secret(rel) or secret(target.name):
        raise WorkbenchError("secret", 403)
    if not target.is_file():
        raise WorkbenchError("gone", 404)
    return target, RAW.get(target.suffix.lower(), "application/octet-stream")


def _read(target: Path) -> tuple[bytes, str]:
    data = target.read_bytes()
    return data, hashlib.sha256(data).hexdigest()


def editable(target: Path) -> str:
    """The mark of the file as it is now, for `write`; "" when it is not edited here."""
    try:
        if target.stat().st_size > MAX_SAVE:
            return ""
        data, mark = _read(target)
        data.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    return "" if b"\0" in data else mark


def write(folder: Path, rel: str, text: str, was: str) -> dict[str, Any]:
    """Save a file he edited, only over the one he saw. Its line ends and its BOM stay."""
    rel = clean(rel)
    target = inside(folder, rel)
    if secret(rel) or secret(target.name):
        raise WorkbenchError("secret", 403)
    if not target.is_file():
        raise WorkbenchError("gone", 404)
    try:
        before, mark = _read(target)
    except OSError as exc:
        raise WorkbenchError("read", 404) from exc
    if mark != was:
        raise WorkbenchError("changed", 409)
    out = text.replace("\r\n", "\n")
    if before.count(b"\r\n") * 2 > before.count(b"\n"):
        out = out.replace("\n", "\r\n")
    data = out.encode("utf-8")
    if before.startswith(b"\xef\xbb\xbf") and not data.startswith(b"\xef\xbb\xbf"):
        data = b"\xef\xbb\xbf" + data
    if len(data) > MAX_SAVE:
        raise WorkbenchError("long", 413)
    try:
        # Whole or not at all, with the same permissions.
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".huo-", delete=False) as f:
            f.write(data)
        os.chmod(f.name, target.stat().st_mode & 0o7777)
        os.replace(f.name, target)
    except OSError as exc:
        Path(f.name).unlink(missing_ok=True)
        raise WorkbenchError("write", 409) from exc
    return {"mark": hashlib.sha256(data).hexdigest(), "size": len(data)}


def create(folder: Path, rel: str, text: str) -> dict[str, Any]:
    """HX-83: a new text file of the folder, with the folders it needs. Never over one that is there."""
    if rel.startswith("/") or not clean(rel):
        raise WorkbenchError("path", 400)
    rel = clean(rel)
    target = inside(folder, rel)
    if secret(rel) or secret(target.name):
        raise WorkbenchError("secret", 403)
    data = text.replace("\r\n", "\n").encode("utf-8")
    if len(data) > MAX_SAVE:
        raise WorkbenchError("long", 413)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "xb") as f:
            f.write(data)
    except FileExistsError as exc:
        raise WorkbenchError("exists", 409) from exc
    except (OSError, ValueError) as exc:
        raise WorkbenchError("write", 409) from exc
    return {"path": rel, "size": len(data)}


def full(target: Path) -> str:
    """A long text whole, up to MAX_FULL."""
    with io.open(target, "rb") as f:
        return f.read(MAX_FULL).decode("utf-8", "replace").replace("\r\n", "\n")
