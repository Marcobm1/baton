"""Opt-in browser checks for the three-line task rows and task times (GN-110, BATON_VISUAL_SMOKE=1)."""
import os
import time

import pytest

import test_chat_browser as visual
from test_queue import _task as _queued, _web
from test_queue_edits_browser import _serve
from test_task_rows import _stamp, _task, _touch

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium


def _fill(store, runner):
    now = time.time()
    runner.set_overheated(True)      # keeps the queued rows waiting
    store.save_many([
        _task("timeout", title="Make the importer handle very large spreadsheets without timing out",
              status="failed", started_at=now - 3900, finished_at=now - 300,
              message="The agent took longer than 60 minutes and was stopped."),
        _task("openpr", title="Add the login page", status="done", started_at=now - 900, finished_at=now - 660,
              pr_url="https://github.com/u/demo/pull/7", message="Done: review the pull request.",
              diff_stat={"files": 3, "insertions": 120, "deletions": 8}),
        _task("merged", title="Explain the queue in the README", status="done", started_at=now - 7500,
              finished_at=now - 7200, merged=True, pr_url="https://github.com/u/demo/pull/8",
              summary="Summary: Rewrote the queue section of the README with a worked example and a picture of "
                      "the drag handle.\nChanges:\n- README\nChecks:\n- pytest -q"),
        _task("nochange", title="Check the cache headers", status="no-changes", started_at=now - 90400,
              finished_at=now - 90000, message="The agent finished without changing anything."),
    ])
    store.save(_task("run", title="Refactor the runner's clean-up", status="running", started_at=now - 1500,
                     steps=[f"{_stamp(now - 1400)} Running Claude Code…"]))
    _touch(store, "run", now - 700)
    q1, q2 = _queued("q1", created=1.0), _queued("q2", created=2.0)
    q1.title, q2.title = "Translate the settings page", "Tidy the logs folder"
    store.save_many([q1, q2])


@pytest.mark.parametrize("lang", ["en", "es"])
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", [360, 1280])
def test_task_rows_fit_and_tick(chromium, tmp_path, monkeypatch, width, theme, lang):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang=lang).app
    runner = app.state.ctx.runner
    _fill(runner.store, runner)
    browser, expect = chromium
    server, worker, sock = _serve(app)
    mobile = width == 360
    context = browser.new_context(viewport={"width": width, "height": 900}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme)
    try:
        page = context.new_page()
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        page.goto(base + "/tasks")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        cards = page.locator(".task-card")
        expect(cards).to_have_count(7)
        # Line 2 stays one line (clamped with an ellipsis), whatever its length.
        for i in range(7):
            line2 = cards.nth(i).locator(".task-line2")
            box = line2.bounding_box()
            line_height = line2.evaluate("e => parseFloat(getComputedStyle(e).lineHeight) || 20")
            assert box["height"] <= line_height * 1.6, (i, box)
        # HX-47: on a PC, a task is two lines: what does not fit beside its state takes one more.
        rows, column = page.evaluate("""[[...document.querySelectorAll('.task-card')].map(e => e.getBoundingClientRect().height),
          [...new Set([...document.querySelectorAll('.task-card .task-title')].map(e => Math.round(e.getBoundingClientRect().x)))]]""")
        if not mobile:
            assert min(rows) < 72 and max(rows) < 96 and len(column) == 1, (rows, column)  # all titles align past the grip
            assert page.evaluate("""() => {
                const heading = document.querySelector('#history h3').getBoundingClientRect();
                const query = document.querySelector('#history .task-search-input').getBoundingClientRect();
                const origins = Array.from(document.querySelectorAll('.task-origin'), el => Math.round(el.getBoundingClientRect().x));
                return query.left > heading.right && query.top <= heading.top && new Set(origins).size === 1;
            }""")
        # The queue keeps only the drag handle (GN-143) and it works.
        rows = page.locator("[data-queue-id]")
        expect(rows).to_have_count(2)
        expect(rows.first.locator(".queue-grip")).to_be_visible()
        assert page.locator(".queue-check, [data-move]").count() == 0
        # HX-43: the handle stands beside the task, and the usual priority is not written.
        row, grip = rows.first.bounding_box(), rows.first.locator(".queue-grip").bounding_box()
        assert row["y"] <= grip["y"] and grip["y"] + grip["height"] <= row["y"] + row["height"] + 1 and row["height"] < 135, (row, grip)
        assert (grip["x"] > row["x"] + row["width"] / 2) == mobile
        expect(page.locator(".pill.prio-normal").first).to_be_hidden()
        rows.last.locator(".queue-grip").drag_to(rows.first, target_position={"x": 20, "y": 2})
        expect(rows.first).to_have_attribute("data-queue-id", "q2")
        # What is amber is that it has been quiet too long; that it works is blue, as in the list of chats (HX-125).
        assert page.locator(".task-card.is-stale .stale-text").count() == 2
        # Read at once: the page's own refresh can change the rows between two questions.
        colours = page.evaluate("['.task-card.is-stale .stale-text', '.st-running .task-now'].map(q => [...document.querySelectorAll(q)].map(e => getComputedStyle(e).color))")
        assert [len(some) for some in colours] == [2, 1] and len(set(colours[0])) == 1 and colours[1][0] not in colours[0], colours
        info = page.evaluate("(() => { const e = document.body.appendChild(document.createElement('i')); e.style.color = 'var(--info)'; const c = getComputedStyle(e).color; e.remove(); return c; })()")
        assert colours[1][0] == info
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / f"task-rows-{width}-{theme}-{lang}.png", full_page=True)

        page.goto(base + "/tasks/run")
        timing = page.locator("#task-timing")
        expect(timing).to_contain_text("25m")
        expect(page.locator("#task-idle")).to_have_class("stale-text")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if lang == "en":
            expect(timing).to_have_text("working 25m · last step 11m ago")
        page.screenshot(path=visual.ARTIFACTS / f"task-timing-{width}-{theme}-{lang}.png")
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
