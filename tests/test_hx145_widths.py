"""HX-145: the conversation list and window size determine the space available to each page."""

from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from townhall.models import TurnResult

from browser_proxy import serve_from
from test_chat_browser import chromium  # noqa: F401
from test_chat_layout_browser import pytestmark  # noqa: F401
from test_hx143_chat_debate import BODY, START, debates  # noqa: F401
from test_paper_night_browser import BASE, served  # noqa: F401


@pytest.fixture
def desktop(chromium, served):  # noqa: F811
    with closing(chromium[0].new_context(
        viewport={"width": 1920, "height": 900}, service_workers="block", reduced_motion="reduce",
    )) as context:
        context.add_init_script("window.EventSource = undefined")
        context.route(f"{BASE}/**", served)
        yield context.new_page()


def test_wide_lists_and_their_headers_share_the_available_width(desktop):
    for path, content in (
        ("/", ".project-list"), ("/tasks", "#history .task-list"), ("/tasks/new", ".task-compose"),
        ("/settings", ".st-panels"), ("/townhall", ".th-grid"),
    ):
        assert desktop.goto(BASE + path).ok
        panel = desktop.locator(content).first
        panel.wait_for()
        for side in ("460px", "folded"):
            desktop.evaluate("""side => {
                const doc = document.documentElement;
                if (side === "folded") doc.dataset.list = side;
                else doc.style.setProperty('--side-width', side);
            }""", side)
            assert panel.evaluate("""el => {
                const main = document.querySelector("main").getBoundingClientRect();
                const bar = document.querySelector("main .page-head");
                const edge = bar.getBoundingClientRect().right - parseFloat(getComputedStyle(bar).paddingRight);
                const box = el.getBoundingClientRect();
                return main.right - edge <= 28 && Math.abs(box.right - edge) <= 1 &&
                    (el.matches(".st-panels") || box.left - main.left <= 28) &&
                    document.documentElement.scrollWidth <= document.documentElement.clientWidth;
            }"""), (path, side)


def test_tasks_line_up_with_and_without_the_queue(desktop):
    desktop.goto(BASE + "/tasks")
    desktop.evaluate("document.fonts.ready")
    rows = desktop.locator(".task-card:visible")
    grip = desktop.locator(".queue-moves")
    assert grip.count() == 1
    for queued in (True, False):
        if not queued:
            grip.evaluate("el => el.closest('.task-card').remove()")
        assert rows.evaluate_all("""rows => {
            const rect = (row, selector) => row.querySelector(selector).getBoundingClientRect();
            const first = rect(rows[0], ".task-title"), origin = rect(rows[0], ".task-origin");
            return rows.length >= 3 && rows.every(row => {
                const title = rect(row, ".task-title"), who = rect(row, ".task-origin");
                return Math.abs(first.x - title.x) < 1 && Math.abs(origin.x - who.x) < 1 &&
                    Math.abs(title.y - who.y) < 1 && title.right < who.left;
            });
        }"""), queued
    # History alone needs no empty handle column. Its left edge still opens the task.
    link = desktop.locator('a.task-title[href="/tasks/done"]')
    assert link.evaluate("""link => {
        const row = link.closest(".task-card").getBoundingClientRect();
        return link.getBoundingClientRect().left - row.left <= 34 &&
            document.elementFromPoint(row.left + 2, row.top + 6).closest("a") === link;
    }""")


def test_conclusion_and_transcript_use_two_columns_only_when_both_fit(debates, chromium):  # noqa: F811
    app, ctx, _ = debates
    client = TestClient(app)
    data = client.post(START, headers={"X-Baton-CSRF": ctx.csrf_token}, json=BODY).json()
    with closing(chromium[0].new_context(service_workers="block", reduced_motion="reduce")) as context:
        context.route(f"{BASE}/**", serve_from(client))
        page = context.new_page()
        # A partial debate keeps its warning above the result and transcript.
        page.set_viewport_size({"width": 1920, "height": 900})
        page.goto(BASE + data["url"])
        assert page.locator("#th-result").bounding_box()["y"] < page.locator("#th-transcript").bounding_box()["y"]
        record = ctx.townhall.store.get(data["id"])
        record.turns = [TurnResult(p.id, p.name, p.model, "debate", 1, "Use a copy.") for p in record.participants]
        ctx.townhall.store.save(record)
        page.reload()
        for width in (1920, 1440, 390):
            page.set_viewport_size({"width": width, "height": 900})
            answer = page.locator("#th-result").bounding_box()
            turns = page.locator("#th-transcript").bounding_box()
            if width == 1920:
                assert answer["x"] + answer["width"] < turns["x"]
                assert abs(answer["y"] - turns["y"]) <= 1
            else:
                assert answer["y"] + answer["height"] <= turns["y"]
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
