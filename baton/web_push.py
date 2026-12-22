"""HX-59: Huo's own notices, on each phone or computer that asked for them (Web Push).

The browser gives an address at its maker's push service (Google, Mozilla, Apple, Microsoft)
and two keys of its own. A notice goes there encrypted for that browser alone (RFC 8291), so
the service in between carries it and cannot read it; it only knows that this computer sent
something. The service worker shows it (`pwa.py`), also with Huo closed.

- **Only known services.** The address comes from a browser, so it is untrusted: https and one
  of `HOSTS`, never followed elsewhere. It cannot be used to make this computer call another.
- **Tied to the session.** Each device keeps the seal of the access key and the session
  generation it was added with. Another key, or "Sign out everywhere", and it gets nothing more.
- **The signing key** (VAPID, RFC 8292) is made here once, stays in the data folder and is no
  password of anything: it only proves that the same computer sends each time.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from . import db
from .auth import SESSION_ABSOLUTE_MAX, SESSION_MAX_AGE

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:                       # an install that has not caught up yet: no notices, all else works
    ec = None  # type: ignore[assignment]

KEY_FILE = "web-push-key.pem"
HOSTS = ("fcm.googleapis.com", "web.push.apple.com", "updates.push.services.mozilla.com")
HOST_ENDS = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
CONTACT = "https://github.com/Marcobm1/baton"      # who to ask about these notices: the project, not him
MAX_DEVICES = 20
MAX_TEXT = 600
RECORD = 4096
TTL = 24 * 3600                                    # how long the service keeps one for a phone that is off
_TAG = re.compile(r"[^A-Za-z0-9_.:-]")

_log = logging.getLogger(__name__)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64(text: str) -> bytes:
    try:
        return base64.b64decode(str(text) + "=" * (-len(str(text)) % 4), altchars=b"-_", validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("not base64") from exc


def allowed(endpoint: str) -> bool:
    """Whether an address belongs to a browser maker's push service."""
    try:
        parts = urlsplit(endpoint)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and port in (None, 443) and not parts.username and len(endpoint) <= 2000
            and (host in HOSTS or host.endswith(HOST_ENDS)))


