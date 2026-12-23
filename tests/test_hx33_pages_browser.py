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
                side = page.locator(".sidebar")
                assert side.bounding_box()["width"] == 272
                on = side.locator('a[aria-current="page"]')
                tint, accent = page.evaluate("""() => { const probe = document.createElement('i'); document.body.append(probe);
                  probe.style.background = 'var(--row-on)'; const a = getComputedStyle(probe).backgroundColor;
                  probe.style.background = 'var(--accent-tint)'; return [a, getComputedStyle(probe).backgroundColor]; }""")
                assert on.count() == 1 and on.evaluate("e => getComputedStyle(e).backgroundColor") == tint != accent, path
                # Its three controls stay, with a name each, in one line.
                foot = side.locator(".side-foot button:visible")
                tops = foot.evaluate_all(
                    "els => els.map(e => [Math.round((r => r.top + r.height / 2)(e.getBoundingClientRect())), e.getAttribute('aria-label') || e.title])")
                assert max(top for top, _ in tops) - min(top for top, _ in tops) <= 1 and all(name for _, name in tops), path
        # Folded, the list is the strip it was.
        if width > 1200:
            page.locator("[data-sidebar-toggle]").click()
            assert page.locator(".sidebar").bounding_box()["width"] == 56
            boxes = [page.locator(sel).bounding_box() for sel in (".sidebar .mark", ".side-toggle", ".sidebar .jump-trigger")]
            assert all(low["y"] + low["height"] <= high["y"] + 1 for low, high in zip(boxes, boxes[1:], strict=False)), boxes
        assert not faults
    finally:
        context.close()
