"""HX-131: what the pages keep open does not hold up a restart, and what his log said is dealt with."""

from __future__ import annotations

import asyncio
import logging
import socket
import threading
import time

import httpx
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from baton import __main__ as cli
from baton.closing import EndsStreams, Streams
from baton.config import Settings
from baton.github import Hub
from baton.web import create_app


def test_streams_end_and_answers_under_way_do_not():
    streams, app = Streams(), FastAPI()
    app.add_middleware(EndsStreams, streams=streams)
    left = []

    @app.api_route("/stream", methods=["GET", "POST"])
    async def stream():
        async def goes_on():
            try:
                yield "data: one\n\n"
                asyncio.get_running_loop().call_later(0.05, streams.end)
                await asyncio.sleep(0.4)
                yield "data: two\n\n"
            finally:
                left.append(1)
        return StreamingResponse(goes_on(), media_type="text/event-stream")

    @app.get("/file")
    async def download():
        async def parts():
            yield b"a"
            streams.end()
            await asyncio.sleep(0.05)
            yield b"b"
        return StreamingResponse(parts(), media_type="application/zip")

    async def ask():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://huo") as client:
            written = await client.post("/stream")
            streams._closing = False
            watched = await client.get("/stream")
            late = await client.get("/stream")          # one that begins when it is closing
            return written.text, watched.text, late.status_code, (await client.get("/file")).content

    written, watched, late, file = asyncio.run(ask())
    assert written == "data: one\n\ndata: two\n\n" and watched == "data: one\n\n" and late == 200 and file == b"ab"
    assert len(left) >= 2 and not streams._open


def test_the_server_does_not_wait_for_an_open_page(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(Hub, "load", no_projects)
    monkeypatch.setattr(cli, "SHUTDOWN_GRACE", 90)              # it would wait all this
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = cli._server(create_app(Settings(data_dir=tmp_path, self_update=False)), "127.0.0.1", port)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 60
        while not server.started and time.monotonic() < until:
            time.sleep(0.05)
        opened, how = threading.Event(), []

        def page():
            try:
                with httpx.stream("GET", f"http://127.0.0.1:{port}/api/workspace/events", timeout=None) as answer:
                    for _line in answer.iter_lines():
                        opened.set()
                how.append("ended")
            except httpx.HTTPError as exc:
                how.append(type(exc).__name__)

        reader = threading.Thread(target=page, daemon=True)
        reader.start()
        assert opened.wait(30)
        server.should_exit = True
        thread.join(timeout=45)
        reader.join(timeout=10)
        assert not thread.is_alive() and how == ["ended"]       # as an answer ends, not cut
    finally:
        server.should_exit = True
        baton_log = logging.getLogger("baton")                  # its log setup keeps records from pytest
        baton_log.handlers.clear()
        baton_log.propagate = True


def test_what_the_browser_keeps_is_renewed(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(Hub, "load", no_projects)
    client = TestClient(create_app(Settings(data_dir=tmp_path, self_update=False)))
    font = "/static/fonts/lora-latin.woff2"
    first = client.get(font)
    again = client.get(font, headers={"If-None-Match": first.headers["etag"]})
    # Kept from before with "no-cache", it was asked about at each page for ever: a 304 said nothing new.
    assert again.status_code == 304 and again.headers["cache-control"] == first.headers["cache-control"] == "public, max-age=31536000, immutable"
