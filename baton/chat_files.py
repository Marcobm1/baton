"""HX-54: the files that go with a message, kept with the conversation.

A picture or a document he attached used to be gone from the page once sent, and its file was
deleted when the agent closed. They stay in `<data>/chat-uploads/<chat>/` while the conversation
exists, and each message remembers which ones went with it. Any other file (a zip, a video, a
database) is uploaded on its own first and waits in `chat-uploads/held/` until the message is
sent; the agent gets its path and opens it with its own tools.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from collections.abc import AsyncIterator, Iterable
from pathlib import Path
from typing import Any

from . import db, step_output
from .chat_documents import DocumentError, is_env_name, safe_name

FOLDER = "chat-uploads"
HELD = "held"
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_FILES = 10                       # per message, besides pictures and documents
MAX_IMAGES = 10                      # per message to an agent (a local model takes fewer)
MAX_LISTED = 30
HELD_SECONDS = 24 * 3600             # an upload nobody sent
MIMES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
_TOKEN = re.compile(r"^[a-f0-9]{16}$")
_PLACE = re.compile(r"^[A-Za-z0-9_-]{1,64}/[^/\\:\x00-\x1f]{1,120}$")


def kind_of(name: str) -> str:
    return "image" if Path(name).suffix.lower() in MIMES else "document" if name.startswith("doc_") else "file"


def shown_name(name: str) -> str:
    """`doc_03_notes.md` is `notes.md` to him."""
    return re.sub(r"^(?:doc|file)_\d+_", "", name)


def entry(path: Path) -> dict[str, Any]:
    """What a message keeps of one of its files."""
    return {"at": f"{path.parent.name}/{path.name}", "name": shown_name(path.name), "kind": kind_of(path.name),
            "size": path.stat().st_size}


def clean(items: Any) -> list[dict[str, Any]]:
    out = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and _PLACE.match(str(item.get("at") or "")) and ".." not in item["at"]:
            size = item.get("size")
            out.append({"at": item["at"], "name": str(item.get("name") or "")[:120], "kind": kind_of(item["at"].split("/")[1]),
                        "size": size if isinstance(size, int) and size >= 0 else 0})
    return out[:MAX_LISTED]


def to_db(items: Any) -> str:
    kept = clean(items)
    return json.dumps(kept, ensure_ascii=False) if kept else ""


def from_db(raw: str) -> list[dict[str, Any]]:
    try:
        return clean(json.loads(raw)) if raw else []
    except ValueError:
        return []


def find(data_dir: Path, at: str) -> tuple[Path, str] | None:
    """(file, type) of what a message kept. Only a picture is served as what it is."""
    if not _PLACE.match(at) or ".." in at or at.startswith(HELD + "/"):
        return None
    target = Path(data_dir) / FOLDER / at
    if target.is_symlink() or not target.is_file():
        return None
    name = target.name
    plain = "text/plain; charset=utf-8" if name.startswith(("doc_", "out_")) else "application/octet-stream"
    return target, MIMES.get(target.suffix.lower(), plain)


# ------------------------------------------------------------------ uploads
async def hold(data_dir: Path, name: Any, chunks: AsyncIterator[bytes]) -> dict[str, Any]:
    """Keep one uploaded file until the message goes."""
    if is_env_name(name):
        raise DocumentError("env")
    from .chat_stash import tokens         # it reads this module

    root = Path(data_dir) / FOLDER / HELD
    tidy(root, tokens(data_dir))
    token = secrets.token_hex(8)
    folder = root / token
    folder.mkdir(parents=True)
    target, size = folder / safe_name(name), 0
    try:
        with open(target, "wb") as out:
            async for chunk in chunks:
                size += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise DocumentError("file_too_large", str(MAX_FILE_BYTES // (1024 * 1024)))
                out.write(chunk)
        if not size:
            raise DocumentError("empty")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return {"token": token, "name": target.name, "size": size}


def tidy(root: Path, keep: Iterable[str] = ()) -> None:
    """Uploads nobody sent go after a day; `keep`: those of a message kept for later (HX-60)."""
    if not root.is_dir():
        return
    kept = set(keep)
    for old in root.iterdir():
        try:
            if old.name not in kept and time.time() - old.stat().st_mtime > HELD_SECONDS:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            continue


def held(data_dir: Path, tokens: Any) -> list[Path]:
    """The uploads a message names, or DocumentError."""
    if tokens in (None, []):
        return []
    if not isinstance(tokens, list) or len(tokens) > MAX_FILES:
        raise DocumentError("too_many", str(MAX_FILES))
    found = []
    for token in tokens:
        folder = Path(data_dir) / FOLDER / HELD / str(token)
        inside = list(folder.iterdir()) if _TOKEN.match(str(token)) and folder.is_dir() else []
        if not inside:
            raise DocumentError("file_gone")
        found.append(inside[0])
    return found


def take(found: list[Path], upload_dir: Path) -> list[Path]:
    """Move them beside the conversation's other files."""
    if not found:
        return []
    upload_dir.mkdir(parents=True, exist_ok=True)
    start, out = len(list(upload_dir.iterdir())), []
    for number, source in enumerate(found, start=start + 1):
        target = upload_dir / f"file_{number:02d}_{source.name}"
        shutil.move(str(source), target)
        shutil.rmtree(source.parent, ignore_errors=True)
        out.append(target)
    return out


# ------------------------------------------------------------------ the end
def folders_of(messages: Iterable[dict[str, Any]]) -> list[str]:
    """The folders of these messages' files, the oldest first."""
    return list(dict.fromkeys(f["at"].split("/")[0] for m in messages for f in m.get("files") or []))


def forget(data_dir: Path, folders: Iterable[str]) -> None:
    """Delete the files of a deleted conversation, unless a copy of it still shows them."""
    for name in folders:
        if not re.match(r"^[A-Za-z0-9_-]{1,64}$", name) or name == HELD:
            continue
        with db.connect(data_dir) as conn:
            used = conn.execute("SELECT 1 FROM chat_messages WHERE files LIKE ? LIMIT 1", (f'%"at": "{name}/%',)).fetchone()
        if used is None and not step_output.used(data_dir, Path(data_dir) / FOLDER / name):
            shutil.rmtree(Path(data_dir) / FOLDER / name, ignore_errors=True)
