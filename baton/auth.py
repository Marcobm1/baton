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

One device at a time (HX-77): a token also carries which device it is of, so one can be
signed out by itself; the list is in `devices.py`.

Sliding sign-in (TL-06): a token also carries the date of its first sign-in.
While the browser is used, the middleware swaps a cookie with under 15 days
left for a fresh one of the same generation and the same first sign-in date,
so a device used at least once a month stays in; one unused for 30 days, or
180 days after the key was typed, must sign in again.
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
from dataclasses import dataclass
from pathlib import Path

COOKIE_NAME = "baton_session"
SESSION_MAX_AGE = 30 * 24 * 3600  # 30 days without use; survives restarts until the key rotates
SESSION_RENEW_BELOW = 15 * 24 * 3600   # TL-06: a used cookie with less left than this is renewed
SESSION_ABSOLUTE_MAX = 180 * 24 * 3600  # TL-06: no session outlives its first sign-in by more
LOGIN_MAX_FAILURES = 10
LOGIN_WINDOW_SECONDS = 60.0
GENERATION_KEY = "session_generation"   # the `meta` row that holds the current generation
# Files in the data folder that keep the form tokens across restarts (`stable_token`).
CSRF_TOKEN_FILE = "csrf-token"
LOGIN_CSRF_TOKEN_FILE = "login-csrf-token"

_log = logging.getLogger(__name__)


def _signing_key(access_key: str) -> bytes:
    return hmac.new(access_key.encode("utf-8"), b"baton-session-v1", hashlib.sha256).digest()


def push_seal(access_key: str, generation: int) -> str:
    """HX-59: what a device that gets notices was added with. Another key, or "Sign out everywhere"
    (a new generation), gives another seal, and the devices with the old one get nothing more."""
    if not access_key:
        return "open"
    return hmac.new(_signing_key(access_key), f"push.{generation}".encode("ascii"), hashlib.sha256).hexdigest()[:32]


def _sign(access_key: str, payload: str) -> str:
    return hmac.new(_signing_key(access_key), payload.encode("ascii"), hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Session:
    """What a valid session token says: its generation, first sign-in and end (Unix seconds)."""

    generation: int
    issued: int
    expires: int
    device: str = ""        # HX-77


def make_session_token(access_key: str, *, generation: int = 0, now: float | None = None,
                       max_age: int = SESSION_MAX_AGE, issued: int | None = None, device: str = "") -> str:
    """Create a signed, expiring session token derived from access_key.

    `generation` is signed with the rest: a token only works while it matches
    the current one (see `SessionGeneration`). `issued` is the first sign-in
    (default: now); the token never lasts past `issued + SESSION_ABSOLUTE_MAX`.
    `device` is the one it is of (default: a new one)."""
    if not access_key:
        raise ValueError("access_key must be non-empty")
    if generation < 0:
        raise ValueError("generation must be >= 0")
    device = device or secrets.token_hex(8)
    if not device.isalnum() or not device.isascii():
        raise ValueError("a device id is letters and digits")
    current = time.time() if now is None else now
    first = int(current) if issued is None else int(issued)
    exp = min(int(current + max_age), first + SESSION_ABSOLUTE_MAX)
    nonce = secrets.token_urlsafe(16)
    payload = f"v4.{generation}.{first}.{exp}.{device}.{nonce}"
    return f"{payload}.{_sign(access_key, payload)}"


def read_session_token(token: str | None, access_key: str, *, generation: int = 0,
                       now: float | None = None) -> Session | None:
    """The `Session` in token when it has a valid HMAC for access_key, has not
    expired and belongs to the current `generation`; None otherwise.

    Tokens from before HX-77 (`v3.<gen>.<first>.<exp>.<nonce>.<sig>`) say no device: their nonce tells it.
    Those from before TL-06 (`v2.<gen>.<exp>.<nonce>.<sig>`) and before GN-154
    (`v1.<exp>.<nonce>.<sig>`, generation 0) still work, so an update signs
    nobody out. They were made at sign-in for SESSION_MAX_AGE, so their first
    sign-in is `exp - SESSION_MAX_AGE`."""
    if not token or not access_key:
        return None
    parts, device = token.split("."), ""
    if len(parts) == 4 and parts[0] == "v1":
        _, exp_str, nonce, sig = parts
        token_generation, issued_str = "0", ""
    elif len(parts) == 5 and parts[0] == "v2":
        _, token_generation, exp_str, nonce, sig = parts
        issued_str = ""
    elif len(parts) == 6 and parts[0] == "v3":
        _, token_generation, issued_str, exp_str, nonce, sig = parts
        if not issued_str.isdigit():
            return None
    elif len(parts) == 7 and parts[0] == "v4":
        _, token_generation, issued_str, exp_str, device, nonce, sig = parts
        if not issued_str.isdigit() or not device.isalnum():
            return None
    else:
        return None
    payload = token.rsplit(".", 1)[0]
    if (not exp_str.isdigit() or not token_generation.isdigit() or not nonce
            or len(sig) != 64 or not payload.isascii()):
        return None
    if not secrets.compare_digest(sig, _sign(access_key, payload)):
        return None
    if int(token_generation) != generation:
        return None
    current = time.time() if now is None else now
    exp = int(exp_str)
    if exp <= current:
        return None
    issued = int(issued_str) if issued_str else exp - SESSION_MAX_AGE
    return Session(generation=int(token_generation), issued=issued, expires=exp,
                   device=device or "a" + hashlib.sha256(nonce.encode("ascii")).hexdigest()[:15])


def verify_session_token(token: str | None, access_key: str, *, generation: int = 0,
                         now: float | None = None) -> bool:
    """True only when token has a valid HMAC for access_key, has not expired and
    belongs to the current `generation` (see `read_session_token`)."""
    return read_session_token(token, access_key, generation=generation, now=now) is not None


def renew_session_token(session: Session, access_key: str, *,
                        now: float | None = None) -> tuple[str, int] | None:
    """TL-06: a fresh token and its lifetime in seconds for a valid session with
    under SESSION_RENEW_BELOW left, or None when it needs no renewal or cannot
    get more time (SESSION_ABSOLUTE_MAX after its first sign-in).

    The new token keeps the session's generation and first sign-in, so "Sign out
    every other device" and a key change still end it."""
    current = time.time() if now is None else now
    if session.expires - current >= SESSION_RENEW_BELOW:
        return None
    if min(int(current + SESSION_MAX_AGE), session.issued + SESSION_ABSOLUTE_MAX) <= session.expires:
        return None   # at the 180-day limit: the next sign-in needs the key
    token = make_session_token(access_key, generation=session.generation, now=current,
                               issued=session.issued, device=session.device)
    expires = int(token.split(".")[3])
    return token, max(1, int(expires - current))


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
