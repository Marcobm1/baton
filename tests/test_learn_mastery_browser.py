"""LE-13 in a real browser: the subject page and the rings with seen and demonstrated.

docs/learning-example with some progress stored (a part read, a check right, a miss
due today, the reading check waiting), at 380 and 1280 px in Paper and Night: nothing
scrolls sideways (also at 320 px), every text reaches 4.5:1 on its background, the
ring is 112 px with the seen arc under the accent arc and the legend beside it, every
link on the path is at least 44 px high, and the outline of a part shows both numbers.
Runs in CI's browser job; skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import time

import pytest

from baton.learn_correct import Submissions
from baton.learn_progress import ProgressStore
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import ES, PART1, SUBJECT
from test_learn_shell_browser import BASE, _context, _fits, _sweep, served  # noqa: F401

S, T = "01-python-basics", "01-lists"
DAY = 24 * 3600


def _seed(data_dir) -> None:
    """A part read, one check right, a miss two days ago (due today), the reading check sent."""
    progress = ProgressStore(data_dir)
    progress.set_mark(S, T, "part", "01-what-a-list-holds")
    progress.record_answer(S, T, "what-a-list-stores", [2], True)
    progress.record_answer(S, T, "which-are-copies", [1], False, at=time.time() - 2 * DAY)
    Submissions(data_dir).add(S, T, "reading-check", "reading-check", "my answer")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_subject_page_rings_and_outline(chromium, served, width, scheme):  # noqa: F811
    browser, expect = chromium
    handler, data_dir = served
    _seed(data_dir)
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        assert page.goto(BASE + SUBJECT).ok
        assert _fits(page), (width, scheme)
        assert _sweep(page, "subject") > 20

        ring = page.locator(".learn-mastery .learn-ring")
        expect(ring).to_have_attribute("aria-label", ES["learn_ring_label"] % (20, 50))
        box = ring.bounding_box()
        assert round(box["width"]) == 112 and round(box["height"]) == 112, box
        legend = page.locator(".learn-legend").bounding_box()
        assert legend["x"] >= box["x"] + box["width"], (box, legend)         # beside the ring
        # Seen is drawn first (under), demonstrated over it; seen is the longer arc here.
        arcs = page.evaluate("""() => [...document.querySelectorAll('.learn-mastery svg circle')].map((c) =>
            [c.getAttribute('class'), parseFloat(c.getAttribute('stroke-dasharray')), getComputedStyle(c).stroke])""")
        assert [a[0] for a in arcs] == ["learn-ring-track", "learn-ring-seen", "learn-ring-arc"], arcs
        assert arcs[1][1] > arcs[2][1] and len({a[2] for a in arcs}) == 3, arcs

        # The path: the current topic's card with its four phases and the review line, all links 44 px high.
        current = page.locator(".learn-path-item.is-current")
        expect(current.locator(".learn-path-phase")).to_have_count(4)
        expect(current.locator(".learn-path-due")).to_have_text(ES["learn_due_one"])
        heights = page.evaluate("""() => [...document.querySelectorAll('.learn-path a, .learn-back-square')]
            .map((a) => [a.textContent.trim().slice(0, 30), a.getBoundingClientRect().height])""")
        assert len(heights) >= 7 and min(h for _, h in heights) >= 44, heights
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"learn-subject-{width}-{scheme}.png", full_page=True)

        # The planned subject: dashed circles, no content yet.
        assert page.goto(BASE + "/learn/02-statistics").ok
        assert _fits(page)
        expect(page.locator(".learn-path-item.is-planned .learn-path-line")).to_have_text(ES["learn_no_content"])
        dashed = page.evaluate("getComputedStyle(document.querySelector('.is-planned .learn-path-n')).borderTopStyle")
        assert dashed == "dashed"

        # Home: the ring names both numbers; the outline of a part shows them too.
        assert page.goto(BASE + "/learn").ok
        expect(page.locator(".learn-subject .learn-ring").first).to_have_attribute(
            "aria-label", ES["learn_ring_label"] % (20, 50))
        _sweep(page, "home")
        assert page.goto(BASE + PART1).ok
        expect(page.locator(".learn-outline-line")).to_have_text(ES["learn_topic_line"] % (20, 50))
        assert _fits(page)
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_subject_page_fits_at_320_px(chromium, served, scheme):  # noqa: F811
    browser, _ = chromium
    handler, data_dir = served
    _seed(data_dir)
    context = _context(browser, 320, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        for path in (SUBJECT, "/learn/02-statistics", "/learn"):
            assert page.goto(BASE + path).ok, path
            assert _fits(page), (scheme, path)
    finally:
        context.close()
