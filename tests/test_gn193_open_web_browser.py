"""Opt-in rendered check of GN-193 in /chat (BATON_VISUAL_SMOKE=1): Confirm's
"Open web" switch is off by default, shows on the mode chip and as a badge on
the chat once on, and switching it in a running chat starts a new container."""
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
from test_chat_browser import ARTIFACTS, contrast_failures

chromium = visual.chromium   # the same browser fixture as the chat's visual checks

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

FAKE_CODEX = Path(__file__).with_name("fake_codex_app_server.py")
CATALOG = {"gpt-6.2-sol": {"label": "Sol", "efforts": ["low", "medium", "high"]}}


@pytest.fixture
def codex_server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOG if agent == "codex" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  chat_scratch=str(tmp_path / "scratch"), agents_sandbox_image=""))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    # The container is ready: a fake `docker` wrapper runs the fake app-server.
    monkeypatch.setattr(ctx.agent_chats, "sandbox_setup", lambda agent="opencode", *_a, **_kw: [])
    ctx.agent_chats.agent_sandbox_command = lambda agent, folder, cname, inner: [sys.executable, str(FAKE_CODEX)]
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
def test_open_web_switch(chromium, codex_server, layout, width, height, theme):
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert page.goto(f"{codex_server}/chat?agent=codex").ok
        chip = page.locator('[data-cc-chip="mode"]')
        expect(chip).to_contain_text("Confirmar")
        expect(chip).not_to_contain_text("Web abierta")

        # Off by default, said in the mode popover.
        chip.click()
        switch = page.locator('.cc-pop-web[role="switch"]')
        expect(switch).to_have_attribute("aria-checked", "false")
        expect(switch).to_contain_text("Web abierta: no")
        page.screenshot(path=str(ARTIFACTS / f"gn193-open-web-off-{layout}-{theme}.png"), full_page=False)
        switch.click()
        expect(chip).to_contain_text("Web abierta")

        page.locator("[data-text]").fill("hola")
        page.locator("[data-send]").click()
        badge = page.locator("[data-open-web-badge]")
        expect(page.locator(".msg-assistant").last).to_contain_text("Codex echo: hola")
        # Always on the mode chip; on a phone the top bar hides its badges (all of them).
        expect(chip).to_contain_text("Web abierta")
        if not mobile:
            expect(badge).to_be_visible()
            expect(badge).to_have_text("WEB ABIERTA")
        assert not contrast_failures(page, f"{layout}-{theme} open web on")
        page.screenshot(path=str(ARTIFACTS / f"gn193-open-web-on-{layout}-{theme}.png"), full_page=False)

        # Off again in the running chat: a new container, the badge goes, a line says so.
        expect(page.locator('[data-cc-chip="mode"]')).to_be_enabled()
        chip.click()
        page.locator('.cc-pop-web[role="switch"]').click()
        expect(badge).to_be_hidden()
        expect(page.locator(".ag-settings").last).to_contain_text("solo el proveedor del modelo")
    finally:
        context.close()
