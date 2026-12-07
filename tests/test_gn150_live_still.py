"""GN-150: live refresh keeps still under the thumb and tints changed rows.

The first tests read the markup and the script; the browser test (opt-in,
BATON_VISUAL_SMOKE=1) checks the behaviour on a phone-sized page.
"""
import os
import re
from pathlib import Path

import pytest

from test_queue import _task, _web

ROOT = Path(__file__).resolve().parents[1]
LIVE_JS = (ROOT / "baton" / "static" / "live.js").read_text(encoding="utf-8")
STYLE = (ROOT / "baton" / "static" / "style.css").read_text(encoding="utf-8")


def test_task_rows_carry_a_live_key_and_ignore_what_changes_by_itself(tmp_path, monkeypatch):
    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    runner = c.app.state.ctx.runner
    runner.set_overheated(True)                  # nothing starts: both stay queued
    runner.store.save_many([_task("a", created=0), _task("b", created=1)])
    html = c.get("/tasks").text
    assert 'data-live-key="task:a"' in html and 'data-live-key="task:b"' in html
    # The queue place changes for every row when one is added: not a reason to tint.
    assert '<span data-live-ignore class="task-line2-text queue-info">1st · ' in html


def test_project_cards_and_attention_items_carry_a_live_key(tmp_path, monkeypatch):
    c = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en")
    failed = _task("broken")
    failed.status = "failed"
    c.app.state.ctx.runner.store.save(failed)
    html = c.get("/?refresh=1").text
    # GN-155: the key sits on the item's wrapper, which also holds its "Later" button.
    assert re.search(r'class="attn-row" data-live-key="attn:', html)
    template = (ROOT / "baton" / "templates" / "projects.html").read_text(encoding="utf-8")
    assert 'data-live-key="project:{{ p.id }}"' in template
    assert 'class="attn-wait small muted" data-live-ignore' in template


def test_script_waits_for_the_thumb_keeps_the_anchor_and_tints():
    for name in ('"touchstart"', '"touchend"', '"touchcancel"', '"scroll"'):
        assert name in LIVE_JS, name
    assert "STILL_AFTER = 1000" in LIVE_JS and "TINT_MS = 1600" in LIVE_JS
    assert "untilStill()" in LIVE_JS and "keepAnchor(held)" in LIVE_JS
    assert 'classList.add("live-changed")' in LIVE_JS
    # Times and marked parts are left out of the comparison.
    assert '"time, [data-live-ignore]"' in LIVE_JS


def test_tint_fades_and_is_static_under_reduced_motion():
    assert re.search(r"\.live-changed \{[^}]*animation: live-changed 1\.6s", STYLE)
    assert "@keyframes live-changed" in STYLE
    # The global reduced-motion rule stops every animation; the class keeps a static tint.
    assert re.search(r"prefers-reduced-motion: reduce\) \{\s*\* \{[^}]*animation: none !important", STYLE)


TOUCH = """(down) => {
    const touch = new Touch({identifier: 1, target: document.body, clientX: 100, clientY: 300});
    document.body.dispatchEvent(new TouchEvent(down ? 'touchstart' : 'touchend', {
        bubbles: true, touches: down ? [touch] : [], changedTouches: [touch]}));
}"""


@pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
def test_phone_list_waits_for_the_thumb_keeps_the_row_and_tints_the_new_one(tmp_path, monkeypatch):
    import test_chat_browser as visual
    from test_queue_edits_browser import _serve

    pw = pytest.importorskip("playwright.sync_api")
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="en").app
    runner = app.state.ctx.runner
    runner.set_overheated(True)
    runner.store.save_many([_task(f"t{i:02d}", created=i) for i in range(30)])
    server, worker, sock = _serve(app)
    with pw.sync_playwright() as driver:
        try:
            browser = driver.chromium.launch(channel=os.environ.get("PLAYWRIGHT_CHANNEL") or None)
        except pw.Error as error:
            pytest.skip(f"No Chromium: {error}")
        expect = pw.expect
        context = browser.new_context(viewport={"width": 360, "height": 740}, has_touch=True, is_mobile=True)
        try:
            page = context.new_page()
            page.clock.install()
            page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/tasks")
            rows = page.locator("[data-live-key^='task:']")
            expect(rows).to_have_count(30)
            page.evaluate("document.querySelector('[data-live-key=\"task:t15\"]').scrollIntoView()")
            page.clock.run_for(1_200)                      # the scroll settles
            top = page.evaluate("document.querySelector('[data-live-key=\"task:t15\"]').getBoundingClientRect().top")
            assert page.evaluate("scrollY") > 0

            # A finger on the screen: the new task waits, quietly.
            page.evaluate(TOUCH, True)
            runner.store.save(_task("new", priority="high", created=99))
            page.clock.run_for(12_000)
            page.wait_for_timeout(300)
            expect(rows).to_have_count(30)
            expect(page.locator("[data-live-status]")).not_to_contain_text("Paused")

            # The finger lifts: the list updates in place and the row under it stays put.
            page.evaluate(TOUCH, False)
            page.clock.run_for(1_500)
            expect(rows).to_have_count(31)
            after = page.evaluate(
                "document.querySelector('[data-live-key=\"task:t15\"]').getBoundingClientRect().top")
            assert abs(after - top) <= 2, (top, after)

            # Only the new row is tinted (queue places moved, but they are ignored), then not.
            expect(page.locator("[data-live-key='task:new']")).to_have_class(re.compile(r"\blive-changed\b"))
            assert page.locator(".live-changed").count() == 1
            visual.ARTIFACTS.mkdir(exist_ok=True)
            page.screenshot(path=visual.ARTIFACTS / "gn150-tinted-row.png")
            page.clock.run_for(1_700)
            expect(page.locator(".live-changed")).to_have_count(0)
        finally:
            context.close()
            browser.close()
            server.should_exit = True
            worker.join(timeout=10)
            sock.close()
