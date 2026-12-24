"""Opt-in browser checks for in-place updates and connection indicator, GN-81/GN-82 (BATON_VISUAL_SMOKE=1)."""
import os
import re
import socket
import time
from threading import Thread

import pytest
import uvicorn

import test_chat_browser as visual
from test_queue import _task, _web
from test_queue_edits_browser import _serve

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium

INJECT_FIELD = """() => {
    const field = document.createElement('input');
    field.id = 'note';
    field.setAttribute('aria-label', 'note');
    document.getElementById('tasks-live').prepend(field);
}"""


@pytest.mark.parametrize("width", [1280, 360])
def test_task_list_updates_in_place_and_typed_text_survives(chromium, tmp_path, monkeypatch, width):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    runner = app.state.ctx.runner
    runner.set_overheated(True)
    runner.store.save_many([_task("a", created=0), _task("b", created=1)])
    server, worker, sock = _serve(app)
    browser, expect = chromium
    mobile = width == 360
    context = browser.new_context(viewport={"width": width, "height": 800}, has_touch=mobile, is_mobile=mobile)
    try:
        page = context.new_page()
        # The timer alone: with its stream connected the page asks every 45 s, not every 10.
        page.add_init_script("window.EventSource = undefined")
        page.clock.install()
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/tasks")
        page.evaluate("window.notReloaded = true")
        queued = page.locator("[data-queue-id]")
        status = page.locator("[data-live-status]")
        expect(queued).to_have_count(2)
        expect(status).to_contain_text("Updated")

        # A field in the list with typed text holds the update, focused or not.
        page.evaluate(INJECT_FIELD)
        page.locator("#note").fill("half a thought")
        runner.store.save(_task("c", created=2))
        page.clock.run_for(11_000)
        expect(status).to_contain_text("Paused while you edit")
        page.locator("#note").blur()        # the field loses focus, the text stays
        page.clock.run_for(3_000)
        page.wait_for_timeout(300)
        expect(page.locator("#note")).to_have_value("half a thought")
        expect(queued).to_have_count(2)

        # Nothing held: the list is replaced in place, without reloading the page.
        page.locator("#note").fill("")
        # Empty but focused is still editing. Release focus before the next tick.
        page.locator("#note").blur()
        page.clock.run_for(3_000)
        expect(queued).to_have_count(3)
        expect(status).to_contain_text("Updated")
        assert page.evaluate("window.notReloaded === true")

        # The queue script bound the new rows: a drag saves and shows the server's order in place.
        page.locator("[data-queue-id=c] .queue-grip").drag_to(queued.nth(1).locator(".queue-grip"))
        expect(queued.nth(1)).to_have_attribute("data-queue-id", "c")
        assert not page.evaluate("document.body.classList.contains('queue-dragging')")     # its hand and no selection
        assert page.evaluate("window.notReloaded === true")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / f"live-tasks-{width}.png")

        # A failed update says so and keeps the list; Retry brings it back.
        page.route("**/tasks", lambda route: route.abort())
        with page.expect_event("requestfailed", predicate=lambda r: r.url.endswith("/tasks")):
            page.clock.run_for(11_000)
        # GN-151 keeps one failed poll quiet for 15 seconds.
        page.clock.run_for(16_000)
        expect(status).to_contain_text("Could not update")
        expect(queued).to_have_count(3)
        page.screenshot(path=visual.ARTIFACTS / f"live-tasks-failed-{width}.png")
        page.unroute("**/tasks")
        runner.store.save(_task("d", created=3))
        status.get_by_role("button", name="Retry").click()
        expect(queued).to_have_count(4)
        expect(status).not_to_contain_text("Could not update")
        assert page.evaluate("window.notReloaded === true")
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()


def test_projects_update_in_place(chromium, tmp_path, monkeypatch):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    runner = app.state.ctx.runner
    server, worker, sock = _serve(app)
    browser, expect = chromium
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    try:
        page = context.new_page()
        page.clock.install()
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/?refresh=1")
        page.evaluate("window.notReloaded = true")
        expect(page.locator(".project-card")).to_have_count(1)
        requested = []
        page.on("request", lambda request: requested.append(request.url))
        failed = _task("broken")
        failed.repo, failed.status, failed.finished_at = "x/demo", "failed", time.time()
        failed.title = "The task that failed"
        runner.store.save(failed)
        page.clock.run_for(61_000)
        expect(page.locator(".project-card")).to_contain_text("The task that failed")
        assert page.evaluate("window.notReloaded === true")
        # The update read the cached view, never the forced GitHub reload.
        assert requested and not any("refresh=1" in url for url in requested)
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()


def _serve_on(app, port: int = 0):
    """Start uvicorn on a specific TCP port (or an ephemeral one) and wait until listening."""
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    sock = socket.create_server(("127.0.0.1", port))
    worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    worker.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    assert server.started, "uvicorn did not start in time"
    return server, worker, sock


def _stop_server(server, worker, sock):
    if server is not None:
        server.should_exit = True
    if worker is not None:
        worker.join(timeout=10)
    if sock is not None:
        sock.close()


