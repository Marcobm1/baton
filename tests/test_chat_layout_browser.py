"""Opt-in rendered check (BATON_VISUAL_SMOKE=1): a long conversation list stays in
its own scroll area.

The chat's grid had no row size, so its one row grew to the height of the list.
With more conversations than fit, the composer went below the screen, the list
had nothing to scroll and the welcome text moved as conversations were deleted
(seen on Marco's PC, 2026-11-30).
"""
import os
import socket
from threading import Thread

import pytest
import uvicorn

from baton import web
from baton.config import Settings
import test_chat_browser as visual

chromium = visual.chromium   # the same browser fixture as the chat's visual checks

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "find_codex", lambda: "fake-codex")
    monkeypatch.setattr(web, "catalog", lambda agent: {"gpt-6.2-astra": {"label": "Astra", "efforts": ["low"]}}
                        if agent == "codex" else {})
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="es",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": []})
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{port}", ctx.chat_history
        finally:
            server.should_exit = True
            worker.join(timeout=10)


def _layout(page):
    return page.evaluate("""() => {
        const r = s => document.querySelector(s).getBoundingClientRect();
        const list = document.querySelector('.thread-list');
        return {vh: innerHeight, composer: r('[data-form]').bottom, empty: r('[data-empty]').top,
                listH: list.clientHeight, listSH: list.scrollHeight};
    }""")


@pytest.mark.parametrize("width,height", [(1280, 720), (1920, 1000)])
def test_a_long_list_scrolls_by_itself(chromium, server, width, height):
    browser, expect = chromium
    base, history = server
    ids = [history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch",
                                 title=f"Conversación de prueba {i}")["id"] for i in range(3)]
    context = browser.new_context(viewport={"width": width, "height": height})
    try:
        page = context.new_page()
        assert page.goto(f"{base}/chat?agent=codex").ok
        expect(page.locator(".thread-item")).to_have_count(3)
        few = _layout(page)
        ids += [history.create_thread(agent="codex", model="gpt-6.2-astra", effort="low", folder_key="scratch",
                                      title=f"Conversación de prueba {i}")["id"] for i in range(3, 60)]
        page.reload()
        expect(page.locator(".thread-item")).to_have_count(60)
        many = _layout(page)
        # The composer stays on screen and the welcome text stays where it was.
        assert many["composer"] <= many["vh"] + 1, many
        assert abs(many["empty"] - few["empty"]) <= 1, (few, many)
        # The list scrolls inside its own area.
        assert many["listSH"] > many["listH"] and many["listH"] < many["vh"]
        page.locator(".thread-list").hover()
        page.mouse.wheel(0, 2000)
        page.wait_for_function("document.querySelector('.thread-list').scrollTop > 0")
    finally:
        context.close()
