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


def _serve(app):
    sock = socket.create_server(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    worker.start()
    return server, worker, sock


def _drag_row(page, source, dy, *, touch):
    """Press a row away from its links and buttons, move it by dy pixels, release.

    A touch press holds 400 ms first, as a person does on a phone."""
    box = source.bounding_box()
    x, y = box["x"] + box["width"] - 12, box["y"] + box["height"] / 2
    kind = "touch" if touch else "mouse"
    handle = source.element_handle()
    page.evaluate("""([row, x, y, kind]) => row.dispatchEvent(new PointerEvent('pointerdown',
        {bubbles: true, pointerId: 7, pointerType: kind, isPrimary: true, button: 0, clientX: x, clientY: y}))""",
                  [handle, x, y, kind])
    if touch:
        page.wait_for_timeout(400)
    for step in range(1, 9):
        page.evaluate("""([x, y, kind]) => dispatchEvent(new PointerEvent('pointermove',
            {bubbles: true, pointerId: 7, pointerType: kind, isPrimary: true, clientX: x, clientY: y}))""",
                      [x, y + dy * step / 8, kind])
        page.wait_for_timeout(20)
    hint = page.evaluate("document.querySelector('.is-lifted')?.dataset.hint || ''")
    page.evaluate("""([x, y, kind]) => dispatchEvent(new PointerEvent('pointerup',
        {bubbles: true, pointerId: 7, pointerType: kind, isPrimary: true, button: 0, clientX: x, clientY: y}))""",
                  [x, y + dy, kind])
    return hint


@pytest.mark.parametrize("touch", [False, True], ids=["mouse", "touch-hold"])
def test_drag_the_whole_row(chromium, tmp_path, monkeypatch, touch):
    """Drag a queued row from anywhere on it: the others move aside, a child can't go
    before the task it waits for, and a priority change is announced before the drop."""
    app = _web(tmp_path, monkeypatch, tmp_path, tmp_path / "gates", lang="es").app
    runner = app.state.ctx.runner
    runner.set_overheated(True)
    rows = [_task(k, created=i) for i, k in enumerate(["first", "parent", "child", "last"])]
    rows[2].predecessor_runs = ["parent"]
    rows[0].priority = "high"
    runner.store.save_many(rows)
    server, worker, sock = _serve(app)
    browser, expect = chromium
    size = {"width": 360, "height": 800} if touch else {"width": 1280, "height": 800}
    context = browser.new_context(viewport=size, has_touch=touch, is_mobile=touch)
    try:
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{sock.getsockname()[1]}/tasks")
        queued = page.locator("[data-queue-id]")
        expect(queued).to_have_count(4)
        ids = lambda: queued.evaluate_all("rows => rows.map(r => r.dataset.queueId)")  # noqa: E731
        assert ids() == ["first", "parent", "child", "last"]
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        height = queued.nth(0).bounding_box()["height"]

        # The child can't go above the task it waits for: it comes back, nothing is sent.
        hint = _drag_row(page, queued.nth(2), -2 * height, touch=touch)
        assert "depende" in hint
        expect(page.locator("#queue-error")).to_contain_text("depende")
        assert ids() == ["first", "parent", "child", "last"]
        assert runner.store.get("child").queue_rank is None

        # The parent goes to the top, into the high group, and brings its child along.
        page.reload()
        hint = _drag_row(page, queued.nth(1), -1.2 * height, touch=touch)
        assert "alta" in hint and "Lleva 1" in hint
        expect(queued.first).to_have_attribute("data-queue-id", "parent")
        assert ids() == ["parent", "child", "first", "last"]
        assert runner.store.get("parent").priority == "high"
        visual.ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=visual.ARTIFACTS / f"task-queue-drag-{'touch' if touch else 'mouse'}.png")
    finally:
        context.close()
        server.should_exit = True
        worker.join(timeout=10)
        sock.close()
