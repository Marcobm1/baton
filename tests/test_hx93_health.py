"""HX-93: what keeps an agent from working here, and the order that puts it right.

The programs are small scripts of the test: no real CLI is asked whether he is signed in."""

from __future__ import annotations

import json
import logging
import sys
from types import SimpleNamespace

import pytest

from baton import agent_health, web
from baton.agent_health import AgentHealth, order, signed_in
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site
from test_hx25_composer_menu import browser_only, chromium, huo  # noqa: F401

STATE_OF = agent_health.state_of        # conftest puts one that runs nothing in its place
HIS = {"email": "someone@example.com", "orgName": "Secret Org", "subscriptionType": "max", "apiProvider": "firstParty"}


@pytest.fixture
def program(tmp_path, monkeypatch):
    """A program that answers what the test says: write(stdout, code). Its arguments are kept in `asked`."""
    said, asked = tmp_path / "said.json", tmp_path / "asked.txt"
    script = tmp_path / "cli.py"
    script.write_text("import json, sys\nsaid = json.load(open(sys.argv[1], encoding='utf-8'))\nopen(sys.argv[2], 'a', encoding='utf-8').write(' '.join(sys.argv[3:]) + '\\n')\n"
                      "sys.stdout.write(said['out']); sys.stderr.write(said['err']); sys.exit(said['code'])\n", encoding="utf-8")
    real = agent_health.subprocess.run
    monkeypatch.setattr(agent_health.subprocess, "run", lambda argv, **kw: real([sys.executable, str(script), str(said), str(asked), *argv[1:]], **kw))

    def write(out="", code=0, err=""):
        said.write_text(json.dumps({"out": out, "err": err, "code": code}), encoding="utf-8")
    write.asked = lambda: asked.read_text(encoding="utf-8").split("\n")[:-1]
    write()
    return write


def test_claude_code_is_asked_with_its_own_command_and_only_a_yes_or_a_no_is_kept(program, caplog):
    caplog.set_level(logging.DEBUG)
    for said, answer in (({"loggedIn": True, **HIS}, True), ({"loggedIn": False, **HIS}, False), ({"loggedIn": False, "apiProvider": "bedrock"}, None),
                         ({"loggedIn": "yes"}, None), ([], None)):
        program(json.dumps(said), 0 if answer else 1)
        assert signed_in("claude-code", "claude") is answer
    program("error: unknown command 'auth'", 1)
    assert signed_in("claude-code", "claude") is None and set(program.asked()) == {"auth status --json"}
    assert not any(word in caplog.text for word in ("example.com", "Secret Org"))


def test_codex_is_asked_the_same_way(program):
    for out, err, code, answer in (("Logged in using ChatGPT", "", 0, True), ("", "Logged in using an API key", 0, True), ("", "Not logged in", 1, False),
                                   ("", "error: unrecognized subcommand 'status'", 2, None), ("", "", 0, None)):
        program(out, code, err)
        assert signed_in("codex", "codex") is answer, (out, err)
    assert set(program.asked()) == {"login status"}
    assert signed_in("gemini", "agy") is None and signed_in("opencode", "opencode") is None and len(program.asked()) == 5       # they have no such command


def test_what_is_wrong_goes_from_the_program_to_its_session(monkeypatch):
    says = {"in": True, "version": "1.2.3"}
    monkeypatch.setattr(agent_health, "signed_in", lambda agent, exe: says["in"])
    monkeypatch.setattr(agent_health.agent_updates, "read_version", lambda exe: says["version"])
    assert STATE_OF("codex", "") == "missing" and STATE_OF("codex", "x") == ""
    says["in"] = None
    assert STATE_OF("codex", "x") == ""                                 # not known is not a problem
    says["in"] = False
    assert STATE_OF("codex", "x") == "signed-out"
    says["version"] = ""
    assert STATE_OF("codex", "x") == "broken" and STATE_OF("codex", "x", "1.2.3") == "signed-out"


def test_the_order_is_written_here_for_each_case():
    assert order("claude-code", "signed-out") == "claude auth login" and order("codex", "signed-out") == "codex login" and order("gemini", "signed-out") == ""
    assert order("claude-code", "missing", windows=True) == "winget install --id Anthropic.ClaudeCode --exact"
    assert order("claude-code", "missing", windows=False) == "npm install -g @anthropic-ai/claude-code" and order("codex", "missing", windows=True) == "npm install -g @openai/codex"
    assert order("gemini", "missing", windows=False) == ""              # only its page says it
    by_npm = {"how": "npm", "command": "npm install -g opencode-ai@latest"}
    assert order("opencode", "broken", by_npm) == by_npm["command"] and order("opencode", "broken", {"how": "own", "command": "opencode upgrade"}) == "npm install -g @opencode/cli"
    assert set(agent_health.PAGES) == set(agent_health.WORDS) and all(page.startswith("https://") for page in agent_health.PAGES.values())


# --------------------------------------------------------------- when it looks

@pytest.fixture
def health(monkeypatch):
    now = {"exe": "claude.exe", "state": "", "clock": 1000.0, "work": False, "looks": []}
    versions = SimpleNamespace(_exe=lambda agent, again=False: now["exe"], at_work=lambda agent: now["work"], _read=lambda agent: "1.0.0")
    monkeypatch.setattr(agent_health.time, "monotonic", lambda: now["clock"])
    monkeypatch.setattr(agent_health, "state_of", lambda agent, exe, version="": now["looks"].append(version) or now["state"])
    monkeypatch.setattr(agent_health.threading, "Thread", lambda target, args, **kw: SimpleNamespace(start=lambda: target(*args)))
    return AgentHealth(versions), now


