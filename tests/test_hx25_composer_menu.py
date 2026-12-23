"""HX-25: "/" lists what Huo and the agent can do; "@" lists the folder's files."""

from __future__ import annotations

import pytest

from baton import chat_commands, workbench
from fastapi.testclient import TestClient
from test_agents_phase2 import _events, _make_app, _wait
from test_chat_layout_browser import chromium, pytestmark as browser_only  # noqa: F401


@pytest.fixture
def huo(tmp_path, monkeypatch):
    app, scratch = _make_app(tmp_path, monkeypatch)
    scratch.mkdir()
    (scratch / "src/auth").mkdir(parents=True)
    for name in ("src/auth/session.py", "src/main.py", "my notes.md"):
        (scratch / name).write_text("x\n", encoding="utf-8")
    with TestClient(app) as client:
        headers = {"X-Baton-CSRF": client.get("/chat?agent=claude-code").text.split('data-csrf="')[1].split('"')[0]}
        yield app, client, headers


def _start(huo, agent):
    app, client, headers = huo
    model = {"claude-code": "claude-sonnet-4-6", "codex": "gpt-6.2-sol"}[agent]
    made = client.post("/api/agents", headers=headers, json={
        "agent": agent, "model": model, "effort": "low", "folder": "scratch", "mode": "host"})
    assert made.status_code == 200, made.text
    return made.json()["id"]


def _say(huo, cid, text):
    app, client, headers = huo
    assert client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": text}).status_code == 202
    _wait(lambda: not app.state.agent_chats.get(cid).busy)
    return "".join(e.get("text", "") for e in _events(client, cid) if e.get("type") in ("text", "message", "user"))


def _listed(huo, agent):
    return huo[1].get("/api/workbench/commands", params={"folder": "scratch", "agent": agent}).json()


def test_each_agent_s_own_commands_are_kept_for_the_folder(huo):
    assert _listed(huo, "claude-code") == {"sign": "/", "commands": []}
    _start(huo, "claude-code")
    # Not the ones Huo has itself, nor what is not a name; the help is one line.
    assert _listed(huo, "claude-code")["commands"] == [{"name": "ship", "about": "Test, commit and open the PR"}]
    _start(huo, "codex")
    _wait(lambda: _listed(huo, "codex")["commands"])
    assert _listed(huo, "codex") == {"sign": "$", "commands": [{"name": "review-docs", "about": "Reads the docs"}]}
    assert huo[1].get("/api/workbench/commands", params={"folder": "scratch", "agent": "x"}).status_code == 404


def test_a_command_goes_first_and_the_notes_wait_for_the_next_message(huo):
    app = huo[0]
    app.state.ctx.notes.save("global", "Always in Spanish")
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    sent = []
    turn = chat._turn
    chat._turn = lambda text, *a, **kw: (sent.append(text), turn(text, *a, **kw))[1]
    _say(huo, cid, "/ship the docs")
    _say(huo, cid, "/usr is a folder")               # not one of its commands: an ordinary message
    _say(huo, cid, "and now")
    assert sent[0] == "/ship the docs"
    assert "Always in Spanish" in sent[1] and sent[1].endswith("/usr is a folder")
    assert sent[2] == "and now"


def test_what_an_agent_says_is_cleaned():
    odd = [{"name": "a" * 200}, {"name": "/ok", "description": "x" * 500}, {"name": "ok"}, {"name": "model"}, None, 3]
    found = chat_commands.clean(odd)
    assert [c["name"] for c in found] == ["ok"] and len(found[0]["about"]) == chat_commands.ABOUT
    assert chat_commands.clean("no") == [] and len(chat_commands.clean([{"name": f"n{i}"} for i in range(999)])) == chat_commands.MAX


def test_a_search_can_find_folders(huo):
    ask = lambda **q: huo[1].get("/api/workbench/search", params={"folder": "scratch", **q}).json()["files"]  # noqa: E731
    assert ask(q="auth", folders="1")[0] == "src/auth/" and "src/auth/" not in ask(q="auth")
    assert ask(q="", folders="1")[:2] == ["my notes.md", "src/"]
    assert workbench.score("src/auth", "auth") == 0


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_the_menus_in_the_box(chromium, huo, width):  # noqa: F811
    from test_chat_layout_browser import chat_site
    browser, expect = chromium
    app = huo[0]
    _start(huo, "claude-code")
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            assert page.goto(base + "/chat?agent=claude-code").ok
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            box, menu = page.locator("[data-text]"), page.get_by_role("listbox")
            rows = menu.get_by_role("option")
            box.click()
            page.keyboard.type("/")
            expect(rows.first).to_contain_text("/model")
            expect(menu).to_contain_text("/ship")
            expect(menu).not_to_contain_text("/fork")                # there is no answer to fork from yet
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            page.keyboard.type("sh")
            expect(rows.first).to_contain_text("/ship")
            page.keyboard.press("Enter")                             # picks, does not send
            expect(box).to_have_value("/ship ")
            expect(menu).to_be_hidden()

            page.keyboard.type("look at @sess")
            expect(rows).to_have_count(1)
            page.keyboard.press("Tab")
            expect(box).to_have_value("/ship look at @src/auth/session.py ")
            page.keyboard.type("@note")
            expect(rows.first).to_contain_text("my notes.md")
            rows.first.click()
            expect(box).to_have_value('/ship look at @src/auth/session.py @"my notes.md" ')
            expect(box).to_be_focused()

            page.keyboard.type("@zzz")
            expect(menu).to_contain_text("No matching files.")
            page.keyboard.press("Escape")
            expect(menu).to_be_hidden()
            page.keyboard.type("z")
            expect(menu).to_be_hidden()                              # it does not insist
            expect(page.locator(".msg-user")).to_have_count(0)

            # One of Huo's own presses the button that already does it.
            box.fill("")
            page.keyboard.type("/mod")
            page.keyboard.press("ArrowDown")
            page.keyboard.press("ArrowUp")
            page.keyboard.press("Enter")
            expect(page.locator("[data-cc-popover]")).to_be_visible()
            expect(box).to_have_value("")
            page.keyboard.press("Escape")
            box.click()
            page.keyboard.type("/zzz")
            expect(menu).to_contain_text("No matching command.")
            with page.expect_request("**/api/agents"):               # nothing to pick: it is a message
                page.keyboard.press("Enter")
            assert not errors
        finally:
            page.close()
