"""Opt-in rendered check of GN-164 in /chat (BATON_VISUAL_SMOKE=1): ⋯ → "Ask aside…"
opens a sheet whose read-only copy of the session knows the conversation; "Add to
chat" quotes its answer in the composer; then "Fork from here" under an answer opens
a linked chat whose forked session knows it too."""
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
CATALOGS = {"claude-code": {"claude-sonnet-4-6": {"label": "Sonnet", "efforts": ["low", "medium", "high"]}},
            "codex": {"gpt-6.2-sol": {"label": "GPT", "efforts": ["low"]}}}
SHOTS = Path(os.environ["BATON_GN164_SHOTS"]) if os.environ.get("BATON_GN164_SHOTS") else None


@pytest.fixture
def claude_app(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_claude", lambda: "fake-claude")
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    # Only these two, whatever else this computer has installed.
    monkeypatch.setattr(web, "find_agy", lambda: None)
    monkeypatch.setattr(web, "find_opencode", lambda: None)
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOGS.get(agent, {}))
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="en",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    ctx.agent_chats.claude_command = lambda model, effort, resume: (
        [sys.executable, str(FAKE_CLAUDE), "--model", model] + (["--resume", resume] if resume else []))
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
def test_ask_aside_then_fork_from_here(chromium, claude_app, layout, width, height):
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile)
    try:
        page = context.new_page()
        assert page.goto(f"{claude_app}/chat?agent=claude-code").ok
        page.locator('[data-cc-chip="mode"]').click()
        page.locator(".cc-pop-mode.is-warn").click()
        page.locator("[data-text]").fill("remember apple")
        page.locator("[data-send]").click()
        expect(page.locator(".msg-assistant").last).to_contain_text("Remembered apple.")
        expect(page.locator("[data-send]")).to_be_enabled()

        # ⋯ → Ask aside…: a read-only copy that knows the conversation.
        page.locator("[data-chat-menu] summary").click()
        page.locator("[data-ask-aside]").click()
        sheet = page.locator("[data-aside]")
        expect(sheet).to_be_visible()
        expect(sheet.locator("[data-aside-send]")).to_be_enabled()
        # HX-45: quoting something while a question is being written does not erase it.
        sheet.locator("[data-aside-text]").fill("why ")
        page.evaluate("document.dispatchEvent(new CustomEvent('huo:ask-aside', {detail: {text: 'apple'}}))")
        expect(sheet.locator("[data-aside-text]")).to_have_value("why\n\n> apple\n\n")
        sheet.locator("[data-aside-text]").fill("recall")
        sheet.locator("[data-aside-send]").click()
        expect(sheet.locator(".aside-answer")).to_contain_text("Recalled: apple.")
        expect(sheet.locator("[data-aside-add]")).to_be_enabled()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"gn164-ask-aside-{layout}.png"))
        sheet.locator("[data-aside-add]").click()
        expect(page.locator("[data-text]")).to_have_value("From a side question:\n> Recalled: apple.\n\n")
        sheet.locator("[data-aside-close]").click()
        expect(page.locator("[data-aside]")).to_have_count(0)
        page.locator("[data-text]").fill("")

        # Fork from here under the answer: a linked chat whose session knows it too.
        fork = page.locator(".msg-assistant [data-msg-fork]").last
        expect(fork).to_be_visible()
        fork.click()
        page.wait_for_url("**/chat?agent=claude-code&thread=*")
        expect(page.locator(".cont-link")).to_contain_text("Forked from")
        expect(page.locator(".cont-first")).to_contain_text("fork")
        expect(page.locator(".msg-assistant").first).to_contain_text("Remembered apple.")
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"gn164-forked-{layout}.png"))
        page.locator('[data-cc-chip="mode"]').click()
        page.locator(".cc-pop-mode.is-warn").click()
        page.locator("[data-text]").fill("recall")
        page.locator("[data-send]").click()
        expect(page.locator(".msg-assistant").last).to_contain_text("Recalled: apple.")
    finally:
        context.close()