def device_name(agent: str) -> str:
    """"Edge · Windows" from a browser's user agent; "Browser" when it says nothing known."""
    browser = next((name for mark, name in (("Edg", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("Firefox/", "Firefox"),
                                            ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if mark in agent), "")
    system = next((name for mark, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
                                           ("Mac OS X", "Mac"), ("CrOS", "ChromeOS"), ("Linux", "Linux")) if mark in agent), "")
    return " · ".join(filter(None, (browser, system))) or "Browser"


def _expand(key: bytes, info: bytes, length: int) -> bytes:
    """One block of HKDF-Expand (RFC 5869), all these keys need."""
    return hmac.new(key, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt(text: bytes, client_key: bytes, client_secret: bytes, *, private: Any = None, salt: bytes = b"") -> bytes:
    """`text` for one browser: the body of an aes128gcm message (RFC 8291 and RFC 8188)."""
    private = private or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    theirs = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), client_key)
    ours = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = hmac.new(client_secret, private.exchange(ec.ECDH(), theirs), hashlib.sha256).digest()
    secret = hmac.new(salt, _expand(shared, b"WebPush: info\x00" + client_key + ours, 32), hashlib.sha256).digest()
    key = _expand(secret, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _expand(secret, b"Content-Encoding: nonce\x00", 12)
    head = salt + RECORD.to_bytes(4, "big") + bytes([len(ours)]) + ours
    return head + AESGCM(key).encrypt(nonce, text + b"\x02", None)


class WebPush:
    def __init__(self, data_dir: Path, seal: Callable[[], str], *, client_factory: Callable[[], httpx.Client] | None = None,
                 clock: Callable[[], float] = time.time):
        self.data_dir = Path(data_dir)
        self.seal = seal
        self.clock = clock
        self._client = client_factory or (lambda: httpx.Client(timeout=10.0, follow_redirects=False))
        self._lock = threading.Lock()
        self._key: Any = None

    # ------------------------------------------------------------------ key
    @property
    def available(self) -> bool:
        return ec is not None

    def _private(self) -> Any:
        with self._lock:
            if self._key is None:
                path = self.data_dir / KEY_FILE
                if path.exists():
                    self._key = serialization.load_pem_private_key(path.read_bytes(), None)
                else:
                    key = ec.generate_private_key(ec.SECP256R1())
                    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                    self.data_dir.mkdir(parents=True, exist_ok=True)
                    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                        out.write(pem)
                    self._key = key
            return self._key

    def public_key(self) -> str:
        """What a browser needs to accept notices from this computer and from no other."""
        return b64(self._private().public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))

    def _authorization(self, endpoint: str) -> str:
        parts = urlsplit(endpoint)
        claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": CONTACT}
        signed = ".".join(b64(json.dumps(x, separators=(",", ":")).encode()) for x in ({"typ": "JWT", "alg": "ES256"}, claims))
        r, s = decode_dss_signature(self._private().sign(signed.encode("ascii"), ec.ECDSA(hashes.SHA256())))
        return f"vapid t={signed}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={self.public_key()}"

    # -------------------------------------------------------------- devices
    def _rows(self) -> list[dict[str, Any]]:
        """The devices that may still get one; those of an ended session go."""
        now = self.clock()
        with db.connect(self.data_dir) as conn:
            conn.execute("DELETE FROM push_devices WHERE seal != ? OR seen_at < ? OR (issued > 0 AND issued < ?)",
                         (self.seal(), now - SESSION_MAX_AGE, now - SESSION_ABSOLUTE_MAX))
            return [dict(row) for row in conn.execute("SELECT * FROM push_devices ORDER BY added_at")]

    def any(self) -> bool:
        return self.available and bool(self._rows())

    def devices(self) -> list[dict[str, Any]]:
        return [{"id": r["id"], "name": r["name"], "every": bool(r["every"]), "added_at": r["added_at"], "failed": r["failed"]} for r in self._rows()]

    def end_session(self, session: str) -> None:
        """HX-77: that device was signed out, so it gets nothing more."""
        with db.connect(self.data_dir) as conn:
            conn.execute("DELETE FROM push_devices WHERE session = ? AND session != ''", (session,))

    def add(self, subscription: Any, *, agent: str = "", every: bool | None = None, issued: float = 0, session: str = "") -> dict[str, Any]:
        """Keep a browser's address, or its new keys. ValueError for one that is not a push service's."""
        keys = subscription.get("keys") if isinstance(subscription, dict) else None
        endpoint = str(subscription.get("endpoint") or "") if isinstance(subscription, dict) else ""
        if not isinstance(keys, dict) or not allowed(endpoint):
            raise ValueError("not a push service")
        public, secret = unb64(keys.get("p256dh", "")), unb64(keys.get("auth", ""))
        if len(public) != 65 or len(secret) != 16:
            raise ValueError("bad keys")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public)      # ValueError off the curve
        rows, ident, now = self._rows(), hashlib.sha256(endpoint.encode()).hexdigest()[:16], self.clock()
        if len(rows) >= MAX_DEVICES and all(r["id"] != ident for r in rows):
            raise ValueError("too many devices")
        with db.connect(self.data_dir) as conn:
            conn.execute(
                "INSERT INTO push_devices (id, endpoint, public, secret, name, every, seal, issued, added_at, seen_at, session)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET public = excluded.public, secret = excluded.secret,"
                " name = excluded.name, seal = excluded.seal, issued = excluded.issued, seen_at = excluded.seen_at, session = excluded.session, failed = 0",
                (ident, endpoint, b64(public), b64(secret), device_name(agent), every is not False, self.seal(), issued, now, now, session))
            if every is not None:
                conn.execute("UPDATE push_devices SET every = ? WHERE id = ?", (every, ident))
        return next(d for d in self.devices() if d["id"] == ident)

    def remove(self, ident: str) -> bool:
        with db.connect(self.data_dir) as conn:
            return conn.execute("DELETE FROM push_devices WHERE id = ?", (str(ident),)).rowcount > 0

    # -------------------------------------------------------------- sending
    def send(self, title: str, body: str, *, link: str = "/", tag: str = "", urgent: bool = False, silent: bool = False,
             again: bool = False, shown: bool = False, short: bool = False, only: str = "", ttl: int = TTL) -> tuple[bool, str]:
        """One notice to every device (or to `only` one). `short`: an ordinary answer, only for those that
        asked for every one. `again`: one with the same tag sounds again. `shown`: by the system, also with Huo in front. Returns (any arrived, what happened)."""
        if not self.available:
            return False, "Huo: not available"
        rows = [r for r in self._rows() if (not only or r["id"] == only) and (r["every"] or not short)]
        if not rows:
            return False, "Huo: no device"
        notice = {"title": title[:120], "body": body[:MAX_TEXT], "link": link if link.startswith("/") and not link.startswith(("//", "/\\")) else "/",
                  "tag": _TAG.sub("", tag)[:80], "silent": silent, "again": again, "shown": shown, "asks": urgent}
        payload, sent, wrong = json.dumps(notice, ensure_ascii=False).encode("utf-8"), 0, []
        with self._client() as client:
            for row in rows:
                try:
                    code = self._post(client, row, payload, notice["tag"], urgent, ttl)
                except (httpx.HTTPError, ValueError) as exc:
                    code = 0
                    _log.warning("A notice could not be sent to %s (%s)", row["name"], type(exc).__name__)
                sent += 200 <= code < 300
                if code in (404, 410):                     # the browser let it go: it said no, or was removed
                    self.remove(row["id"])
                    continue
                with db.connect(self.data_dir) as conn:
                    conn.execute("UPDATE push_devices SET failed = ? WHERE id = ?", (0 if 200 <= code < 300 else row["failed"] + 1, row["id"]))
                if not 200 <= code < 300:
                    wrong.append(f"{row['name']}: {code or 'no answer'}")
        return sent > 0, "Huo: " + (", ".join(wrong) if wrong else f"ok ({sent})" if sent else "no device")

    def _post(self, client: httpx.Client, row: dict[str, Any], payload: bytes, tag: str, urgent: bool, ttl: int) -> int:
        if not allowed(row["endpoint"]):
            raise ValueError("not a push service")
        headers = {"TTL": str(max(0, int(ttl))), "Urgency": "high" if urgent else "normal", "Content-Encoding": "aes128gcm",
                   "Content-Type": "application/octet-stream", "Authorization": self._authorization(row["endpoint"])}
        if tag:                                            # one still waiting there is replaced, not added to
            headers["Topic"] = hashlib.sha256(tag.encode()).hexdigest()[:32]
        return client.post(row["endpoint"], content=encrypt(payload, unb64(row["public"]), unb64(row["secret"])), headers=headers).status_code
