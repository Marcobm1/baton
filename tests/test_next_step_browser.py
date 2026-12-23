"""Opt-in browser checks for the task page's next step (GN-111, BATON_VISUAL_SMOKE=1)."""
import os

import pytest

import test_chat_browser as visual
from test_next_step import QUOTA_LOG, _app, pr, task, win
from test_queue_edits_browser import _serve

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [360, 1280])
def test_next_step_fits(chromium, tmp_path, monkeypatch, width, theme, lang):
    windows = [win("claude", "week", 0, 2 * 3600 + 600), win("codex", "5h", 80), win("opencode", "5h", 30)]
    client, store = _app(tmp_path, monkeypatch, lang=lang, windows=windows,
                         live=pr(checks_state="failed", failed=("lint", "pytest", "docs")))
    store.save(task(id="quota", status="failed", pr_url="", title="Export the monthly report as CSV",
                    message="The agent stopped with exit code 1; see the log."))
    store.log_path("quota").write_text(QUOTA_LOG, encoding="utf-8")
    store.save(task(id="checks", title="Add the login page"))
    browser, expect = chromium
    server, worker, sock = _serve(client.app)
    mobile = width == 360
    context = browser.new_context(viewport={"width": width, "height": 800}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme)
    try:
        page = context.new_page()
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        visual.ARTIFACTS.mkdir(exist_ok=True)
        for task_id, kind in (("quota", "quota"), ("checks", "checks")):
            page.goto(f"{base}/tasks/{task_id}")
            section = page.locator(f'[data-next-step="{kind}"]')
            expect(section).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            primary = section.locator(".next-step-primary")
            others = page.locator(".next-step .btn:visible, .task-actions .btn:visible").evaluate_all("all => all.map(e => Math.round(e.getBoundingClientRect().height))")
            if mobile:
                assert primary.bounding_box()["height"] >= 44
            else:                                    # HX-125: with a mouse, the buttons of a task are all of one height
                assert len(others) > 1 and set(others) == {32}, others
            expect(section.locator(".next-step-reason")).to_be_visible()
            page.screenshot(path=visual.ARTIFACTS / f"next-step-{kind}-{width}-{theme}-{lang}.png")
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
