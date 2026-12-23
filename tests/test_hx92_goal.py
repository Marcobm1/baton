"""HX-92: a goal he pauses, or that stopped before it was met, and goes on with."""

from __future__ import annotations

import pytest

from baton import chat_goal
from hx92_page import huo, new_page, shots  # noqa: F401
from test_agents_phase2 import _events, _wait
from test_chat_goal import automatic, ended, goal, new_chat
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium  # noqa: F401
from test_work_folders import env  # noqa: F401


def _tell(client, headers, cid, what, status=200):
    r = client.post(f"/api/agents/{cid}/goal/{what}", headers=headers)
    assert r.status_code == status, r.text
    return r.json()


def _allow(client, headers, cid, chat):
    _wait(lambda: chat.pending)
    client.post(f"/api/agents/{cid}/permission", json={"id": next(iter(chat.pending)), "allow": True}, headers=headers)


def _saved(client, tid):
    return client.get(f"/api/chat-threads/{tid}").json()


def test_what_is_kept_of_a_goal():
    goal_ = {"objective": "x", "max": 3, "used": 2, "state": "paused", "reason": "", "detail": "", "check": "", "result": {"a": 1}}
    assert '"objective": "x"' in chat_goal.keep(goal_) and "result" not in chat_goal.keep(goal_)
    for state, reason, goes in (("active", "", False), ("ended", "done", False), ("ended", "met", False), ("ended", "ended", False),
                                ("ended", "cap", True), ("ended", "blocked", True), ("ended", "closed", True), ("ended", "message", True)):
        assert bool(chat_goal.keep(goal_ | {"state": state, "reason": reason})) is goes
    assert chat_goal.keep(None) == ""


