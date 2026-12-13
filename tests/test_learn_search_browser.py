"""LE-15 in a real browser: the quick search and the short notices, at 380 and 1280 px, Paper and Night.

Ctrl+K on a PC and the header's button on a phone open the search; it finds topics,
parts, glossary terms by either name (without accents too) and papers, grouped by kind;
arrows and Enter open a result; Escape closes it and gives the focus back. With as many
terms and papers as Marco's course (242 and 133) each key press stays fast. Its last row
hands the words to Huo's own search. Notices for "Notes saved" and "added to review" are
read politely, never take the focus and go away alone. Nothing scrolls sideways at 320
px. Uses a copy of docs/learning-example. Runs in CI's browser job (GN-212); skipped where
Chromium is missing."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.learn_reading import ReadingStore
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import ES, EXAMPLE, PART1, SUBJECT, TOPIC
from test_learn_search import grow
from test_learn_shell_browser import GROUND, SWEEP

BASE = "http://testserver"


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    grow(root)
    settings = Settings(data_dir=tmp_path / "data", lang="es", self_update=False, learning_dir=str(root))
    return serve_from(TestClient(web.create_app(settings))), settings.data_dir


def _context(browser, width: int, scheme: str = "light"):
    phone = width < 900
    return browser.new_context(viewport={"width": width, "height": 860}, is_mobile=phone, has_touch=phone,
                               color_scheme=scheme, reduced_motion="reduce")


def _fits(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def _sweep(page, where: str) -> None:
    result = page.evaluate(SWEEP)
    assert not result["failing"], (where, result["failing"])


def _groups(page) -> list[str]:
    return page.locator("#learn-search .learn-search-label").all_inner_texts()


def _selected(page) -> str:
    return page.evaluate("""() => { const i = document.querySelector('#learn-search input');
        const o = document.getElementById(i.getAttribute('aria-activedescendant'));
        return o && o.getAttribute('aria-selected') === 'true' ? o.getAttribute('href') : ''; }""")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_quick_search(chromium, served, width, scheme):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    phone = width < 900
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        assert page.goto(BASE + "/learn").ok
        assert page.evaluate("getComputedStyle(document.body).backgroundColor") == GROUND[scheme]
        button = page.locator(".learn-top [data-learn-search-open]")
        dialog = page.locator("#learn-search")
        field = dialog.locator("input")
        # The way in: the header's button on a phone; Ctrl+K on a PC, where the header keeps its items.
        if phone:
            expect(button).to_be_visible()
            box = button.bounding_box()
            assert box["width"] >= 44 and box["height"] >= 44
            button.click()
            opener = "[data-learn-search-open]"
        else:
            expect(button).to_be_hidden()
            page.locator(".learn-aa-button").focus()
            page.keyboard.press("Control+k")
            opener = ".learn-aa-button"
        expect(dialog).to_be_visible()
        expect(field).to_be_focused()
        box = dialog.bounding_box()
        if phone:            # the whole screen, where the keyboard takes the lower half
            assert box["x"] == 0 and abs(box["width"] - width) <= 1 and box["y"] == 0
        else:
            assert box["width"] <= 640 and box["y"] < 200
        # Nothing typed: the topics.
        assert _groups(page) == [ES["learn_search_topics"]]

        # A term by its other name and without accents; groups in their order.
        field.fill("copia")
        expect(dialog.locator('[role=option][href="/learn/library/glossary/shallow-copy"]')).to_be_visible()
        assert dialog.locator('[role=option][href="/learn/library/glossary/shallow-copy"] .learn-search-other'
                              ).inner_text() == "copia superficial"
        field.fill("atencion 7")
        hrefs = dialog.locator("[role=option]").evaluate_all("els => els.map(e => e.getAttribute('href'))")
        assert hrefs[0] == "/learn/library/glossary/gen-term-7", hrefs      # the title that starts so comes first
        field.fill("attention")
        assert _groups(page) == [ES["learn_search_terms"], ES["learn_search_papers"]]
        # A long group shows its first rows and "See all", the library list with the same words.
        more = dialog.locator('[role=option][href="/learn/library/glossary?q=attention"]')
        expect(more).to_have_text(ES["learn_search_all"] % (239))
        expect(dialog.locator('[role=option][href="/learn/library/papers?q=attention"]')).to_have_count(1)
        assert _fits(page)
        _sweep(page, "search open")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"learn-search-{width}-{scheme}.png")

        # The count is said, not shown; nothing found is shown.
        status = dialog.locator(".learn-search-status")
        assert status.get_attribute("role") == "status"
        field.fill("zzzz nothing")
        expect(status).to_have_text(ES["learn_search_none"] % "zzzz nothing")
        expect(status).to_be_visible()

        # Each key press stays fast with 242 terms and 133 papers.
        took = page.evaluate("""() => { const i = document.querySelector('#learn-search input'); const t0 = performance.now();
            for (const q of ['a', 'at', 'att', 'atte', 'atten', 'attent', 'attenti', 'attentio', 'attention', 'e', 'li', 'co'])
              { i.value = q; i.dispatchEvent(new Event('input')); }
            return (performance.now() - t0) / 12; }""")
        assert took < 25, took

        # Arrows and Enter: a part, opened from the keyboard.
        # Every word is in the topic's summary too: the topic, the part, then Huo's row.
        field.fill("what a list holds")
        assert _groups(page) == [ES["learn_search_topics"], ES["learn_search_parts"]]
        assert _selected(page) == TOPIC
        page.keyboard.press("ArrowDown")
        assert _selected(page) == PART1
        page.keyboard.press("ArrowDown")
        assert _selected(page) == "#"                       # the row for Huo's search
        page.keyboard.press("ArrowDown")
        assert _selected(page) == TOPIC                     # round again
        page.keyboard.press("ArrowUp")
        page.keyboard.press("ArrowUp")
        assert _selected(page) == PART1
        page.keyboard.press("Enter")
        page.wait_for_url(BASE + PART1)
        expect(page.locator("h1")).to_have_text("What a list holds")

        # Escape closes it and gives the focus back where it was.
        if phone:
            page.locator(".learn-top [data-learn-search-open]").click()
        else:
            page.locator(".learn-aa-button").focus()
            page.keyboard.press("Meta+k")                   # Cmd+K on a Mac
        expect(dialog).to_be_visible()
        field.fill("mutable")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        assert page.evaluate("(s) => document.activeElement.matches(s)", opener)

        # Huo's search: the last row takes the same words there.
        page.keyboard.press("Control+k")
        field.fill("lists")
        dialog.locator(".learn-search-group.is-huo [role=option]").click()
        expect(dialog).to_be_hidden()
        jump = page.locator("#workspace-jump")
        expect(jump).to_be_visible()
        expect(jump.locator("input")).to_have_value("lists")
        expect(jump.locator("input")).to_be_focused()
        assert not errors, errors
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [380, 1280])
def test_short_notices(chromium, served, width, scheme):  # noqa: F811
    browser, expect = chromium
    handler, data_dir = served
    context = _context(browser, width, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        assert page.goto(BASE + PART1).ok
        notice = page.locator("[data-learn-notice]")
        assert notice.get_attribute("role") == "status" and notice.get_attribute("aria-live") == "polite"
        assert notice.inner_text() == ""
        # "Add to review": the card keeps a quiet state, the notice says it, the focus stays.
        page.locator(".learn-part a.learn-ref-term").first.click()
        page.locator(".learn-pop-add").click()
        expect(notice).to_have_text(ES["learn_notice_added"] % "reference")
        expect(notice).to_be_visible()
        expect(page.locator(".learn-pop-added")).to_have_text(ES["learn_in_review"])
        assert page.evaluate("!!document.activeElement.closest('#learn-pop')")
        assert page.evaluate("getComputedStyle(document.querySelector('[data-learn-notice]')).pointerEvents") == "none"
        # Nothing covers it: not the term's sheet or card, not the header.
        shown, pop, top = notice.bounding_box(), page.locator("#learn-pop").bounding_box(),             page.locator(".learn-top").bounding_box()
        assert shown["y"] >= top["y"] + top["height"] - 1, (shown, top)
        assert (shown["y"] + shown["height"] <= pop["y"] or pop["y"] + pop["height"] <= shown["y"] or
                shown["x"] + shown["width"] <= pop["x"] or pop["x"] + pop["width"] <= shown["x"]), (shown, pop)
        _sweep(page, "notice")
        assert _fits(page)
        page.screenshot(path=ARTIFACTS / f"learn-notice-{width}-{scheme}.png")
        expect(notice).to_have_text("", timeout=6000)                # gone by itself
        page.keyboard.press("Escape")

        # Notes: saved quietly while he pauses; the notice comes when he leaves the field.
        notes = page.locator("#learn-notes-text")
        notes.fill("Una lista guarda referencias.")
        page.wait_for_timeout(2200)
        assert ReadingStore(data_dir).note("01-python-basics", "01-lists", "01-what-a-list-holds").text == \
            "Una lista guarda referencias."
        assert notice.inner_text() == ""
        notes.evaluate("e => e.blur()")
        expect(notice).to_have_text(ES["learn_notice_saved"])
        assert page.locator(".learn-notes-status").inner_text() == ""
        # The button says it again, also with nothing new to send.
        page.locator(".learn-notes button[type=submit]").click()
        expect(notice).to_have_text(ES["learn_notice_saved"])
        expect(page.locator(".learn-notes button[type=submit]")).to_be_focused()
        # A failure is not a notice: it stays next to the notes.
        page.route(f"{BASE}/**/note/**", lambda route: route.fulfill(status=500, body="no"))
        notes.fill("Otra nota.")
        page.locator(".learn-notes button[type=submit]").click()
        expect(page.locator(".learn-notes-status")).to_have_text(ES["learn_notes_failed"])
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_nothing_scrolls_sideways_at_320_px(chromium, served, scheme):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    context = _context(browser, 320, scheme)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        for path in ("/learn", SUBJECT, TOPIC, PART1, "/learn/library/glossary"):
            assert page.goto(BASE + path).ok
            expect(page.locator(".learn-top [data-learn-search-open]")).to_be_visible()
            assert _fits(page), path
        page.locator(".learn-top [data-learn-search-open]").click()
        page.locator("#learn-search input").fill("generated reading on attention with a long title")
        page.locator("#learn-search input").fill("attention")
        assert _fits(page)
        _sweep(page, "search at 320")
    finally:
        context.close()


def test_huo_pages_keep_ctrl_k_for_huo_search(chromium, served):  # noqa: F811
    browser, expect = chromium
    handler, _ = served
    context = _context(browser, 1280)
    try:
        context.route(f"{BASE}/**", handler)
        page = context.new_page()
        assert page.goto(BASE + "/tasks").ok
        page.keyboard.press("Control+k")
        expect(page.locator("#workspace-jump")).to_be_visible()
        assert page.locator("#learn-search").count() == 0
        # Inside Learn, Huo's dialog does not open on top of Learn's.
        page.goto(BASE + "/learn")
        page.keyboard.press("Control+k")
        expect(page.locator("#learn-search")).to_be_visible()
        expect(page.locator("#workspace-jump")).to_be_hidden()
    finally:
        context.close()
