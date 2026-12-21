"""HX-12: a chat that asks for a permission or an answer is in "Needs you", on the Chat link."""

from __future__ import annotations

import re
import time

import pytest

import test_chat_browser as visual
import test_gn112_needs_you as needs
from baton import chat_approvals, i18n
from baton.agent_chat import Permission
from test_chat_layout_browser import chromium, server  # noqa: F401
from test_chat_mode_switch import _start, env  # noqa: F401

SECRET = "rm -rf C:/secret"


def _ask(env, tid, pid="p1", kind="permission", expires=600):  # noqa: F811
    chat = env["app"].state.agent_chats.for_thread(tid)
    chat.pending[pid] = Permission(id=pid, rpc_id=1, allow="once", deny="no", expires=time.time() + expires)
    chat.emit(kind, id=pid, title=SECRET)
    return chat


def _counts(page):
    return dict(re.findall(r'nav-badge needs-badge" data-needs-badge="(\w+)"[^>]*>(\d+)<', page))


def test_a_waiting_chat_is_an_item_until_it_is_answered(env):  # noqa: F811
    client, headers = env["client"], env["headers"]
    tid = _start(env)["thread_id"]
    client.patch(f"/api/chat-threads/{tid}", json={"title": "Arreglar la ruta"}, headers=headers)
    chat = _ask(env, tid)
    _ask(env, tid, "old", expires=-1)                              # expired: nothing to answer any more
    data = client.get("/api/needs").json()
    assert data["keys"] == [f"chat-{tid}:ask-p1"]
    [item] = data["items"]
    assert set(item) == {"key", "href", "title"} and item["title"] == "Permission: Arreglar la ruta"
    assert item["href"].startswith(f"/approvals/{chat.id}/p1?") and SECRET not in str(data)

    page = client.get("/quotas").text
    assert _counts(page) == {"chat": "1", "tasks": "0"}
    assert page.count('aria-label="Chat, Needs you: 1"') >= 1 and 'aria-label="Tasks"' in page

    chat.pending.pop("p1")                                         # answered here or on Telegram
    assert client.get("/api/needs").json()["keys"] == []
    _ask(env, tid, "q1", kind="question")
    assert client.get("/api/needs").json()["items"][0]["title"].startswith("Question: ")


def test_a_key_never_breaks_the_list_and_a_chat_without_a_name_has_one(env):  # noqa: F811
    tid = _start(env)["thread_id"]
    _ask(env, tid, "a b\tc")
    chats = env["app"].state.agent_chats.open_chats()
    labels = {"approval": "Permission", "question": "Question"}
    [item] = chat_approvals.needs_items(chats, lambda ids: {}, labels)
    assert item["key"] == f"chat-{tid}:ask-a_b_c" and item["title"] == "Permission: OpenCode"
    assert chat_approvals.needs_items([], lambda ids: pytest.fail("no chat, no read"), labels) == []


@pytest.mark.skipif(visual.os.environ.get("BATON_VISUAL_SMOKE") != "1", reason="browser")
def test_the_badge_the_toast_and_the_open_conversation(chromium, server):  # noqa: F811
    """The list is served by hand: what is tested is where it counts and when it stays quiet."""
    browser, expect = chromium
    url, history = server
    tid = history.create_thread(agent="codex", folder_key="scratch", title="Una")["id"]
    waiting: list[dict] = []
    context = browser.new_context(viewport={"width": 390, "height": 800})
    try:
        page = context.new_page()
        page.route("**/api/needs", lambda r: r.fulfill(
            json={"keys": [x["key"] for x in waiting], "items": waiting}))

        def poll():
            page.evaluate("document.dispatchEvent(new CustomEvent('huo:change', {detail: 'approvals'}))")

        assert page.goto(url + "/quotas").ok
        chat, tasks = (page.locator(f".tab-bar [data-needs-badge={k}]") for k in ("chat", "tasks"))
        expect(chat).to_be_hidden()
        page.wait_for_timeout(300)
        waiting.append({"key": f"chat-{tid}:ask-1", "title": "Permiso: Una", "href": f"/chat?agent=codex&thread={tid}"})
        poll()
        expect(chat).to_have_text("1")
        expect(tasks).to_be_hidden()
        expect(page.get_by_text("Permiso: Una")).to_be_visible()
        assert page.title().startswith("(1) ")

        # In that conversation the question is on screen: it does not count there.
        assert page.goto(f"{url}/chat?agent=codex&thread={tid}").ok
        page.wait_for_function("window.HuoNeeds && window.HuoViewing")
        poll()
        page.wait_for_timeout(400)
        assert page.evaluate("HuoNeeds.unseen()") == 0
        assert page.get_by_text("Permiso: Una").count() == 0
        page.evaluate("HuoNeeds.viewing('')")
        assert page.evaluate("HuoNeeds.unseen()") == 1
    finally:
        context.close()


def test_strings_and_fixture():
    assert needs.PR and all(i18n.strings(x)["needs_ask_approval"] for x in ("en", "es"))
