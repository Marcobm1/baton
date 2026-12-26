"""Opt-in browser check for GN-121 (BATON_VISUAL_SMOKE=1): New task remembers the last
repository and priority, and "Reuse a recent task" fills the form without sending it."""
import os
import socket
import time
from threading import Thread

import pytest
import uvicorn

import test_chat_browser as visual
from test_queue import _task, _web

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium


@pytest.fixture
def base_url(tmp_path, monkeypatch):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    store = app.state.ctx.store
    older = _task("older", priority="low", created=time.time() - 100)
    older.title, older.details, older.status = "Export CSV", "Write the CSV export.", "done"
    newer = _task("newer", priority="high", created=time.time() - 50)
    newer.title, newer.details, newer.status = "Fix the footer", "It overlaps on 360 px.", "done"
    store.save_many([older, newer])
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as sock:
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)


@pytest.mark.parametrize("size", [(360, 740), (1280, 900)])
def test_new_task_remembers_and_reuses(chromium, base_url, size):
    browser, expect = chromium
    context = browser.new_context(viewport={"width": size[0], "height": size[1]})
    try:
        page = context.new_page()
        page.goto(f"{base_url}/tasks/new")
        expect(page.locator("select[name=repo]")).to_have_value("x/demo")
        expect(page.locator("select[name=priority]")).to_have_value("high")   # the newest task's
        chosen = page.locator(".choices .choice:has(input:checked)")
        expect(chosen.locator(".task-picked")).to_be_visible()
        expect(page.locator(".task-picked:visible")).to_have_count(1)

        reuse = page.locator("#recent-tasks")
        expect(reuse).to_be_visible()
        reuse.locator("summary").click()
        picks = page.locator(".recent-pick")
        expect(picks).to_have_count(2)
        expect(picks.first).to_contain_text("Fix the footer")                 # newest first
        assert picks.first.bounding_box()["height"] >= 40                     # a thumb can hit it
        expect(page.locator("input[name=title]")).to_have_value("")           # opening sends nothing

        picks.nth(1).click()
        expect(page.locator("input[name=title]")).to_have_value("Export CSV")
        expect(page.locator("textarea[name=details]")).to_have_value("Write the CSV export.")
        expect(page.locator("#recent-note")).to_contain_text("Export CSV")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()
