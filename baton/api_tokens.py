"""API tokens of other programs: read-only ones (GN-205), GET-only access to Huo's status endpoints,
and the ones of other agents (HX-78), for the conversations and nothing else (`outside.py`).

A small helper such as the Telegram assistant needs to *read* where projects,
quotas, machines, alerts and tasks stand, but must never start a task, press a button
or read anything else. Handing it `BATON_ACCESS_KEY` (or a session cookie)
would give it everything, so Huo issues separate Bearer tokens instead:

  - the raw token is shown once when it is created; Huo stores only its SHA-256
    hash in `baton.sqlite3` (as with machine tokens), never the token itself;
  - a token unlocks only `GET` on `READ_ONLY_PATHS`; every other route and
    every other method answers 401, checked in the auth middleware before any
    route runs;
  - tokens are created, listed and revoked on /settings; "Sign out every other
    device" (GN-154) does not touch them, each one is revoked on its own.

What a token may do is its scope, fixed when it is created: a token of one kind opens
nothing of the other.

See docs/api-tokens.md.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from pathlib import Path
from typing import Any

from . import db

# The only paths a read-only token may read, and only with GET
# (GN-205; /api/tasks: GN-209; /api/needs: GN-210).
READ_ONLY_PATHS = frozenset({"/api/projects", "/api/quotas", "/api/machines", "/api/alerts", "/api/tasks",
                             "/api/needs"})
TOKEN_PREFIX = "baton_ro_"          # makes a leaked token easy to recognise (and to grep for)
# HX-78: the conversations, for another agent. The routes under it ask for the token again, with its scope.
CHATS_PATH = "/api/outside/"
CHATS_PREFIX = "baton_ch_"
READ, CHATS_READ, CHATS = "read", "chats-read", "chats"       # `chats` also starts, writes and stops
CHAT_SCOPES = (CHATS, CHATS_READ)
_PREFIXES = {READ: TOKEN_PREFIX, CHATS_READ: CHATS_PREFIX, CHATS: CHATS_PREFIX}
MAX_TOKEN_LENGTH = 256
LAST_USED_EVERY = 60.0              # write "last used" at most once a minute per token

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def allows(method: str, path: str) -> bool:
    """True when a read-only token may make this request."""
    return method == "GET" and path in READ_ONLY_PATHS


def scopes_for(method: str, path: str) -> tuple[str, ...]:
    """The kinds of token that may make this request. None: no token opens it."""
    if path.startswith(CHATS_PATH):
        return CHAT_SCOPES if method == "GET" else (CHATS,) if method == "POST" else ()
    return (READ,) if allows(method, path) else ()


def _clean_name(name: str) -> str:
    return " ".join(str(name or "").split())[:60]


class ApiTokenStore:
    """API tokens in the `api_tokens` table (hash only)."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    def create(self, name: str, *, scope: str = READ, now: float | None = None) -> tuple[dict[str, Any], str]:
        """Create a token; returns `(token_info, raw_token)`. The raw token is never stored."""
        clean = _clean_name(name)
        if scope not in _PREFIXES:
            raise KeyError(scope)
        if not clean:
            raise ValueError("A name is required.")
        base = _SLUG_RE.sub("-", clean.lower()).strip("-")[:32] or "token"
        token_id = f"{base}-{secrets.token_hex(3)}"
        raw_token = _PREFIXES[scope] + secrets.token_urlsafe(32)
        created = time.time() if now is None else float(now)
        with db.connect(self.data_dir) as conn:
            conn.execute(
                "INSERT INTO api_tokens (id, name, token_hash, scope, created_at, last_used) "
                "VALUES (?, ?, ?, ?, ?, 0.0)",
                (token_id, clean, hash_token(raw_token), scope, created),
            )
        return {"id": token_id, "name": clean, "scope": scope, "created_at": created}, raw_token

    def list(self) -> list[dict[str, Any]]:
        """Every token of both kinds, newest first, without its hash."""
        with db.connect(self.data_dir) as conn:
            rows = conn.execute(
                "SELECT id, name, scope, created_at, last_used FROM api_tokens ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def revoke(self, token_id: str) -> bool:
        with db.connect(self.data_dir) as conn:
            cur = conn.execute("DELETE FROM api_tokens WHERE id = ?", (token_id,))
        return cur.rowcount > 0

    def verify(self, raw_token: str, scopes: tuple[str, ...] = (READ,), *, now: float | None = None) -> dict[str, Any] | None:
        """The token's row when `raw_token` is a live token of one of `scopes`, else None.

        Looking the hash up by value is safe: the token carries 256 random bits,
        so timing on the hash reveals nothing that helps to guess one."""
        if not raw_token or len(raw_token) > MAX_TOKEN_LENGTH or not raw_token.startswith(tuple(_PREFIXES[s] for s in scopes)):
            return None
        digest = hash_token(raw_token)
        with db.connect(self.data_dir) as conn:
            row = conn.execute(
                "SELECT id, name, scope, last_used FROM api_tokens WHERE token_hash = ?", (digest,)
            ).fetchone()
            if row is None or row["scope"] not in scopes:
                return None
            ts = time.time() if now is None else float(now)
            if ts - float(row["last_used"] or 0.0) >= LAST_USED_EVERY:
                conn.execute("UPDATE api_tokens SET last_used = ? WHERE id = ?", (ts, row["id"]))
        return {"id": row["id"], "name": row["name"], "scope": row["scope"]}
