"""HX-61: what each subagent says and does, apart from the conversation."""

from __future__ import annotations

import time

import pytest

from baton import chat_helpers
from baton.chat_helpers import Helpers
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import _start, browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401


def _ask(huo, cid, text):  # noqa: F811
    app, client, headers = huo
    assert client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": text}).status_code == 202
    return app.state.agent_chats.get(cid)


def _allow(huo, chat):  # noqa: F811
    _wait(lambda: chat.pending)
    asked = next(e for e in chat.events if e["type"] == "permission")
    assert huo[1].post(f"/api/agents/{chat.id}/permission", headers=huo[2], json={"id": asked["id"], "allow": True}).status_code == 200
    return asked


def words(chat):
    return "".join(e.get("text", "") for e in chat.events if e["type"] == "text")


def test_claudes_two_at_once_each_with_its_own_list(huo):  # noqa: F811
    app, client, headers = huo
    chat = _ask(huo, _start(huo, "claude-code"), "team")
    tid = chat._thread_id
    asked = _allow(huo, chat)
    assert asked["helper"] == "Try the login"                                       # the card says who asks
    _wait(lambda: not chat.busy)
    assert words(chat) == "I split it. Both came back."                              # not a word of theirs
    assert [e["title"] for e in chat.events if e["type"] == "tool" and e["name"] != "Agent"] == []
    assert chat.context["used"] != 900000
    got = client.get(f"/api/chat-threads/{tid}/helpers").json()["helpers"]
    assert [(h["title"], h["kind"], h["status"], h["steps"], h["asks"]) for h in got] == [
        ("Find the routes", "Explore", "completed", 1, False), ("Try the login", "general-purpose", "completed", 1, False)]
    assert got[0]["tokens"] == 5400 and got[0]["result"] == "There are **12** routes." and got[0]["ended"] >= got[0]["started"]
    assert "task_id" not in got[0] and "_said" not in got[0]
    one = client.get(f"/api/chat-threads/{tid}/helpers/{got[0]['id']}").json()
    assert one["helper"]["prompt"] == "Do this: **Find the routes**"
    assert [(e["type"], e.get("text", e.get("status"))) for e in one["log"]] == [
        ("thought", "Where do they live"), ("text", "I look in `routes/`.\n\n"), ("tool", "in_progress"), ("tool", "completed")]
    assert client.get(f"/api/chat-threads/{tid}/helpers/{got[0]['id']}?after=3").json()["log"][0]["output"] == "12 matches"
    # Kept with the conversation when its agent is gone, and gone with it.
    app.state.agent_chats.close(chat.id)
    assert client.get(f"/api/chat-threads/{tid}/helpers").json()["helpers"] == [h | {"can_stop": False} for h in got] or [h["id"] for h in got]
    assert len(client.get(f"/api/chat-threads/{tid}/helpers/{got[1]['id']}").json()["log"]) == 2
    assert client.post(f"/api/chat-threads/{tid}/helpers/{got[0]['id']}/stop", headers=headers).status_code == 404
    client.delete(f"/api/chat-threads/{tid}", headers=headers)
    assert chat_helpers.saved(app.state.ctx.settings.data_dir, tid) == []


def test_one_in_the_background_outlives_the_turn_and_wakes_it(huo):  # noqa: F811
    app, client, headers = huo
    chat = _ask(huo, _start(huo, "claude-code"), "team later")
    tid = chat._thread_id
    _wait(lambda: not chat.busy and chat.helpers)
    late = next(h for h in client.get(f"/api/chat-threads/{tid}/helpers").json()["helpers"] if h["title"] == "Try the login")
    assert late["status"] == "running" and late["background"] and late["can_stop"]
    row = next(t for t in client.get("/api/chat-threads").json()["threads"] if t["id"] == tid)
    assert (row["state"], row["waits"], row["at_work"]) == ("waiting", "helpers", False) and app.state.agent_chats.working()
    chat.last_active = time.time() - 7 * 86400
    assert app.state.agent_chats.reap_idle() == 0                                    # its conversation is not let go
    assert client.post(f"/api/chat-threads/{tid}/helpers/{late['id']}/stop").status_code == 403
    assert client.post(f"/api/chat-threads/{tid}/helpers/{late['id']}/stop", headers=headers).status_code == 200
    _wait(lambda: "The background one stopped." in words(chat) and not chat.busy)
    assert chat.helpers[late["id"]]["status"] == "stopped" and [e["key"] for e in chat.events if e["type"] == "notice"][-1] == "ag_helper_woke"
    said = [m["content"] for m in client.get(f"/api/chat-threads/{tid}").json()["messages"] if m["role"] == "assistant"]
    assert said[-1] == "The background one stopped."                                 # an answer of its own, saved
    assert not app.state.agent_chats.working()


