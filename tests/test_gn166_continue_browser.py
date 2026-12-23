"""Opt-in rendered check of GN-166 in /chat (BATON_VISUAL_SMOKE=1): with the context at
85 %, Send offers "Compact first, then send", which compacts and then delivers the
message; then ⋯ → "Continue in…" lists Codex and opens a linked Codex chat."""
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
SHOTS = Path(os.environ["BATON_GN166_SHOTS"]) if os.environ.get("BATON_GN166_SHOTS") else None


@pytest.fixture
def two_agents(tmp_path, monkeypatch):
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
def test_compact_first_then_continue_in_codex(chromium, two_agents, layout, width, height):
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile)
    try:
        page = context.new_page()
        assert page.goto(f"{two_agents}/chat?agent=claude-code").ok
        page.locator('[data-cc-chip="mode"]').click()
        page.locator(".cc-pop-mode.is-warn").click()
        page.locator("[data-text]").fill("big")
        page.locator("[data-send]").click()
        expect(page.locator("[data-ctx-text]")).to_contain_text("%")
        expect(page.locator("[data-send]")).to_have_attribute("data-mode", "send")     # the turn has ended, not only answered

        # From 80 %: Send asks first. Cancel keeps the draft; "Compact first, then send" chains both.
        page.locator("[data-text]").fill("what next?")
        page.locator("[data-send]").click()
        choice = page.locator(".ctx-choice")
        expect(choice).to_be_visible()
        expect(choice).to_contain_text("Compact first, then send")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"gn166-compact-first-{layout}.png"))
        choice.locator(".ctx-choice-compact").click()
        expect(choice).to_have_count(0)
        expect(page.locator(".msg-user").last).to_contain_text("what next?")
        expect(page.locator("[data-log]")).to_contain_text("compacted")
        expect(page.locator("[data-send]")).to_be_enabled()
        log = page.locator("[data-log]").inner_text()
        assert log.index("compacted") < log.rindex("what next?")

        # ⋯ → Continue in… → Codex: a linked chat in the same folder.
        page.locator("[data-chat-menu] summary").click()
        page.locator("[data-continue-in]").click()
        card = page.locator(".continue-card")
        expect(card.locator(".continue-target")).to_have_count(1)
        expect(card.locator('.continue-target[data-agent="codex"]')).to_contain_text("Codex")
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"gn166-continue-card-{layout}.png"))
        page.locator("[data-text]").fill("carry on please")
        card.locator(".continue-target").click()
        page.wait_for_url("**/chat?agent=codex&thread=*")
        expect(page.locator(".cont-link")).to_contain_text("Continued from Claude Code")
        expect(page.locator(".cont-first")).to_be_visible()
        expect(page.locator("[data-text]")).to_have_value("carry on please")
        if SHOTS:
            page.screenshot(path=str(SHOTS / f"gn166-continued-{layout}.png"))
        # And back: the Claude Code chat links to the new one.
        page.locator(".cont-link a").click()
        page.wait_for_url("**/chat?agent=claude-code&thread=*")
        expect(page.locator(".cont-link")).to_contain_text("Continued in Codex")
    finally:
        context.close()
