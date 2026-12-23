"""HX-113: one frame for every page: the same bar at the top, the same width under it, one filled button at most.

The pages grew one by one, and each had its own head: with a back arrow or without, at 24 or at 94 px, with
tabs in its place or with nothing. Looking at a page alone does not find that; this puts them side by side.
"""

import pytest
from fastapi.testclient import TestClient

from baton import web
from baton.config import Settings
from test_chat_browser import chromium  # noqa: F401
from test_chat_layout_browser import pytestmark  # noqa: F401
from test_models import model_item, write_config
from test_paper_night_browser import BASE, served  # noqa: F401

PAGES = ("/", "/p/me/demo", "/tasks", "/tasks/failed", "/tasks/new", "/tasks/recurring", "/tasks/workflows", "/helpers", "/pulls",
         "/townhall", "/townhall/history", "/quotas", "/models", "/tools", "/machines", "/machines/inspection", "/settings", "/notes",
         "/ranking", "/ranking/evidence", "/ranking/delivery")
BAR = """() => {
  const bar = document.querySelector('main .task-top, main .page-head, main .pl-top'), box = bar.getBoundingClientRect(), look = getComputedStyle(bar);
  const ground = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(), dot = document.createElement('i');
  dot.style.background = ground; document.body.append(dot); const accent = getComputedStyle(dot).backgroundColor; dot.remove();
  const filled = [...document.querySelectorAll('main :is(a, button, summary)')].filter(e => e.checkVisibility({visibilityProperty: true}) && e.getClientRects().length && getComputedStyle(e).backgroundColor === accent);
  return {top: box.top, high: box.height, wide: box.width - document.querySelector('main').clientWidth, line: look.borderBottomWidth,
          from: Math.round(box.left + parseFloat(look.paddingLeft) - document.querySelector('main').getBoundingClientRect().left), heads: document.querySelectorAll('main .page-head').length, filled: filled.map(e => e.textContent.trim())};
}"""


@pytest.mark.parametrize("width", [1000, 1440, 1920])
def test_every_page_has_the_same_bar(chromium, served, width):  # noqa: F811
    context = chromium[0].new_context(viewport={"width": width, "height": 860}, service_workers="block", reduced_motion="reduce")
    try:
        context.add_init_script("window.EventSource = undefined")
        context.route(f"{BASE}/**", served)
        page, bars = context.new_page(), {}
        for path in PAGES:
            assert page.goto(BASE + path).ok, path
            page.locator("main .page-head, main .pl-top").first.wait_for()
            bars[path] = page.evaluate(BAR)
            if path in ("/tasks", "/settings"):              # it stays while the page moves under it
                page.evaluate("document.querySelector('main').style.minHeight = '3000px'; scrollTo(0, 600)")
                assert page.evaluate(BAR)["top"] == 0, path
        for path, bar in bars.items():
            assert (bar["top"], round(bar["high"]), round(bar["wide"]), bar["line"]) == (0, 52, 0, "1px"), (path, bar)
            assert bar["heads"] <= 1 and len(bar["filled"]) <= 1, (path, bar)
        assert len({bar["from"] for path, bar in bars.items() if path != "/notes"}) == 1, bars      # the notes fold the side list
    finally:
        context.close()


def test_on_a_phone_the_bar_at_the_top_says_it_once(chromium, served):  # noqa: F811
    context = chromium[0].new_context(viewport={"width": 390, "height": 860}, is_mobile=True, has_touch=True, service_workers="block")
    try:
        context.add_init_script("window.EventSource = undefined")
        context.route(f"{BASE}/**", served)
        page = context.new_page()
        for path in PAGES:
            assert page.goto(BASE + path).ok, path
            assert page.locator("main .back-link:visible, main .page-up-sep:visible").count() == 0, path
            assert page.evaluate("[...document.querySelectorAll('main .page-head h2')].every(h => h.getBoundingClientRect().width <= 1)"), path
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), path
        page.goto(BASE + "/tasks/new")
        assert page.locator(".mobile-loc-parent").is_visible()              # and from there he goes back
    finally:
        context.close()


def test_what_is_empty_has_no_box_and_a_row_has_no_filled_button(tmp_path, chromium, served):  # noqa: F811
    context = chromium[0].new_context(viewport={"width": 1440, "height": 860}, service_workers="block")
    try:
        context.route(f"{BASE}/**", served)
        page = context.new_page()
        page.goto(BASE + "/townhall")
        look = page.locator(".empty-state").first.evaluate("e => { const s = getComputedStyle(e); return [s.borderTopWidth, s.backgroundColor, s.boxShadow]; }")
        assert look == ["0px", "rgba(0, 0, 0, 0)", "none"]
        # The form of a review by the clock comes from the button of the empty state, and only from there.
        assert page.locator("#th-sched-new").is_hidden()
        page.locator('[data-open-details="th-sched-new"]').click()
        page.locator("#sc-name").wait_for()
    finally:
        context.close()
    data = tmp_path / "models"
    data.mkdir()
    write_config(data, [model_item(data), model_item(data, "other", vram=6.0)])
    html = TestClient(web.create_app(Settings(data_dir=data, self_update=False, lang="en"))).get("/models").text
    assert html.count('action="/models/') == 2 and '<button type="submit" class="btn"' not in html
