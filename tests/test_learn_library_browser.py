"""LE-03 in a real browser at 380 px and 1280 px: glossary popovers and the library filter.

Uses a copy of docs/learning-example with three more papers, so the paper filters have
something to choose. Runs in CI's browser job (GN-212); skipped where Playwright's
Chromium is missing."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_library import PAPERS
from test_learn_pages import EXAMPLE, PART1

BASE = "http://testserver"


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    papers = root / "library" / "papers.yml"
    papers.write_text(papers.read_text(encoding="utf-8") + PAPERS, encoding="utf-8")
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(root)))
    return serve_from(TestClient(app))


def _page(chromium, served, width):  # noqa: F811
    browser, expect = chromium
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 820}, is_mobile=phone, has_touch=phone,
                                  color_scheme="dark", reduced_motion="reduce")
    context.route("http://testserver/**", served)
    return context, context.new_page(), expect, phone


def _no_sideways_scroll(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def _focus_is(page, selector: str) -> bool:
    return page.evaluate("(s) => !!document.activeElement && document.activeElement.matches(s)", selector)


def _tab_to(page, selector: str, limit: int = 150) -> None:
    for _ in range(limit):
        page.keyboard.press("Tab")
        if _focus_is(page, selector):
            return
    raise AssertionError(f"{selector} is not reachable with Tab")


@pytest.mark.parametrize("width", [380, 1280])
def test_glossary_popover_by_keyboard_and_pointer(chromium, served, width):  # noqa: F811
    context, page, expect, phone = _page(chromium, served, width)
    try:
        assert page.goto(BASE + PART1).ok
        term = '.learn-part a.learn-ref-term[data-term="reference"]'
        first = page.locator(term).first
        expect(first).to_have_attribute("role", "button")
        expect(first).to_have_attribute("aria-expanded", "false")
        pop = page.locator(".learn-pop")
        expect(pop).to_be_hidden()

        # Keyboard: Enter opens, the focus goes into the popover, Escape closes and gives it back.
        _tab_to(page, term)
        page.keyboard.press("Enter")
        expect(pop).to_be_visible()
        assert page.url == BASE + PART1                      # the link did not navigate
        expect(page.locator(".learn-pop-title")).to_have_text("reference")
        expect(page.locator(".learn-pop-other")).to_have_text("referencia")
        expect(page.locator(".learn-pop-other")).to_have_attribute("lang", "es")
        expect(page.locator(".learn-pop-def")).to_contain_text("the address of an object")
        expect(page.locator(".learn-pop-see a")).to_have_text(["mutable"])
        expect(page.locator(".learn-pop-more")).to_have_attribute("href", "/learn/library/glossary/reference")
        expect(first).to_have_attribute("aria-expanded", "true")
        assert _focus_is(page, ".learn-pop")
        assert _no_sideways_scroll(page)

        box = page.evaluate("""() => {
            const p = document.querySelector('.learn-pop').getBoundingClientRect();
            const t = document.activeElement && document.querySelector('[aria-expanded="true"]').getBoundingClientRect();
            const close = document.querySelector('.learn-pop-close').getBoundingClientRect();
            return {left: p.left, right: p.right, top: p.top, bottom: p.bottom, width: p.width,
                    termTop: t.top, termBottom: t.bottom, vw: document.documentElement.clientWidth, vh: innerHeight, close: close.height};
        }""")
        if phone:
            # A bottom sheet: the whole width, on the bottom edge, a 44 px close button.
            assert box["left"] == 0 and abs(box["right"] - box["vw"]) <= 1, box
            assert abs(box["bottom"] - box["vh"]) <= 1, box
            assert box["close"] >= 44, box
            assert box["termBottom"] <= box["top"], box          # the sheet never hides the term it explains
        else:
            # LE-14: on a wide reading screen the card opens in the side rail, beside the text.
            assert box["width"] <= 24 * 16 + 1 and box["left"] >= 0 and box["right"] <= box["vw"], box
            assert page.evaluate("document.getElementById('learn-pop').parentElement.matches('[data-learn-term-slot]')")
            assert box["left"] >= page.locator(".learn-part").bounding_box()["x"] + 600, box
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"learn-popover-{width}.png")

        page.keyboard.press("Escape")
        expect(pop).to_be_hidden()
        assert _focus_is(page, term)
        expect(first).to_have_attribute("aria-expanded", "false")

        # Space opens it too, and closes it again.
        page.keyboard.press(" ")
        expect(pop).to_be_visible()
        page.keyboard.press("Escape")
        expect(pop).to_be_hidden()

        # Pointer: one popover at a time; another term replaces it; a tap elsewhere closes it.
        first.click()
        expect(page.locator(".learn-pop-title")).to_have_text("reference")
        page.locator('.learn-part a.learn-ref-term[data-term="mutable"]').first.click()
        expect(page.locator(".learn-pop-title")).to_have_text("mutable")
        assert page.locator(".learn-pop").count() == 1
        expect(page.locator('a.learn-ref-term[aria-expanded="true"]')).to_have_count(1)
        expect(page.locator(".learn-pop-other")).to_have_count(0)        # same name in both languages
        page.locator("h1").click()
        expect(pop).to_be_hidden()

        # The close button.
        first.click()
        page.locator(".learn-pop-close").click()
        expect(pop).to_be_hidden()

        # "Open in the library" goes to the entry.
        first.click()
        page.locator(".learn-pop-more").click()
        page.wait_for_url(BASE + "/learn/library/glossary/reference")
        expect(page.locator("h1")).to_have_text("reference")
        assert _no_sideways_scroll(page)
    finally:
        context.close()


@pytest.mark.parametrize("width", [380, 1280])
def test_library_filters_as_you_type(chromium, served, width):  # noqa: F811
    context, page, expect, phone = _page(chromium, served, width)
    try:
        for path in ("/learn", "/learn/library/glossary", "/learn/library/papers", "/learn/library/videos",
                     "/learn/library/tools", "/learn/library/resources", "/learn/library/glossary/shallow-copy",
                     "/learn/library/papers/numpy-array-programming", "/learn/library/tools/python-docs",
                     "/learn/library/resources/fluent-python"):
            assert page.goto(BASE + path).ok, path
            assert _no_sideways_scroll(page), (width, path)

        page.goto(BASE + "/learn/library/glossary")
        rows = page.locator(".learn-lib-row:visible")
        expect(rows).to_have_count(3)
        expect(page.locator("[data-learn-filter-submit]")).to_be_hidden()     # filtering is live
        page.locator('input[name="q"]').fill("copia")
        expect(rows).to_have_count(1)
        expect(rows.locator(".learn-lib-title")).to_have_text("shallow copy")
        expect(page.locator("[data-learn-count]")).to_have_text("1 de 3")
        assert page.url == BASE + "/learn/library/glossary?q=copia"
        page.locator('input[name="q"]').fill("zzz")
        expect(rows).to_have_count(0)
        expect(page.locator("[data-learn-none]")).to_be_visible()
        page.locator('input[name="q"]').fill("")
        expect(rows).to_have_count(3)
        page.screenshot(path=ARTIFACTS / f"learn-glossary-{width}.png", full_page=True)

        page.goto(BASE + "/learn/library/papers")
        expect(rows).to_have_count(4)
        page.locator('select[name="challenge_day"]').select_option("yes")
        expect(rows).to_have_count(2)
        page.locator('select[name="status"]').select_option("reading")
        expect(rows).to_have_count(1)
        expect(rows.locator(".learn-lib-title")).to_have_text("A technical paper")
        assert page.url == BASE + "/learn/library/papers?status=reading&challenge_day=yes"
        # The same address without scripts' help gives the same list (the server filters too).
        page.reload()
        expect(rows).to_have_count(1)
        page.screenshot(path=ARTIFACTS / f"learn-papers-{width}.png", full_page=True)

        page.goto(BASE + "/learn/library/papers/numpy-array-programming")
        page.screenshot(path=ARTIFACTS / f"learn-entry-{width}.png", full_page=True)
    finally:
        context.close()


@pytest.mark.parametrize("width", [380, 1280])
def test_library_priority_groups_and_archive_filter(chromium, tmp_path, monkeypatch, width):  # noqa: F811
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    resources = root / "library" / "resources.yml"
    resources.write_text(
        resources.read_text(encoding="utf-8")
        + "- id: cs221m\n  kind: course\n  title: CS 221M\n  url: https://cs221m.github.io\n  what: Causal interp.\n"
          "  priority: high\n"
        + "- id: incident-old\n  kind: incident\n  title: Old Incident\n  priority: low\n",
        encoding="utf-8",
    )
    app = web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(root)))
    context, page, expect, _ = _page(chromium, serve_from(TestClient(app)), width)
    try:
        assert page.goto(BASE + "/learn/library").ok
        assert _no_sideways_scroll(page)
        expect(page.locator('[data-learn-group="high"] .learn-lib-row:visible')).to_have_count(1)

        assert page.goto(BASE + "/learn/library/resources").ok
        assert _no_sideways_scroll(page)
        archive = page.locator('details[data-learn-group="low"]')
        expect(archive).to_be_visible()
        assert not archive.evaluate("el => el.open")
        page.locator('input[name="q"]').fill("incident")
        assert archive.evaluate("el => el.open")
        expect(archive.locator(".learn-lib-row:visible")).to_have_count(1)
        page.locator('input[name="q"]').fill("")
        assert not archive.evaluate("el => el.open")
    finally:
        context.close()

