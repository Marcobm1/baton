"""LE-04 in a real browser at 380 px and 1280 px: checks graded in the page, marking a
part read, the quiz one question at a time, and "Continue" on /learn.

Uses docs/learning-example (a copy) and a data folder of its own per width. Runs in
CI's browser job (GN-212); skipped where Playwright's Chromium is missing."""

from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from browser_proxy import serve_from
from learn_places import place_in
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_pages import ES, EXAMPLE, PART1, PART2, TOPIC

BASE = "http://testserver"


@pytest.fixture
def served(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    # The TestClient follows a form's redirect itself (Chromium refuses a 303 made up by a
    # Playwright route), so after a form the address is the POST's; the tests check content.
    return serve_from(TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False,
                                                         learning_dir=str(root)))))


def _fits(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@pytest.mark.parametrize("width", [380, 1280])
def test_checks_marks_quiz_and_continue(chromium, served, width, tmp_path):  # noqa: F811
    browser, expect = chromium

    def option(question: str, yaml_index: int) -> str:
        """LE-18: the input of the option written ``yaml_index``-th, wherever it is drawn."""
        place = place_in(tmp_path / "data", tmp_path / "course", question, yaml_index)
        return f'input[name="choice"][value="{place}"]'

    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 820}, is_mobile=phone, has_touch=phone,
                                  color_scheme="dark", reduced_motion="reduce")
    try:
        context.route("http://testserver/**", served)
        page = context.new_page()
        ARTIFACTS.mkdir(exist_ok=True)

        # A single check: no answer in the page, then graded in place without leaving it.
        assert page.goto(BASE + PART1).ok
        check = page.locator("#check-what-a-list-stores")
        assert "Each number is an object of its own" not in page.content()
        if phone:
            heights = check.locator("label.learn-option").evaluate_all("els => els.map(e => e.offsetHeight)")
            assert min(heights) >= 44, heights
        check.locator(option("what-a-list-stores", 1)).check()        # a wrong one
        check.get_by_role("button", name=ES["learn_check_submit"]).click()
        graded = page.locator("#check-what-a-list-stores.is-graded")
        expect(graded.locator(".learn-verdict")).to_have_text(ES["learn_check_wrong"])
        expect(graded.locator(".learn-explain")).to_contain_text("Each number is an object of its own")
        expect(graded.locator(".learn-verdict")).to_be_focused()
        expect(graded.locator("li.is-answer .learn-tag-answer")).to_have_text(ES["learn_check_answer"])
        assert page.url == BASE + PART1
        assert _fits(page), width
        graded.scroll_into_view_if_needed()
        page.screenshot(path=ARTIFACTS / f"learn-check-{width}.png")

        # A glossary term inside the graded block opens its popover.
        graded.locator("a.learn-ref-term").first.click()
        expect(page.locator("#learn-pop")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator("#learn-pop")).to_be_hidden()

        # Try again: the empty form comes back; the right answer this time.
        graded.get_by_role("button", name=ES["learn_check_again"]).click()
        form = page.locator("#check-what-a-list-stores form[data-learn-check]")
        expect(form).to_be_visible()
        assert form.locator("input:checked").count() == 0
        assert "Each number is an object of its own" not in page.content()
        form.locator(option("what-a-list-stores", 2)).check()   # not the label's centre: the "reference" term can sit there
        form.get_by_role("button", name=ES["learn_check_submit"]).click()
        expect(page.locator("#check-what-a-list-stores .learn-verdict")).to_have_text(ES["learn_check_right"])

        # "Yes, next part" at the stop marks the part read and goes on (LE-14).
        page.locator(".learn-stop").get_by_role("button", name=ES["learn_stop_yes"]).click()
        expect(page.locator("h1")).to_have_text("Copies")      # the proxy follows the redirect itself
        page.goto(BASE + PART1)
        expect(page.locator(".learn-stop .learn-done")).to_contain_text("Leída el")

        # A multi check sent with nothing chosen says so and sends nothing.
        page.goto(BASE + PART2)
        multi = page.locator("#check-which-are-copies")
        multi.get_by_role("button", name=ES["learn_check_submit"]).click()
        expect(multi.locator(".learn-check-error")).to_have_text(ES["learn_check_choose"])
        multi.locator(option("which-are-copies", 2)).check()
        multi.locator(option("which-are-copies", 3)).check()
        multi.get_by_role("button", name=ES["learn_check_submit"]).click()
        expect(page.locator("#check-which-are-copies .learn-verdict")).to_have_text(ES["learn_check_right"])

        # The quiz: one question at a time, then the score and what to review.
        page.goto(BASE + TOPIC + "/phase/quiz")
        expect(page.locator(".learn-missing")).to_be_visible()      # a soft gate: it says, it does not block
        page.get_by_role("button", name=ES["learn_quiz_start"]).click()
        expect(page.locator(".learn-check-title")).to_contain_text("Pregunta 1 de 2")
        assert page.locator(".learn-quiz .learn-check").count() == 1
        page.locator(option("alias-append", 1)).check()
        page.get_by_role("button", name=ES["learn_check_submit"]).click()
        expect(page.locator(".learn-verdict")).to_have_text(ES["learn_check_wrong"])
        assert _fits(page), width
        page.get_by_role("link", name=ES["learn_quiz_next"]).click()
        expect(page.locator(".learn-check-title")).to_contain_text("Pregunta 2 de 2")
        page.locator(option("shallow-nested", 2)).check()
        page.get_by_role("button", name=ES["learn_check_submit"]).click()
        page.get_by_role("link", name=ES["learn_quiz_see_score"]).click()
        expect(page.locator(".learn-score h2")).to_have_text(ES["learn_quiz_score"] % (1, 2))
        expect(page.locator(".learn-misses a", has_text="Repasa:")).to_have_count(1)
        assert _fits(page), width
        page.screenshot(path=ARTIFACTS / f"learn-quiz-score-{width}.png", full_page=True)

        # /learn: the subject's ring (LE-13: both checks right are theory's 40 points; the quiz at
        # 1 of 2 is under 80 %) and Continue at the next step still open.
        page.goto(BASE + "/learn")
        expect(page.locator(".learn-continue")).to_have_attribute("href", PART2)
        expect(page.locator(".learn-continue")).to_have_text(ES["learn_continue"])
        expect(page.locator(".learn-continue-label")).to_have_text(ES["learn_home_continue"])
        expect(page.locator(".learn-subject .learn-ring-n").first).to_have_text("40 %")
        assert _fits(page), width
        page.screenshot(path=ARTIFACTS / f"learn-progress-{width}.png", full_page=True)

        page.goto(BASE + TOPIC)
        assert _fits(page), width
        page.screenshot(path=ARTIFACTS / f"learn-topic-progress-{width}.png", full_page=True)
    finally:
        context.close()
