"""HX-69: "Try it": start one of his MCP servers, or connect to it, and list its tools as an agent would. Then it ends.

Only the part of the protocol that this needs, in its two ways: one message a line with a program, and one POST a
message with an address (which answers with JSON or with a stream of events). Nothing is called but the list of tools.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import httpx

from . import __version__
from .mcp_servers import Given, Server
from .ping import _NO_WINDOW, agent_env
from .proc import attach_job, close_job, kill_tree

log = logging.getLogger(__name__)

PROTOCOL = "2025-06-18"
START = 60.0                    # `npx` and `uvx` bring it from the internet the first time
ANSWER = 20.0
MAX_TOOLS, MAX_ABOUT, MAX_BYTES, MAX_PAGES = 200, 400, 4_000_000, 20
HELLO = {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "huo", "version": __version__}}


class Failed(Exception):
    """`key` names the page's text (`mcp_err_try_<key>`); `what`, what the server said, without its keys."""

    def __init__(self, key: str, what: str = "", **words: Any):
        super().__init__(key)
        self.key, self.what, self.words = key, what, words


def tools(server: Server, *, start: float = START, answer: float = ANSWER) -> dict[str, Any]:
    """{"name", "version", "tools": [{"name", "about"}], "more"} of the server, or Failed."""
    hide = Given((server,)).hide
    talk = _Program(server, start, answer) if server.kind == "program" else _Address(server, answer)
    try:
        hello = talk.ask("initialize", HELLO, start)
        talk.tell("notifications/initialized")
        found: list[dict[str, Any]] = []
        cursor = None
        for _ in range(MAX_PAGES):
            page = talk.ask("tools/list", {"cursor": cursor} if cursor else {}, answer)
            found += [one for one in page.get("tools") or [] if isinstance(one, dict) and one.get("name")]
            cursor = page.get("nextCursor")
            if not cursor or len(found) > MAX_TOOLS:
                break
        about = hello.get("serverInfo") if isinstance(hello.get("serverInfo"), dict) else {}
        return {"name": hide(about.get("title") or about.get("name"))[:80], "version": hide(about.get("version"))[:40], "more": max(0, len(found) - MAX_TOOLS),
                "tools": [{"name": str(one["name"])[:128], "about": hide(one.get("description"))[:MAX_ABOUT]} for one in found[:MAX_TOOLS]]}
    except Failed as exc:
        exc.what = hide(exc.what)
        raise
    finally:
        talk.close()


def _result(message: Any, method: str) -> dict[str, Any]:
    if isinstance(message, dict) and isinstance(message.get("error"), dict):
        if method == "tools/list" and message["error"].get("code") == -32601:
            return {}                        # one with prompts or resources and no tools
        raise Failed("said", str(message["error"].get("message") or ""))
    if not isinstance(message, dict) or not isinstance(message.get("result"), dict):
        raise Failed("odd")
    return message["result"]


