"""HX-145: one explicit check for three existing CLI sessions, with no live accounts."""

import asyncio
import json
import subprocess
import threading
from types import SimpleNamespace

import pytest

from baton import agent_accounts, agent_health, agent_prefs, web
from baton.routes import agent_tools
from test_gemini import AGY_USAGE
from test_hx25_composer_menu import huo  # noqa: F401

URL = "/api/agent-accounts"


def test_session_check_uses_only_fixed_commands_in_parallel_and_returns_only_states(huo, monkeypatch, caplog):  # noqa: F811
    app, client, headers = huo
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    before = app.state.ctx.agent_prefs
    starts = threading.Barrier(3, timeout=10)
    calls = {}
    private = "private@example.test"

    def run(argv, **kwargs):
        calls[argv[0]] = (argv[1:], kwargs)
        starts.wait()
        replies = {"agy": AGY_USAGE, "claude": json.dumps({"loggedIn": True, "email": private}), "codex": "Logged in using ChatGPT"}
        return subprocess.CompletedProcess(argv, 0, stdout=replies[argv[0]], stderr=private)

    monkeypatch.setattr(subprocess, "run", run)
    assert client.post(URL).status_code == 403
    assert client.post(URL, headers={**headers, "Origin": "https://other.invalid"}).status_code == 403
    assert not calls
    response = client.post(URL, headers=headers, json={"agent": "ignored", "command": "ignored"})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json() == {"accounts": [
        {"agent": "codex", "state": "ready"},
        {"agent": "claude-code", "state": "ready"},
        {"agent": "gemini", "state": "ready"},
    ]}
    assert calls["codex"][0] == ["login", "status"]
    assert calls["claude"][0] == ["auth", "status", "--json"]
    assert calls["agy"][0] == ["-p", "/usage", "--output-format", "json", "--print-timeout", "10s"]
    for _, options in calls.values():
        assert options["stdin"] == subprocess.DEVNULL and 0 < options["timeout"] <= 20
        assert not options.get("shell") and "GITHUB_TOKEN" not in options["env"]
    assert private not in caplog.text
    assert app.state.ctx.agent_prefs == before
    assert not (app.state.ctx.settings.data_dir / "gemini-quota.json").exists()


def test_disabled_and_missing_programs_are_skipped_and_rechecking_sees_changes(huo, monkeypatch):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    monkeypatch.setattr(web, "find_agy", lambda: None)
    agent_prefs.set_on(ctx.settings.data_dir, "claude-code", False)
    asked = []
    monkeypatch.setattr(agent_health, "signed_in", lambda agent, exe: asked.append(agent) or False)
    assert client.post(URL, headers=headers).json()["accounts"] == [
        {"agent": "codex", "state": "signed-out"},
        {"agent": "claude-code", "state": "off"},
        {"agent": "gemini", "state": "missing"},
    ]
    assert asked == ["codex"]
    agent_prefs.set_on(ctx.settings.data_dir, "claude-code", True)
    monkeypatch.setattr(ctx.agent_versions, "holds", lambda agent: agent == "codex")
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(agent_accounts, "_gemini", lambda exe: True)
    assert client.post(URL, headers=headers).json()["accounts"] == [
        {"agent": "codex", "state": "unknown"},
        {"agent": "claude-code", "state": "signed-out"},
        {"agent": "gemini", "state": "ready"},
    ]
    assert asked == ["codex", "claude-code"]


@pytest.mark.parametrize(("code", "text", "expected"), [
    (1, "Not signed in", "signed-out"),
    (1, AGY_USAGE, "unknown"),
    (0, "{}", "unknown"),
    (0, "broken", "unknown"),
    (0, None, "unknown"),
])
def test_gemini_requires_a_fresh_affirmative_answer(code, text, expected, monkeypatch, caplog):
    def run(argv, **kwargs):
        if text is None:
            raise subprocess.TimeoutExpired("private-command", 20, output="private-output")
        return subprocess.CompletedProcess(argv, code, stdout=text, stderr="private-output")

    monkeypatch.setattr(subprocess, "run", run)
    versions = SimpleNamespace(holds=lambda agent: False, _exe=lambda agent, again: "agy")
    assert agent_accounts._check(versions, "gemini") == expected
    assert "private-command" not in caplog.text and "private-output" not in caplog.text


def test_overlapping_requests_share_only_the_current_scan(monkeypatch):
    runs = []

    async def scan(versions, off):
        runs.append(versions)
        return [{"agent": "codex", "state": "ready" if len(runs) == 1 else "unknown"}]

    monkeypatch.setattr(agent_accounts, "discover", scan)
    request = SimpleNamespace(headers={}, app=SimpleNamespace(state=SimpleNamespace()))
    ctx = SimpleNamespace(agent_versions="test", agent_prefs={"off": []}, check_post=lambda *args: None)

    async def requests():
        a, b = await asyncio.gather(agent_tools.accounts(request, ctx), agent_tools.accounts(request, ctx))
        assert a.body == b.body and len(runs) == 1
        c = await agent_tools.accounts(request, ctx)
        assert c.body != a.body and len(runs) == 2

    asyncio.run(requests())


def test_switch_defers_the_display_probe_but_cannot_bypass_the_container(huo, monkeypatch):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    checks = []

    def probe(agent):
        checks.append(agent)
        return [{"step": "login", "command": "baton sandbox-login codex"}]

    monkeypatch.setattr(ctx.agent_chats, "sandbox_setup", probe)
    page = client.get("/chat?agent=codex&switch=1&model=gpt-6.2-sol")
    assert page.status_code == 200 and 'data-setup-pending=' in page.text
    assert 'value="full" disabled data-mode' in page.text
    path = "/api/agent-setup?agent=codex"
    assert client.post(path).status_code == 403
    assert client.post("/api/agent-setup?agent=invalid", headers=headers).status_code == 404
    assert not checks
    hint = client.post(path, headers=headers)
    assert hint.headers["cache-control"] == "no-store"
    assert hint.json()["ready"] is False and "baton sandbox-login codex" in hint.json()["hint"]
    assert checks == ["codex"]
    denied = client.post("/api/agents", headers=headers, json={
        "agent": "codex", "model": "gpt-6.2-sol", "effort": "low", "folder": "scratch", "mode": "confirm"})
    assert denied.status_code == 403 and "baton sandbox-login codex" in denied.text
    assert checks == ["codex", "codex"]
