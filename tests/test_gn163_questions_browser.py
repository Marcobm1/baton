"""Opt-in rendered check of GN-163 in /chat (BATON_VISUAL_SMOKE=1): Claude asks two
questions, the card shows "1 of 2", a tap on a single choice moves on, several
choices and "Something else…" work, and the answers reach Claude."""
import os
import socket
import sys
from pathlib import Path
from threading import Thread

import pytest
import uvicorn

from baton import web
from baton.config import Settings
import test_chat_browser as visual

chromium = visual.chromium

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

FAKE_CLAUDE = Path(__file__).with_name("fake_claude_chat.py")
CATALOG = {"claude-sonnet-4-6": {"label": "Sonnet", "efforts": ["low", "medium", "high"]}}
SHOTS = Path(os.environ.get("BATON_GN163_SHOTS", "")) if os.environ.get("BATON_GN163_SHOTS") else None


@pytest.fixture
def claude_server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_claude", lambda: "fake-claude")
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOG if agent == "claude-code" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="en",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    ctx.agent_chats.claude_command = lambda model, effort, resume: [sys.executable, str(FAKE_CLAUDE), "--model", model]
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            ctx.agent_chats.close_all()
            server.should_exit = True
            worker.join(timeout=10)


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_question_card_answers_with_taps(chromium, claude_server, layout, width, height, theme):
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert page.goto(f"{claude_server}/chat?agent=claude-code").ok
        # No sandbox image in a test: "On this computer", where Claude asks too.
        page.locator('[data-cc-chip="mode"]').click()
        page.locator(".cc-pop-mode.is-warn").click()
        page.locator("[data-text]").fill("ask")
        page.locator("[data-send]").click()
        card = page.locator(".ag-question")
        expect(card.locator(".ag-perm-head")).to_have_text("Asks you · 1 of 2")
        expect(card.locator(".ag-q-text")).to_have_text("What is your favourite colour?")
        send = card.locator(".ag-perm-actions .btn").nth(1)
        expect(send).to_be_disabled()                 # nothing chosen yet
        if SHOTS:
            card.screenshot(path=str(SHOTS / f"gn163-question-1-{layout}-{theme}.png"))
        card.locator(".ag-q-opt", has_text="Blue").click()
        # A single choice moves on by itself; the second one takes several.
        expect(card.locator(".ag-perm-head")).to_have_text("Asks you · 2 of 2")
        expect(card.locator(".ag-q-hint")).to_have_text("Choose one or more.")
        card.locator(".ag-q-opt", has_text="Apple").click()
        card.locator(".ag-q-opt", has_text="Pear").click()
        card.locator(".ag-q-other-btn").click()
        card.locator(".ag-q-other").fill("kiwi")
        expect(card.locator('.ag-q-opt[aria-pressed="true"]')).to_have_count(2)
        expect(send).to_have_text("Send answers")
        if SHOTS:
            card.screenshot(path=str(SHOTS / f"gn163-question-2-{layout}-{theme}.png"))
        # Back keeps what was chosen.
        card.locator(".ag-perm-actions .btn", has_text="Back").click()
        expect(card.locator('.ag-q-opt[aria-pressed="true"] .ag-q-label')).to_have_text(["Blue"])
        card.locator(".ag-perm-actions .btn", has_text="Next").click()
        send.click()
        expect(card.locator(".ag-outcome")).to_have_text("Answered")
        expect(card.locator(".ag-q-summary dd")).to_have_text(["Blue", "Apple, Pear, kiwi"])
        expect(page.locator(".msg-assistant").last).to_contain_text('"Which fruits do you like?"="Apple, Pear, kiwi"')
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if SHOTS:
            card.screenshot(path=str(SHOTS / f"gn163-answered-{layout}-{theme}.png"))
    finally:
        context.close()
