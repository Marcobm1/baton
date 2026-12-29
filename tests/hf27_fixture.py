"""HF-27. Signed-in terminal rehearsal with synchronous, in-memory Atlas sessions."""

import json
from queue import SimpleQueue
import re
import secrets
from threading import Condition, Lock
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request

from baton.sse import Bell
from baton.terminals import COLS, ROWS, Terminal

_PATH = "/pilot/api/terminals"
_THREADS = ("pilot-a", "pilot-b")
_FIELDS = {"open": {"cols", "rows"}, "size": {"id", "cols", "rows"},
           "input": {"id", "text"}, "clear": {"id"}, "close": {"id"}}
_BANNER = "Atlas · sandbox\nType help for commands."
# Match JavaScript trim() for the accepted input alphabet (C0 is rejected below).
_SPACE = " \xa0\u1680" + "".join(map(chr, range(0x2000, 0x200B))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"


class AtlasPty:
    """Only these constant replies exist. No host paths, command evaluation or I/O."""

    def resize(self, cols, rows):
        self.cols, self.rows = cols, rows

    def write(self, command):
        return {
            "help": "help  pwd  ls  git status  clear  exit",
            "pwd": "/workspace/atlas",
            "ls": "README.md  src  tests",
            "git status": "On branch main\nWorking tree clean",
            "exit": "Process exited (0)",
        }.get(command, "Unknown command. Type help.")


class AtlasTerminal(Terminal):
    """Keep Huo's write checks, sizing, clear, end and replay. Never call Terminal's
    constructor (it discovers a shell and builds its environment even with a fake opener).
    The request lock serializes the synchronous writer and reader.
    """

    def __init__(self, id_, number, cols, rows):
        self.id, self.number, self.shell = id_, number, "atlas"
        self.history = []
        self.ended, self.code = False, None
        self._more, self.bell = Condition(), Bell()
        self._sizing, self._freed = Lock(), False
        self._writes = SimpleQueue()
        self._chunks = [_BANNER]
        self._start, self.end = 0, len(_BANNER)
        self.pty = AtlasPty()
        self.resize(cols, rows)

    def write(self, text):
        if text == "\x0c":
            # Terminal.clear already discarded the replay. There is no prompt to redraw,
            # including after exit, when Terminal.write would refuse another keystroke.
            return
        super().write(text)
        line = self._writes.get_nowait()
        if not self.history or self.history[-1] != line:
            self.history = [*self.history[-49:], line]
        command = line.strip(_SPACE)
        if command == "clear":
            self.clear()
            return
        output = f"\n$ {line}\n{self.pty.write(command)}"
        _, previous, _ = self.since(0, 0)
        # Replay positions count Python characters. The wire limit counts UTF-16
        # units, so drop a split surrogate at the left edge of an otherwise valid tail.
        tail = (previous + output).encode("utf-16-le")[-2 * 32768:].decode("utf-16-le", errors="ignore")
        self._chunks = [tail]
        self.end += len(output)
        self._start = self.end - len(tail)
        if command == "exit":
            self.code = 0
            self._finish()

    def close(self):
        # There is no PID or reader to stop.
        self._finish()

    def entry(self):
        _, text, ended = self.since(0, 0)
        return {"id": self.id, "number": self.number, "cols": self.pty.cols, "rows": self.pty.rows,
                "ended": ended, "code": self.code, "text": text, "history": self.history.copy()}


class Workspace:
    def __init__(self):
        self.sessions = {thread: {} for thread in _THREADS}
        self.revisions = {thread: secrets.token_hex(32) for thread in _THREADS}

    def snapshot(self, thread):
        return {"thread": thread, "revision": self.revisions[thread],
                "terminals": [session.entry() for session in self.sessions[thread].values()]}

    def open(self, thread, cols, rows, id_):
        sessions = self.sessions[thread]
        used = {session.number for session in sessions.values()}
        if len(used) >= 4:
            raise HTTPException(422, "Terminal limit reached")
        if any(id_ in group for group in self.sessions.values()):
            raise HTTPException(409, "Terminal unavailable")
        number = next(n for n in range(1, 5) if n not in used)
        sessions[id_] = AtlasTerminal(id_, number, cols, rows)

    def act(self, body):
        thread, action = body["thread"], body["action"]
        if body["revision"] != self.revisions[thread]:
            raise HTTPException(409, "Refresh the terminal list")
        if action == "open":
            self.open(thread, body["cols"], body["rows"], secrets.token_urlsafe(12))
        else:
            sessions = self.sessions[thread]
            session = sessions.get(body["id"])
            if session is None:
                raise HTTPException(404, "Unknown terminal")
            if session.ended and action in ("size", "input"):
                raise HTTPException(422, "Terminal ended")
            if action == "size":
                session.resize(body["cols"], body["rows"])
            elif action == "input":
                session.write(body["text"])
            elif action == "clear":
                session.clear()
            elif action == "close":
                sessions.pop(session.id).close()
        self.revisions[thread] = secrets.token_hex(32)
        return self.snapshot(thread)


def _require(ok):
    if not ok:
        raise HTTPException(400, "Invalid terminal action")


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs))
    return fields


