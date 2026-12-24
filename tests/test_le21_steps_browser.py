"""LE-21 in a real browser: a section is read when its end was on the screen and he spent some time in it, "Leave it here" keeps
the place, and "Continue" opens the section it names. The page's clock is a fake one: no test waits for real seconds."""

from __future__ import annotations

import pytest

from baton.learn_reading import ReadingStore
from test_learn_pages import ES, PART1
from test_learn_reading_browser import (  # noqa: F401
    BASE, PART1_ID, SUBJECT_ID, TOPIC_ID, _context, _fits, _sweep, chromium, served,
)

KEY = (SUBJECT_ID, TOPIC_ID, PART1_ID)
ROWS = """() => [...document.querySelectorAll("[data-learn-sections] > li")].map(li => [li.querySelector("a").getAttribute("href").slice(1),
    li.classList.contains("is-read"), li.querySelector("a").getAttribute("aria-current")])"""


def _to(page, section: str, end: bool = False) -> None:
    """His own scroll: a key, then the screen at the start of a section, or where its end shows."""
    page.keyboard.press("Shift")
    page.evaluate("""([id, end]) => {
        const heads = [...document.querySelectorAll(".learn-part h2[id]")], at = heads.findIndex(h => h.id === id);
        const top = node => node.getBoundingClientRect().top + scrollY;
        scrollTo(0, end ? top(heads[at + 1]) - innerHeight + 4 : top(heads[at]) - 70);
    }""", [section, end])


@pytest.mark.parametrize("width,scheme", [(1280, "light"), (380, "dark"), (320, "light")])
def test_reading_by_sections(chromium, served, width, scheme):  # noqa: F811
    browser, expect = chromium
    handler, data_dir = served
    store, context = ReadingStore(data_dir), _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        page.clock.install()
        page.goto(BASE + PART1)
        ids = [row[0] for row in page.evaluate(ROWS)]
        assert len(ids) == 8 and not any(row[1] for row in page.evaluate(ROWS)) and _fits(page)
        # Running through the page marks nothing; staying where a section's end has not come, neither.
        for one in ids[2:7]:
            _to(page, one, end=True)
            page.clock.run_for(1100)
        assert not any(row[1] for row in page.evaluate(ROWS))
        # In it, and its end on the screen: read. The row he is in says so.
        _to(page, ids[2], end=True)
        with page.expect_response(lambda r: "/position/" in r.url and ids[2] in (r.request.post_data or "")):
            page.clock.run_for(25_000)
        rows = {row[0]: row[1:] for row in page.evaluate(ROWS)}
        assert rows[ids[2]][0] is True and sum(read for read, _ in rows.values()) == 1
        assert [i for i, (_, now) in rows.items() if now == "location"] == [ids[2]]
        assert store.sections(*KEY) == {ids[2]}
        # Away from the screen for long: the time that passes is not his.
        _to(page, ids[4], end=True)
        page.evaluate("scrollBy(0, -40)")
        page.clock.run_for(1100)
        _sweep(page, "sections")
        page.locator("[data-learn-sections]").scroll_into_view_if_needed()
        _sweep(page, "outline")
        assert page.evaluate("[...document.querySelectorAll('.learn-step-end a, [data-learn-sections] a')].every(a => a.getBoundingClientRect().height >= 43.5)")
        # "Leave it here": home, the section above is read and the one below is where he goes on.
        leave = page.locator(f'[data-learn-leave="{ids[4]}"]')
        order = []
        page.on("request", lambda r: order.append("home") if r.url == BASE + "/learn" else None)
        page.on("response", lambda r: order.append("saved") if "/position/" in r.url else None)
        leave.click()
        page.wait_for_url(BASE + "/learn")
        assert order == ["saved", "home"]                       # at the same time, home came at times with the place of before
        assert store.sections(*KEY) == {ids[2], ids[3]} and store.position(*KEY).section == ids[4]
        go = page.locator("a.learn-continue")
        expect(page.locator(".learn-continue-phase")).to_contain_text(ES["learn_step_at"] % "Section 3")
        go.click()
        page.wait_for_url(f"{BASE}{PART1}#{ids[4]}")
        head = page.evaluate(f"document.getElementById('{ids[4]}').getBoundingClientRect().top")
        assert 0 <= head <= 140, head
        assert _fits(page)
    finally:
        context.close()
