"""Opt-in rendered check of CH-12 "See the loop" in the local chat (BATON_VISUAL_SMOKE=1)."""
import os
import socket
from threading import Thread

import pytest
import uvicorn

import test_chat_browser as visual
from baton import github, models, web
from baton.config import Settings
from test_chat_browser import ARTIFACTS, contrast_failures
from test_harness_trace import _round_script
from test_local_harness import _start_fake_tool_llm
from test_models import model_item, write_config

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

chromium = visual.chromium   # the same browser fixture as the chat's visual checks


@pytest.fixture
def loop_server(tmp_path, monkeypatch):
    llm, port, recorded = _start_fake_tool_llm(_round_script)

    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
    write_config(tmp_path, [model_item(tmp_path, "qwen", port=port)])
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scratch / "nota.txt").write_text("hola", encoding="utf-8")
    app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False, chat_scratch=str(scratch)))
    ctx = app.state.ctx
    overview = ctx.models.overview
    # The fake server answers like a running llama-server.
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {
        **overview(lang), "models": [{**m, "status": "running"} for m in overview(lang)["models"]]})
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{listener.getsockname()[1]}", recorded
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            llm.shutdown()


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_each_round_is_drawn_as_it_happens(chromium, loop_server, layout, width, height, theme):
    browser, expect = chromium
    base, recorded = loop_server
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        page.add_init_script("localStorage.setItem('baton-chat-agent', 'local');"
                             "localStorage.setItem('baton-chat-harness-folder', 'scratch');")
        assert page.goto(f"{base}/chat?agent=local").ok
        # Tools on, in the scratch folder; then the Loop chip appears.
        page.locator('[data-cc-chip="mode"]').click()
        page.locator(".cc-pop-mode").nth(1).click()
        page.locator("[data-cc-settings]").click()
        chip = page.locator('[data-cc-chip="loop"]')
        expect(chip).to_be_visible()
        expect(chip).to_contain_text("Bucle: oculto")
        chip.click()
        page.get_by_role("button", name="Ver el bucle").click()
        expect(chip).to_contain_text("Bucle: visible")

        page.locator("[data-text]").fill("¿Cuánto es 6*7?")
        page.locator("[data-text]").press("Control+Enter")
        rounds = page.locator(".loop-round")
        expect(rounds).to_have_count(2, timeout=15_000)
        expect(page.locator(".msg-assistant .msg-body").last).to_contain_text("It is 42.")
        first, second = rounds.nth(0), rounds.nth(1)
        expect(first.locator(".loop-summary")).to_contain_text("Ronda 1 · 2 mensajes enviados (+2) · pidió: calculate, list_files · 812 entrada · 31 salida")
        expect(second.locator(".loop-summary")).to_contain_text("Ronda 2 · 5 mensajes enviados (+3) · respondió")
        first.locator(".loop-summary").click()
        expect(first.locator(".loop-msg.is-system .loop-pre")).to_contain_text(recorded[0]["messages"][0]["content"][:60])
        expect(first.locator(".loop-section", has_text="Devuelto al modelo")).to_contain_text("6 * 7 = 42")
        failures = contrast_failures(page, "loop")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"loop-{layout}-{theme}.png", animations="disabled", full_page=True)
        assert not failures, failures
    finally:
        context.close()
