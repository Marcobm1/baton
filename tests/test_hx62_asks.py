"""HX-62: what a conversation asks, and what he allowed in it."""

from __future__ import annotations

import base64
import os
import sys

import pytest

from baton import chat_rules, own_settings, web
from baton.chat_rules import Ask, Asks, levels_for, ordinary_file, program, site, unwrapped
from test_agents_chat import FAKE_ACP, MODELS, pending_permission
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401

PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


@pytest.fixture(autouse=True)
def _opencode(monkeypatch):
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")


def _start(huo, agent, mode="host", **more):  # noqa: F811
    model = {"claude-code": "claude-sonnet-4-6", "codex": "gpt-6.2-sol", "opencode": MODELS[0]}[agent]
    huo[0].state.agent_chats.command = lambda: [sys.executable, str(FAKE_ACP)]
    made = huo[1].post("/api/agents", headers=huo[2], json={
        "agent": agent, "model": model, "effort": "low", "folder": "scratch", "mode": mode, **more})
    assert made.status_code == 200, made.text
    return made.json()["id"]


def _say(huo, cid, text):  # noqa: F811
    """Send it and wait for the end of the turn or a question."""
    chat = huo[0].state.agent_chats.get(cid)
    assert huo[1].post(f"/api/agents/{cid}/prompt", headers=huo[2], json={"text": text}).status_code == 202
    _wait(lambda: chat.pending or not chat.busy)
    return chat


def _answer(huo, chat, expect=200, **body):  # noqa: F811
    pid = next(iter(chat.pending))
    got = huo[1].post(f"/api/agents/{chat.id}/permission", headers=huo[2], json={"id": pid, "allow": True, **body})
    assert got.status_code == expect, got.text
    if expect == 200:
        _wait(lambda: pid not in chat.pending and (chat.pending or not chat.busy))


# ------------------------------------------------------------------ what is an ordinary file
def test_only_files_of_the_folder_that_nobody_else_obeys(tmp_path):
    root, out = tmp_path / "repo", tmp_path / "out"
    (root / "src").mkdir(parents=True)
    out.mkdir()
    (out / "secret.txt").write_text("x")
    for ok in ("src/a.py", "new/deep/b.txt", str(root / "README.md"), ".github/workflows/x.yml", ".env.example", "src/../a.py"):
        assert ordinary_file(ok, root), ok
    for no in ("", ".", "../out/secret.txt", str(out / "secret.txt"), ".git/config", "sub/.git/hooks/pre-commit", ".GIT/config", ".git./config",
               ".vscode/tasks.json", ".claude/settings.json", ".mcp.json", "sub/.npmrc", ".env", "deploy.pem", "GIT~1/config", "a\0b", "src"):
        assert not ordinary_file(no, root), no
    os.symlink(out, root / "link")
    os.link(out / "secret.txt", root / "same.txt")
    assert not ordinary_file("link/new.txt", root) and not ordinary_file("same.txt", root)
    # In its container the agent names the folder otherwise.
    assert ordinary_file("/workspace/src/a.py", root, "/workspace", isolated=True)
    for no in ("/etc/passwd", "/workspace/../etc/passwd", "/workspace/.git/config", str(root / "a.py"), "/workspace2/a.py", "C:\\repo\\a.py", "..\\a.py"):
        assert not ordinary_file(no, root, "/workspace", isolated=True), no


