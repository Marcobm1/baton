"""LE-12 in a real browser: Learn's own shell, Paper and Night, at 380 and 1280 px.

Every Learn page in both modes: no sideways scroll (also at 320 px), the four sections
at the bottom on a phone and in the header on a wide screen, and every piece of text
measured against the background it is drawn on (4.5:1 or more). Then the mode chosen
with "Aa" is kept and set before the first paint, and a study page reports its active
time. Uses docs/learning-example only. Runs in CI's browser job (GN-212); skipped
where Playwright's Chromium is missing."""

from __future__ import annotations

import shutil
import time

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.learn_time import StudyTime
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import EXAMPLE, PART1, SUBJECT, TOPIC

BASE = "http://testserver"
PAGES = ["/learn", SUBJECT, "/learn/02-statistics", TOPIC, PART1, f"{TOPIC}/02-copies",
         f"{TOPIC}/phase/reading-check", f"{TOPIC}/phase/exercises", f"{TOPIC}/phase/quiz", "/learn/review",
         "/learn/library/glossary", "/learn/library/resources", "/learn/library/glossary/mutable"]
GROUND = {"light": "rgb(251, 248, 241)", "dark": "rgb(23, 22, 20)"}

# Every text node's colour against the background it sits on (parents' backgrounds
# blended in order), as WCAG 2 contrast. Clipped screen-reader text is left out.
SWEEP = """() => {
  const parse = (c) => {
    const m = /rgba?\\(([^)]+)\\)/.exec(c || "");
    if (!m) return null;
    const p = m[1].split(/[\\s,\\/]+/).filter(Boolean).map(Number);
    return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
  };
  const blend = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat([1]);
  const background = (el) => {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const c = parse(getComputedStyle(e).backgroundColor);
      if (c && c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    let base = [255, 255, 255, 1];
    for (let i = layers.length - 1; i >= 0; i--) base = blend(layers[i], base);
    return base;
  };
  const lum = (c) => {
    const l = c.slice(0, 3).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * l[0] + 0.7152 * l[1] + 0.0722 * l[2];
  };
  const out = [], seen = new Set();
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let checked = 0;
  while (walk.nextNode()) {
    const node = walk.currentNode, el = node.parentElement;
    if (!node.textContent.trim() || !el || seen.has(el)) continue;
    seen.add(el);
    if (el.closest("script, style, noscript, .learn-sr, .conn-open-label, iframe")) continue;
    const box = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (!box.width || !box.height || cs.visibility === "hidden" || Number(cs.opacity) === 0) continue;
    const bg = background(el), fg = blend(parse(cs.color), bg);
    const a = lum(fg), b = lum(bg), ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    checked++;
    if (ratio < 4.5) out.push({text: node.textContent.trim().slice(0, 40), cls: String(el.className), ratio: ratio.toFixed(2),
                               color: cs.color, bg: "rgb(" + bg.slice(0, 3).map(Math.round).join(", ") + ")"});
  }
  return {checked, failing: out};
}"""


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    settings = Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(root))
    app = web.create_app(settings)
    return serve_from(TestClient(app)), settings.data_dir


def _context(browser, width: int, scheme: str):
    phone = width < 900
    return browser.new_context(viewport={"width": width, "height": 860}, is_mobile=phone, has_touch=phone,
                               color_scheme=scheme, reduced_motion="reduce")


