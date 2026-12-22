"""HX-92: what goes into the box and how: long messages, a long paste as text, an upload that failed."""

from __future__ import annotations

import sys

import pytest

from baton import agent_chat
from hx92_page import huo, new_page, shots  # noqa: F401
from test_agents_chat import FAKE_ACP
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium  # noqa: F401
from test_work_folders import env  # noqa: F401
from test_work_folders import start as _acp

LONG = "".join(f"línea {n} con \"comillas\" & | > %PATH%\n" for n in range(3000))[:agent_chat.MAX_PROMPT_CHARS - 4].strip() + " fin"


# ------------------------------------------------------------------ long messages (a1)
def _whole(client, headers, chat):
    """The longest message reaches its agent whole, and not in its command line: Windows takes 32,767 characters there."""
    heard = []
    send = chat.client._send if hasattr(chat.client, "_send") else chat.client.send
    setattr(chat.client, "_send" if hasattr(chat.client, "_send") else "send", lambda message, *more: (heard.append(str(message)), send(message, *more))[1])
    assert client.post(f"/api/agents/{chat.id}/prompt", json={"text": LONG}, headers=headers).status_code == 202
    _wait(lambda: not chat.busy)
    assert any(repr(LONG[-200:])[1:-1] in one and repr(LONG[:200])[1:-1] in one for one in heard)
    assert "línea 2999" not in " ".join(map(str, chat.client.proc.args)) and len(" ".join(map(str, chat.client.proc.args))) < 32_767
    assert chat.alive and "error" not in [e["type"] for e in chat.events]
    saved = client.get(f"/api/chat-threads/{chat._thread_id}").json()["messages"]
    assert saved[0]["content"] == LONG


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_claude_and_codex_read_a_long_message_from_their_stdin(huo, agent):  # noqa: F811
    app, client, headers = huo
    chat = app.state.agent_chats.get(_start(huo, agent))
    assert len(LONG) > 115_000
    _whole(client, headers, chat)


@pytest.mark.parametrize("agent,model", [("opencode", "local-inkling/inkling-2-mini"), ("gemini", "gemini-4-neon")])
def test_opencode_and_gemini_too(env, monkeypatch, agent, model):  # noqa: F811
    if agent == "gemini":
        from test_gemini import CATALOG
        from baton import web
        monkeypatch.setattr(web, "find_agy", lambda: "agy")
        monkeypatch.setattr(web, "catalog", lambda which: CATALOG if which == "gemini" else {})
        env["app"].state.agent_chats.gemini_command = lambda: [sys.executable, str(FAKE_ACP), "--gemini"]
    made = _acp(env, agent=agent, model=model, mode="host")
    assert made.status_code == 200, made.text
    chat = env["app"].state.agent_chats.get(made.json()["id"])
    assert chat.client.proc.args[0] == sys.executable                    # the pretend one, never his
    _whole(env["client"], env["headers"], chat)


def test_no_test_can_start_his_own_agents():
    from baton import chat_claude, chat_codex
    assert agent_chat.opencode_command() is None and agent_chat.agy_command() is None
    assert chat_claude.claude_chat_command("m") is None and chat_codex.codex_chat_command() is None


# ------------------------------------------------------------------ the box
PASTE = """([text, plain]) => {
  const box = document.querySelector("[data-text]");
  box.focus();
  if (plain) box.dispatchEvent(new KeyboardEvent("keydown", {key: "V", code: "KeyV", ctrlKey: true, shiftKey: true, bubbles: true}));
  const data = new DataTransfer();
  data.setData("text/plain", text);
  const paste = new ClipboardEvent("paste", {clipboardData: data, bubbles: true, cancelable: true});
  return box.dispatchEvent(paste);
}"""


@browser_only
def test_a_long_paste_as_text_and_an_upload_again(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    with chat_site(app) as base:
        page = new_page(browser, base, "/chat?agent=claude-code", permissions=["clipboard-read", "clipboard-write"])
        try:
            box, chips = page.locator("[data-text]"), page.locator("[data-attach-bar] .attach-doc")
            long = "a line of a log\n" * 900
            assert page.evaluate(PASTE, [long, False]) is False                        # it became a chip
            expect(chips).to_have_count(1)
            chips.locator(".attach-rm").click()
            page.evaluate("text => navigator.clipboard.writeText(text)", long)
            box.press("Control+Shift+V")                                                # the browser's own paste
            page.wait_for_function("n => document.querySelector('[data-text]').value.length >= n - 1", arg=len(long))
            expect(chips).to_have_count(0)
            box.fill("")
            assert page.evaluate(PASTE, [long, True]) is True

            # One that is read here, and one that goes as it is, while nobody answers.
            page.route("**/api/chat-documents", lambda route: route.abort())
            page.route("**/api/chat-files?**", lambda route: route.abort())
            page.locator("[data-attach-input]").set_input_files([
                {"name": "notas.txt", "mimeType": "text/plain", "buffer": b"hola"},
                {"name": "datos.bin", "mimeType": "application/octet-stream", "buffer": b"\x00\x01" * 5_000_000}])
            expect(chips).to_have_count(2)
            expect(chips.first).to_contain_text("The connection was cut.")
            expect(chips.last).to_contain_text("The connection was cut.")
            shots(page, "upload-again")
            page.unroute("**/api/chat-documents")
            page.unroute("**/api/chat-files?**")
            chips.first.get_by_role("button", name="Try again").press("Enter")
            expect(chips.first).to_contain_text("tokens")
            expect(chips.last).to_contain_text("The connection was cut.")
            page.evaluate("dispatchEvent(new Event('online'))")                         # the other goes by itself
            expect(chips.last).to_contain_text("9.5 MB")
            expect(page.locator(".attach-doc.is-error")).to_have_count(0)
            # What will never go is only said.
            page.route("**/api/chat-files?**", lambda route: route.fulfill(status=400, json={"detail": "The file is larger than 50 MB."}))
            page.locator("[data-attach-input]").set_input_files([{"name": "enorme.bin", "mimeType": "application/octet-stream", "buffer": b"\x00\x01" * 5_000_000}])
            expect(chips.last).to_contain_text("larger than 50 MB")
            expect(chips.last.get_by_role("button", name="Try again")).to_have_count(0)
            assert page.errors == []
        finally:
            page.context.close()
