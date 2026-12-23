"""LE-08 in a real browser at 380 px and 1280 px: an exercise sent for correction, the
"Being corrected" state, the correction arriving without a reload, an attempt that waits
and is sent again, and "Ask about this part".

Uses docs/learning-example (a copy), a data folder of its own per width and a fake
corrector (no real agent). Runs in CI's browser job (GN-212); skipped where Playwright's
Chromium is missing."""

from __future__ import annotations

import shutil
import threading

import pytest
from fastapi.testclient import TestClient

from baton import github, web
from baton.config import Settings
from baton.learn_correct import Corrector
from browser_proxy import serve_from
from test_chat_browser import ARTIFACTS, chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_learn_correct import CODE, CORRECTION, OUTPUT, FakeAgent
from test_learn_pages import ES, EXAMPLE, PART1, TOPIC

BASE = "http://testserver"


class GatedAgent(FakeAgent):
    """Answers only once the test opens the gate, so the page can be seen while it waits."""

    def __init__(self):
        super().__init__(CORRECTION)
        self.gate = threading.Event()

    def __call__(self, prompt: str, **kwargs) -> str:
        self.gate.wait(30)
        return super().__call__(prompt, **kwargs)


@pytest.fixture
def app(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    root = tmp_path / "course"
    shutil.copytree(EXAMPLE, root)
    client = TestClient(web.create_app(Settings(data_dir=tmp_path / "data", lang="es", self_update=False,
                                                learning_dir=str(root))))
    agent = GatedAgent()
    state = {"found": False}
    ctx = client.app.state.ctx
    ctx.learn_corrector = Corrector(ctx.settings.data_dir, model="opus", effort="medium",
                                    find=lambda: "claude" if state["found"] else None, run=agent)
    return client, agent, state


def _fits(page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


@pytest.mark.parametrize("width", [380, 1280])
def test_answers_are_corrected_in_the_page(chromium, app, width):  # noqa: F811
    browser, expect = chromium
    client, agent, state = app
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 820}, is_mobile=phone, has_touch=phone,
                                  color_scheme="dark", reduced_motion="reduce")
    try:
        context.route("http://testserver/**", serve_from(client))
        page = context.new_page()
        ARTIFACTS.mkdir(exist_ok=True)

        # "Ask about this part" sits under the part's title and opens the chat with the part.
        assert page.goto(BASE + PART1).ok
        ask = page.get_by_role("link", name=ES["learn_ask"])
        expect(ask).to_be_visible()
        assert ask.get_attribute("href") == "/chat?agent=claude-code&learn=01-python-basics%2F01-lists%2F01-what-a-list-holds"
        if phone:
            assert ask.bounding_box()["height"] >= 44
        assert _fits(page), width

        # An exercise: code, output and notes, sent; it is being corrected, then the correction arrives.
        state["found"] = True
        assert page.goto(BASE + TOPIC + "/phase/exercises").ok
        block = page.locator("#answers-01-shopping-list")
        block.get_by_label(ES["learn_answer_code"]).fill(CODE)
        block.get_by_label(ES["learn_answer_output"]).fill(OUTPUT)
        block.get_by_label(ES["learn_answer_notes"]).fill("Porque es una lista nueva.")
        block.get_by_role("button", name=ES["learn_answer_send"]).click()
        status = page.locator("#answers-01-shopping-list .learn-sub-status")
        expect(status).to_have_text(ES["learn_sub_correcting"])
        expect(page.locator("#answers-01-shopping-list form.learn-answer-form")).to_have_count(0)
        assert _fits(page), width
        page.locator("#answers-01-shopping-list").scroll_into_view_if_needed()
        page.screenshot(path=ARTIFACTS / f"learn-correcting-{width}.png")
        agent.gate.set()
        correction = page.locator("#answers-01-shopping-list .learn-correction")
        expect(correction).to_contain_text("Logrado", timeout=20_000)       # the page asks every 5 s
        expect(correction.locator("strong").first).to_have_text("Logrado")
        expect(correction).to_contain_text("Corregido por Claude Code (opus, medium)")
        expect(page.locator("#answers-01-shopping-list .learn-attempt-answer pre").first).to_contain_text("basket.copy()")
        expect(page.locator("#answers-01-shopping-list form.learn-answer-form")).to_have_count(1)
        assert _fits(page), width
        page.locator("#answers-01-shopping-list").scroll_into_view_if_needed()
        page.screenshot(path=ARTIFACTS / f"learn-correction-{width}.png", full_page=True)

        # The reading check with no agent: it waits, says why, and is sent again later.
        state["found"] = False
        assert page.goto(BASE + TOPIC + "/phase/reading-check").ok
        block = page.locator("#answers-reading-check")
        block.get_by_label(ES["learn_answer_text"]).fill("Referencias a objetos que viven en otro sitio.")
        block.get_by_role("button", name=ES["learn_answer_send"]).click()
        waiting = page.locator("#answers-reading-check .learn-sub-status.is-waiting")
        expect(waiting).to_contain_text(ES["learn_sub_waiting"])
        expect(waiting).to_contain_text(ES["learn_sub_why_no_agent"])
        again = waiting.get_by_role("button", name=ES["learn_sub_send_again"])
        if phone:
            assert again.bounding_box()["height"] >= 44
        assert _fits(page), width
        page.screenshot(path=ARTIFACTS / f"learn-waiting-{width}.png", full_page=True)
        state["found"] = True
        again.click()
        expect(page.locator("#answers-reading-check .learn-correction")).to_contain_text("Logrado", timeout=20_000)
        expect(page.locator(".learn-mark .learn-done")).to_be_visible()      # a correction marks the step done
    finally:
        context.close()
