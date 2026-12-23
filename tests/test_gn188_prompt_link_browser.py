"""Opt-in rendered check of GN-168 in /chat (BATON_VISUAL_SMOKE=1): a prompt link
(`/chat?agent=local&prompt=…`) fills the box and shows the note, sends nothing, and leaves the
permission mode (the local harness switch) as it was."""
import os
import socket
from threading import Thread
from urllib.parse import quote

import pytest
import uvicorn

from baton import web
from baton.config import Settings
import test_chat_browser as visual

chromium = visual.chromium

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

PROMPT = "Explain why the nightly job failed"
MODEL = {"id": "fake-model", "name": "Fake model", "status": "running", "family_key": "fake", "ctx": 4096,
         "abliterated": False, "uses_gpu": False, "notice": ""}


@pytest.fixture
def local_server(tmp_path, monkeypatch):
    # One local model, so the page is a usable local chat; no other agent matters here.
    app = web.create_app(Settings(data_dir=tmp_path / "data", self_update=False, lang="en",
                                  chat_scratch=str(tmp_path / "scratch")))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx.models, "overview", lambda lang: {"models": [MODEL], "groups": []})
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
def test_prompt_link_fills_the_box_and_sends_nothing(chromium, local_server, layout, width, height):
    browser, expect = chromium
    mobile = layout == "mobile"
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile)
    try:
        page = context.new_page()
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.method != "GET" else None)
        assert page.goto(f"{local_server}/chat?agent=local&prompt={quote(PROMPT)}").ok

        expect(page.locator("[data-text]")).to_have_value(PROMPT)
        note = page.locator(".linked-prompt-note")
        expect(note).to_have_count(1)
        expect(note).to_be_visible()
        expect(note).to_contain_text("nothing has been sent")

        # Nothing was sent: no conversation turn, no write request, and the box still holds the text.
        page.wait_for_timeout(500)
        expect(page.locator(".msg-user")).to_have_count(0)
        assert posts == []
        expect(page.locator("[data-text]")).to_have_value(PROMPT)

        # The permission mode is untouched: the harness switch keeps its default (off).
        expect(page.locator('[data-harness-mode][value="off"]')).to_be_checked()
        expect(page.locator('[data-harness-mode][value="on"]')).not_to_be_checked()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    finally:
        context.close()