def _simulate_tab_return(page):
    """Hide and re-show the document so live.js receives a real visibilitychange."""
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
        document.dispatchEvent(new Event('visibilitychange'));
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
        document.dispatchEvent(new Event('visibilitychange'));
    }""")


@pytest.mark.parametrize("width", [1280, 360])
def test_connection_indicator_survives_server_drop_and_recovers_on_visibilitychange(
    chromium, tmp_path, monkeypatch, width
):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    runner = app.state.ctx.runner
    runner.set_overheated(True)
    runner.store.save_many([_task("a", created=0), _task("b", created=1)])
    server, worker, sock = _serve_on(app)
    port = sock.getsockname()[1]
    browser, expect = chromium
    mobile = width == 360
    where = "mobile" if mobile else "sidebar"
    context = browser.new_context(viewport={"width": width, "height": 800}, has_touch=mobile, is_mobile=mobile)
    try:
        page = context.new_page()
        # Exercise the timer fallback deterministically. Real streams run in test_workspace_daily.
        page.add_init_script("window.EventSource = undefined")
        page.clock.install()
        page.goto(f"http://127.0.0.1:{port}/tasks")
        page.evaluate("window.notReloaded = true")
        conn = page.locator(f'[data-conn-status="{where}"]')
        role_status = conn.locator('[role="status"]')
        expect(conn).to_be_visible()
        expect(conn).to_have_attribute("data-state", "connected")
        expect(role_status).to_contain_text("Connected")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

        # Actually drop the server: TCP connections now fail with ECONNREFUSED.
        _stop_server(server, worker, sock)
        server = worker = sock = None

        # GN-151: the first failed poll (10 s) stays green through the 15 s grace...
        with page.expect_event("requestfailed", predicate=lambda r: r.url.endswith("/tasks")):
            page.clock.run_for(11_000)
        expect(conn).to_have_attribute("data-state", "connected")
        # ...then amber ("Reconnecting…") + "Last data ...".
        page.clock.run_for(16_000)
        expect(conn).to_have_attribute("data-state", "reconnecting")
        expect(role_status).to_contain_text("Reconnecting")
        expect(conn.locator("[data-conn-detail]")).to_be_visible()
        # On a desktop it is a dot on the rail, and "Retry" is in what it opens (HX-126).
        expect(conn.locator("[data-conn-retry]") if mobile else conn.locator("[data-conn-open]")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

        # Repeated failures + 2 minutes elapsed -> red ("Disconnected") + "Last data 2 min".
        page.clock.run_for(95_000)
        expect(conn).to_have_attribute("data-state", "error")
        expect(role_status).to_contain_text("Disconnected")
        expect(role_status).to_contain_text(re.compile(r"Last data 2 min"))
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / f"conn-lost-{width}.png")

        # Bring Huo back up on the same port and return to the tab: visibilitychange retries at once.
        runner.store.save(_task("c", created=2))
        server, worker, sock = _serve_on(app, port=port)
        _simulate_tab_return(page)
        expect(conn).to_have_attribute("data-state", "connected")
        expect(role_status).to_contain_text("Connected")
        expect(conn.locator("[data-conn-retry]")).to_be_hidden()
        expect(page.locator("[data-queue-id]")).to_have_count(3)
        assert page.evaluate("window.notReloaded === true")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.screenshot(path=visual.ARTIFACTS / f"conn-recovered-{width}.png")
    finally:
        context.close()
        _stop_server(server, worker, sock)


def test_connection_indicator_on_non_live_page_tracks_visibility_and_streams(chromium, tmp_path, monkeypatch):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    server, worker, sock = _serve_on(app)
    port = sock.getsockname()[1]
    browser, expect = chromium
    context = browser.new_context(viewport={"width": 360, "height": 800}, has_touch=True, is_mobile=True)
    try:
        page = context.new_page()
        page.clock.install()
        # /quotas has no data-live regions; live.js still tracks streams, fetches, and /healthz.
        page.goto(f"http://127.0.0.1:{port}/quotas")
        conn = page.locator('[data-conn-status="mobile"]')
        role_status = conn.locator('[role="status"]')
        expect(conn).to_be_visible()
        expect(conn).to_have_attribute("data-state", "connected")

        # An EventSource error on a same-origin stream turns the indicator amber, then red when closed.
        page.route("**/api/fake-stream", lambda route: route.abort())
        page.evaluate("window._testEs = new EventSource('/api/fake-stream');"
                      "window._testEs.addEventListener('error', () => { window._esErr = true; })")
        page.wait_for_function("window._esErr === true")
        page.clock.run_for(16_000)          # GN-151: past the grace
        expect(conn).to_have_attribute("data-state", re.compile(r"reconnecting|error"))
        page.evaluate("window._testEs.close()")
        page.unroute("**/api/fake-stream")

        # The stream is closed and /healthz answered meanwhile (GN-151: probed during the grace):
        # the indicator is back to connected; Retry, if still shown, checks /healthz again.
        retry = conn.locator("[data-conn-retry]")
        retry.evaluate("b => { if (b.offsetParent) b.click(); }")      # it can come back by itself first
        expect(conn).to_have_attribute("data-state", "connected")

        # Drop the real server and return to the tab: /healthz fails immediately on visibilitychange.
        _stop_server(server, worker, sock)
        server = worker = sock = None
        _simulate_tab_return(page)
        expect(conn).to_have_attribute("data-state", "connected")     # GN-151: the grace
        page.clock.run_for(16_000)
        expect(conn).to_have_attribute("data-state", "reconnecting")
        page.clock.run_for(65_000)
        expect(conn).to_have_attribute("data-state", "error")
        expect(role_status).to_contain_text("Disconnected")
        expect(role_status).to_contain_text(re.compile(r"Last data \d+ min"))
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

        # Server returns; visibilitychange recovers immediately.
        server, worker, sock = _serve_on(app, port=port)
        _simulate_tab_return(page)
        expect(conn).to_have_attribute("data-state", "connected")
    finally:
        context.close()
        _stop_server(server, worker, sock)