def test_it_looks_again_sooner_when_something_is_wrong(health):
    one, now = health
    one.look("claude-code")
    one.look("claude-code")
    assert one.known("claude-code") == {"state": "", "asking": False} and now["looks"] == ["1.0.0"]
    now["state"], now["clock"] = "signed-out", now["clock"] + agent_health.KEEP
    one.look("claude-code")
    assert one.known("claude-code")["state"] == "signed-out" and len(now["looks"]) == 2
    now["clock"] += agent_health.KEEP_BAD
    now["state"] = ""
    one.look("claude-code")
    assert one.known("claude-code")["state"] == "" and now["looks"][-1] == ""       # and it is started again to see whether it does


def test_pressing_looks_now_but_not_ten_times_a_second(health):
    one, now = health
    for _ in range(3):
        one.look("claude-code", force=True)
    assert len(now["looks"]) == 1
    now["clock"] += agent_health.FORCED_GAP
    one.look("claude-code", force=True)
    assert len(now["looks"]) == 2


def test_a_missing_one_is_told_without_running_anything_and_an_update_is_not_a_problem(health):
    one, now = health
    now["exe"] = ""
    one.look("claude-code")
    assert one.known("claude-code")["state"] == "missing" and now["looks"] == []
    now["exe"], now["work"] = "claude.exe", True
    one.look("claude-code", force=True)
    assert one.known("claude-code") == {"state": "", "asking": False} and now["looks"] == []
    assert one.known("cloud") == {"state": "", "asking": False}


# -------------------------------------------------------------- the pages

def _wrong(client, agent="claude-code"):
    ask = lambda: client.get(f"/api/agent-health?agent={agent}").json()  # noqa: E731
    _wait(lambda: not ask()["asking"])
    return ask()


def test_the_page_gets_the_words_and_the_order(huo, monkeypatch):  # noqa: F811
    _, client, head = huo
    monkeypatch.setattr(web, "find_claude", lambda: "claude.exe")
    monkeypatch.setattr(web, "find_codex", lambda: None)
    monkeypatch.setattr(agent_health, "state_of", lambda agent, exe, version="": "signed-out")
    got = _wrong(client)
    assert got["state"] == "signed-out" and got["command"] == "claude auth login" and "Claude Code" in got["title"] and got["text"]
    assert _wrong(client, "codex")["state"] == "missing"
    assert client.get("/api/agent-health?agent=nobody").status_code == 404
    assert client.post("/api/agent-health/claude-code/check", json={}).status_code == 403
    assert client.post("/api/agent-health/claude-code/check", json={}, headers=head).json()["state"] == "signed-out"
    row = next(one for one in client.get("/api/agent-versions").json()["agents"] if one["agent"] == "claude-code")
    assert row["wrong"]["command"] == "claude auth login"


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_reads_what_is_wrong_puts_it_right_and_it_goes(chromium, huo, monkeypatch, width):  # noqa: F811
    browser, expect = chromium
    now = {"state": "signed-out"}
    monkeypatch.setattr(web, "find_claude", lambda: "claude.exe")
    monkeypatch.setattr(agent_health, "FORCED_GAP", 0)
    monkeypatch.setattr(agent_health, "state_of", lambda agent, exe, version="": now["state"])
    with chat_site(huo[0]) as base:
        tab = browser.new_page(viewport={"width": width, "height": 844})
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        try:
            tab.goto(f"{base}/chat?agent=claude-code")
            card = tab.locator("[data-agent-health]")
            expect(card.locator("h3")).to_contain_text("Claude Code")
            expect(card.locator("code")).to_have_text("claude auth login")
            again = card.get_by_role("button", name="Look again")
            again.focus()
            tab.keyboard.press("Enter")
            expect(card).to_contain_text("It is still the same.")
            expect(card.get_by_role("button", name="Look again")).to_be_focused()
            assert tab.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            # Hidden, it stays hidden here for that problem; another one is told.
            card.get_by_role("button", name="Hide this notice").click()
            expect(card).to_be_hidden()
            tab.reload()
            tab.wait_for_load_state("networkidle")
            expect(card).to_be_hidden()
            now["state"] = "broken"
            tab.evaluate("HuoHealth.look()")
            expect(card.locator("h3")).to_contain_text("does not start")
            now["state"] = ""
            card.get_by_role("button", name="Look again").click()
            expect(card).to_be_hidden()
            expect(tab.get_by_text("Claude Code works again.")).to_be_visible()
            assert errors == []
        finally:
            tab.close()


@browser_only
def test_an_agent_that_is_not_here_has_its_order_where_the_box_would_be(chromium, huo, monkeypatch):  # noqa: F811
    browser, expect = chromium
    app = huo[0]
    monkeypatch.setattr(web, "find_codex", lambda: None)
    with chat_site(app) as base:
        tab = browser.new_page(viewport={"width": 390, "height": 844})
        try:
            tab.goto(f"{base}/chat?agent=codex")
            card = tab.locator("[data-agent-health]")
            expect(card.locator("h3")).to_contain_text("Codex is not installed")
            expect(card.locator("code")).to_have_text("npm install -g @openai/codex")
            expect(card.get_by_role("link", name="How it is installed")).to_have_attribute("href", agent_health.PAGES["codex"])
            expect(card.get_by_role("button", name="Hide this notice")).to_have_count(0)
            tab.goto(f"{base}/settings#agents")
            expect(tab.locator('[data-agent-row="codex"] .agent-command code')).to_have_text("npm install -g @openai/codex")
            assert tab.evaluate("[...document.querySelectorAll('[data-agent-row]')].every(row => row.scrollWidth <= row.clientWidth)")
        finally:
            tab.close()
