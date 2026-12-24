"""HX-33 in a real browser: the other pages have the chat's frame, and nothing got too small or lost."""

from __future__ import annotations

import pytest

from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401

PAGES = ("/", "/tasks", "/tasks/new", "/townhall", "/quotas", "/machines", "/settings")
SMALL = """() => [...document.querySelectorAll('main :is(.btn, button), .tab-bar :is(a, summary)')]
  .filter(e => e.getClientRects().length && !e.closest('[hidden]') && getComputedStyle(e).visibility === 'visible')
  .map(e => [e.textContent.trim().slice(0, 30), Math.round(e.getBoundingClientRect().height)]).filter(([, h]) => h && h < 24)"""


@pytest.mark.parametrize("width", [1440, 390])
def test_every_page_has_the_frame(chromium, server, width):  # noqa: F811
    browser, _expect = chromium
    base, _history = server
    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        for path in PAGES:
            assert page.goto(base + path).ok, path
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), path
            assert page.evaluate(SMALL) == [], path
            if width > 1200:
                side = page.locator(".rail")
                assert side.bounding_box()["width"] == 52 and page.locator(".chat-sidebar").bounding_box()["width"] == 272
                on = side.locator(':is(a[aria-current="page"], [data-here]):visible')
                tint, accent = page.evaluate("""() => { const probe = document.createElement('i'); document.body.append(probe);
                  probe.style.background = 'var(--row-on)'; const a = getComputedStyle(probe).backgroundColor;
                  probe.style.background = 'var(--accent-tint)'; return [a, getComputedStyle(probe).backgroundColor]; }""")
                assert on.count() == 1 and on.evaluate("e => getComputedStyle(e).backgroundColor") == tint != accent, path
                # Every place has a name for who does not see its drawing, one under the other, on the same line down.
                cells = side.locator(":is(a, button):visible").evaluate_all(
                    "els => els.map(e => { const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top, r.bottom, e.getAttribute('aria-label')]; })")
                assert len({x for x, *_ in cells}) == 1 and all(name for *_, name in cells), path
                assert all(up[2] <= down[1] for up, down in zip(cells, cells[1:], strict=False)) and cells[-1][2] <= 860, path
        # Folded, the page has the room of the list, and so has the next one.
        if width > 1200:
            page.locator(".rail [data-sidebar-toggle]").click()
            for path in PAGES[:2]:
                assert page.locator(".chat-sidebar").is_hidden() and page.locator("main").bounding_box()["x"] == 52
                page.goto(base + path)
        assert not faults
    finally:
        context.close()
