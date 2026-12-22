"""HX-92: a denial with a note also in Codex, whose answer has no room for one."""

from __future__ import annotations

from types import SimpleNamespace

from hx92_page import huo, new_page, shots  # noqa: F401
from test_agents_phase2 import _events, _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium  # noqa: F401

NOTE = "not there, use the test database"


def _asked(huo, text="run echo hola"):  # noqa: F811
    app, client, headers = huo
    chat = app.state.agent_chats.get(_start(huo, "codex"))
    assert client.post(f"/api/agents/{chat.id}/prompt", headers=headers, json={"text": text}).status_code == 202
    _wait(lambda: chat.pending)
    order, request, respond = [], chat.client.request, chat.client.respond
    chat.client.request = lambda method, params, *a: (order.append((method, params)), request(method, params, *a))[1]
    chat.client.respond = lambda rid, result: (order.append(("answer", result)), respond(rid, result))[1]
    return chat, order


def _deny(huo, chat, **more):  # noqa: F811
    r = huo[1].post(f"/api/agents/{chat.id}/permission", headers=huo[2], json={"id": next(iter(chat.pending)), "allow": False, **more})
    assert r.status_code == 200, r.text
    _wait(lambda: not chat.busy)


def test_the_note_goes_into_the_turn_that_asked(huo):  # noqa: F811
    chat, order = _asked(huo)
    _deny(huo, chat, note=f"  {NOTE}\n")
    # In the turn before the answer lets it go on, so that its next step has read it.
    assert [name for name, _ in order[:2]] == ["turn/steer", "answer"] and order[1][1] == {"decision": "decline"}
    assert order[0][1]["input"][0]["text"].endswith(f"The user's note: {NOTE}") and order[0][1]["threadId"] == chat.session_id
    done = next(e for e in _events(huo[1], chat.id) if e["type"] == "permission_done")
    assert (done["outcome"], done["note"]) == ("denied", NOTE)
    assert [e for e in chat.events if e["type"] == "user"][1:] == []                # it is no message of its own


def test_a_turn_that_does_not_take_it_leaves_it_for_the_next(huo):  # noqa: F811
    chat, order = _asked(huo)
    chat.steer = lambda *a: False
    _deny(huo, chat, note=NOTE)
    _wait(lambda: len([e for e in chat.events if e["type"] == "user"]) == 2 and not chat.busy)
    said = [e for e in chat.events if e["type"] == "user"][1]
    assert said["note"] == NOTE and "The user denied" in said["text"]


def test_without_a_note_nothing_changes(huo):  # noqa: F811
    chat, order = _asked(huo)
    _deny(huo, chat)
    assert order == [("answer", {"decision": "decline"})]
    assert "note" not in next(e for e in chat.events if e["type"] == "permission_done")


def test_a_subagent_s_note_goes_to_it(huo):  # noqa: F811
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "codex"))
    sent = []
    chat.client = SimpleNamespace(request=lambda method, params, timeout: sent.append(params), close=lambda: None)
    chat.busy, chat._turn_id, chat.helpers["child"] = True, "t1", {"turn_id": "t2"}
    try:
        assert chat.steer("x", "child") and (sent[0]["threadId"], sent[0]["expectedTurnId"]) == ("child", "t2")
        assert not chat.steer("x", "gone") and chat.steer("x") and sent[1]["expectedTurnId"] == "t1"
    finally:
        chat.busy = False


@browser_only
def test_it_on_the_page(chromium, huo):  # noqa: F811
    browser, expect = chromium
    with chat_site(huo[0]) as base:
        page = new_page(browser, base, "/chat?agent=codex")
        page.locator("[data-text]").fill("run echo hola")
        page.keyboard.press("Enter")
        card = page.locator(".ag-perm")
        card.get_by_role("button", name="Deny with a note…").click()
        page.keyboard.type(NOTE)
        shots(page, "codex-deny-note")
        card.get_by_role("button", name="Deny and send note").click()
        expect(card.locator(".ag-outcome")).to_contain_text(NOTE)
        expect(card.locator("textarea")).to_have_count(0)
        shots(page, "codex-denied")
        assert page.errors == []
        page.context.close()
