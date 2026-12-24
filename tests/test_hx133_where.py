"""HX-133: where he is, on every page: the name of a long page goes up to the bar with his scroll, and on a phone no page is without one."""

import pytest
from test_chat_browser import chromium  # noqa: F401
from test_chat_layout_browser import pytestmark  # noqa: F401
from test_paper_night_browser import BASE, served  # noqa: F401

SEEN = """() => { const now = document.querySelector('main .page-now'), s = getComputedStyle(now);
  return s.display !== 'none' && s.visibility === 'visible' ? Math.round(parseFloat(s.opacity) * 10) / 10 : 0; }"""


@pytest.fixture
def opened(chromium, served):  # noqa: F811
    made = []

    def _open(**kind):
        context = chromium[0].new_context(service_workers="block", **kind)
        context.add_init_script("window.EventSource = undefined")
        context.route(f"{BASE}/**", served)
        made.append(context)
        return context.new_page()
    yield _open
    for context in made:
        context.close()


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
@pytest.mark.parametrize("path", ["/tasks/failed", "/p/me/demo"])
def test_the_name_goes_up_to_the_bar_when_it_leaves_the_page(opened, path, motion):
    page = opened(viewport={"width": 1440, "height": 700}, reduced_motion=motion)
    assert page.goto(BASE + path).ok
    page.evaluate("document.querySelector('main').style.minHeight = '3000px'")
    name = page.locator("main .page-name")
    assert name.count() == 1 and page.locator("main .page-now").inner_text().strip() in name.inner_text()
    page.wait_for_function(f"({SEEN})() === 0")                    # it is big under the bar: said once
    page.evaluate("scrollTo(0, 500)")
    page.wait_for_function(f"({SEEN})() === 1")
    bar = page.locator("main .page-head").bounding_box()
    now = page.locator("main .page-now").bounding_box()
    assert bar["y"] >= 0 and bar["y"] <= now["y"] and now["y"] + now["height"] <= 52, (bar, now)
    page.evaluate("scrollTo(0, 0)")
    page.wait_for_function(f"({SEEN})() === 0")
    assert page.locator("main .page-now").get_attribute("aria-hidden") == "true"           # a screen reader has the heading


def test_on_a_phone_every_page_under_another_says_both(opened):
    page = opened(viewport={"width": 390, "height": 780}, is_mobile=True, has_touch=True)
    for path, up in (("/machines/inspection", "/machines"), ("/ranking/evidence", "/ranking"), ("/ranking/delivery", "/ranking"), ("/townhall/history", "/townhall")):
        assert page.goto(BASE + path).ok, path
        assert page.locator(".mobile-loc-parent").get_attribute("href") == up, path
        assert page.locator(".mobile-loc-cur").inner_text().strip(), path
        first = page.evaluate("Math.min(...[...document.querySelectorAll('main > *')].filter(e => e.checkVisibility() && e.getBoundingClientRect().height > 4).map(e => e.getBoundingClientRect().top)) - document.querySelector('.mobile-top').getBoundingClientRect().bottom")
        assert 0 <= first <= 24, (path, first)                                             # no hole where the bar of a wide screen was
    page.goto(BASE + "/p/me/demo")
    name, button = page.locator("main .page-name").bounding_box(), page.locator("main .page-head .btn").bounding_box()
    assert button["y"] < name["y"] + name["height"] and name["y"] < button["y"] + button["height"], (name, button)       # one row


def test_on_a_phone_a_tab_of_the_town_hall_opens_with_the_tabs_in_sight(opened):
    page = opened(viewport={"width": 390, "height": 600}, is_mobile=True, has_touch=True)
    for tab in ("team", "council", "orchestrator"):
        page.goto("about:blank")
        page.goto(f"{BASE}/townhall#{tab}")
        page.locator(f"#{'orchestrations' if tab == 'orchestrator' else tab}").wait_for()
        page.wait_for_timeout(200)
        under = page.evaluate("document.querySelector('.team-nav').getBoundingClientRect().top - document.querySelector('.mobile-top').getBoundingClientRect().bottom")
        assert under >= 0, (tab, under)


def test_the_history_of_the_team_folds_its_filters_on_a_phone(opened):
    page = opened(viewport={"width": 390, "height": 780}, is_mobile=True, has_touch=True)
    page.goto(BASE + "/townhall/history?agent=codex&kind=debate")
    more, box = page.locator("[data-filters-toggle]"), page.locator("#thh-by")
    assert more.inner_text().endswith("2") and more.get_attribute("aria-expanded") == "false" and box.is_hidden()
    more.click()
    assert box.is_visible() and more.get_attribute("aria-expanded") == "true"
    box.locator("select").first.focus()                      # a touch inside does not close it
    box.locator("select").first.click()
    page.keyboard.press("Escape")
    page.goto(BASE + "/townhall/history")
    assert box.is_hidden()
    wide = opened(viewport={"width": 1280, "height": 780})
    wide.goto(BASE + "/townhall/history")
    assert wide.locator("#thh-by").is_visible() and wide.locator("[data-filters-toggle]").is_hidden()
