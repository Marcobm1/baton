"""Lightweight session authentication to prevent local privilege escalation.

When BATON_ACCESS_KEY is configured, every route except /healthz, /login and
/static/* requires an HttpOnly, SameSite=Strict cookie signed with HMAC-SHA256
derived from BATON_ACCESS_KEY.

Why signed cookies instead of trusting Tailscale identity headers on loopback:
Baton listens on 127.0.0.1:8787, which is reachable both by Tailscale Serve and
by any restricted local agent (OpenCode, local AI, or a container reaching host
loopback). Any local process can forge HTTP headers such as Tailscale-User-Login,
so loopback headers cannot distinguish the owner from a local agent. By contrast,
BATON_ACCESS_KEY is stripped from every agent subprocess by agent_env(), and an
HttpOnly browser cookie is invisible to scripts and local agent subprocesses.

Sign out all devices (GN-154): every token carries a *generation* number inside
its signed payload, and Huo keeps the current generation in baton.sqlite3.
"Sign out every other device" on /machines adds one to it, so every cookie
signed before is refused, while BATON_ACCESS_KEY stays the same (no `.env`
edit, no restart). The device that pressed the button gets a fresh cookie.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path

COOKIE_NAME = "baton_session"
SESSION_MAX_AGE = 30 * 24 * 3600  # 30 days; survives restarts until the key rotates
LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW_SECONDS = 60.0
GENERATION_KEY = "session_generation"   # the `meta` row that holds the current generation
# Files in the data folder that keep the form tokens across restarts (`stable_token`).
CSRF_TOKEN_FILE = "csrf-token"
LOGIN_CSRF_TOKEN_FILE = "login-csrf-token"

_log = logging.getLogger(__name__)


def _signing_key(access_key: str) -> bytes:
    return hmac.new(access_key.encode("utf-8"), b"baton-session-v1", hashlib.sha256).digest()


def _sign(access_key: str, payload: str) -> str:
    return hmac.new(_signing_key(access_key), payload.encode("ascii"), hashlib.sha256).hexdigest()


def make_session_token(access_key: str, *, generation: int = 0, now: float | None = None,
                       max_age: int = SESSION_MAX_AGE) -> str:
    """Create a signed, expiring session token derived from access_key.

    `generation` is signed with the rest: a token only works while it matches
    the current one (see `SessionGeneration`)."""
    if not access_key:
        raise ValueError("access_key must be non-empty")
    if generation < 0:
        raise ValueError("generation must be >= 0")
    exp = int((time.time() if now is None else now) + max_age)
    nonce = secrets.token_urlsafe(16)
    payload = f"v2.{generation}.{exp}.{nonce}"
    return f"{payload}.{_sign(access_key, payload)}"


def verify_session_token(token: str | None, access_key: str, *, generation: int = 0,
                         now: float | None = None) -> bool:
    """True only when token has a valid HMAC for access_key, has not expired and
    belongs to the current `generation`.

    Tokens from before GN-154 (`v1.<exp>.<nonce>.<sig>`, no generation) count as
    generation 0, so an update does not sign anybody out; the first "Sign out
    every other device" ends them too."""
    if not token or not access_key:
        return False
    parts = token.split(".")
    if len(parts) == 4 and parts[0] == "v1":
        version, exp_str, nonce, sig = parts
        token_generation = "0"
        payload = f"{version}.{exp_str}.{nonce}"
    elif len(parts) == 5 and parts[0] == "v2":
        version, token_generation, exp_str, nonce, sig = parts
        payload = f"{version}.{token_generation}.{exp_str}.{nonce}"
    else:
        return False
    if (not exp_str.isdigit() or not token_generation.isdigit() or not nonce
            or len(sig) != 64 or not payload.isascii()):
        return False
    if not secrets.compare_digest(sig, _sign(access_key, payload)):
        return False
    if int(token_generation) != generation:
        return False
    current = time.time() if now is None else now
    return int(exp_str) > current


class SessionGeneration:
    """The current session generation (GN-154), kept in the `meta` table.

    Read once at start and then from memory: the auth middleware asks on every
    request, and only `bump()` changes it (Huo is one process)."""

    def __init__(self, data_dir: Path | None):
        self.data_dir = data_dir
        self._lock = threading.Lock()
        self.value = self._load()

    def _load(self) -> int:
        if self.data_dir is None:
            return 0
        from . import db

        try:
            raw = db.meta_value(self.data_dir, GENERATION_KEY, "0")
        except Exception as exc:
            # Fail closed: a generation no cookie can carry yet, so every
            # device signs in again, and logins in this process still work.
            _log.warning("Could not read the session generation (%s); every device must sign in again",
                         type(exc).__name__)
            return 1_000_000 + secrets.randbelow(1_000_000)
        return int(raw) if raw.isdigit() else 0

    def bump(self) -> int:
        """End every session signed so far; returns the new generation."""
        with self._lock:
            new = self.value + 1
            if self.data_dir is not None:
                from . import db

                db.set_meta_value(self.data_dir, GENERATION_KEY, str(new))
            self.value = new
            return new


def stable_token(data_dir: Path | None, name: str) -> str:
    """A random form token kept in `data_dir/<name>`, so it outlives a restart.

    The anti-CSRF token used to be new at every start: each self-update then made
    every open page's saves fail with 403, and the chat ignored those failures, so
    what the owner did after an update was silently lost. Kept in a file it stays
    the same; another website still cannot know it. Delete the file to get a new
    one at the next start. Unreadable or unwritable: a fresh one for this run."""
    fresh = secrets.token_urlsafe(32)
    if data_dir is None:
        return fresh
    path = Path(data_dir) / name
    try:
        saved = path.read_text(encoding="ascii").strip()
        if len(saved) >= 32 and saved.replace("-", "").replace("_", "").isalnum():
            return saved
    except (OSError, UnicodeError):
        pass
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(fresh, encoding="ascii")
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except OSError as exc:
        _log.warning("Could not keep the form token (%s); open pages need a reload after a restart",
                     type(exc).__name__)
    return fresh


def check_access_key(submitted: str, access_key: str) -> bool:
    """Constant-time check of the submitted access key."""
    if not access_key:
        return False
    return secrets.compare_digest(submitted.strip().encode("utf-8"), access_key.encode("utf-8"))


def safe_next_path(raw: str | None) -> str:
    """Allow only local relative paths as post-login redirects (no open redirects)."""
    path = (raw or "").strip()
    if (not path or not path.startswith("/") or path.startswith("//")
            or "\\" in path or "\r" in path or "\n" in path
            or path == "/login" or path.startswith("/login?")):
        return "/"
    return path


class LoginRateLimiter:
    """Small in-memory sliding-window throttle against local brute force on /login."""

    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES,
                 window_seconds: float = LOGIN_WINDOW_SECONDS):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = {}

    def _prune(self, bucket: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def is_limited(self, client: str, *, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._failures.get(client)
            if not bucket:
                return False
            self._prune(bucket, t)
            if not bucket:
                self._failures.pop(client, None)
                return False
            return len(bucket) >= self.max_failures

    def record_failure(self, client: str, *, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._failures.setdefault(client, deque())
            self._prune(bucket, t)
            bucket.append(t)

    def reset(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)