def test_a_program_is_only_that_program():
    for command, name in {
        "pytest -q tests/test_a.py": "pytest", "pytest.exe tests\\a.py": "pytest", "npm run lint -- --fix": "npm run lint", "npm.cmd test": "npm test",
        "python -m pytest -x": "python -m pytest", "git diff HEAD~1": "git diff", "make build": "make build",
    }.items():
        assert program(command) == name, command
    for no in ("", "pytest; rm -rf .", "pytest && curl x", "pytest | sh", "pytest > a", "pytest $(id)", "pytest `id`", "pytest\nrm x", "FOO=1 pytest", "./pytest",
               "python x.py", "python -m http.server", "bash -c pytest", "git push", "git diff --output=/tmp/x", "git -c core.pager=x log", "go test -exec sh",
               "npm run", "npm run -- x", "make -C /", "npm install x", "rm -rf x", "pytest 'a"):
        assert program(no) == "", no
    assert unwrapped("/bin/bash -lc 'pytest -q'") == "pytest -q" and unwrapped('"C:/P/pwsh.exe" -NoProfile -Command "npm test"') == "npm test"
    assert unwrapped("bash -lc 'a' b") == "bash -lc 'a' b"
    assert site("https://Docs.Python.org/3/") == "docs.python.org" and site("https://a@b.c/") == site("file:///x") == site(None) == ""


def test_which_agent_can_be_told_what():
    assert levels_for("claude-code", "confirm") == levels_for("codex", "host") == ("each", "edits", "auto")
    assert levels_for("codex", "confirm") == levels_for("opencode", "host") == ("each", "edits")
    assert levels_for("gemini", "host") == ("each",) and levels_for("claude-code", "full") == ()
    assert Asks().offers(Ask("tool", "mcp__x__y")) and not Asks().goes_on(Ask("tool", "mcp__x__y"))


# ------------------------------------------------------------------ each agent
@pytest.mark.parametrize("agent", ["claude-code", "codex", "opencode"])
def test_edits_go_on_and_nothing_else_does(huo, agent, tmp_path):  # noqa: F811
    app, client, headers = huo
    chat = _say(huo, _start(huo, agent), ("edit" if agent == "codex" else "write") + " a.txt one")
    say = "edit" if agent == "codex" else "write"
    assert chat.level == "each" and [o["kind"] for o in pending_permission(chat)["always"]] == ["edits"]
    _answer(huo, chat, 400, always="nothing-like-this")
    _answer(huo, chat, always="edits")
    assert chat.level == "edits" and (chat.folder / "a.txt").read_text().strip() == "one"
    before = len([e for e in chat.events if e["type"] == "permission"])
    _say(huo, chat.id, f"{say} a.txt two")
    assert not chat.pending and (chat.folder / "a.txt").read_text().strip() == "two"
    assert len([e for e in chat.events if e["type"] == "permission"]) == before
    assert any(e.get("unasked") for e in chat.events if e["type"] == "tool")                      # and the step says so
    (chat.folder / ".vscode").mkdir()
    for ask in (f"{say} .vscode/tasks.json x", f"{say} ../outside.txt x", "run pytest -q", *(["edit a.txt delete"] if agent == "codex" else [])):
        _say(huo, chat.id, ask)
        assert chat.pending, ask
        _answer(huo, chat, allow=False)
    # Back to everything.
    assert client.post(f"/api/agents/{chat.id}/asks", headers=headers, json={"level": "each"}).json()["asks"]["level"] == "each"
    _say(huo, chat.id, f"{say} a.txt three")
    assert chat.pending


def test_a_command_a_program_and_the_way_back(huo):  # noqa: F811
    app, client, headers = huo
    cid = _start(huo, "claude-code")
    chat = _say(huo, cid, "run npm run lint")
    offers = pending_permission(chat)["always"]
    assert [(o["kind"], o["value"]) for o in offers] == [("command", "npm run lint"), ("program", "npm run lint")]
    _answer(huo, chat, always=offers[0]["id"])
    _say(huo, cid, "run npm run lint")
    assert not chat.pending
    _say(huo, cid, "run npm run lint -- --fix")                                                    # not that very command
    _answer(huo, chat, always=offers[1]["id"])
    _say(huo, cid, "run npm run lint -- --quiet")
    assert not chat.pending
    compound = "npm run lint; rm -rf ."
    _say(huo, cid, f"run {compound}")
    # The request can be pending before its event arrives. Never inspect the previous card.
    card = pending_permission(chat)
    assert card["command"] == compound
    assert [(o["kind"], o["value"]) for o in card["always"]] == [("command", compound)]
    _answer(huo, chat, allow=False)
    # It stays with the conversation when its agent starts again, only in the same place.
    tid = chat._thread_id
    client.post(f"/api/agents/{cid}/close", headers=headers)
    again = app.state.agent_chats.get(_start(huo, "claude-code", thread_id=tid))
    assert [r["kind"] for r in again.rules] == ["command", "program"]
    assert chat_rules.kept(app.state.ctx.chat_history.get_thread(tid)["asks"], "confirm") is None
    got = client.post(f"/api/agents/{again.id}/asks", headers=headers, json={"forget": again.rules[0]["id"]}).json()["asks"]
    assert [r["kind"] for r in got["rules"]] == ["program"]
    client.post(f"/api/agents/{again.id}/asks", headers=headers, json={"forget": got["rules"][0]["id"]})
    _say(huo, again.id, "run npm run lint")
    assert again.pending
    assert client.post(f"/api/agents/{again.id}/asks", json={"level": "edits"}).status_code == 403


