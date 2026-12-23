"""LE-20 in a real browser: today's session from /learn to its end, with the keyboard on
a PC and by touch on a phone, in both modes, and without scripts.

Uses docs/learning-example (a copy, with more checks) and a data folder of its own.
Runs in CI's browser job (GN-212); skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from learn_places import places
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import ES, EXAMPLE
from test_learn_progress import CHECK1, send_check
from test_learn_review import Clock, at
from test_learn_session import more_checks

BASE = "http://testserver"


@pytest.fixture
def app(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    more_checks(root, "02-copies", "extra", 6)
    client = TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False,
                                                learning_dir=str(root))))
    client.app.state.ctx.learn_clock = Clock(at(1))
    send_check(client, CHECK1, [1])                      # due tomorrow, with the term it names
    client.app.state.ctx.learn_clock.set(2)
    return client


def _context(browser, width: int, scheme: str, **more):
    phone = width < 900
    return browser.new_context(viewport={"width": width, "height": 820}, is_mobile=phone, has_touch=phone,
                               color_scheme=scheme, reduced_motion="reduce", **more)


def _fits(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def _small_targets(page) -> list:
    return page.locator(".learn-session button:visible, .learn-session a.btn:visible, .learn-session summary:visible, "
                        ".learn-session label.learn-option, .learn-session-read a").evaluate_all(
        "els => els.map(e => [e.textContent.trim().slice(0, 30), e.getBoundingClientRect().height]).filter(x => x[1] < 44)")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width", [320, 380])
def test_by_touch_on_a_phone(chromium, app, width, scheme):  # noqa: F811
    browser, expect = chromium
    context = _context(browser, width, scheme)
    errors: list[str] = []
    ARTIFACTS.mkdir(exist_ok=True)

    def shot(name: str) -> None:
        assert _fits(page), (name, width)
        page.screenshot(path=ARTIFACTS / f"learn-session-{name}-{width}-{scheme}.png")

    try:
        context.route(f"{BASE}/**", serve_from(app))
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        assert page.goto(BASE + "/learn").ok
        card = page.locator(".learn-session-card")
        expect(card).to_contain_text(ES["learn_session_size"] % (5, 5))
        # One filled button on the page: "Continue" keeps its place with an outline.
        fills = page.evaluate("""() => ['.learn-session-go', 'a.learn-continue'].map(
            (s) => getComputedStyle(document.querySelector(s)).backgroundColor)""")
        assert fills[0] != "rgba(0, 0, 0, 0)" and fills[1] == "rgba(0, 0, 0, 0)", fills
        shot("home")
        card.get_by_role("button", name=ES["learn_start"]).tap()

        expect(page.locator("h1")).to_have_text(ES["learn_quiz_question"] % (1, 5))
        assert _small_targets(page) == []
        shot("question")
        page.get_by_role("button", name=ES["learn_session_unknown"]).tap()
        expect(page.locator(".learn-verdict")).to_have_text(ES["learn_session_answer"])
        expect(page.locator(".learn-verdict")).to_be_in_viewport()
        shot("graded")
        page.get_by_role("link", name=ES["learn_next"]).tap()

        page.get_by_text(ES["learn_review_show"]).tap()          # the term
        known = page.get_by_role("button", name=ES["learn_review_knew"], exact=True)
        page.wait_for_function("""() => { const b = document.querySelector('.learn-card-marks').getBoundingClientRect(),
            d = document.querySelector('.learn-card-back').getBoundingClientRect(); return d.bottom >= b.bottom - 1; }""")
        shot("term")
        assert _small_targets(page) == []
        known.tap()
        for n in range(3, 6):
            expect(page.locator("h1")).to_have_text(ES["learn_quiz_question"] % (n, 5))
            page.locator("label.learn-option").first.tap()
            page.get_by_role("button", name=ES["learn_check_submit"]).tap()
            if n == 3:
                expect(page.locator(".learn-session-read a")).to_be_visible()
                assert _small_targets(page) == []
                shot("new")
            page.locator("[data-learn-next]").tap()
        expect(page.locator("h1")).to_have_text(ES["learn_session_done"])
        assert _small_targets(page) == []
        shot("end")
        page.get_by_role("link", name=ES["learn_session_finish"]).tap()
        expect(page.locator(".learn-session-card")).to_contain_text(ES["learn_session_done"])
        shot("done")
        assert errors == []
    finally:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_with_the_keyboard_on_a_pc(chromium, app, scheme):  # noqa: F811
    browser, expect = chromium
    context = _context(browser, 1280, scheme)
    try:
        context.route(f"{BASE}/**", serve_from(app))
        page = context.new_page()
        page.goto(BASE + "/learn")
        page.screenshot(path=ARTIFACTS / f"learn-session-home-1280-{scheme}.png")
        page.locator(".learn-session-go").press("Enter")
        # The focus is in the question: its number chooses, Enter checks, Enter goes on.
        expect(page.locator(".learn-check")).to_be_focused()
        right = str(places(app, CHECK1, 2))
        page.keyboard.press(right)
        expect(page.locator(f"#q-{CHECK1}-{right}")).to_be_checked()
        page.screenshot(path=ARTIFACTS / f"learn-session-question-1280-{scheme}.png")
        page.keyboard.press("Enter")
        expect(page.locator(".learn-verdict")).to_be_focused()
        expect(page.locator(".learn-verdict")).to_have_text(ES["learn_check_right"])
        page.keyboard.press("Enter")
        # A term: Enter turns it over, and only a number marks it.
        expect(page.locator(".learn-card")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator(".learn-card-def")).to_be_visible()
        page.keyboard.press("Enter")
        expect(page.locator(".learn-card-def")).to_be_visible()
        page.keyboard.press("1")
        expect(page.locator("h1")).to_have_text(ES["learn_quiz_question"] % (3, 5))
        # Outside the question the numbers do nothing (WCAG 2.1.4).
        page.locator(".back-link").focus()
        page.keyboard.press("1")
        assert page.locator("input[name=choice]:checked").count() == 0
        assert _fits(page)
    finally:
        context.close()


def test_without_scripts(chromium, app):  # noqa: F811
    browser, expect = chromium
    context = _context(browser, 380, "light", java_script_enabled=False)
    try:
        context.route(f"{BASE}/**", serve_from(app))
        page = context.new_page()
        page.goto(BASE + "/learn")
        page.locator(".learn-session-go").click()
        page.locator("label.learn-option").first.click()
        page.get_by_role("button", name=ES["learn_check_submit"]).click()
        expect(page.locator(".learn-verdict")).to_be_visible()
        page.locator("[data-learn-next]").click()
        expect(page.locator("h1")).to_have_text(ES["learn_quiz_question"] % (2, 5))
    finally:
        context.close()
