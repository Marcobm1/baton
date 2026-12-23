"""Opt-in browser check for the "Can't reach Huo" page (GN-118, BATON_VISUAL_SMOKE=1).

Real Chromium installs the service worker from a running Huo, Huo stops, and opening a
page shows the offline page instead of the browser's error. When Huo comes back on the
same port the offline page finds it and reloads by itself. 127.0.0.1 counts as a secure
context, so no https is needed here.
"""
import os
import socket
import time
from threading import Thread

import pytest
import uvicorn

import test_chat_browser as visual
from test_queue import _web

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium


class Huo:
    """A Huo on a fixed port that can be stopped and started again."""

    def __init__(self, app, port):
        self.app, self.port, self.server, self.worker = app, port, None, None

    def start(self):
        self.server = uvicorn.Server(uvicorn.Config(self.app, lifespan="off", log_config=None, access_log=False))
        sock = socket.create_server(("127.0.0.1", self.port))
        self.worker = Thread(target=self.server.run, kwargs={"sockets": [sock]}, daemon=True)
        self.worker.start()
        deadline = time.time() + 10
        while not self.server.started and time.time() < deadline:
            time.sleep(0.02)

    def stop(self):
        self.server.should_exit = True
        self.worker.join(timeout=10)


@pytest.fixture
def huo(tmp_path, monkeypatch):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    with socket.create_server(("127.0.0.1", 0)) as probe:
        port = probe.getsockname()[1]
    server = Huo(app, port)
    server.start()
    try:
        yield server
    finally:
        if server.worker.is_alive():
            server.stop()


@pytest.fixture
def page(chromium):
    browser, _ = chromium
    context = browser.new_context(viewport={"width": 390, "height": 800})
    try:
        yield context.new_page()
    finally:
        context.close()


def test_offline_page_replaces_the_browser_error_and_recovers(chromium, huo, page):
    _, expect = chromium
    base = f"http://127.0.0.1:{huo.port}"
    page.goto(f"{base}/tasks")
    page.evaluate("navigator.serviceWorker.ready.then(() => true)")
    page.reload()                                   # now the page is controlled by the worker
    page.wait_for_function("navigator.serviceWorker.controller !== null")

    huo.stop()
    page.goto(f"{base}/tasks")
    expect(page.locator("h1")).to_contain_text("reach")
    expect(page.locator("#retry")).to_be_visible()
    assert page.evaluate("document.body.scrollWidth <= document.documentElement.clientWidth")      # fits a phone
    assert page.evaluate("caches.keys().then(k => k.length)") == 0       # nothing was stored

    huo.start()                                     # same port: the page notices and reloads
    page.wait_for_function("document.querySelector('#retry') === null", timeout=20000)
    expect(page).to_have_url(f"{base}/tasks")