def test_claudes_own_reviewer_and_when_there_is_none(huo):  # noqa: F811
    app, client, headers = huo
    cid = _start(huo, "claude-code", asks="auto")
    chat = _say(huo, cid, "run make build")
    assert chat.level == "auto" and not chat.pending
    _say(huo, cid, "run rm -rf build")                                                             # what it leaves open is his
    assert chat.pending
    _answer(huo, chat, allow=False)
    assert client.post(f"/api/agents/{cid}/asks", headers=headers, json={"level": "each"}).status_code == 200
    _say(huo, cid, "run make build")
    assert chat.pending
    _answer(huo, chat)
    client.post(f"/api/agents/{cid}/settings", headers=headers, json={"model": "claude-opus-4-6", "effort": "low"})
    got = client.post(f"/api/agents/{cid}/asks", headers=headers, json={"level": "auto"})
    assert got.status_code == 409 and "goes on asking" in got.json()["detail"] and chat.level == "each"


def test_codexs_own_reviewer_turn_by_turn(huo):  # noqa: F811
    app, client, headers = huo
    cid = _start(huo, "codex", asks="auto")
    chat = _say(huo, cid, "run make build")
    assert not chat.pending and chat.level == "auto"
    client.post(f"/api/agents/{cid}/asks", headers=headers, json={"level": "each"})
    assert chat._reviewer() == {"approvalsReviewer": "user", "sandboxPolicy": {"type": "readOnly"}}
    _say(huo, cid, "run make build")
    assert chat.pending
    _answer(huo, chat, allow=False)
    # More network or another folder is never "that command".
    assert chat._ask_of({"networkApprovalContext": {"host": "x"}}, "npm test", False).kind == "other"
    assert chat._ask_of({"grantRoot": "/", "itemId": "x"}, "", True).kind == "other"


def test_what_a_new_one_asks_is_his_choice(huo):  # noqa: F811
    app, client, _ = huo
    folder = app.state.ctx.settings.data_dir
    assert app.state.agent_chats.get(_start(huo, "opencode")).level == "each"
    own_settings.put(folder, "chat_asks", "auto")
    assert app.state.agent_chats.get(_start(huo, "opencode")).level == "each"                       # it has no reviewer: everything
    assert app.state.agent_chats.get(_start(huo, "claude-code")).level == "auto"
    own_settings.put(folder, "chat_asks", "edits")
    assert app.state.agent_chats.get(_start(huo, "opencode")).level == "edits"
    assert app.state.agent_chats.get(_start(huo, "opencode", asks="each")).level == "each"


