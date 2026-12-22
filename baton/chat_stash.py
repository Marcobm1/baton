"""HX-60: messages he wrote and keeps for later (Ctrl+S), with what was attached to them.

They are on the server, so one kept on the phone is there on the PC. The list has the words; the
pictures and the documents stay in a file of their own, read when he takes the message back.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from pathlib import Path
from typing import Any

from . import chat_files, db

FOLDER = "chat-stash"
MAX_KEPT = 100
MAX_BYTES = 45 * 1024 * 1024          # ten pictures of 4 MB, as they travel
MAX_TEXT = 120_000
_ID = re.compile(r"^[a-f0-9]{16}$")
_log = logging.getLogger(__name__)


class StashError(ValueError):
    """What he asked cannot be done; the text is a key of `i18n`."""


def _file(data_dir: Path, ident: str) -> Path:
    return Path(data_dir) / FOLDER / f"{ident}.json"


def tokens(data_dir: Path) -> set[str]:
    """The uploads that wait with a kept message: the daily tidying leaves them."""
    with db.connect(data_dir) as conn:
        return {t for row in conn.execute("SELECT tokens FROM chat_stash WHERE tokens != ''") for t in row["tokens"].split()}


def listed(data_dir: Path) -> list[dict[str, Any]]:
    with db.connect(data_dir) as conn:
        rows = conn.execute("SELECT id, SUBSTR(text, 1, 400) AS text, attachments, at FROM chat_stash ORDER BY at DESC").fetchall()
    return [dict(row) for row in rows]


def keep(data_dir: Path, text: Any, images: Any = None, documents: Any = None, files: Any = None) -> str:
    """Keep one. `images`: data URLs; `documents`: read ones; `files`: uploads by their token."""
    text = text.strip() if isinstance(text, str) else ""
    images = [x for x in images or [] if isinstance(x, str) and x.startswith("data:image/")] if isinstance(images, list) else []
    documents = [{k: d[k] for k in ("name", "kind", "text") if isinstance(d.get(k), str)} for d in documents if isinstance(d, dict)] if isinstance(documents, list) else []
    files = [{"token": f["token"], "name": str(f.get("name") or "")[:200], "size": f["size"] if isinstance(f.get("size"), int) else 0}
             for f in files if isinstance(f, dict) and isinstance(f.get("token"), str)] if isinstance(files, list) else []
    count = len(images) + len(documents) + len(files)
    if not text and not count:
        raise StashError("stash_empty")
    body = json.dumps({"images": images, "documents": documents, "files": files}, ensure_ascii=False)
    if len(text) > MAX_TEXT or len(body.encode("utf-8")) > MAX_BYTES:
        raise StashError("stash_too_big")
    chat_files.held(data_dir, [f["token"] for f in files])         # DocumentError when one is gone
    ident = secrets.token_hex(8)
    with db.connect(data_dir) as conn:
        if conn.execute("SELECT COUNT(*) FROM chat_stash").fetchone()[0] >= MAX_KEPT:
            raise StashError("stash_full")
    if count:
        _file(data_dir, ident).parent.mkdir(parents=True, exist_ok=True)
        _file(data_dir, ident).write_text(body, encoding="utf-8")
    with db.connect(data_dir) as conn:
        conn.execute("INSERT INTO chat_stash (id, text, attachments, tokens, at) VALUES (?, ?, ?, ?, ?)",
                     (ident, text, count, " ".join(f["token"] for f in files), time.time()))
    return ident


def take(data_dir: Path, ident: str, *, keep_it: bool = False) -> dict[str, Any] | None:
    """The whole message, and it leaves the list (its uploads wait again as any other)."""
    if not _ID.match(str(ident)):
        return None
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT text, attachments FROM chat_stash WHERE id = ?", (ident,)).fetchone()
    if row is None:
        return None
    rest: dict[str, Any] = {"images": [], "documents": [], "files": []}
    if row["attachments"]:
        try:
            rest |= json.loads(_file(data_dir, ident).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            _log.warning("What was attached to a kept message cannot be read (%s)", type(exc).__name__)
    if not keep_it:
        remove(data_dir, ident)
    return {"text": row["text"], **rest}


def remove(data_dir: Path, ident: str) -> bool:
    if not _ID.match(str(ident)):
        return False
    with db.connect(data_dir) as conn:
        gone = conn.execute("DELETE FROM chat_stash WHERE id = ?", (ident,)).rowcount > 0
    _file(data_dir, ident).unlink(missing_ok=True)
    return gone
