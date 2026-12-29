"""Deterministic SSE replay. Only Python tests can change the in-memory snapshot."""

import asyncio
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import wraps
import json
from threading import Condition

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from baton import db
from baton.chat_kept import Said
from baton.sse import PING


_IDLE = "event: idle\ndata: {}\n\n"
_HEADERS = {"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"}


@dataclass
class _Turn:
    thread: str
    chat: str
    events: list[dict] = field(default_factory=list)
    busy: bool = True
    after: int = 0
    generation: int = 1


def _frame(event):
    return f"id: {event['seq']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


class LiveReplay:
    """A synthetic workspace with resumable agent sessions.

    The test controls input from its own thread. The server registers a queue
    and takes its replay snapshot under the same lock, so no frame can fall
    between the initial read and a subscription. Its event routes only read the replay.
    """

    def __init__(self):
        self._changed = Condition()
        self._turns: dict[str, _Turn] = {}
        self._counts: dict[str, int] = {}
        self._extra = defaultdict(list)
        self._next = 0
        self._message_id = 10000
        self._clients = defaultdict(dict)
        self._peak = defaultdict(int)
        self._requests = defaultdict(list)

    def active(self, key):
        with self._changed:
            return len(self._clients[key])

    def peak(self, key):
        with self._changed:
            return self._peak[key]

    def wait_active(self, key, count):
        with self._changed:
            assert self._changed.wait_for(lambda: self.active(key) == count, timeout=10), (key, self.active(key), count)

    def cursors(self, key):
        with self._changed:
            return [after for after, _ in self._requests[key]]

    def last_ids(self, key):
        with self._changed:
            return [last for _, last in self._requests[key]]

    def _send(self, key, frame):
        for queue, loop in self._clients[key].items():
            loop.call_soon_threadsafe(queue.put_nowait, frame)

    def drop(self, key):
        """Close current streams without idle. The event log remains replayable."""
        with self._changed:
            self._send(key, None)

    def close(self):
        with self._changed:
            for key in self._clients:
                self.drop(key)

    def invalidate(self, name):
        assert name in {"chats", "tasks", "approvals", "marks", "pulse"}
        with self._changed:
            self._send("workspace", f"data: {name}\n\n")

    def start(self, thread):
        assert thread in {"pilot-a", "pilot-b"}
        with self._changed:
            assert thread not in self._turns or not self._turns[thread].busy
            self._next += 1
            turn = self._turns[thread] = _Turn(thread, f"replay-{self._next}")
            self.invalidate("chats")
            return turn.chat

    def resume(self, chat):
        """Begin a second turn on this agent, keeping its nonzero replay cursor."""
        with self._changed:
            turn = self._turn(chat)
            assert turn and not turn.busy
            turn.busy = True
            turn.generation += 1
            self.invalidate("chats")
            return chat

    @contextmanager
    def locked_turn(self, thread):
        """Keep a pilot decision and a concurrent stop, resume or restart in order."""
        with self._changed:
            yield self._turns.get(thread)

    def _turn(self, chat):
        return next((t for t in self._turns.values() if t.chat == chat), None)

    def restart(self, chat, *, active=True):
        """Discard the old agent and outstanding draft while keeping committed history."""
        with self._changed:
            turn = self._turn(chat)
            assert turn
            del self._turns[turn.thread]
            self.drop(chat)
            self.drop("workspace")
            if active:
                return self.start(turn.thread)
            return None

    def emit(self, chat, kind, *, skip=False, copies=1, **fields):
        """Skip or duplicate a frame on the wire only. The log stays contiguous."""
        with self._changed:
            turn = self._turn(chat)
            assert turn and turn.busy
            seq = len(turn.events)
            event = {**fields, "seq": seq, "type": kind, "ts": 1_798_344_000 + self._next + seq / 1000}
            turn.events.append(event)
            if not skip:
                for _ in range(copies):
                    self._send(chat, _frame(event))
            return seq

    def finish(self, chat):
        with self._changed:
            turn = self._turn(chat)
            assert turn and turn.busy
            self.emit(chat, "done")
            turn.busy = False
            # Use Huo's production reducer, including text corrections and tool updates.
            said = Said()
            for event in turn.events[turn.after:]:
                said.add(event)
            turn.after = len(turn.events)
            if saved := said.take():
                # The seeded profile uses IDs below 10,000. Keep new rows out of SQLite.
                self._message_id += 1
                self._extra[turn.thread].append({"id": self._message_id, "role": "assistant", "content": saved["text"],
                                                 "tools": saved["tools"], "created_at": turn.events[-1]["ts"]})
            self._send(chat, _IDLE)
            self.invalidate("chats")

    def extra(self, thread):
        with self._changed:
            return list(self._extra[thread])

    def select(self, thread, messages):
        """Switch disposable tails only while the current session is idle."""
        with self.locked_turn(thread) as turn:
            assert not turn or not turn.busy
            self._turns.pop(thread, None)
            self._extra[thread] = messages

    def append_user(self, thread, text):
        with self._changed:
            self._message_id += 1
            self._extra[thread].append({"id": self._message_id, "role": "user", "content": text,
                                        "created_at": 1_798_344_000 + self._next})

    def project(self, handler, *, decisions=False, turns=None, debates=False):
        """Overlay live fields on the real read handlers without simulating an agent process."""
        @wraps(handler)
        async def read(*args, **kwargs):
            result = await handler(*args, **kwargs)
            data = json.loads(result.body)
            headers = {"Cache-Control": "private, no-store"}
            with self._changed:
                if "threads" in data:
                    headers["X-Huo-Pilot-Live"] = "1"
                    if decisions:
                        headers["X-Huo-Pilot-Decisions"] = "1"
                    if turns:
                        headers["X-Huo-Pilot-Turns"] = "1"
                    if debates:
                        headers["X-Huo-Pilot-Debates"] = "1"
                    for row in data["threads"]:
                        thread = row["id"]
                        extra = self._extra[thread]
                        if turns and turns.supports(thread):
                            turns.project(row)
                        else:
                            row["msg_count"] += len(extra)
                        if extra:
                            row["updated_at"] = extra[-1]["created_at"]
                        if (turn := self._turns.get(thread)) and turn.busy:
                            row.update(state="running", at_work=True)
                else:
                    thread = data["id"]
                    if turns and turns.supports(thread):
                        turns.project(data, history=True)
                    else:
                        data["messages"] = (data["messages"] + self._extra[thread])[-48:]
                        data["msg_count"] = self._counts[thread] + len(self._extra[thread])
                    if turn := self._turns.get(thread):
                        size = len(turn.events)
                        data["live"] = {"id": turn.chat, "thread_id": thread, "alive": True, "busy": turn.busy,
                                        "events": size, "after": turn.after}
            return JSONResponse(data, headers=headers)

        return read

    async def _stream(self, key, after=0, last=None):
        queue = asyncio.Queue()
        with self._changed:
            if key == "workspace":
                queue.put_nowait("data: ready\n\n")
            else:
                turn = self._turn(key)
                if not turn:
                    return
                for event in turn.events[after:]:
                    queue.put_nowait(_frame(event))
                if not turn.busy:
                    queue.put_nowait(_IDLE)
            self._requests[key].append((after, last))
            self._clients[key][queue] = asyncio.get_running_loop()
            self._peak[key] = max(self._peak[key], self.active(key))
            self._changed.notify_all()
        try:
            while True:
                try:
                    async with asyncio.timeout(12):
                        frame = await queue.get()
                except TimeoutError:
                    frame = "data: pulse\n\n" if key == "workspace" else PING
                if frame is None:
                    return
                yield frame
                if frame == _IDLE:
                    return
        finally:
            with self._changed:
                del self._clients[key][queue]
                self._changed.notify_all()

    def register(self, app, directory):
        with db.connect(directory) as conn:
            self._counts = dict(conn.execute(
                "SELECT t.id, count(m.id) FROM chat_threads t LEFT JOIN chat_messages m ON m.thread_id=t.id GROUP BY t.id"
            ))

        @app.get("/api/workspace/events")
        async def workspace():
            return StreamingResponse(self._stream("workspace"), media_type="text/event-stream", headers=_HEADERS)

        @app.get("/api/agents/{chat_id}/events")
        async def events(request: Request, chat_id: str, after: int = Query(0, ge=0)):
            with self._changed:
                if not self._turn(chat_id):
                    raise HTTPException(404, "Unknown replay")
            last = request.headers.get("last-event-id")
            if last and last.isdigit() and len(last) <= 16:
                after = int(last) + 1
            return StreamingResponse(self._stream(chat_id, after, last), media_type="text/event-stream", headers=_HEADERS)
