"""HX-131: the streams that the open pages keep end as soon as Huo is told to close.

A page keeps one open while it is on screen: what changed, the task map, a turn. The server waits for its connections before
it closes, so each update spent its five seconds of grace on them and then cut them, with an error of forty lines in the log.
Now they are ended as an answer ends, and the page asks again until the new version is there, as it did.

An answer to a POST is work under way (a local model that writes), so that one keeps its grace.
"""

from __future__ import annotations

from typing import Any

import anyio


class Streams:
    """The open ones. All of it runs in the server's own loop."""

    def __init__(self) -> None:
        self._open: set[anyio.CancelScope] = set()
        self._closing = False

    def opened(self, one: anyio.CancelScope) -> None:
        self._open.add(one)
        if self._closing:
            one.cancel()

    def ended(self, one: anyio.CancelScope) -> None:
        self._open.discard(one)

    def end(self) -> None:
        self._closing = True
        for one in list(self._open):
            one.cancel()


class EndsStreams:
    """ASGI middleware, inside the others: for them the stream ended by itself."""

    def __init__(self, app: Any, streams: Streams) -> None:
        self.app, self.streams = app, streams

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope["method"] != "GET":
            await self.app(scope, receive, send)
            return
        with anyio.CancelScope() as going:
            async def sending(message: dict) -> None:
                await send(message)             # its beginning is out before it can be ended
                if message["type"] == "http.response.start" and any(
                        name.lower() == b"content-type" and value.startswith(b"text/event-stream") for name, value in message.get("headers") or ()):
                    self.streams.opened(going)

            try:
                await self.app(scope, receive, sending)
            finally:
                self.streams.ended(going)
        if going.cancelled_caught:
            await send({"type": "http.response.body", "body": b"", "more_body": False})
