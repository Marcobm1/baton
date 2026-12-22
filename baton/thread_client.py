"""HX-78: how a program of this computer asks Huo about its conversations: `baton thread` and `baton mcp`.

Its token is read from a private file of its own (`<data>/tokens/<name>.token`) or from
`BATON_THREAD_TOKEN`; never from the arguments, which other programs can see. It only talks to this computer,
follows no redirect and uses no proxy, so the token goes nowhere else.

Standard library only: an agent starts this each time it opens.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit

TOKEN_ENV = "BATON_THREAD_TOKEN"
SERVING = "serving.json"            # the port the running Huo listens on (`baton serve` writes it)
PORT = 8787
PATH = "/api/outside/"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
TOKEN = re.compile(r"baton_ch_[A-Za-z0-9_-]{20,200}")
TIMEOUT = 200                       # opening an agent in its container takes its time


class Problem(RuntimeError):
    """What to tell whoever asked, in one line."""


def data_folder(given: str = "") -> Path:
    """Not from a `.env` of the folder it runs in: that is some repository's, and must not say where the token is."""
    return Path(given or os.environ.get("BATON_DATA_DIR") or Path.home() / ".baton")


def token_file(data_dir: Path, name: str) -> Path:
    if not NAME.fullmatch(name):
        raise Problem("The name is letters, digits and dashes, such as claude-code.")
    return Path(data_dir) / "tokens" / f"{name}.token"


def keep_token(data_dir: Path, name: str, token: str) -> Path:
    token = token.strip()
    if not TOKEN.fullmatch(token):
        raise Problem("That is not a token for the conversations. Create one in Huo: Settings, Access and security, Connect an agent.")
    path = token_file(data_dir, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        path.parent.chmod(0o700)
    fresh = path.with_suffix(".new")
    fresh.unlink(missing_ok=True)
    # Private from its first moment, not after it is written. On Windows the home folder already is.
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as out:
        out.write(token + "\n")
    os.replace(fresh, path)
    return path


def read_token(data_dir: Path, name: str) -> str:
    given = os.environ.get(TOKEN_ENV, "").strip()
    if given:
        return given
    path = token_file(data_dir, name)
    try:
        if os.name != "nt" and path.stat().st_mode & 0o077:
            raise Problem(f"Others on this computer can read {path}. Run: chmod 600 {path}")
        return path.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError) as exc:
        raise Problem(f"There is no token called {name} on this computer. Create one in Huo (Settings, Access and security, Connect an agent) "
                      f"and keep it with: baton thread token --as {name}") from exc


def thread_id(text: str) -> str:
    """A conversation by its id or by its link in Huo."""
    text = text.strip()
    found = parse_qs(urlsplit(text).query).get("thread", [""])[0] if "thread=" in text else text
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", found):
        raise Problem("That is not a conversation's id nor its link.")
    return found


class Huo:
    def __init__(self, data_dir: Path, name: str = "terminal", url: str = ""):
        self.data_dir, self.name = Path(data_dir), name
        self.url = url

    def _where(self) -> tuple[str, int]:
        if self.url:
            parts = urlsplit(self.url)
            if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost", "::1"):
                raise Problem("Huo is only asked on this computer: http://127.0.0.1:<port>")
            return parts.hostname, parts.port or PORT
        try:
            port = json.loads((self.data_dir / SERVING).read_text(encoding="utf-8"))["port"]
        except (OSError, ValueError, KeyError, TypeError):
            port = PORT                 # an older Huo, or one that has not started yet
        return "127.0.0.1", port if type(port) is int and 0 < port < 65536 else PORT

    def link(self, path: str) -> str:
        host, port = self._where()
        return f"http://{host}:{port}{path}"

    def ask(self, path: str, body: dict[str, Any] | None = None, *, post: bool = False, **query: Any) -> dict[str, Any]:
        """The answer, or Problem with Huo's own words. The token is read each time: a new one needs no restart."""
        host, port = self._where()
        sent = json.dumps(body or {}).encode() if post or body is not None else None
        where = PATH + path + ("?" + urlencode({k: v for k, v in query.items() if v}) if any(query.values()) else "")
        headers = {"Authorization": "Bearer " + read_token(self.data_dir, self.name), "Accept": "application/json",
                   **({"Content-Type": "application/json"} if sent is not None else {})}
        connection = http.client.HTTPConnection(host, port, timeout=TIMEOUT)
        try:
            connection.request("POST" if sent is not None else "GET", where, body=sent, headers=headers)
            answer = connection.getresponse()
            raw = answer.read()
        except TimeoutError as exc:
            raise Problem("Huo did not answer in time.") from exc
        except ConnectionRefusedError as exc:
            raise Problem(f"Huo is not running on this computer (nothing answers on port {port}). Start it and try again.") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise Problem(f"Huo stopped answering ({type(exc).__name__}).") from exc
        finally:
            connection.close()
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if answer.status >= 400 or not isinstance(data, dict):
            detail = (data or {}).get("detail") if isinstance(data, dict) else ""
            if isinstance(detail, dict):
                detail = detail.get("text")
            if answer.status == 401:
                detail = f"Huo does not accept the token called {self.name}: it was revoked, or it is of another kind. Create one in Settings, Access and security."
            elif not isinstance(detail, str) or not detail:
                detail = f"What answers on port {port} is not Huo, or is an older one ({answer.status})."
            raise Problem(detail)
        return data

    # ------------------------------------------------------------ what can be asked
    def folders(self) -> dict[str, Any]:
        return self.ask("folders")

    def threads(self, *, find: str = "", folder: str = "", limit: int = 20) -> list[dict[str, Any]]:
        return self.ask("threads", q=find, folder=_folder(folder), limit=limit)["threads"]

    def read(self, thread: str, *, before: int = 0, limit: int = 20) -> dict[str, Any]:
        return self.ask("threads/" + quote(thread_id(thread)), before=before, limit=limit)

    def start(self, folder: str, text: str, **more: Any) -> dict[str, Any]:
        return self.ask("threads", {"folder": _folder(folder), "text": text, **{k: v for k, v in more.items() if v}})

    def send(self, thread: str, text: str) -> dict[str, Any]:
        return self.ask(f"threads/{quote(thread_id(thread))}/messages", {"text": text})

    def wait(self, thread: str, *, after: int = 0, seconds: float = 25) -> dict[str, Any]:
        return self.ask(f"threads/{quote(thread_id(thread))}/wait", after=after, seconds=seconds or "0")

    def stop(self, thread: str) -> dict[str, Any]:
        return self.ask(f"threads/{quote(thread_id(thread))}/stop", post=True)


def _folder(given: str) -> str:
    """`.` and other paths in full: Huo runs in another folder. A key (owner/repo, scratch) goes as it is."""
    path = Path(given).expanduser() if given else None
    if path is None or not (given.startswith((".", "~")) or path.is_absolute()):
        return given
    return os.path.abspath(path)


def read_message(file: str = "") -> str:
    """The message from a file or from what is piped in: in the arguments any program of this computer could read it."""
    if file and file != "-":
        try:
            return Path(file).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise Problem(f"The message could not be read from {file} ({type(exc).__name__}).") from exc
    if sys.stdin is None:
        raise Problem("There is no message.")
    if sys.stdin.isatty():
        print(f"Write the message and end with {'Ctrl+Z and Enter' if os.name == 'nt' else 'Ctrl+D'}:", file=sys.stderr)
    elif hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    try:
        return sys.stdin.read().lstrip("\ufeff")
    except UnicodeError as exc:
        raise Problem("The message is not UTF-8 text.") from exc
