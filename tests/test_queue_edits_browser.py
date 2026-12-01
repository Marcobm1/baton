"""Opt-in browser checks for the task queue (BATON_VISUAL_SMOKE=1)."""
import os
import socket
from threading import Thread

import pytest
import uvicorn

import test_chat_browser as visual
from test_queue import _task, _web

pytestmark = pytest.mark.skipif(os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Opt-in browser checks")
chromium = visual.chromium


@pytest.mark.parametrize("width", [1280, 360])
def test_queue_controls(chromium, tmp_path, monkeypatch, width):
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="es").app
    runner = app.state.ctx.runner
    runner.set_overheated(True)
    rows = [_task(k, created=i) for i, k in enumerate(["docs", "cli", "tests"])]
    for task, title in zip(rows, ["Actualizar la ayuda", "Revisar el comando", "Verificar las pruebas"], strict=True):
        task.title = title
    runner.store.save_many(rows)
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    browser, expect = chromium
    with socket.create_server(("127.0.0.1", 0)) as sock:
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        mobile = width == 360
        context = browser.new_context(viewport={"width": width, "height": 800}, has_touch=mobile, is_mobile=mobile)
        try:
            page = context.new_page()
            page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/tasks")
            rows = page.locator("[data-queue-id]")
            page.locator("#queue-all").check()
            expect(page.locator(".queue-check:checked")).to_have_count(3)
            rows.last.locator(".queue-check").uncheck()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            visual.ARTIFACTS.mkdir(exist_ok=True)
            page.screenshot(path=visual.ARTIFACTS / f"task-queue-{width}.png")
            if mobile:
                rows.last.locator("[data-move=up]").click()
            else:
                rows.last.locator(".queue-grip").drag_to(rows.nth(1), target_position={"x": 20, "y": 2})
            expect(rows.nth(1)).to_have_attribute("data-queue-id", "tests")
            rows.last.locator(".queue-check").check()
            # Another client starts a task before this click: 409 reloads the table.
            changed = runner.store.get("cli")
            changed.status = "running"
            runner.store.save(changed)
            page.locator("[data-action=top]").click()
            expect(rows).to_have_count(2)
            assert runner.store.get("cli").status == "running"
        finally:
            context.close()
            server.should_exit = True
            worker.join(timeout=10)
