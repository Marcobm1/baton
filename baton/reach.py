"""HX-77: the address other devices use to reach this computer: the one in `.env`, or what Tailscale serves.

Huo listens only on this computer. Tailscale Serve gives it an https address for the owner's own devices;
nobody else can open it. This asks the `tailscale` program what there is, and turns it on when he presses.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import threading
import time
from typing import Any

from . import programs

_log = logging.getLogger(__name__)
KEEP = 60.0
WAIT = 8


def program() -> str | None:
    """Where `tailscale` is: on PATH, or where its Windows installer puts it."""
    found = programs.which("tailscale")
    if found or os.name != "nt":
        return found
    usual = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tailscale", "tailscale.exe")
    return usual if os.path.isfile(usual) else None


def _run(*args: str) -> Any:
    done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=WAIT,
                          stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        raise OSError(f"tailscale exited with {done.returncode}")
    return done.stdout


def served(config: Any, port: int) -> str:
    """The https address that Tailscale Serve gives to this port, from `tailscale serve status --json`."""
    web = config.get("Web") if isinstance(config, dict) else None
    for host, one in (web.items() if isinstance(web, dict) else ()):
        handlers = one.get("Handlers") if isinstance(one, dict) else None
        proxy = str(((handlers or {}).get("/") or {}).get("Proxy") or "") if isinstance(handlers, dict) else ""
        if re.fullmatch(rf"(?:https?(?:\+insecure)?://)?(?:127\.0\.0\.1|localhost):{port}/?", proxy):
            name, _, at = str(host).rpartition(":")
            return f"https://{name}" + ("" if at == "443" else f":{at}")
    return ""


class Reach:
    def __init__(self, public_url: str, port: int) -> None:
        self.public_url, self.port = public_url.strip().rstrip("/"), port
        self._lock = threading.Lock()
        self._seen: tuple[float, dict[str, str]] | None = None

    def look(self, fresh: bool = False) -> dict[str, str]:
        """{state: missing | off | idle | on, url}: `idle` is Tailscale working without serving Huo. It blocks."""
        with self._lock:
            if self._seen and not fresh and time.monotonic() - self._seen[0] < KEEP:
                return self._seen[1]
            state = self._ask()
            self._seen = time.monotonic(), state
            return state

    def _ask(self) -> dict[str, str]:
        tool = program()
        if tool is None:
            return {"state": "missing", "url": ""}
        try:
            status = json.loads(_run(tool, "status", "--json"))
            if not isinstance(status, dict) or status.get("BackendState") != "Running":
                return {"state": "off", "url": ""}
            url = served(json.loads(_run(tool, "serve", "status", "--json") or "{}"), self.port)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            _log.info("Tailscale did not say how it is (%s)", type(exc).__name__)
            return {"state": "off", "url": ""}
        return {"state": "on" if url else "idle", "url": url}

    def serve(self) -> dict[str, str]:
        """Ask Tailscale to give Huo its https address, for his own devices only."""
        tool = program()
        if tool is None:
            return self.look(True)
        try:
            _run(tool, "serve", "--bg", str(self.port))
        except (OSError, subprocess.SubprocessError) as exc:
            _log.warning("Tailscale could not serve Huo (%s)", type(exc).__name__)
        return self.look(True)

    def base(self, here: str = "") -> str:
        """The address for another device: what `.env` says, what Tailscale serves, or the one this page was opened
        with when it is not of this computer alone. "" when there is none."""
        return self.public_url or self.look()["url"] or ("" if re.match(r"https?://(?:localhost|127\.|\[::1\])", here) else here)
