"""GN-212: a hanging test must not stall Huo's self-update for 30 minutes.

- The browser proxy never hands a live stream to the blocking TestClient call.
- Every test has a time limit (pytest's own faulthandler options in pyproject.toml).
- With BATON_REQUIRE_BROWSER=1 (the CI browser job) a "no browser" skip fails.
"""
import asyncio
import os
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.testclient import TestClient

from browser_proxy import serve_from

ROOT = Path(__file__).resolve().parent.parent


class FakeRoute:
    def __init__(self, url, accept):
        self.request = SimpleNamespace(method="GET", url=url, post_data_buffer=None,
                                       headers={"accept": accept})
        self.fulfilled = None

    def fulfill(self, **kwargs):
        self.fulfilled = kwargs


def _app():
    app = FastAPI()

    @app.get("/page")
    def page():
        return PlainTextResponse("hello")

    @app.get("/events")
    async def events():
        async def forever():
            while True:
                yield "data: pulse\n\n"
                await asyncio.sleep(0.05)
        return StreamingResponse(forever(), media_type="text/event-stream")

    return app


def test_the_proxy_leaves_a_live_stream_pending_and_serves_the_rest():
    serve = serve_from(TestClient(_app()))
    stream = FakeRoute("http://testserver/events", "text/event-stream")
    done = threading.Event()
    worker = threading.Thread(target=lambda: (serve(stream), done.set()), daemon=True)
    worker.start()
    assert done.wait(10), "the proxy blocked on a live stream"
    assert stream.fulfilled is None

    page = FakeRoute("http://testserver/page", "text/html,*/*")
    serve(page)
    assert page.fulfilled["status"] == 200 and page.fulfilled["body"] == b"hello"
    assert page.fulfilled["content_type"].startswith("text/plain")


def test_every_test_has_a_time_limit():
    options = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    assert 0 < float(options["faulthandler_timeout"]) <= 600
    assert options["faulthandler_exit_on_timeout"] is True


def _pytest(tmp_path, *args, env=None):
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-n", "0", "-p", "no:cacheprovider", *args],
                          cwd=tmp_path, capture_output=True, text=True, timeout=120,
                          env={**os.environ, **(env or {})})


def test_a_hanging_test_is_stopped_with_its_stack(tmp_path):
    (tmp_path / "test_stuck.py").write_text(
        "import threading\n\ndef test_stuck():\n    threading.Event().wait()\n", encoding="utf-8")
    start = time.monotonic()
    result = _pytest(tmp_path, "-o", "faulthandler_timeout=2", "-o", "faulthandler_exit_on_timeout=true")
    out = result.stdout + result.stderr
    assert result.returncode != 0
    assert "Timeout" in out and "test_stuck.py" in out, out[-2000:]   # the stack names the stuck line
    assert time.monotonic() - start < 60


def test_require_browser_turns_a_browser_skip_into_a_failure(tmp_path):
    (tmp_path / "test_skips.py").write_text(
        "import pytest\n\n"
        "def test_no_chromium():\n    pytest.skip('Install Playwright Chromium or set PLAYWRIGHT_CHANNEL')\n\n"
        "def test_no_playwright():\n    pytest.importorskip('playwright_missing_here.sync_api')\n\n"
        "def test_other_reason():\n    pytest.skip('no sh')\n", encoding="utf-8")
    # The code of this checkout too: an update is tried with the environment of the version that is installed.
    env = {"PYTHONPATH": os.pathsep.join((str(ROOT / "tests"), str(ROOT)))}
    relaxed = _pytest(tmp_path, "-p", "conftest", env={**env, "BATON_REQUIRE_BROWSER": ""})
    assert relaxed.returncode == 0 and "3 skipped" in relaxed.stdout, relaxed.stdout[-1500:]
    strict = _pytest(tmp_path, "-p", "conftest", env={**env, "BATON_REQUIRE_BROWSER": "1"})
    assert "2 failed, 1 skipped" in strict.stdout, strict.stdout[-1500:]
    assert "BATON_REQUIRE_BROWSER=1 but the browser test was skipped" in strict.stdout