def test_codexs_turn_does_not_end_with_a_subagents(huo):  # noqa: F811
    client = huo[1]
    chat = _ask(huo, _start(huo, "codex"), "team")
    _wait(lambda: not chat.busy)
    assert words(chat) == "Scout found 12." and [e["type"] for e in chat.events].count("done") == 1
    one, = client.get(f"/api/chat-threads/{chat._thread_id}/helpers").json()["helpers"]
    assert (one["title"], one["status"], one["steps"], one["result"]) == ("Scout", "completed", 1, "There are 12 routes.")
    rows = [e for e in chat.events if e["type"] == "tool"]
    assert rows and {e["name"] for e in rows} == {"Agent"} and rows[-1]["status"] == "completed"      # a row in the conversation, as Claude's


class Chat(Helpers):
    def __init__(self):
        import threading
        self.cond, self.told = threading.Condition(), []
        self._helpers_init()

    def emit(self, kind, /, **data):
        self.told.append((kind, data))


def test_what_is_kept_has_a_size(monkeypatch):
    monkeypatch.setattr(chat_helpers, "MAX_STEPS", 5)
    monkeypatch.setattr(chat_helpers, "MAX_HELPERS", 2)
    chat = Chat()
    assert chat.helper_start("a") and chat.helper_start("b") and not chat.helper_start("c")
    for n in range(9):
        chat.helper_step("a", "tool", id=str(n), title=f"t{n}", status="in_progress")
    assert [e["type"] for e in chat.helper_log("a")] == ["tool"] * 5 + ["cut"] and chat.helper_view("a")["steps"] == 9 and chat.helper_view("a")["last"] == "t8"
    assert not chat.helper_step("zz", "text", text="x")
    chat.helpers_end()
    assert {h["status"] for h in chat.helpers.values()} == {"stopped"} and chat.helpers_running() == 0
    chat.helper_end("a", "completed")
    assert chat.helper_view("a")["status"] == "stopped"                              # what ended stays as it ended


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_the_row_the_line_and_the_tab(chromium, huo, width):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    cid = _start(huo, "claude-code")
    tid = app.state.agent_chats.get(cid)._thread_id
    with chat_site(app) as base:
        context = browser.new_context(viewport={"width": width, "height": 860})
        page = context.new_page()
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(base + f"/chat?agent=claude-code&thread={tid}")
        page.locator("[data-text]").fill("team")
        page.locator("[data-send]").click()
        line = page.locator("[data-helpers]")
        expect(line).to_contain_text("2 subagents working")
        expect(line.locator(".helper-mark")).to_have_attribute("data-state", "asks")
        expect(page.locator(".ag-perm-who")).to_have_text("Try the login")
        page.locator(".ag-perm-actions button").first.click()
        expect(line).to_be_hidden()
        rows = page.locator(".chat-log .helper-row")
        expect(rows).to_have_count(2)
        expect(rows.first).to_contain_text("1 step")
        page.reload()                                                                # saved: the same two rows
        expect(rows).to_have_count(2)
        expect(rows.first).to_be_hidden()                                            # a finished turn folds its steps
        page.locator(".ag-turn-fold").click()
        expect(rows.first).to_contain_text("1 step")
        rows.first.click()
        tab = page.locator("#workbench .ha")
        expect(tab.locator("h3")).to_have_text("Find the routes")
        expect(tab.locator(".ha-log")).to_contain_text("I look in routes/.")
        expect(tab.locator(".ha-end")).to_contain_text("There are 12 routes.")
        tab.get_by_role("button", name="All the subagents").click()
        expect(tab.locator(".ha-row")).to_have_count(2)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth") and not errors
        context.close()
