"""Opt-in rendered check of CH-13, messages while a local model works (BATON_VISUAL_SMOKE=1)."""
import os
from http.server import ThreadingHTTPServer
import socket
import time
from threading import Event, Thread

import pytest
import uvicorn

import test_chat_browser as visual
import test_local_harness
from baton import github, models, web
from baton.config import Settings
from test_chat_browser import ARTIFACTS, contrast_failures
from test_local_harness import _start_fake_tool_llm
from test_models import model_item, write_config

pytestmark = pytest.mark.skipif(
    os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="Set BATON_VISUAL_SMOKE=1 to run chat visual checks"
)

GO = Event()
chromium = visual.chromium   # the same browser fixture as the chat's visual checks


def _script(call_num, body):
    """Answers what it was last told. "slow" makes it think for two seconds, "held" until the test says so;
    "tool" makes it ask for a calculation first."""
    last = body["messages"][-1]
    said = last["content"] if isinstance(last.get("content"), str) else ""
    if last["role"] == "user" and said.startswith("slow"):
        time.sleep(2)
    if last["role"] == "user" and said.startswith("held"):
        GO.wait(60)
    if last["role"] == "user" and "tool" in said:
        return [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": f"c{call_num}", "type": "function",
                 "function": {"name": "calculate", "arguments": '{"expression": "6 * 7"}'}}]}}]}]
    return [{"choices": [{"delta": {"content": f"answer to: {said or last['role']}"}}]}]


@pytest.fixture
def queue_server(tmp_path, monkeypatch):
    # Like llama-server, it answers /health while it is still busy with a stopped answer.
    monkeypatch.setattr(test_local_harness, "HTTPServer", ThreadingHTTPServer)
    llm, port, recorded = _start_fake_tool_llm(_script)

    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(models, "_is_llama_server", lambda proc: True)
    # This fixture supplies the running state. It needs no host TCP inventory.
    monkeypatch.setattr(models, "_listener", lambda p: models.psutil.Process() if p == port else None)
    write_config(tmp_path, [model_item(tmp_path, "qwen", port=port)])
    app = web.create_app(Settings(data_dir=tmp_path, lang="es", self_update=False))
    ctx = app.state.ctx
    overview = ctx.models.overview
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


def _page(browser, base, layout, theme):
    mobile = layout == "mobile"
    width, height = (390, 844) if mobile else (1280, 900)
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=mobile,
                                  has_touch=mobile, color_scheme=theme, reduced_motion="reduce")
    page = context.new_page()
    page.add_init_script("localStorage.setItem('baton-chat-agent', 'local');")
    assert page.goto(f"{base}/chat?agent=local").ok
    return context, page


def _tools_on(page):
    page.locator('[data-cc-chip="mode"]').click()
    page.locator(".cc-pop-mode").nth(1).click()


@pytest.mark.parametrize("layout,theme", [("desktop", "light"), ("mobile", "dark")])
def test_send_now_joins_the_running_loop(chromium, queue_server, layout, theme):
    browser, expect = chromium
    base, recorded = queue_server
    context, page = _page(browser, base, layout, theme)
    try:
        _tools_on(page)
        composer, send = page.locator("[data-text]"), page.locator("[data-send]")
        GO.clear()
        # On the desktop he presses "Send now" before the answer has said its number, on the phone after.
        early, waits = layout == "desktop", []
        page.route("**/harness", lambda route: waits.append(route) if early else route.continue_())
        composer.fill("held tool: what is 6*7?")
        composer.press("Control+Enter")
        expect(send).to_have_attribute("aria-label", "Parar")
        composer.fill("Answer in one word.")
        expect(send).to_have_attribute("aria-label", "Poner en cola")
        composer.press("Control+Enter")
        item = page.locator(".cc-queue-item")
        expect(item).to_contain_text("Answer in one word.")
        expect(composer).to_have_value("")
        failures = contrast_failures(page, "queue")
        ARTIFACTS.mkdir(exist_ok=True)
        page.screenshot(path=ARTIFACTS / f"local-queue-{layout}-{theme}.png", animations="disabled")
        # The page saves the turn when it ends: a reload before that would find nothing.
        with page.expect_response(lambda r: r.url.endswith("/messages") and r.request.method == "POST"):
            with page.expect_response(lambda r: r.url.endswith("/steer")) as told:
                item.get_by_role("button", name="Enviar ahora").click()
                expect(page.locator(".cc-queue-item.is-steering")).to_contain_text("Entra en la siguiente ronda")
                if early:
                    waits.pop().continue_()
            assert told.value.ok
            GO.set()                                    # the server has it: now the first round may end
            # The turn went on: his message sits between the two parts of the answer.
            expect(page.locator(".msg-assistant .msg-body").last).to_have_text("answer to: Answer in one word.",
                                                                              timeout=15_000)
        expect(page.locator(".cc-queue")).to_be_hidden()
        users = page.locator(".msg-user .msg-body")
        expect(users).to_have_count(2)
        expect(users.nth(1)).to_have_text("Answer in one word.")
        assert len(recorded) == 2                       # one turn, two rounds; nothing sent twice
        assert recorded[1]["messages"][-1] == {"role": "user", "content": "Answer in one word."}
        # Saved as the page shows it.
        page.reload()
        expect(page.locator(".msg-user .msg-body")).to_have_count(2)
        assert not failures, failures
    finally:
        GO.set()
        context.close()


def test_the_queue_follows_the_turn_and_holds_after_stop(chromium, queue_server):
    browser, expect = chromium
    base, recorded = queue_server
    context, page = _page(browser, base, "desktop", "dark")
    try:
        composer, send = page.locator("[data-text]"), page.locator("[data-send]")
        # Tools off: when the answer ends, the next message is sent by itself.
        composer.fill("slow one")
        composer.press("Control+Enter")
        composer.fill("second")
        composer.press("Control+Enter")
        expect(page.locator(".msg-assistant .msg-body").last).to_have_text("answer to: second", timeout=15_000)
        assert [b["messages"][-1]["content"] for b in recorded] == ["slow one", "second"]

        # Stop holds what is waiting; nothing goes by itself.
        composer.fill("slow two")
        composer.press("Control+Enter")
        composer.fill("third")
        composer.press("Control+Enter")
        expect(send).to_have_attribute("aria-label", "Parar")
        send.click()
        held = page.locator(".cc-queue.is-held")
        expect(held).to_contain_text("En espera")
        page.wait_for_timeout(2500)
        assert len(recorded) == 3
        # Send now on a held message sends it.
        held.get_by_role("button", name="Enviar ahora").click()
        expect(page.locator(".msg-assistant .msg-body").last).to_have_text("answer to: third", timeout=15_000)
        expect(page.locator(".cc-queue")).to_be_hidden()

        # Without tools, Send now stops the answer and sends this one.
        composer.fill("slow three")
        composer.press("Control+Enter")
        composer.fill("fourth")
        composer.press("Control+Enter")
        page.locator(".cc-queue-item").get_by_role("button", name="Enviar ahora").click()
        expect(page.locator(".msg-assistant .msg-body").last).to_have_text("answer to: fourth", timeout=15_000)
        expect(page.locator(".cc-queue")).to_be_hidden()
    finally:
        context.close()
