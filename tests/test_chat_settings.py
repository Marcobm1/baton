"""Changing the model and effort of a running conversation, and what All
permissions still needs (GN-46).

The fake agents switch the way the real ones did on Marco's PC on 2026-11-30:
Claude Code through control requests, Codex through `turn/start`, OpenCode and
Gemini through `session/set_config_option`.
"""


import pytest
from fastapi.testclient import TestClient

from baton import sandbox
from baton.i18n import strings

import test_agents_phase2 as phase2
from test_agents_chat import create, env, finished, say, stream  # noqa: F401  (env is a fixture)

EN, ES = strings("en"), strings("es")


def _start(client, headers, **body):
    r = client.post("/api/agents", json={"folder": "scratch", "mode": "confirm", **body}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"], r.json()["thread_id"]


def _ask(client, headers, chat, cid, text):
    assert client.post(f"/api/agents/{cid}/prompt", json={"text": text}, headers=headers).status_code == 202
    phase2._wait(lambda: not chat.busy)
    return [e["text"] for e in phase2._events(client, cid) if e["type"] == "text"][-1]


def _change(client, headers, cid, **body):
    return client.post(f"/api/agents/{cid}/settings", json=body, headers=headers)


def _saved(app, tid):
    thread = app.state.ctx.chat_history.get_thread(tid)
    lines = [m["content"] for m in thread["messages"] if m["meta"] == "settings"]
    return thread["model"], thread["effort"], lines


def _client(app):
    client = TestClient(app)
    client.__enter__()
    page = client.get("/chat?agent=claude-code").text
    return client, {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}


def test_claude_code_switches_model_and_effort_between_turns(tmp_path, monkeypatch):
    app, _scratch = phase2._make_app(tmp_path, monkeypatch)
    client, headers = _client(app)
    try:
        cid, tid = _start(client, headers, agent="claude-code", model="claude-sonnet-4-6", effort="high")
        chat = app.state.agent_chats.get(cid)
        assert _ask(client, headers, chat, cid, "settings?") == "Using claude-sonnet-4-6 at high."

        r = _change(client, headers, cid, model="claude-opus-4-6", effort="max")
        assert r.status_code == 200, r.text
        assert (r.json()["model"], r.json()["effort"]) == ("claude-opus-4-6", "max")
        # The next turn runs with them, in the same session: nothing was restarted.
        assert _ask(client, headers, chat, cid, "settings?") == "Using claude-opus-4-6 at max."
        assert app.state.agent_chats.get(cid) is chat

        # "Default" takes the effort of the start away: the model's own default.
        assert _change(client, headers, cid, effort="default").status_code == 200
        assert _ask(client, headers, chat, cid, "settings?") == "Using claude-opus-4-6 at medium."

        # A reopened or resumed conversation starts with what is in force now, and its
        # history says where it changed.
        assert _saved(app, tid) == ("claude-opus-4-6", "default", ["claude-opus-4-6 max", "claude-opus-4-6 default"])
        events = [e for e in phase2._events(client, cid) if e["type"] == "settings"]
        assert [(e["before_model"], e["model"], e["effort"]) for e in events] == [
            ("claude-sonnet-4-6", "claude-opus-4-6", "max"), ("claude-opus-4-6", "claude-opus-4-6", "default")]

        # A model this agent does not offer, and an unknown effort, are refused before
        # anything is asked.
        assert _change(client, headers, cid, model="gpt-6.2-sol").status_code == 400
        assert _change(client, headers, cid, effort="turbo").status_code == 400
        assert chat.model == "claude-opus-4-6"
    finally:
        client.__exit__(None, None, None)


def test_a_change_waits_for_the_turn_and_a_refusal_changes_nothing(tmp_path, monkeypatch):
    app, _scratch = phase2._make_app(tmp_path, monkeypatch)
    monkeypatch.setitem(phase2.CLAUDE_CATALOG, "nope-model", {"label": "Nope", "efforts": []})
    client, headers = _client(app)
    try:
        cid, tid = _start(client, headers, agent="claude-code", model="claude-sonnet-4-6", effort="low")
        chat = app.state.agent_chats.get(cid)
        # A turn waiting for an approval: the change is refused, not mixed into it.
        assert client.post(f"/api/agents/{cid}/prompt", json={"text": "write x.txt body"}, headers=headers).status_code == 202
        phase2._wait(lambda: bool(chat.pending))
        r = _change(client, headers, cid, effort="high")
        assert r.status_code == 409 and r.json()["detail"] == EN["ag_settings_busy"]
        pid = next(iter(chat.pending))
        client.post(f"/api/agents/{cid}/permission", json={"id": pid, "allow": False}, headers=headers)
        phase2._wait(lambda: not chat.busy)

        # The agent refuses the model: the conversation keeps the one it had.
        r = _change(client, headers, cid, model="nope-model")
        assert r.status_code == 502 and "nope-model" in r.json()["detail"]
        assert (chat.model, chat.effort, chat.busy) == ("claude-sonnet-4-6", "low", False)
        assert _saved(app, tid) == ("claude-sonnet-4-6", "low", [])
        assert _ask(client, headers, chat, cid, "settings?") == "Using claude-sonnet-4-6 at low."
    finally:
        client.__exit__(None, None, None)


def test_codex_carries_the_change_on_the_next_turn(tmp_path, monkeypatch):
    app, _scratch = phase2._make_app(tmp_path, monkeypatch)
    monkeypatch.setitem(phase2.CODEX_CATALOG, "gpt-6.2-astra",
                        {"label": "GPT-6.2 Astra", "efforts": ["low", "medium", "high"]})
    client, headers = _client(app)
    try:
        cid, tid = _start(client, headers, agent="codex", model="gpt-6.2-sol", effort="default")
        chat = app.state.agent_chats.get(cid)
        # "Default" is what Codex chose itself (its config said medium).
        assert _ask(client, headers, chat, cid, "settings?") == "Using gpt-6.2-sol at medium."

        assert _change(client, headers, cid, model="gpt-6.2-astra", effort="high").status_code == 200
        assert _ask(client, headers, chat, cid, "settings?") == "Using gpt-6.2-astra at high."
        # Back to "default": Codex keeps an effort until told otherwise, so Baton
        # sends the one the thread started with.
        assert _change(client, headers, cid, effort="default").status_code == 200
        assert _ask(client, headers, chat, cid, "settings?") == "Using gpt-6.2-astra at medium."
        assert _saved(app, tid)[:2] == ("gpt-6.2-astra", "default")
    finally:
        client.__exit__(None, None, None)


def _reply(chat):
    """The text of the last turn."""
    start = max(i for i, e in enumerate(chat.events) if e["type"] == "user")
    return "".join(e.get("text", "") for e in chat.events[start + 1:] if e["type"] == "text")


def test_opencode_switches_through_its_config_options(env):  # noqa: F811
    cid = create(env, model="local-inkling/inkling-2-mini", effort="low").json()["id"]
    chat = finished(say(env, cid, "hello"))
    assert "model local-inkling/inkling-2-mini, effort low" in _reply(chat)

    post = env["client"].post
    r = post(f"/api/agents/{cid}/settings", json={"model": "opencode-go/glm-5.3", "effort": "high"},
             headers=env["headers"])
    assert r.status_code == 200, r.text
    finished(say(env, cid, "again"))
    assert "model opencode-go/glm-5.3, effort high" in _reply(chat)

    # An effort this agent does not offer: said so, and its default is used.
    assert post(f"/api/agents/{cid}/settings", json={"effort": "max"}, headers=env["headers"]).json()["effort"] == "default"
    finished(say(env, cid, "third"))
    assert "effort default" in _reply(chat)
    events = stream(env, cid)
    assert any(e["type"] == "notice" and e["key"] == "ag_effort_missing" for e in events)
    assert [(e["model"], e["effort"]) for e in events if e["type"] == "settings"] == [
        ("opencode-go/glm-5.3", "high"), ("opencode-go/glm-5.3", "default")]


def test_the_page_lets_the_chips_change_after_the_start():
    js = (phase2.Path(__file__).parents[1] / "baton" / "static" / "agents-chat.js").read_text(encoding="utf-8")
    # Model and effort unlock between turns; folder and mode stay what the conversation started with.
    assert 'id: "model"' in js and "isLocked: function () { return !!chat && (busy || changing); }" in js
    assert '"/settings"' in js and 'm.meta === "settings"' in js


@pytest.mark.parametrize("state, expected", [
    ({"docker": None}, ["install"]),
    ({"running": False}, ["start"]),
    ({"image": False, "volume": False}, ["image", "login"]),
    ({"volume": False}, ["login"]),
    # GN-67: a volume left by an unfinished login, and a CLI that could not be asked.
    ({"signed_in": False}, ["login"]),
    ({"signed_in": None}, ["signin_check"]),
    ({}, []),
])
def test_all_permissions_says_what_is_missing(monkeypatch, state, expected):
    monkeypatch.setattr(sandbox, "find_docker", lambda: state.get("docker", "docker"))
    monkeypatch.setattr(sandbox, "docker_running", lambda: state.get("running", True))
    monkeypatch.setattr(sandbox, "docker_available", lambda image: state.get("image", True))
    monkeypatch.setattr(sandbox, "docker_volume_exists", lambda volume: state.get("volume", True))
    monkeypatch.setattr(sandbox, "agent_signed_in", lambda agent, image: state.get("signed_in", True))
    steps = sandbox.sandbox_setup("codex", "baton-agents-sandbox:latest")
    assert [s["step"] for s in steps] == expected
    text = sandbox.setup_text(EN, steps)
    if "image" in expected:
        assert "docker build -f docker/agents-sandbox.Dockerfile -t baton-agents-sandbox:latest ." in text
    if "login" in expected:
        assert "baton sandbox-login codex" in text
    # OpenCode needs no login: its models are local.
    opencode = sandbox.sandbox_setup("opencode", "baton-opencode-sandbox:latest")
    assert "login" not in [s["step"] for s in opencode]


def test_the_chat_page_shows_the_missing_step(env):  # noqa: F811
    # The fixture's Docker is installed but not running.
    assert ES["ag_setup_start"] in env["page"]
    r = create(env, mode="full")
    assert r.status_code == 403 and r.json()["detail"] == ES["ag_setup_start"]


def test_an_alias_keeps_the_full_name_it_was_given(tmp_path, monkeypatch):
    app, _scratch = phase2._make_app(tmp_path, monkeypatch)
    monkeypatch.setitem(phase2.CLAUDE_CATALOG, "opus", {"label": "Opus", "efforts": ["low", "high"]})
    client, headers = _client(app)
    try:
        cid, tid = _start(client, headers, agent="claude-code", model="claude-sonnet-4-6", effort="low")
        assert _change(client, headers, cid, model="opus").json()["model"] == "opus"
        # Claude Code applies an alias as the full name; the saved line keeps both.
        assert _saved(app, tid)[2] == ["opus low claude-opus-5-5"]
    finally:
        client.__exit__(None, None, None)
