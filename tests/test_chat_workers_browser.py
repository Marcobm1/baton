"""Opt-in rendered check of CH-07 workers in /chat (BATON_VISUAL_SMOKE=1)."""
import os
import socket
import sys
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

CATALOG = {"gpt-6.2-astra": {"label": "Astra", "efforts": ["low", "medium"]}}
SUMMARY = "BATON_SUMMARY_BEGIN\nSummary: wrote **hecho.txt** on the Desktop.\nBATON_SUMMARY_END"


@pytest.fixture
def worker_server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: CATALOG if agent == "codex" else {})
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  work_folders=[("Escritorio", str(desktop))]))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    monkeypatch.setattr(ctx.agent_chats, "sandbox_ready", lambda agent: False)
    ctx.runner.agents_available = lambda: {a: "" for a in ("claude-code", "codex", "gemini", "opencode", "local")}
    # The worker's agent: a short script that waits a moment, so the card is seen running.
    script = f"import time; time.sleep(1.5); open('hecho.txt','w').write('x'); print({SUMMARY!r})"
    ctx.runner._agent_cmd = lambda task, wt: [sys.executable, "-c", script]
    history = ctx.chat_history
    thread = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="medium",
                                   folder_key="folder:escritorio", folder_label="Escritorio", title="Ordenar el Escritorio")
    tid = thread["id"]
    history.append_message(tid, "user", "¿Qué harías con el Escritorio?")
    history.append_message(tid, "assistant", "Crea un archivo `hecho.txt` en el Escritorio para marcar que está ordenado.")
    history.set_plan(tid, [{"content": "Revisar las carpetas", "status": "completed"},
                           {"content": "Mover las capturas a Imágenes", "status": "pending"}])
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{port}", tid, ctx, desktop
        finally:
            ctx.agent_chats.close_all()
            server.should_exit = True
            worker.join(timeout=10)


@pytest.mark.parametrize("layout,width,height", [("desktop", 1280, 900), ("mobile", 390, 844)])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_worker_from_an_answer_runs_and_its_result_comes_back(chromium, worker_server, layout, width, height, theme):
    browser, expect = chromium
    base, tid, ctx, desktop = worker_server
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert page.goto(f"{base}/chat?agent=codex&thread={tid}").ok
        # A plan item and the menu open the same form, filled or empty.
        page.locator(".cc-plan-line").click()
        page.locator(".cc-plan-item", has_text="Mover las capturas").locator(".plan-worker").click()
        expect(page.locator(".worker-dialog textarea")).to_have_value("Mover las capturas a Imágenes")
        page.locator(".worker-dialog").get_by_role("button", name="Cancelar").click()
        page.locator("[data-chat-menu] summary").click()
        page.locator("[data-new-worker]").click()
        expect(page.locator(".worker-dialog textarea")).to_have_value("")
        page.locator(".worker-dialog").get_by_role("button", name="Cancelar").click()
        expect(page.locator(".worker-dialog")).to_have_count(0)
        launch = page.locator(".msg-assistant .worker-launch")
        expect(launch).to_be_visible()
        launch.click()
        dialog = page.locator(".worker-dialog")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("sin rama, sin PR y sin deshacer")
        expect(dialog.locator("textarea")).to_have_value("Crea un archivo `hecho.txt` en el Escritorio para marcar que está ordenado.")
        expect(dialog.locator("select").nth(0)).to_have_value("codex")     # the conversation's own agent
        expect(dialog.locator("select").nth(1)).to_have_value("gpt-6.2-astra")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"worker-form-{layout}-{theme}.png", animations="disabled")
        failures = contrast_failures(page, "form")
        dialog.get_by_role("button", name="Lanzar").click()
        expect(dialog).to_have_count(0)

        card = page.locator(".worker-card:not(.is-result)")
        expect(card).to_contain_text("Crea un archivo")
        result = page.locator(".worker-card.is-result")
        expect(result).to_contain_text("hecho.txt", timeout=20_000)
        expect(card.locator(".worker-state")).to_have_text("hecha")
        assert (desktop / "hecho.txt").exists()
        task = ctx.store.for_thread(tid)[0]
        assert task.status == "done"

        # Nothing reached the agent; "Give to the agent" only fills the composer.
        result.get_by_role("button", name="Dar al agente").click()
        expect(page.locator("[data-text]")).to_have_value(f'Report from the worker "Crea un archivo `hecho.txt` en el Escritorio para marcar que está ordenado." (Baton task {task.id}), status: done.\n\nSummary: wrote **hecho.txt** on the Desktop.')
        assert not [m for m in ctx.chat_history.get_thread(tid)["messages"] if m["role"] == "user"][1:]
        failures += contrast_failures(page, "result")
        page.screenshot(path=ARTIFACTS / f"worker-result-{layout}-{theme}.png", animations="disabled", full_page=True)

        # A reload draws both cards where they were, once.
        page.reload()
        expect(page.locator(".worker-card.is-result")).to_have_count(1)
        expect(page.locator(".worker-card:not(.is-result)")).to_have_count(1)
        expect(page.locator(".worker-card.is-result .btn", has_text="Dar al agente")).to_be_visible()
        # The task page links back to the conversation.
        page.goto(f"{base}/tasks/{task.id}")
        expect(page.get_by_role("link", name="Desde el chat: Ordenar el Escritorio")).to_be_visible()
        assert not failures, failures
    finally:
        context.close()