async def _body(request: Request):
    types = request.headers.getlist("content-type")
    if len(types) != 1 or types[0].partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected JSON")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 8192:
            raise HTTPException(413, "Request too large")
        raw.extend(chunk)
    try:
        body = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _require(isinstance(body, dict) and body.get("thread") in _THREADS)
        action = body.get("action")
        _require(isinstance(action, str) and action in _FIELDS)
        _require(body.keys() == {"thread", "revision", "action"} | _FIELDS[action])
        _require(isinstance(body["revision"], str) and re.fullmatch("[0-9a-f]{64}", body["revision"]))
        if "id" in body:
            _require(isinstance(body["id"], str) and re.fullmatch("[a-zA-Z0-9_-]{16}", body["id"]))
        if "cols" in body:
            for value, (low, high) in ((body["cols"], COLS), (body["rows"], ROWS)):
                _require(type(value) is int and low <= value <= high)
        if "text" in body:
            text = body["text"]
            _require(isinstance(text, str) and text.strip(_SPACE) and not re.search(r"[\x00-\x1f\x7f]", text))
            _require(len(text.encode("utf-16-le")) <= 2 * 512)
        return body
    except (ValueError, RecursionError) as error:
        raise HTTPException(400, "Invalid JSON") from error


def add_terminals(app: FastAPI, preview):
    ctx = app.state.ctx
    workspace = Workspace()
    lock = Lock()

    def pinned(request: Request):
        active = preview.active
        if (not active or request.headers.getlist("x-huo-pilot") != [active.digest]
                or request.headers.getlist("x-huo-build") != [preview.baseline["server"]]):
            raise HTTPException(409, "Inactive rehearsal")

    async def check(request: Request):
        pinned(request)
        origin = f"{request.url.scheme}://{request.url.netloc}"
        post = request.method == "POST"
        if (request.headers.getlist("origin") not in ([[origin]] if post else [[], [origin]])
                or request.headers.getlist("sec-fetch-site") not in ([], ["same-origin"])):
            raise HTTPException(403, "Expected the rehearsal origin")
        if post:
            tokens = request.headers.getlist("x-baton-csrf")
            if len(tokens) != 1 or not tokens[0].isascii():
                raise HTTPException(403, "Invalid CSRF token")
            ctx.check_post(request, tokens[0])
            if request.url.query:
                raise HTTPException(422, "Unexpected parameters")
        else:
            async for chunk in request.stream():
                if chunk:
                    raise HTTPException(400, "Unexpected request body")

    router = APIRouter(dependencies=[Depends(check)])

    @router.get(_PATH)
    def read(request: Request, thread: str):
        if thread not in _THREADS or request.query_params.multi_items() != [("thread", thread)]:
            raise HTTPException(422, "Expected one Atlas thread")
        with lock:
            pinned(request)
            return workspace.snapshot(thread)

    @router.post(_PATH)
    def act(request: Request, body: Annotated[dict, Depends(_body)]):
        # Different tabs may race, even on separate TestClient event loops.
        with lock:
            pinned(request)
            return workspace.act(body)

    app.include_router(router)
