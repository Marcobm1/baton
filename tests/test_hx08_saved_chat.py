"""HX-08: a saved conversation is read even when its agent cannot be used now."""

from __future__ import annotations

import socket
import time
from threading import Thread

import pytest
import uvicorn
from fastapi.testclient import TestClient

from baton import web
from test_agents_phase2 import _make_app
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)


@pytest.fixture
def no_models(tmp_path, monkeypatch):
    """Codex is installed and lists no models; Claude Code works."""
    app, _ = _make_app(tmp_path, monkeypatch)
    monkeypatch.setattr(web, "catalog", lambda agent: {"claude-opus-4-6": {"label": "Opus", "efforts": []}} if agent == "claude-code" else {})
    history = app.state.ctx.chat_history
    tid = history.create_thread(agent="codex", model="gpt-6.2-sol", effort="", folder_key="scratch", folder_label="scratch", title="Avisos")["id"]
    history.append_message(tid, "user", "Salen <b>dos</b> avisos.")
    history.append_message(tid, "system", "sess-1", meta="fork-session")
    history.append_message(tid, "assistant", "Es la **cola**.\n\n<img src=x onerror=window.bad=1>", tools=[{"id": "1"}, {"id": "2"}])
    return app, history, tid


def test_the_page_has_the_conversation_and_no_box_to_write(no_models):
    app, history, tid = no_models
    with TestClient(app) as client:
        page = client.get(f"/chat?agent=codex&thread={tid}").text
        assert "data-saved-thread" in page and "chat-saved.js" in page and "data-form" not in page
        assert 'data-saved-continue="claude-code"' in page and "You can read the conversation" in page
        bare = client.get("/chat?agent=codex").text
        assert "data-saved-thread" not in bare and "chat-saved.js" in bare and 'data-empty-state="chat-setup"' in bare
        empty = history.create_thread(agent="codex", folder_key="scratch", folder_label="scratch")["id"]
        assert "data-saved-thread" not in client.get(f"/chat?agent=codex&thread={empty}").text


@pytest.mark.parametrize("width", [1280, 390])
def test_he_reads_it_and_goes_on_in_another_agent(chromium, no_models, width):  # noqa: F811
    browser, expect = chromium
    app, history, tid = no_models
    web_server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        worker = Thread(target=web_server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        context = browser.new_context(viewport={"width": width, "height": 860}, extra_http_headers={})
        try:
            page = context.new_page()
            faults: list[str] = []
            page.on("pageerror", lambda e: faults.append(str(e)))
            time.sleep(.2)
            page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}/chat?agent=codex&thread={tid}")
            expect(page.locator(".msg-user .msg-body")).to_have_text("Salen <b>dos</b> avisos.")
            expect(page.locator(".msg-assistant strong")).to_have_text("cola")
            expect(page.locator(".msg")).to_have_count(2)
            expect(page.locator(".msg-assistant")).to_contain_text("2 steps")
            assert page.evaluate("window.bad") is None and page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            expect(page.locator("[data-thread-list] .thread-item")).not_to_have_count(0)      # HX-93: the list, with no box to start it
            page.locator('[data-saved-continue="claude-code"]').click()
            page.wait_for_url("**/chat?agent=claude-code&thread=*")
            expect(page.locator("[data-form]")).to_be_visible()
            assert faults == []
        finally:
            context.close()
            web_server.should_exit = True
            worker.join(timeout=10)
    assert history.get_thread(tid)["messages"][-1]["meta"] == "continued-to"
