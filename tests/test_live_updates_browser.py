"""Opt-in browser checks for in-place updates, GN-81 (BATON_VISUAL_SMOKE=1)."""
import os

import pytest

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
        page.locator("h2").click()          # the field loses focus, the text stays
        page.clock.run_for(3_000)
        page.wait_for_timeout(300)
        expect(page.locator("#note")).to_have_value("half a thought")
        expect(queued).to_have_count(2)

        # Rows selected in the queue hold it too.
        page.locator("#note").fill("")
        queued.first.locator(".queue-check").check()
        page.clock.run_for(3_000)
        page.wait_for_timeout(300)
        expect(queued).to_have_count(2)
        expect(queued.first.locator(".queue-check")).to_be_checked()

        # Nothing held: the list is replaced in place, without reloading the page.
        queued.first.locator(".queue-check").uncheck()
        page.clock.run_for(3_000)
        expect(queued).to_have_count(3)
        expect(status).to_contain_text("Updated")
        assert page.evaluate("window.notReloaded === true")

        # The queue script bound the new rows: a move saves and shows the server's order in place.
        page.locator("[data-queue-id=c] [data-move=up]").click()
        expect(queued.nth(1)).to_have_attribute("data-queue-id", "c")
        assert page.evaluate("window.notReloaded === true")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / f"live-tasks-{width}.png")

        # A failed update says so and keeps the list; Retry brings it back.
        page.route("**/tasks", lambda route: route.abort())
        page.clock.run_for(11_000)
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


def test_project_inbox_updates_in_place(chromium, tmp_path, monkeypatch):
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
        expect(page.locator(".attn-box")).to_have_count(0)
        requested = []
        page.on("request", lambda request: requested.append(request.url))
        failed = _task("broken")
        failed.status = "failed"
        failed.title = "The task that failed"
        runner.store.save(failed)
        page.clock.run_for(61_000)
        expect(page.locator(".attn-box")).to_contain_text("The task that failed")
        assert page.evaluate("window.notReloaded === true")
        # The update read the cached view, never the forced GitHub reload.
        assert requested and not any("refresh=1" in url for url in requested)
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
