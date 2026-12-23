"""HX-06 in a real browser: two answers read without names, one chosen, and the chat it starts.

The server's part has its own tests (test_hx06_compare.py); here its answers are played by the
page's own requests, so nothing is started."""

from __future__ import annotations

import json

import pytest

from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401

FORM = {"max": 8000, "choices": [
    {"agent": "claude-code", "label": "Claude Code", "models": [{"id": "opus", "label": "Opus"}, {"id": "sonnet", "label": "Sonnet"}]},
    {"agent": "codex", "label": "Codex", "models": [{"id": "gpt-6.2-sol", "label": "Sol"}, {"id": "gpt-6.2-astra", "label": "Astra"}]}]}


@pytest.mark.parametrize("width", [1280, 390])
def test_he_reads_both_and_the_names_come_with_his_choice(chromium, server, width):  # noqa: F811
    browser, expect = chromium
    base, history = server
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch",
                                folder_label="scratch", title="Avisos")["id"]
    for role, text in (("user", "Salen dos avisos."), ("assistant", "Es la cola."), ("user", "¿SQLite o Redis?"), ("assistant", "Redis.")):
        history.append_message(tid, role, text)
    his = [m["id"] for m in history.get_thread(tid)["messages"] if m["role"] == "user"][1]
    asked, state = [], {"reads": 0, "chosen": None}

    def told():
        done = state["reads"] > 1
        sides = [{"letter": "A", "state": "done" if done else "working", "text": "Usa **SQLite**.\n\n<img src=x onerror=window.bad=1>"},
                 {"letter": "B", "state": "done" if done else "working", "text": "Usa **Redis**." if done else ""}]
        if state["chosen"] is not None:
            sides[0] |= {"agent": "claude-code", "label": "Claude Code · Opus", "seconds": 4, "error": ""}
            sides[1] |= {"agent": "codex", "label": "Codex · Astra", "seconds": 5, "error": ""}
        return {"id": "cmp-12345678", "state": "chosen" if state["chosen"] is not None else "ready" if done else "working",
                "question": "¿SQLite o Redis?", "chosen": state["chosen"], "thread": "", "sides": sides, "href": f"/chat?agent=codex&thread={tid}"}

    def play(route):
        path, sent = route.request.url.split("/api/chat-compares")[1], route.request.post_data
        if path == "/form":
            return route.fulfill(json=FORM)
        if sent:
            asked.append((path, json.loads(sent)))
        if path.endswith("/choose"):
            state["chosen"] = json.loads(sent)["side"]
        elif not sent:
            state["reads"] += 1
        route.fulfill(json=told())

    context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
    try:
        page = context.new_page()
        faults: list[str] = []
        page.on("pageerror", lambda e: faults.append(str(e)))
        page.route("**/api/chat-compares**", play)
        page.route("**/api/chat-compares/**", play)
        page.goto(f"{base}/chat?agent=codex&thread={tid}")
        page.locator(".msg-user").nth(1).hover()
        page.locator("[data-msg-compare]").nth(1).click()
        sheet = page.locator("[data-compare].cmp")
        expect(sheet.locator("textarea")).to_have_value("¿SQLite o Redis?")
        # This chat's agent and model first; the other agent beside it.
        assert sheet.locator("select").evaluate_all("all => all.map(s => s.value)") == ["codex", "gpt-6.2-astra", "claude-code", "opus"]
        sheet.locator("[data-compare-start]").click()
        expect(sheet.locator("[data-side=A] h3")).to_be_visible()
        body = asked[0][1]
        assert (body["thread"], body["before"], body["sides"][1]) == (tid, str(his), {"agent": "claude-code", "model": "opus"})
        expect(sheet.locator("[data-side=A] .cmp-text strong")).to_have_text("SQLite")
        assert page.evaluate("window.bad") is None
        expect(sheet.locator("[data-pick=A]")).to_be_enabled()
        for name in ("Claude", "Codex", "Opus", "Astra"):
            assert name not in sheet.inner_text()
        if width < 500:                 # one at a time, with a switch
            expect(sheet.locator("[data-side=B]")).to_be_hidden()
            sheet.locator(".cmp-tabs button").nth(1).click()
        expect(sheet.locator("[data-side=B]")).to_contain_text("Usa Redis.")

        # A stray Esc does not lose two answers.
        page.keyboard.press("Escape")
        expect(sheet.locator(".cmp-foot button")).to_have_count(2)
        sheet.locator(".cmp-foot .btn").first.click()
        expect(sheet).to_be_visible()

        sheet.locator("[data-pick=B]").click()
        expect(sheet.locator("[data-side=B] h3")).to_have_text("Codex · Astra")
        expect(sheet.locator("[data-side=B].is-chosen")).to_be_visible()
        assert asked[-1] == ("/cmp-12345678/choose", {"side": "B"})
        assert not [path for path, _ in asked if path.endswith("/close")]
        expect(sheet.locator("[data-compare-open]")).to_be_focused()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        page.keyboard.press("Escape")
        expect(sheet).to_have_count(0)

        # The chat that a choice started says so, and shows both again.
        history.append_message(tid, "system", "cmp-12345678", meta="compared")
        page.goto(f"{base}/chat?agent=codex&thread={tid}")
        page.locator("[data-compare-saved]").click()
        expect(sheet.locator("[data-side=A] h3")).to_have_text("Claude Code · Opus")
        page.keyboard.press("Escape")

        # "/compare" takes what is in the box as the question.
        page.locator("[data-text]").fill("/compare")
        page.keyboard.press("Enter")
        expect(sheet).to_be_visible()
        assert faults == []
    finally:
        context.close()
