"""LE-09 in a real browser at 380 px and 1280 px: the count on /learn, a question
reviewed, then a term card turned over and marked.

Uses docs/learning-example (a copy) and a data folder of its own per width; the
clock is the app's ``learn_clock``, moved by the test. Runs in CI's browser job
(GN-212); skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import re
import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from learn_places import place_in, places
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import ES, EXAMPLE, TOPIC
from test_learn_review import Clock, at

BASE = "http://testserver"


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    client = TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False,
                                                learning_dir=str(root))))
    clock = Clock(at(1))
    client.app.state.ctx.learn_clock = clock
    # A miss on 1 December, sent as the page's script would.
    csrf = re.search(r'<meta name="huo-csrf" content="([^"]+)"', client.get("/learn").text).group(1)
    assert client.post(f"{TOPIC}/check/what-a-list-stores", json={"chosen": places(client, "what-a-list-stores", [1])},
                       headers={"X-Baton-CSRF": csrf}).json()["correct"] is False
    clock.set(2)
    return serve_from(client)


def _fits(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@pytest.mark.parametrize("width", [380, 1280])
def test_review_a_question_then_a_term_card(chromium, served, width, tmp_path):  # noqa: F811
    browser, expect = chromium
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 820}, is_mobile=phone, has_touch=phone,
                                  color_scheme="dark", reduced_motion="reduce")
    try:
        context.route("http://testserver/**", served)
        page = context.new_page()
        ARTIFACTS.mkdir(exist_ok=True)

        # /learn: how many are due today.
        assert page.goto(BASE + "/learn").ok
        card = page.locator(".learn-review-card")
        expect(card).to_contain_text(ES["learn_review_due"] % 2)
        expect(card).to_contain_text(ES["learn_review_left"] % (1, 1))
        assert _fits(page), width
        page.screenshot(path=ARTIFACTS / f"learn-review-home-{width}.png")
        card.click()

        # The question first, with no answer in the page; then graded, with when it comes back.
        expect(page.locator("h1")).to_have_text(ES["learn_review"])
        question = page.locator("#check-what-a-list-stores")
        expect(question.locator(".learn-check-title")).to_contain_text("Lists: names, objects and copies")
        assert "Each number is an object of its own" not in page.content()
        if phone:
            heights = question.locator("label.learn-option").evaluate_all("els => els.map(e => e.offsetHeight)")
            assert min(heights) >= 44, heights
        # The radio itself, not the label's centre: this option names "reference", and on a wide screen
        # the term's button can sit at the centre, where a click opens its popover instead.
        right = place_in(tmp_path / "data", tmp_path / "course", "what-a-list-stores", 2)    # LE-18: drawn shuffled
        question.locator(f'input[name="choice"][value="{right}"]').check()
        question.get_by_role("button", name=ES["learn_check_submit"]).click()
        graded = page.locator("#check-what-a-list-stores.is-graded")
        expect(graded.locator(".learn-verdict")).to_have_text(ES["learn_check_right"])
        expect(graded.locator(".learn-review-when")).to_have_text(ES["learn_review_in_days"] % 3)
        assert _fits(page), width
        page.screenshot(path=ARTIFACTS / f"learn-review-question-{width}.png", full_page=True)
        # A glossary term inside the explanation still opens its popover.
        graded.locator("a.learn-ref-term").first.click()
        expect(page.locator("#learn-pop")).to_be_visible()
        page.keyboard.press("Escape")

        # Then the term: the Spanish name; the English name and the definition only when he asks.
        graded.get_by_role("link", name=ES["learn_next"]).click()
        term = page.locator(".learn-card")
        expect(term.locator(".learn-card-front")).to_have_text("referencia")
        expect(term.locator(".learn-card-en")).to_be_hidden()
        show = term.get_by_text(ES["learn_review_show"])
        if phone:
            assert show.evaluate("e => e.offsetHeight") >= 44
        show.click()
        expect(term.locator(".learn-card-en")).to_have_text("reference")
        expect(term.locator(".learn-card-def")).to_be_visible()
        knew = term.get_by_role("button", name=ES["learn_review_knew"], exact=True)
        if phone:
            assert knew.evaluate("e => e.offsetHeight") >= 44
        assert _fits(page), width
        page.wait_for_timeout(300)                  # style.css animates a <details> opening for 0.2 s
        page.screenshot(path=ARTIFACTS / f"learn-review-term-{width}.png", full_page=True)
        knew.click()

        # Nothing left today; /learn says when the next ones are due.
        expect(page.locator(".learn-review")).to_contain_text(ES["learn_review_none"])
        page.goto(BASE + "/learn")
        expect(page.locator(".learn-review-card")).to_contain_text(ES["learn_review_next_on"] % ("2026-12-05", 2))
        assert _fits(page), width
    finally:
        context.close()