def test_he_pauses_it_and_goes_on(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    goal(client, headers, cid, "run echo uno", cap=2)
    _wait(lambda: chat.pending)
    assert client.post(f"/api/agents/{cid}/goal/pause").status_code == 403          # the page's token, as always
    assert _tell(client, headers, cid, "pause")["goal"]["state"] == "paused"
    _allow(client, headers, cid, chat)
    _wait(lambda: not chat.busy)
    assert automatic(_events(client, cid)) == [] and ended(_events(client, cid)) == []        # the turn ended and nothing followed
    # What he says meanwhile is ordinary, and the goal waits.
    client.post(f"/api/agents/{cid}/prompt", json={"text": "una duda"}, headers=headers)
    _wait(lambda: not chat.busy)
    assert chat.goal["state"] == "paused"
    _tell(client, headers, cid, "resume")
    _wait(lambda: not chat.busy)
    events = _events(client, cid)
    assert automatic(events) == [(1, 2), (2, 2)] and ended(events) == [("cap", "2")]
    first = next(e for e in events if e["type"] == "user" and e.get("goal") == "continue")
    assert "go on with this goal: run echo uno" in first["text"] and "automatic message 1 of 2" in first["text"]
    # It stopped at its cap: one press more and the count starts again. A reload reads all of it.
    _tell(client, headers, cid, "resume")
    _wait(lambda: not chat.busy)
    kept = _saved(client, chat._thread_id)
    assert [m["content"] for m in kept["messages"] if m["meta"] == "goal-continue"] == ["1/2", "2/2", "1/2", "2/2"]
    assert _tell(client, headers, cid, "stop")["goal"]["reason"] == "ended"
    assert _saved(client, chat._thread_id)["goal_kept"] is None and ended(_events(client, cid))[-1] == ("ended", "")
    assert "No hay" in _tell(client, headers, cid, "resume", 409)["detail"]


def test_going_on_in_the_same_turn_only_takes_the_pause_away(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    goal(client, headers, cid, "run echo uno", cap=1)
    _wait(lambda: chat.pending)
    _tell(client, headers, cid, "pause")
    assert _tell(client, headers, cid, "resume")["goal"] | {"result": None} == {
        "objective": "run echo uno", "max": 1, "used": 0, "state": "active", "reason": "", "detail": "", "check": "", "checking": False, "result": None}
    _allow(client, headers, cid, chat)
    _wait(lambda: not chat.busy)
    assert automatic(_events(client, cid)) == [(1, 1)]


def test_a_pause_while_its_check_runs_does_not_stay_checking(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    chat.goal = {"objective": "x", "max": 3, "used": 0, "state": "active", "reason": "", "detail": "", "check": "tests", "checking": True, "result": None}
    assert chat.pause_goal() and chat.goal["checking"] is False
    chat.busy = chat._goal_checking = True
    assert chat.resume_goal() is False and chat.goal["checking"] is True


def test_it_goes_on_after_its_agent_closed_with_what_was_said(env):  # noqa: F811
    client, app, headers, cid, chat = new_chat(env)
    goal(client, headers, cid, "run echo uno", cap=1)
    app.state.ctx.notes.save("global", "Siempre en voz baja")
    _wait(lambda: chat.pending)
    _tell(client, headers, cid, "pause")
    _allow(client, headers, cid, chat)
    _wait(lambda: not chat.busy)
    tid = chat._thread_id
    client.post(f"/api/agents/{cid}/close", headers=headers)
    saved = _saved(client, tid)
    assert "live" not in saved and saved["goal_kept"]["state"] == "paused"
    _tell(client, headers, cid, "resume", 404)
    again = client.post("/api/agents", json={"agent": "opencode", "model": chat.model, "effort": "low", "folder": "folder:escritorio", "mode": "confirm",
                                             "thread_id": tid}, headers=headers).json()
    assert again["goal"]["state"] == "paused" and again["id"] != cid
    new = app.state.agent_chats.get(again["id"])
    _tell(client, headers, new.id, "resume")
    _wait(lambda: not new.busy)
    first = next(e for e in new.events if e["type"] == "user")["text"]
    # OpenCode keeps no session: what was said and his notes go with it, as with a message of his.
    assert first.index("<earlier-conversation>") < first.index("Siempre en voz baja") < first.index("go on with this goal") and not new._carry
    assert automatic(new.events) == [(1, 1)] and "\0" not in first
    # And one he wants no more of, with nobody behind the conversation.
    client.post(f"/api/agents/{new.id}/close", headers=headers)
    assert _saved(client, tid)["goal_kept"]["reason"] == "cap"
    assert client.post(f"/api/agents/threads/{tid}/goal/stop", headers=headers).json() == {"goal": None}
    assert _saved(client, tid)["goal_kept"] is None


@browser_only
def test_the_bar_of_a_goal(chromium, huo):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    long = "run echo uno, and leave every test of the payments folder passing without touching the public functions of the module"
    with chat_site(app) as base:
        page = new_page(browser, base, "/chat?agent=claude-code")
        try:
            page.locator("[data-chat-options]").click()
            page.locator('[data-cc-chip="goal"]').click()
            page.locator("[data-cc-popover]").get_by_text("Up to 3 more turns").click()
            page.keyboard.press("Escape")
            page.locator("[data-text]").fill("write yes.txt body: " + long)
            page.locator("[data-text]").press("Enter")
            bar = page.locator("[data-goal]")
            expect(bar).to_contain_text("automatic 0 of 3")
            chat = app.state.agent_chats.open_chats()[0]
            _wait(lambda: chat.pending)
            shots(page, "goal-active")
            bar.get_by_role("button", name="Pause").click()
            expect(bar).to_contain_text("Goal paused")
            page.get_by_role("button", name="Allow", exact=False).first.click()
            _wait(lambda: not chat.busy)
            expect(page.locator(".msg-auto")).to_have_count(0)
            whole = bar.locator(".cc-goal-text")
            whole.press("Enter")
            expect(whole).to_have_attribute("aria-expanded", "true")
            assert page.evaluate("(e => e.scrollWidth <= e.clientWidth)(document.querySelector('.cc-goal-text'))")
            shots(page, "goal-paused-open")
            whole.press("Enter")
            # Half an hour later its agent is closed and nothing on the page says so.
            app.state.agent_chats.close(chat.id)
            bar.get_by_role("button", name="Go on").press("Enter")
            expect(page.locator(".msg-auto")).to_have_count(3)
            expect(bar).to_contain_text("Goal stopped")
            shots(page, "goal-stopped")
            page.reload()
            expect(bar).to_contain_text("Goal stopped")
            expect(page.locator(".msg-auto")).to_have_count(3)
            bar.get_by_role("button", name="End goal").click()
            expect(bar).to_be_hidden()
            page.reload()
            page.locator(".msg-auto").first.wait_for()
            expect(bar).to_be_hidden()
            assert page.errors == []
        finally:
            page.context.close()


@browser_only
def test_go_on_while_the_page_still_listens_to_the_agent_that_closed(chromium, huo):  # noqa: F811
    from test_hx25_composer_menu import _start
    app, client, headers = huo
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    goal(client, headers, cid, "write yes.txt body: hola", cap=2)
    _wait(lambda: chat.pending)
    thread = _tell(client, headers, cid, "pause")["thread_id"]
    with chat_site(app) as base:
        # Its channel never says a word: the page does not know that the turn ended.
        page = new_page(chromium[0], base, "/chat?agent=claude-code")
        page.route(f"**/api/agents/{cid}/events*", lambda route: None)
        try:
            page.goto(f"{base}/chat?agent=claude-code&thread={thread}")
            go_on = page.locator("[data-goal]").get_by_role("button", name="Go on")
            go_on.wait_for()
            _allow(client, headers, cid, chat)
            _wait(lambda: not chat.busy)
            app.state.agent_chats.close(cid)
            go_on.click()
            chromium[1](page.locator(".msg-auto")).to_have_count(2)
            chromium[1](page.locator("[data-goal]")).to_contain_text("Goal stopped")
        finally:
            page.context.close()


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_claude_and_codex_go_on_too(huo, agent):  # noqa: F811
    from test_hx25_composer_menu import _start
    app, client, headers = huo
    cid = _start(huo, agent)
    chat = app.state.agent_chats.get(cid)
    goal(client, headers, cid, "hola", cap=1)
    _wait(lambda: not chat.busy)
    _tell(client, headers, cid, "resume")
    _wait(lambda: not chat.busy)
    assert automatic(_events(client, cid)) == [(1, 1), (1, 1)]
