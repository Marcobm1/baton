"""GN-152: Android Back closes Huo's overlays; the phone run bar with an inline two-step Stop."""
import os
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from baton.task_store import Task

STATIC = Path(__file__).resolve().parents[1] / "baton" / "static"
TEMPLATES = Path(__file__).resolve().parents[1] / "baton" / "templates"


def _app(tmp_path, status="running", lang="en"):
    app = web.create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False))
    store = app.state.ctx.store
    store.save(Task("t1", "x/demo", "Check the importer", "", "codex", "local", time.time(),
                    status=status, started_at=time.time() - 400))
    return app


def test_back_helper_loads_before_the_page_scripts():
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    head = base[:base.index("</head>")]
    assert "/static/back.js" in head          # deferred scripts run in order: before every page script
    helper = (STATIC / "back.js").read_text(encoding="utf-8")
    assert 'typeof window.CloseWatcher !== "function"' in helper     # feature-detected
    assert "pushState" not in helper                                  # no fake history entries
    for name in ("theme.js", "thread-list.js", "task-filters.js"):
        assert "BatonBack.follow(" in (STATIC / name).read_text(encoding="utf-8"), name


def test_no_confirm_dialog_on_the_task_page():
    assert "confirm(" not in (TEMPLATES / "task.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("lang", ["en", "es"])
def test_running_task_has_the_run_bar(tmp_path, lang):
    app = _app(tmp_path, lang=lang)
    app.state.ctx.runner.can_cancel = lambda task_id: True
    page = TestClient(app).get("/tasks/t1").text
    bar = page[page.index('id="run-bar"'):]
    bar = bar[:bar.index("</div>")]
    assert bar[:bar.index(">")].endswith(" hidden")                  # scripts show it
    assert 'action="/tasks/t1/cancel"' in bar and "data-two-step" in bar
    assert ("Stop" if lang == "en" else "Parar") in bar
    assert re.search(r'data-run-running>(working|trabajando) 6m<', bar)
    assert "data-log-wake" in page                                    # "Keep screen on" (hidden until supported)


def test_queued_task_has_no_run_bar_but_a_two_step_cancel(tmp_path):
    app = _app(tmp_path, status="queued")
    page = TestClient(app).get("/tasks/t1").text
    assert 'id="run-bar"' not in page
    form = page[page.index('class="cancel-form two-step"'):]
    assert 'data-confirm="Cancel now"' in form[:form.index("</form>")]


# ------------------------------------------------------------ opt-in browser checks

browser_only = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")

# A stand-in CloseWatcher: the test plays the Back gesture by calling the newest one.
FAKE_WATCHER = """
window.__watchers = [];
window.CloseWatcher = class {
  constructor() { this.active = true; this.onclose = null; window.__watchers.push(this); }
  destroy() { this.active = false; }
  back() { if (!this.active) return; this.active = false; this.onclose && this.onclose(); }
};
window.__back = () => {
  const live = window.__watchers.filter(w => w.active);
  if (live.length) live[live.length - 1].back();
  return live.length;
};
"""


@pytest.fixture
def phone(tmp_path):
    from test_queue_edits_browser import _serve
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        except pw.Error as error:
            pytest.skip(f"No Chromium for Playwright: {type(error).__name__}")
        app = _app(tmp_path)
        app.state.ctx.runner.can_cancel = lambda task_id: True
        # A finished task, so /tasks shows its history with the search bar and "Filters".
        app.state.ctx.store.save(Task("t2", "x/demo", "Add the login page", "", "codex", "local",
                                      time.time() - 900, status="done", finished_at=time.time() - 600))
        server, worker, sock = _serve(app)
        context = browser.new_context(viewport={"width": 360, "height": 780}, is_mobile=True, has_touch=True)
        context.add_init_script(FAKE_WATCHER)
        try:
            yield context.new_page(), f"http://127.0.0.1:{sock.getsockname()[1]}", pw.expect
        finally:
            context.close()
            browser.close()
            server.should_exit = True
            worker.join(timeout=10)
            sock.close()


@browser_only
def test_back_closes_overlays(phone):
    page, base, expect = phone
    page.goto(base + "/tasks")
    more = page.locator("[data-tab-more]")
    more.locator("summary").click()
    expect(more).to_have_attribute("open", "")
    # Native details opens before its toggle event. Huo syncs the label and Back in that event.
    expect(more.locator("summary")).to_have_attribute("aria-expanded", "true")
    assert page.evaluate("__back()") == 1
    expect(more).not_to_have_attribute("open", "")
    expect(more.locator("summary")).to_have_attribute("aria-expanded", "false")
    # Closed another way: the watcher is released, so Back would leave the page again.
    more.locator("summary").click()
    page.mouse.click(180, 200)                            # a row of the list is there: it does not open
    expect(more).not_to_have_attribute("open", "")
    assert page.evaluate("__back()") == 0

    page.locator("[data-filters-toggle]").click()
    assert page.evaluate("document.documentElement.classList.contains('filters-open')")
    assert page.evaluate("__back()") == 1
    assert not page.evaluate("document.documentElement.classList.contains('filters-open')")


@browser_only
def test_run_bar_two_step_stop(phone):
    page, base, expect = phone
    posts = []
    page.route("**/tasks/t1/cancel", lambda route: (posts.append(route.request.method),
                                                    route.fulfill(status=204, body="")))
    with page.expect_response("**/api/tasks/t1/events"):
        page.goto(base + "/tasks/t1")
    bar = page.locator("#run-bar")
    expect(bar).to_be_visible()
    tab_top = page.locator(".tab-bar").bounding_box()["y"]
    box = bar.bounding_box()
    assert box["y"] + box["height"] <= tab_top
    stop = bar.locator("[data-step-go]")
    assert stop.bounding_box()["height"] >= 44
    stop.evaluate("b => { b.click(); b.click(); }")      # the second, too soon after asking, is ignored
    expect(stop).to_have_text("Stop now")
    expect(bar.locator("[data-step-hint]")).to_have_text("The agent stops; unfinished changes are deleted.")
    bar.locator("[data-step-keep]").click()
    expect(stop).to_have_text("Stop")
    assert posts == []
    stop.click()
    page.wait_for_timeout(450)
    stop.click()
    page.wait_for_timeout(300)
    assert posts == ["POST"]

    # The link drops: the bar says so and offers Retry. (The real answer to Stop comes back to this page.)
    page.goto(base + "/tasks/t1")
    expect(bar).to_be_visible()
    page.evaluate("document.querySelector('[data-conn-status]').dataset.state = 'error'")
    expect(bar.locator("[data-run-lost]")).to_be_visible()
    expect(bar.locator("[data-run-retry]")).to_be_visible()
    expect(bar.locator("[data-run-stop]")).to_be_hidden()
