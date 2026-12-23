"""HX-94: what a step gave besides the text the page shows: its pictures, and the whole of a long output.

A tool may answer with pictures (a screen of Blender, a PNG the agent read) and Huo said nothing of
them; of a long output it kept the two ends. Both are now files beside the ones he attached
(`<data>/chat-uploads/<chat>/`), so they are served, counted and deleted like those (chat_files.py).
The step only names them: `pictures` and `whole`.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import db
from .artifacts import detect_image_mime
from .models import CHAT_MAX_IMAGE_BYTES, validate_image_data_url      # by its first bytes

MAX_PICTURES = 4                     # of one step
SHOWN = 20_000                       # characters of an output the page gets
WHOLE_FROM = 4_000                   # what a saved conversation keeps of it (chat_history.py)
MAX_WHOLE = 4_000_000
_EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
_OURS = re.compile(r"^[A-Za-z0-9_-]{1,64}/(?:tool|out)_[a-f0-9]{16}\.(?:png|jpg|webp|gif|txt)$")
_IN_JSON = re.compile(r'"([A-Za-z0-9_-]{1,64})/(?:tool|out)_[a-f0-9]{16}\.')
_SECRET = re.compile(r"\.env\b", re.IGNORECASE)
_log = logging.getLogger("baton.step_output")


def clip(text: str, limit: int = SHOWN) -> str:
    """HX-88: of a long output, its beginning and, more of it, its end: that is where a test says what failed."""
    if len(text) <= limit:
        return text
    first = limit * 2 // 5
    return f"{text[:first]}\n… ({len(text) - limit} more characters) …\n{text[first - limit:]}"


def ours(at: Any) -> bool:
    return isinstance(at, str) and _OURS.match(at) is not None


def _data_urls(content: Any) -> Iterable[str]:
    """The pictures of a result, as Claude Code, an MCP server (Codex) and ACP (Gemini, OpenCode) write them."""
    for part in content if isinstance(content, list) else []:
        if isinstance(part, dict) and part.get("type") == "content":
            part = part.get("content")
        if not isinstance(part, dict) or part.get("type") != "image":
            continue
        source = part.get("source") if isinstance(part.get("source"), dict) else part
        kind, data = source.get("media_type") or source.get("mimeType"), source.get("data")
        if isinstance(data, str) and data:
            yield f"data:{kind if isinstance(kind, str) else _kind(data)};base64,{data}"


def _kind(data: str) -> str:
    """What a picture is when nobody says it (one Codex made)."""
    try:
        return detect_image_mime(base64.b64decode(data[:24])) or ""
    except ValueError:
        return ""


def of_file(path: str, root: Path) -> list[dict[str, str]]:
    """A picture of his folder that the agent looked at, as if the tool had answered with it."""
    try:
        target = (Path(root) / path).resolve()
        if not target.is_relative_to(Path(root).resolve()) or not target.is_file() or target.stat().st_size > CHAT_MAX_IMAGE_BYTES:
            return []
        return [{"type": "image", "data": base64.b64encode(target.read_bytes()).decode("ascii")}]
    except (OSError, ValueError):
        return []


def _write(folder: Path, name: str, raw: bytes) -> str:
    target = folder / name
    if not target.exists():
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return f"{folder.name}/{name}"


def pictures(folder: Path | None, content: Any) -> list[str]:
    """Keep the pictures of a result; the name of each, as chat_files.find() takes it."""
    kept: list[str] = []
    for url in _data_urls(content) if folder is not None else ():
        if len(kept) == MAX_PICTURES:
            break
        try:
            kind, raw, _ = validate_image_data_url(url)
            kept.append(_write(folder, f"tool_{hashlib.sha256(raw).hexdigest()[:16]}{_EXTENSIONS[kind]}", raw))
        except (ValueError, OSError) as exc:
            _log.info("a picture of a step was not kept (%s)", type(exc).__name__)
    return list(dict.fromkeys(kept))


def whole(folder: Path | None, out: str, step: dict[str, Any]) -> str:
    """Keep all of an output the page or the history would cut. Not what was read: that is a file of his
    already, and most of what an agent does. Nor what names a `.env`: the history leaves it out too."""
    if folder is None or not WHOLE_FROM < len(out) <= MAX_WHOLE or step.get("kind") == "read":
        return ""
    if any(_SECRET.search(str(step.get(key) or "")) for key in ("title", "input", "name")):
        return ""
    raw = out.encode("utf-8", "replace")
    try:
        return _write(folder, f"out_{hashlib.sha256(raw).hexdigest()[:16]}.txt", raw)
    except OSError as exc:
        _log.info("the whole of an output was not kept (%s)", type(exc).__name__)
        return ""


def add(folder: Path | None, step: dict[str, Any], out: str = "", content: Any = None) -> None:
    """What a result brings, into its step."""
    if out:
        step["output"] = clip(out)
        at = whole(folder, out, step)
        if at:
            step["whole"] = at
        else:
            step.pop("whole", None)
    shown = pictures(folder, content)
    if shown:
        step["pictures"] = shown


# ------------------------------------------------------------------ the end
def folders(data_dir: Path, thread_id: str) -> list[str]:
    """The folders with what the steps of a conversation left, also those of its subagents."""
    with db.connect(data_dir) as conn:
        rows = [r[0] for r in conn.execute("SELECT tools FROM chat_messages WHERE thread_id = ? AND tools LIKE '%/%'", (thread_id,))]
        rows += [r[0] for r in conn.execute("SELECT log FROM chat_helpers WHERE thread_id = ?", (thread_id,))]
    return list(dict.fromkeys(name for text in rows for name in _IN_JSON.findall(text or "")))


def used(data_dir: Path, folder: Path) -> bool:
    """Whether a conversation still shows what a step left in this folder."""
    if not any(folder.glob("tool_*")) and not any(folder.glob("out_*")):
        return False
    like = [f'%"{folder.name}/{kind}_%' for kind in ("tool", "out")]
    with db.connect(data_dir) as conn:
        return any(conn.execute(f"SELECT 1 FROM {table} WHERE {column} LIKE ? OR {column} LIKE ? LIMIT 1", like).fetchone()
                   for table, column in (("chat_messages", "tools"), ("chat_helpers", "log")))


def cleaned(step: dict[str, Any]) -> dict[str, Any]:
    """The names a saved step keeps."""
    found: dict[str, Any] = {}
    shown = [at for at in step.get("pictures") or [] if ours(at)][:MAX_PICTURES] if isinstance(step.get("pictures"), list) else []
    if shown:
        found["pictures"] = shown
    if ours(step.get("whole")):
        found["whole"] = step["whole"]
    return found
