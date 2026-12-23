"""HX-88: links, comments and states in a conversation, and both ends of a long output."""

from __future__ import annotations

from fastapi.testclient import TestClient

from baton.agent_chat import _content
from baton.step_output import clip
from test_ao11_send_now_claude import _kinds, _open, _queue, _running_shell
from test_ao11_send_now_claude import _start as _app
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401


# ------------------------------------------------------------------ the server
def test_a_long_output_keeps_its_end():
    text = "".join(f"line {n}\n" for n in range(9000)) + "FAILED test_x"
    kept = clip(text)
    assert kept.startswith("line 0\n") and kept.endswith("FAILED test_x") and len(kept) < 20_100
    assert f"({len(text) - 20_000} more characters)" in kept and clip("short") == "short" and clip("x" * 20_000) == "x" * 20_000
    assert _content([{"type": "content", "content": {"type": "text", "text": text}}])[0] == text      # whole here: step_output.add() cuts it (HX-94)


def test_a_message_in_a_turn_is_unread_until_the_agent_takes_it(tmp_path, monkeypatch):
    app, _ = _app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        headers, cid, chat = _open(client, app)
        client.post(f"/api/agents/{cid}/prompt", json={"text": "write yes.txt body"}, headers=headers)
        _wait(lambda: bool(chat.pending))
        client.post(f"/api/agents/{cid}/queue/{_queue(client, headers, cid, 'check the tests')}/send", json={}, headers=headers)
        assert [e.get("unread") for e in _kinds(chat, "user")] == [None, True] and not _kinds(chat, "taken")
        client.post(f"/api/agents/{cid}/permission", json={"id": next(iter(chat.pending)), "allow": True}, headers=headers)
        _wait(lambda: not chat.busy)
        assert len(_kinds(chat, "taken")) == 1 and not chat.has_unread()


def test_a_turn_cut_for_the_next_message_says_so(tmp_path, monkeypatch):
    app, _ = _app(tmp_path, monkeypatch, "--old-cli")                      # one that takes nothing in the middle of a turn
    with TestClient(app) as client:
        headers, cid, chat = _open(client, app)
        client.post(f"/api/agents/{cid}/prompt", json={"text": "slow npm run build"}, headers=headers)
        _wait(lambda: _running_shell(chat))
        sent = client.post(f"/api/agents/{cid}/queue/{_queue(client, headers, cid, 'check the tests')}/send", json={}, headers=headers)
        assert sent.json()["outcome"] == "interrupting"
        _wait(lambda: not chat.busy)
        kinds = [e["type"] for e in chat.events if e["type"] in ("cutting", "done", "user")]
        assert kinds == ["user", "cutting", "done", "user", "done"] and not any(e.get("unread") for e in chat.events)


def test_where_a_folder_is(huo, tmp_path):  # noqa: F811
    look = lambda folder: huo[1].get("/api/workbench/path", params={"folder": folder})  # noqa: E731
    assert look("scratch").json() == {"path": str(tmp_path / "scratch")} and look("../etc").status_code == 404


# ------------------------------------------------------------------ the page
SAID = "Look at [the shop](http://localhost:5173/cart) or [the docs](https://example.com/a?b=1).\n\nThe **second** paragraph ``` matters."


def _page(browser, base, tid, **context):
    where = browser.new_context(viewport={"width": 1280, "height": 860}, **context)
    page = where.new_page()
    page.set_default_timeout(8000)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.goto(f"{base}/chat?agent=claude-code&thread={tid}")
    page.locator(".msg-assistant .msg-body").first.wait_for()
    page.locator('[data-mode][value="host"]').evaluate("e => { e.checked = true; e.dispatchEvent(new Event('change', {bubbles: true})); }")      # there is no container here
    return page


