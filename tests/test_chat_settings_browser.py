"""Opt-in rendered check of GN-46 in /chat (BATON_VISUAL_SMOKE=1): the model and
effort chips of a running conversation change it between turns."""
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
CATALOG = {"gpt-6.2-astra": {"label": "Astra", "efforts": ["low", "medium", "high"]},
           "gpt-6.2-sol": {"label": "Sol", "efforts": ["low", "medium", "high"]}}


@pytest.fixture
def codex_server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOG if agent == "codex" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    missing = [{"step": "start", "command": ""}]
    monkeypatch.setattr(ctx.agent_chats, "sandbox_setup", lambda *_a, **_kw: missing)
    ctx.agent_chats.codex_command = lambda: [sys.executable, str(FAKE_CODEX)]
    monkeypatch.setattr(ctx.agent_chats, "agent_sandbox_command",
                        lambda agent, folder, cname, inner: [sys.executable, str(FAKE_CODEX)])
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{port}", missing
        finally:
            ctx.agent_chats.close_all()
            server.should_exit = True
            worker.join(timeout=10)


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_model_and_effort_change_between_turns(chromium, codex_server, layout, width, height, theme):
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        base, missing = codex_server
        assert page.goto(f"{base}/chat?agent=codex").ok
        # All permissions says what is missing, not just "no".
        expect(page.locator("[data-full-note]")).to_contain_text("abre Docker Desktop")

        # Bring the fake container online for Confirm after checking the setup hint.
        missing.clear()
        page.reload()

        def ask():
            page.locator("[data-text]").fill("settings?")
            page.locator("[data-send]").click()

        def pick(chip, name):
            page.locator(f'[data-cc-chip="{chip}"]').click()
            page.locator(".cc-pop-opt", has_text=name).first.click()

        pick("model", "Astra")
        ask()
        expect(page.locator(".msg-assistant").last).to_contain_text("Using gpt-6.2-astra at medium")
        expect(page.locator('[data-cc-chip="model"]')).to_be_enabled()

        page.locator('[data-cc-chip="model"]').click()              # HX-13: the effort is under the models
        page.locator(".cc-pop-foot .cc-pop-tab", has_text="Alto").first.click()
        expect(page.locator("[data-cc-popover]")).to_be_hidden()
        expect(page.locator('[data-cc-chip="model"]')).to_contain_text("· Alto")
        line = page.locator(".ag-settings").last
        expect(line).to_contain_text("A partir de aquí: Astra · esfuerzo Alto")
        pick("model", "Sol")
        expect(page.locator(".ag-settings").last).to_contain_text("A partir de aquí: Sol · esfuerzo Alto")
        ask()
        expect(page.locator(".msg-assistant").last).to_contain_text("Using gpt-6.2-sol at high")
        assert not contrast_failures(page, f"{layout}-{theme} after a change")
        page.screenshot(path=str(ARTIFACTS / f"gn46-settings-{layout}-{theme}.png"), full_page=False)

        # After a reload: the same lines, and the chips show what is in force.
        page.reload()
        expect(page.locator(".ag-settings")).to_have_count(2)
        expect(page.locator('[data-cc-chip="model"]')).to_contain_text("Sol")
        expect(page.locator('[data-cc-chip="model"]')).to_contain_text("Alto")
    finally:
        context.close()


FAKE_ACP = Path(__file__).with_name("fake_acp_agent.py")
OC_MODELS = ["opencode-go/glm-5.3", "local-inkling/inkling-2-mini"]


@pytest.fixture
def opencode_server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "opencode_models", lambda: OC_MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    ctx.agent_chats.command = lambda: [sys.executable, str(FAKE_ACP)]
    # The container: the same fake, behind the sandbox command.
    ctx.agent_chats.sandbox_command = lambda folder, name, cfg: [sys.executable, str(FAKE_ACP), "--allow-edit"]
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
def test_the_mode_changes_between_turns_with_a_new_session(chromium, opencode_server, layout, width, height, theme):
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert page.goto(f"{opencode_server}/chat?agent=opencode").ok
        page.evaluate("""() => {
            const r = document.querySelector('[data-agents]');
            const b = Array.from(r.querySelectorAll('[data-catalog] button')).find(x => /Otros/.test(x.textContent));
            if (b) b.click();
            const s = r.querySelector('[data-oc-model]'); s.value = 'local-inkling/inkling-2-mini';
            s.dispatchEvent(new Event('change', {bubbles: true}));
        }""")
        page.locator("[data-text]").fill("recuerda faro")
        page.locator("[data-send]").click()
        expect(page.locator(".msg-assistant").last).to_contain_text("recuerda faro")
        mode_chip = page.locator('[data-cc-chip="mode"]')
        expect(mode_chip).to_be_enabled()

        mode_chip.click()
        expect(page.locator(".cc-pop-note", has_text="sesión nueva")).to_be_visible()
        page.locator(".cc-pop-mode", has_text="Todos los permisos").click()
        expect(page.locator(".ag-settings").last).to_contain_text("A partir de aquí: Todos los permisos")
        if not mobile:   # on a phone the header has no room for it; the red mode chip says it
            expect(page.locator("[data-full-badge]")).to_be_visible()
        expect(mode_chip).to_contain_text("Todos los permisos")

        page.locator("[data-text]").fill("¿qué palabra?")
        page.locator("[data-send]").click()
        # The new session got the conversation so far (the fake repeats what it received).
        expect(page.locator(".msg-assistant").last).to_contain_text("recuerda faro")
        assert not contrast_failures(page, f"{layout}-{theme} after the mode change")
        page.screenshot(path=str(ARTIFACTS / f"gn46-mode-{layout}-{theme}.png"), full_page=False)

        page.reload()
        expect(page.locator(".ag-settings")).to_have_count(1)
        expect(page.locator('[data-cc-chip="mode"]')).to_contain_text("Todos los permisos")
    finally:
        context.close()
