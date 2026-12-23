"""HX-100: what the log of a Huo in use showed, and what a second look at the pages found."""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys

import pytest
from fastapi import Response

from test_hx25_composer_menu import huo  # noqa: F401


class _Silent(Response):
    """What a stream does when he left before it began: it ends without a word."""

    async def __call__(self, scope, receive, send):
        await receive()


@pytest.mark.parametrize("gone", [True, False])
def test_a_page_that_leaves_before_its_answer_is_no_failure(huo, gone):  # noqa: F811
    app, client, _ = huo
    app.add_api_route("/x-silent", lambda: _Silent())
    app.router.routes.insert(0, app.router.routes.pop())
    said = []

    async def receive():
        return {"type": "http.disconnect"} if gone or said else await asyncio.sleep(.05, {"type": "http.request", "body": b"", "more_body": False})

    async def send(message):
        said.append(message)

    cookie = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "GET", "path": "/x-silent", "raw_path": b"/x-silent", "scheme": "http",
             "root_path": "", "query_string": b"", "client": ("127.0.0.1", 1), "server": ("testserver", 80), "headers": [(b"host", b"testserver"), (b"cookie", cookie.encode())]}
    if gone:
        asyncio.run(app(scope, receive, send))
        assert said[0]["status"] == 499
    else:
        with pytest.raises(RuntimeError):              # with somebody there it is a failure, and it is told
            asyncio.run(asyncio.wait_for(app(scope, receive, send), 5))


@pytest.mark.parametrize("name", ["claude", "docker", "gh", "nvidia-smi"])
def test_no_test_starts_a_program_of_the_computer(name):
    # tests/conftest.py: with them the suite read his GitHub token and asked his graphics card 1400 times.
    with pytest.raises(FileNotFoundError):
        subprocess.run([name, "--version"], capture_output=True, timeout=30)
    path = shutil.which(name)
    if path:
        with pytest.raises(FileNotFoundError):
            subprocess.run([path, "--version"], capture_output=True, timeout=30)


def test_a_pretend_one_starts_as_always(tmp_path):
    fake = tmp_path / "docker.py"
    fake.write_text("print('pretend')", encoding="utf-8")
    assert subprocess.run([sys.executable, str(fake)], capture_output=True, text=True, timeout=30).stdout.strip() == "pretend"