@browser_only
def test_what_he_does_with_an_answer(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    history = app.state.ctx.chat_history
    _start(huo, "claude-code")
    tid = history.create_thread(agent="claude-code", model="claude-sonnet-4-6", effort="low", folder_key="scratch", folder_label="scratch", title="Tienda")["id"]
    history.append_message(tid, "user", "¿qué miro? & <b>")
    history.append_message(tid, "assistant", SAID)
    with chat_site(app) as base:
        page = _page(browser, base, tid, permissions=["clipboard-read", "clipboard-write"])
        clipboard = lambda: page.evaluate("navigator.clipboard.readText()")  # noqa: E731
        try:
            menu, answer = page.get_by_role("menu"), page.locator(".msg-assistant").first
            # Each link has its menu.
            answer.get_by_text("the docs").click(button="right")
            expect(menu.get_by_role("menuitem")).to_have_text(["Open in the web view", "Open in the browser", "Copy the link"])
            menu.get_by_text("Copy the link").click()
            page.wait_for_function("navigator.clipboard.readText().then(t => t === 'https://example.com/a?b=1')")
            page.evaluate("window.seen = []; document.addEventListener('huo:web', e => { e.stopImmediatePropagation(); seen.push(e.detail); }, true)")
            answer.get_by_text("the shop").click(button="right")
            menu.get_by_text("Open in the web view").click()
            assert page.evaluate("seen") == ["http://localhost:5173/cart"]
            # As it was written, and back.
            answer.locator("[data-msg-save]").click()
            menu.get_by_text("See the Markdown").click()
            expect(answer.locator(".msg-source")).to_have_text(SAID)
            expect(answer.locator(".msg-body")).to_be_hidden()
            answer.locator("[data-msg-save]").click()
            menu.get_by_role("menuitemcheckbox", name="See the Markdown", checked=True).click()
            expect(answer.locator(".msg-body")).to_be_visible()
            # A link to start from what he sent.
            page.locator(".msg-user").first.hover()
            page.locator("[data-msg-link]").first.click()
            page.wait_for_function("navigator.clipboard.readText().then(t => t.includes('/chat?agent=claude-code&folder=scratch&prompt='))")
            assert clipboard().endswith("prompt=%C2%BFqu%C3%A9+miro%3F+%26+%3Cb%3E")
            # A part of the answer, with what he says of it.
            answer.get_by_text("The second paragraph").evaluate("p => { const r = document.createRange(); r.selectNodeContents(p); getSelection().removeAllRanges(); getSelection().addRange(r); }")
            page.dispatch_event("body", "pointerup")
            page.locator(".pick-bar").get_by_text("Comment").click()
            field = page.locator(".attach-note-edit")
            expect(field).to_be_focused()
            field.fill("why?")
            field.press("Enter")
            chip = page.locator(".attach-note")
            expect(chip).to_contain_text("why?")
            chip.locator(".attach-note-words").click()                          # back to where it was
            expect(answer).to_have_class("msg msg-assistant is-found")
            page.locator("[data-text]").press("Enter")
            sent = page.locator(".msg-user:not(.is-sending)").nth(1)
            expect(sent.locator(".msg-note summary")).to_contain_text("The second paragraph")
            expect(sent).to_contain_text("why?")
            kept = next(m["content"] for m in reversed(history.get_thread(tid)["messages"]) if m["role"] == "user")
            assert kept == "why?\n```cite\nThe second paragraph ''' matters.\n```"
            assert page.errors == []
        finally:
            page.context.close()


@browser_only
def test_his_message_is_there_before_its_agent_starts(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    history = app.state.ctx.chat_history
    _start(huo, "claude-code")
    tid = history.create_thread(agent="claude-code", model="claude-sonnet-4-6", effort="low", folder_key="scratch", folder_label="scratch", title="Uno")["id"]
    history.append_message(tid, "user", "hola")
    history.append_message(tid, "assistant", "dime")
    with chat_site(app) as base:
        page = _page(browser, base, tid)
        try:
            held = []
            page.route("**/api/agents", lambda route: held.append(route))
            box, waiting = page.locator("[data-text]"), page.locator(".msg-user.is-sending")
            box.fill("la <b>segunda</b>")
            box.press("Enter")
            expect(waiting).to_contain_text("la <b>segunda</b>")
            expect(waiting).to_contain_text("Sending…")
            expect(box).to_have_value("la <b>segunda</b>")                       # it is only sent when somebody took it
            held.pop().continue_()
            expect(page.locator(".msg-user")).to_have_count(2)
            expect(waiting).to_have_count(0)
            expect(box).to_have_value("")
            expect(page.locator(".msg-assistant .msg-body")).to_have_count(2)
            page.unroute("**/api/agents")
            page.route("**/prompt", lambda route: route.fulfill(status=500, json={"detail": "it broke"}))
            box.fill("la tercera")
            box.press("Enter")
            expect(page.locator(".chat-log")).to_contain_text("it broke")
            expect(waiting).to_have_count(0)
            expect(box).to_have_value("la tercera")
            assert page.errors == []
        finally:
            page.context.close()
