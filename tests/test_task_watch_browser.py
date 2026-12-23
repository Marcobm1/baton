"""Opt-in browser checks for the running task's log (GN-113)."""

import os
import time

import pytest

from baton import web
from baton.config import Settings
from baton.task_store import Task
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401
from test_queue_edits_browser import _serve

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_watch_log_on_phone(chromium, tmp_path, lang, theme):  # noqa: F811
    app = web.create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False))
    app.state.ctx.task_sse_poll = 0.1
    store = app.state.ctx.store
    task = Task("watch", "x/demo", "Check the importer", "", "codex", "local", time.time(),
                status="running", started_at=time.time())
    store.save(task)
    lines = ["== Running Codex", "ERROR: First attempt failed", "Retrying the import",
             "ERROR: Sample file could not be opened", "Reading the next file", "a" * 140,
             *[f"Checked row {n}" for n in range(1, 56)]]
    path = store.log_path(task.id)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    browser, expect = chromium
    server, worker, sock = _serve(app)
    context = browser.new_context(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True,
                                  color_scheme=theme, permissions=["clipboard-read", "clipboard-write"])
    try:
        page = context.new_page()
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        with page.expect_response("**/api/tasks/watch/events"):
            page.goto(url + "/tasks/watch")
        log = page.locator("#task-log")
        controls = page.locator("#task-log-controls")
        expect(log).to_be_visible()
        expect(page.locator("#task-details")).not_to_have_attribute("open", "")
        expect(controls.locator("[data-log-latest]")).to_have_text("Jump to latest" if lang == "en" else "Ir al final")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert log.evaluate("e => getComputedStyle(e).overflowY") == "clip"
        assert log.evaluate("e => e.scrollHeight === e.clientHeight")
        assert all(button.bounding_box()["height"] >= 44 for button in controls.locator("button").all())
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"task-watch-{theme}-{lang}.png")

        controls.locator("[data-log-wrap]").click()
        expect(log).to_have_class("log task-watch-log is-unwrapped")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        controls.locator("[data-log-copy]").click()
        expect(controls.locator("[data-log-feedback]")).to_have_text("Copied" if lang == "en" else "Copiado")
        assert page.evaluate("navigator.clipboard.readText()").splitlines() == lines
        controls.locator("[data-log-wrap]").click()

        follow = controls.locator("[data-log-follow]")
        controls.locator("[data-log-latest]").click()
        expect(follow).to_have_attribute("aria-pressed", "true")
        with path.open("a", encoding="utf-8") as file:
            file.write("Latest line\n")
        expect(log.locator(".task-log-line").last).to_have_text("Latest line")
        assert log.evaluate("e => e.getBoundingClientRect().bottom < innerHeight")

        controls.locator("[data-log-error]").click()
        expect(log.locator(".is-target")).to_have_text("ERROR: Sample file could not be opened")
        expect(log.locator(".is-target")).to_be_focused()
        expect(follow).to_have_attribute("aria-pressed", "false")
        old_scroll = page.evaluate("scrollY")
        with page.expect_response("**/api/tasks/watch/events?hidden=1"):
            page.evaluate("""() => {
                Object.defineProperty(document, 'hidden', {configurable: true, value: true});
                document.dispatchEvent(new Event('visibilitychange'));
            }""")
        with path.open("a", encoding="utf-8") as file:
            file.write("Background line\n")
        with page.expect_response("**/api/tasks/watch/events"):
            page.evaluate("""() => {
                delete document.hidden;
                document.dispatchEvent(new Event('visibilitychange'));
            }""")
        expect(log.locator(".task-log-line").last).to_have_text("Background line")
        expect(log.locator(".task-log-line")).to_have_count(len(lines) + 2)
        expect(log.locator(".is-target")).to_be_focused()
        assert page.evaluate("scrollY") == old_scroll
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