# ------------------------------------------------------------------ the page
@browser_only
@pytest.mark.parametrize("width", [390, 1280])
def test_the_card_the_menu_and_the_keys(chromium, huo, width):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    cid = _start(huo, "claude-code")
    chat = app.state.agent_chats.get(cid)
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": width, "height": 860})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}")
            box, chip = page.locator("[data-text]"), page.locator('[data-cc-chip="mode"]')
            box.fill("run npm run lint")
            box.press("Enter")
            again = page.get_by_role("group", name="Allow, and do not ask again here:")
            expect(again.get_by_role("button")).to_have_count(2)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            page.locator("body").click(position={"x": 5, "y": 300})
            page.keyboard.press("4")
            expect(page.locator(".ag-outcome")).to_have_count(1)
            expect(again).to_have_count(0)
            assert [r["value"] for r in chat.rules] == ["npm run lint"] and chat.rules[0]["kind"] == "program"
            _wait(lambda: not chat.busy)
            box.fill("run npm run lint -- --fix")
            box.press("Enter")
            expect(page.locator(".ag-unasked")).to_have_count(1)
            _wait(lambda: not chat.busy)
            # Shift+Tab goes round; the chip says it.
            box.press("Shift+Tab")
            expect(chip).to_contain_text("accepts edits")
            box.press("Shift+Tab")
            expect(chip).to_contain_text("auto")
            box.press("Shift+Tab")
            expect(chip).not_to_contain_text("auto")
            chip.click()
            menu = page.get_by_role("group", name="What it asks you")
            expect(menu.get_by_role("button")).to_have_count(3)
            menu.get_by_role("button", name="Everything but editing").click()
            expect(chip).to_contain_text("accepts edits")
            chip.click()
            page.get_by_role("button", name="Ask again: Any “npm run lint …”").click()
            expect(page.locator(".asks-rule")).to_have_count(0)
            assert chat.rules == () and chat.level == "edits"
            page.reload()
            expect(chip).to_contain_text("accepts edits")
            assert not errors
        finally:
            page.close()


def test_what_he_writes_into_the_turn_answers_the_card(huo):  # noqa: F811
    app, client, headers = huo
    for agent in ("claude-code", "codex"):
        cid = _start(huo, agent)
        chat = _say(huo, cid, "run make build")
        asked = next(iter(chat.pending))
        sent = client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "Not that, use make test", "steer": True})
        assert sent.json()["steered"] is True
        _wait(lambda live=chat: not live.busy)
        assert [e["outcome"] for e in chat.events if e["type"] == "permission_done" and e["id"] == asked] == ["denied"]
        assert any(e["type"] == "user" and e.get("steered") for e in chat.events)
    # Waiting its turn is not an answer.
    chat = _say(huo, cid, "run make build")
    assert client.post(f"/api/agents/{cid}/prompt", headers=headers, json={"text": "and then this"}).json()["steered"] is False
    assert chat.pending
    chat.user_stop()


@browser_only
def test_a_picture_in_his_own_answer(chromium, huo, tmp_path):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    chat = app.state.agent_chats.get(_start(huo, "claude-code"))
    picture = tmp_path / "like this.png"
    picture.write_bytes(base64.b64decode(PIXEL))
    with chat_site(app) as base:
        page = browser.new_page(viewport={"width": 390, "height": 860})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            page.goto(base + f"/chat?agent=claude-code&thread={chat._thread_id}")
            page.locator("[data-text]").fill("ask")
            page.locator("[data-text]").press("Enter")
            card = page.locator(".ag-question")
            card.get_by_role("button", name="Something else…").click()
            send = card.locator(".ag-perm-actions button:not(.ghost)")
            expect(send).to_be_disabled()
            card.locator('input[type="file"]').set_input_files(str(picture))
            expect(card.locator(".attach-thumb")).to_have_count(1)
            expect(send).to_be_enabled()
            while send.inner_text().startswith("Next"):
                send.click()
                card.locator(".ag-q-opt").first.click()
            send.click()
            expect(card.locator(".ag-outcome")).to_have_count(1)
            said = next(e for e in chat.events if e["type"] == "permission_done")["answers"]
            path = next(iter(said.values())).removeprefix("[Attached file: ").removesuffix("]")
            assert path.startswith(str(chat.upload_dir)) and os.path.isfile(path)
            expect(card.locator("dd").first).to_have_text(os.path.basename(path))
            assert not errors
        finally:
            page.close()