def _fits(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def _sweep(page, where: str) -> int:
    result = page.evaluate(SWEEP)
    assert not result["failing"], (where, result["failing"])
    return result["checked"]


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_every_page_fits_and_every_text_reaches_4_5_to_1(chromium, served, width, scheme):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        checked = 0
        for path in PAGES:
            assert page.goto(BASE + path).ok, path
            assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND[scheme], path
            assert _fits(page), (width, scheme, path)
            checked += _sweep(page, path)
        assert checked > 300

        # A check answered wrong: the right option on the accent tint, his pick on the review tint.
        page.goto(BASE + PART1)
        check = page.locator(".learn-check").first
        check.locator("input[type=radio], input[type=checkbox]").first.check()
        check.locator("button[type=submit]").click()
        expect(page.locator(".learn-check.is-graded").first).to_be_visible()
        _sweep(page, "graded check")
        # A glossary term open, and the "Aa" panel open.
        page.locator("a.learn-ref-term").first.click()
        expect(page.locator(".learn-pop")).to_be_visible()
        _sweep(page, "term popover")
        page.keyboard.press("Escape")
        page.locator(".learn-aa-button").click()
        expect(page.locator(".learn-aa-panel")).to_be_visible()
        _sweep(page, "Aa panel")
        page.keyboard.press("Escape")
        expect(page.locator(".learn-aa-panel")).to_be_hidden()
        expect(page.locator(".learn-aa-button")).to_be_focused()

        # The sections: a bottom bar of four equal items on a phone, a row in the header on a PC.
        page.goto(BASE + "/learn")
        nav = page.evaluate("""() => {
            const n = document.querySelector('.learn-nav').getBoundingClientRect();
            const items = [...document.querySelectorAll('.learn-nav a')].map((a) => a.getBoundingClientRect());
            const top = document.querySelector('.learn-top').getBoundingClientRect();
            return {bottom: n.bottom, top: n.top, header: top.bottom, h: innerHeight,
                    widths: items.map((r) => Math.round(r.width)), heights: items.map((r) => r.height),
                    current: getComputedStyle(document.querySelector('.learn-nav a[aria-current]')).fontWeight};
        }""")
        assert nav["current"] == "600" and min(nav["heights"]) >= 44, nav
        if width < 900:
            assert abs(nav["bottom"] - nav["h"]) <= 1 and len(set(nav["widths"])) == 1, nav
            button = page.locator("a.learn-continue").bounding_box()
            card = page.locator(".learn-continue-card").bounding_box()
            assert button["width"] > card["width"] - 50          # full width on a phone
        else:
            assert nav["top"] < nav["header"], nav
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"learn-home-{width}-{scheme}.png", full_page=True)
        page.goto(BASE + PART1)
        page.screenshot(path=ARTIFACTS / f"learn-part-{width}-{scheme}.png", full_page=True)
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_nothing_scrolls_sideways_at_320_px(chromium, served, scheme):  # noqa: F811
    browser, _ = chromium
    handler, _ = served
    context = _context(browser, 320, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        for path in PAGES:
            assert page.goto(BASE + path).ok, path
            assert _fits(page), (scheme, path)
    finally:
        context.close()


def test_the_mode_is_kept_and_set_before_the_first_paint(chromium, served):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    context = _context(browser, 380, "light")
    # Record the mode at the moment <body> starts: if it is already right, nothing flashes.
    context.add_init_script("""
        new MutationObserver((list, observer) => {
            if (document.body) { window.__modeAtBody = document.documentElement.dataset.theme || "auto"; observer.disconnect(); }
        }).observe(document, {childList: true, subtree: true});
    """)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        page.goto(BASE + "/learn")
        assert page.evaluate("window.__modeAtBody") == "auto"
        page.locator(".learn-aa-button").click()
        page.get_by_role("button", name="Noche").click()
        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND["dark"]
        page.goto(BASE + PART1)
        assert page.evaluate("window.__modeAtBody") == "dark"
        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND["dark"]
        page.locator(".learn-aa-button").click()
        expect(page.get_by_role("button", name="Noche")).to_have_attribute("aria-pressed", "true")
        page.get_by_role("button", name="Auto").click()
        page.goto(BASE + "/learn")
        assert page.evaluate("window.__modeAtBody") == "auto"
        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND["light"]
        assert page.evaluate("document.querySelector('meta[name=theme-color]').content") == "#F3EEE3"
    finally:
        context.close()


def test_a_study_page_reports_its_active_time(chromium, served):  # noqa: F811
    browser, _ = chromium
    handler, data_dir = served
    context = _context(browser, 1280, "light")
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        page.clock.install()
        page.goto(BASE + PART1)
        page.mouse.move(200, 300)
        page.mouse.move(220, 320)
        page.clock.run_for(61_000)          # one report after 60 active seconds
        week = StudyTime(data_dir, zone="Europe/Madrid")
        deadline = time.monotonic() + 10
        while week.week().total < 60 and time.monotonic() < deadline:
            page.wait_for_timeout(100)
        assert week.week().total == 60
        # Away for longer than the idle limit: no more seconds count.
        page.clock.run_for(240_000)
        page.goto(BASE + "/learn")          # leaving sends the total again: still at most 60 + 120
        page.wait_for_timeout(500)
        assert 60 <= week.week().total <= 180
        # The overview does not count.
        assert page.locator("[data-learn-study]").count() == 0
    finally:
        context.close()