class _Program:
    def __init__(self, server: Server, start: float, answer: float):
        group = {} if os.name == "nt" else {"start_new_session": True}
        self.said: deque[str] = deque(maxlen=12)
        self.lines: queue.Queue[str | None] = queue.Queue(maxsize=2000)
        self.number = 0
        try:
            self.proc = subprocess.Popen([server.command, *server.args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         env={**agent_env(), **server.values}, cwd=str(Path.home()), text=True, encoding="utf-8", errors="replace",
                                         **group, **_NO_WINDOW)
        except OSError as exc:
            raise Failed("start", type(exc).__name__) from exc
        attach_job(self.proc)
        threading.Thread(target=self._read, name="mcp-try", daemon=True).start()
        self._errors = threading.Thread(target=self._read_errors, name="mcp-try-errors", daemon=True)
        self._errors.start()

    def _read(self) -> None:
        for line in iter(lambda: self.proc.stdout.readline(MAX_BYTES), ""):
            try:
                self.lines.put(line, timeout=5)
            except queue.Full:               # silent: it writes without end and nobody waits for it any more
                return
        self.lines.put(None)

    def _read_errors(self) -> None:
        for line in iter(lambda: self.proc.stderr.readline(2000), ""):
            if line.strip():
                self.said.append(line.strip()[:300])

    def tell(self, method: str, params: dict[str, Any] | None = None, number: int | None = None) -> None:
        message = {"jsonrpc": "2.0", **({"id": number} if number else {}), "method": method, **({"params": params} if params is not None else {})}
        try:
            self.proc.stdin.write(json.dumps(message) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):        # silent: it ended; `ask` says how
            pass

    def ask(self, method: str, params: dict[str, Any], timeout: float) -> dict[str, Any]:
        self.number += 1
        self.tell(method, params, self.number)
        end = time.monotonic() + timeout
        while True:
            try:
                line = self.lines.get(timeout=max(0.0, end - time.monotonic()))
            except queue.Empty:
                raise Failed("slow", " ".join(self.said), n=round(timeout)) from None
            if line is None:
                try:
                    code = self.proc.wait(5)
                except subprocess.TimeoutExpired:       # silent: it closed its output and goes on
                    code = "?"
                self._errors.join(2)
                raise Failed("ended", " ".join(self.said), n=code)
            try:
                message = json.loads(line)
            except ValueError:               # silent: many write a greeting there, and the agents skip it too
                continue
            if isinstance(message, dict) and message.get("id") == self.number and "method" not in message:
                return _result(message, method)

    def close(self) -> None:
        if self.proc.poll() is None:
            kill_tree(self.proc)
        else:
            close_job(self.proc)
        for pipe in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            try:
                pipe.close()
            except (OSError, ValueError):    # silent: the program is gone
                pass


class _Address:
    def __init__(self, server: Server, answer: float, client: httpx.Client | None = None):
        self.server, self.number, self.session, self.protocol = server, 0, "", ""
        self.client = client or httpx.Client(timeout=httpx.Timeout(answer, connect=10.0), follow_redirects=False)      # his keys go to no other place

    def _headers(self) -> dict[str, str]:
        more = {"Mcp-Session-Id": self.session} if self.session else {}
        return {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
                **({"MCP-Protocol-Version": self.protocol} if self.protocol else {}), **more, **self.server.values}

    def _post(self, message: dict[str, Any], timeout: float) -> dict[str, Any] | None:
        end = time.monotonic() + timeout
        try:
            with self.client.stream("POST", self.server.url, json=message, headers=self._headers(), timeout=httpx.Timeout(timeout, connect=10.0)) as answer:
                self.session = answer.headers.get("mcp-session-id", self.session)
                self._status(answer)
                if "id" not in message:
                    return None
                kind, size, events, body = answer.headers.get("content-type", ""), 0, [], []
                for line in answer.iter_lines():
                    size += len(line)
                    if size > MAX_BYTES:
                        raise Failed("odd")
                    if time.monotonic() > end:
                        raise Failed("slow", n=round(timeout))
                    if "text/event-stream" not in kind:
                        body.append(line)
                    elif line.startswith("data:"):
                        events.append(line[5:].strip())
                    elif not line and events:
                        found, events = _parsed("\n".join(events)), []
                        if isinstance(found, dict) and found.get("id") == message["id"] and "method" not in found:
                            return found
                return _parsed("\n".join(body or events))
        except httpx.TimeoutException:
            raise Failed("slow", n=round(timeout)) from None
        except (httpx.HTTPError, httpx.InvalidURL, UnicodeError, ValueError) as exc:
            raise Failed("reach", str(exc) or type(exc).__name__) from exc

    def _status(self, answer: httpx.Response) -> None:
        code = answer.status_code
        if code in (401, 403):
            # With no key of his it is the sign-in of the server; with one, the server does not want it.
            raise Failed("signin" if code == 401 and not self.server.values else "refused", n=code)
        if 300 <= code < 400:
            raise Failed("moved", str(answer.headers.get("location") or "")[:200])
        if code in (404, 405, 406, 410):
            raise Failed("not_mcp", n=code)
        if code >= 400:
            answer.read()
            raise Failed("status", answer.text[:300], n=code)

    def tell(self, method: str) -> None:
        self._post({"jsonrpc": "2.0", "method": method}, ANSWER)

    def ask(self, method: str, params: dict[str, Any], timeout: float) -> dict[str, Any]:
        self.number += 1
        got = _result(self._post({"jsonrpc": "2.0", "id": self.number, "method": method, "params": params}, timeout), method)
        if method == "initialize":
            self.protocol = str(got.get("protocolVersion") or PROTOCOL)[:20]
        return got

    def close(self) -> None:
        try:
            if self.session:
                self.client.delete(self.server.url, headers=self._headers(), timeout=5.0)
        except (httpx.HTTPError, ValueError) as exc:
            log.info("An MCP server was not told that the test ended (%s)", type(exc).__name__)
        finally:
            self.client.close()


def _parsed(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:                       # silent: `_result` says that it is not an answer
        return None
