"""GN-178: Confirm runs in the agent's container for Claude Code and Codex.

Marco's GN-144 answers (docs/confirm-on-host.md): Confirm runs in the same
container as All permissions, but the CLI keeps asking; "On this computer"
(mode "host") is an explicit choice, never a silent fallback; a work folder and
a session saved on this computer stay on this computer.

No Docker here: a fake `docker` wrapper (``agent_sandbox_command``) runs the
fake CLIs and records what Baton would have run inside the container.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import db, github, web
from baton.chat_codex import CodexChat
from baton.config import Settings
from baton.i18n import strings
from baton.web import create_app
from test_agents_phase2 import CLAUDE_CATALOG, CODEX_CATALOG, FAKE_CLAUDE, FAKE_CODEX, _events, _wait

EN = strings("en")
CLAUDE = {"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low"}
CODEX = {"agent": "codex", "model": "gpt-6.2-sol", "effort": "low"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "find_claude", lambda: "claude")
    monkeypatch.setattr(web, "find_codex", lambda: "codex")
    monkeypatch.setattr(
        web, "catalog",
        lambda agent: CLAUDE_CATALOG if agent == "claude-code" else (CODEX_CATALOG if agent == "codex" else {}),
    )
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_gn178")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    app = create_app(Settings(
        data_dir=tmp_path / "data", lang="en", self_update=False, sandbox_image="",
        agents_sandbox_image="", chat_scratch=str(scratch),
        work_folders=[("Desk", str(desktop))],
    ))
    chats = app.state.agent_chats
    host_calls: list[str] = []
    sandbox_calls: list[tuple[str, list[str]]] = []
    extra_claude_args: list[str] = []

    def host_claude(model, effort, resume):
        host_calls.append("claude-code")
        return [sys.executable, str(FAKE_CLAUDE), "--model", model, "--effort", effort,
                *(["--resume", resume] if resume else [])]

    def host_codex():
        host_calls.append("codex")
        return [sys.executable, str(FAKE_CODEX)]

    def fake_docker(agent: str, folder: Path, cname: str, inner: list[str]) -> list[str]:
        # What would run inside `docker run ... baton-agents-sandbox <inner>`.
        sandbox_calls.append((agent, list(inner)))
        if agent == "claude-code":
            return [sys.executable, str(FAKE_CLAUDE), *inner[1:], *extra_claude_args]
        return [sys.executable, str(FAKE_CODEX)]

    chats.claude_command = host_claude
    chats.codex_command = host_codex

    def ready(on: bool = True) -> None:
        chats.agent_sandbox_command = fake_docker if on else None

    with TestClient(app) as client:
        page = client.get("/chat?agent=claude-code").text
        headers = {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}

        def start(body: dict, **more):
            return client.post("/api/agents", json={"folder": "scratch", "mode": "confirm", **body, **more},
                               headers=headers)

        yield {
            "client": client, "app": app, "chats": chats, "headers": headers, "scratch": scratch,
            "start": start, "ready": ready, "host_calls": host_calls, "sandbox_calls": sandbox_calls,
            "extra_claude_args": extra_claude_args, "data": tmp_path / "data", "desktop": desktop,
        }


def _allow_next(env, cid: str, chat, allow: bool = True) -> None:
    _wait(lambda: bool(chat.pending))
    pid = next(iter(chat.pending))
    r = env["client"].post(f"/api/agents/{cid}/permission", json={"id": pid, "allow": allow}, headers=env["headers"])
    assert r.status_code == 200, r.text
    _wait(lambda: not chat.busy)


def _prompt(env, cid: str, text: str) -> None:
    r = env["client"].post(f"/api/agents/{cid}/prompt", json={"text": text}, headers=env["headers"])
    assert r.status_code == 202, r.text


def test_claude_code_confirm_runs_in_its_container_and_still_asks(env):
    env["ready"]()
    r = env["start"](CLAUDE)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "confirm" and info["isolated"] is True
    assert env["host_calls"] == []                       # nothing started on this computer
    agent, inner = env["sandbox_calls"][-1]
    assert agent == "claude-code" and inner[0] == "claude"
    # The asking mode, never the bypass flag.
    assert "--dangerously-skip-permissions" not in inner
    i = inner.index("--permission-mode")
    assert inner[i + 1] == "manual"
    assert inner[inner.index("--permission-prompt-tool") + 1] == "stdio"

    cid, chat = info["id"], env["chats"].get(info["id"])
    _prompt(env, cid, "write ok.txt allowed")
    _allow_next(env, cid, chat, allow=True)
    assert (env["scratch"] / "ok.txt").read_text(encoding="utf-8") == "allowed\n"
    _prompt(env, cid, "write no.txt blocked")
    _allow_next(env, cid, chat, allow=False)
    assert not (env["scratch"] / "no.txt").exists()
    kinds = [e["type"] for e in _events(env["client"], cid)]
    assert kinds.count("permission") == 2

    # Sessions made in the container are saved as such (GN-180 resumes them there).
    saved = db.get_chat_session(env["data"], "claude-code", chat.session_id)
    assert saved is not None and saved["place"] == "container"


def test_claude_code_in_the_container_fails_closed_on_a_bypass_mode(env):
    env["ready"]()
    env["extra_claude_args"].append("--unsafe-mode")   # the CLI says bypassPermissions
    r = env["start"](CLAUDE)
    assert r.status_code == 502
    assert "unsafe permission mode" in r.json()["detail"]


def test_codex_confirm_runs_in_its_container_with_danger_full_access_and_untrusted(env):
    env["ready"]()
    r = env["start"](CODEX)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "confirm" and info["isolated"] is True
    assert env["host_calls"] == []
    assert env["sandbox_calls"][-1] == ("codex", ["codex", "app-server"])
    cid, chat = info["id"], env["chats"].get(info["id"])
    # The fake app-server asserts the (sandbox, approvalPolicy) pair it gets; Codex
    # asks only under `untrusted`, so a command and an edit must each ask first.
    assert chat._policy()[1:] == ("danger-full-access", "untrusted")
    _prompt(env, cid, "run echo in-container")
    _allow_next(env, cid, chat, allow=True)
    assert (env["scratch"] / "accepted.txt").read_text(encoding="utf-8").strip() == "echo in-container"
    _prompt(env, cid, "edit blocked.txt nope")
    _allow_next(env, cid, chat, allow=False)
    assert not (env["scratch"] / "blocked.txt").exists()
    assert [e["type"] for e in _events(env["client"], cid)].count("permission") == 2


def test_codex_policy_by_mode_and_place(tmp_path):
    def policy(mode: str, isolated: bool):
        return CodexChat(id="x", folder=tmp_path, folder_label="x", model="m", effort="low",
                         mode=mode, isolated=isolated, session_cwd="/workspace" if isolated else "")._policy()

    assert policy("confirm", True) == ("/workspace", "danger-full-access", "untrusted")
    assert policy("full", True) == ("/workspace", "danger-full-access", "never")
    assert policy("host", False) == (str(tmp_path), "read-only", "untrusted")
    with pytest.raises(Exception, match="isolated Docker container"):
        policy("full", False)


@pytest.mark.parametrize("body", [CLAUDE, CODEX], ids=["claude-code", "codex"])
def test_not_ready_refuses_with_the_steps_and_never_falls_back_to_this_computer(env, body):
    env["ready"](False)
    r = env["start"](body)
    assert r.status_code == 403
    detail = r.json()["detail"]
    assert EN["ag_setup_image"].split("{")[0].strip() in detail
    assert EN["ag_confirm_host_hint"] in detail
    assert env["host_calls"] == [] and env["sandbox_calls"] == []
    # "On this computer" is the owner's explicit choice, and works without Docker.
    r = env["start"](body, mode="host")
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "host" and r.json()["isolated"] is False
    assert env["host_calls"] == [body["agent"]]


@pytest.mark.parametrize("body", [CLAUDE, CODEX], ids=["claude-code", "codex"])
def test_a_work_folder_keeps_confirm_on_this_computer(env, body):
    env["ready"]()
    r = env["start"](body, folder="folder:desk")
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "host" and r.json()["isolated"] is False
    assert env["sandbox_calls"] == []                    # the Desktop is never mounted


def test_hardlinks_refuse_confirm_in_the_container(env, tmp_path):
    env["ready"]()
    outside = tmp_path / "outside.txt"
    outside.write_text("SIBLING\n", encoding="utf-8")
    os.link(str(outside), str(env["scratch"] / "hl.txt"))
    for body in (CLAUDE, CODEX):
        r = env["start"](body)
        assert r.status_code == 403 and EN["ag_confirm_hardlink"] in r.json()["detail"]
    assert env["sandbox_calls"] == []


def test_a_session_saved_on_this_computer_resumes_only_there(env):
    env["ready"]()
    db.save_chat_session(env["data"], session_id="claude-sess-host1", agent="claude-code", folder_key="scratch",
                         folder_label="scratch", model="claude-sonnet-4-6", effort="low", title="old")
    db.save_chat_session(env["data"], session_id="claude-sess-box1", agent="claude-code", folder_key="scratch",
                         folder_label="scratch", model="claude-sonnet-4-6", effort="low", title="new",
                         place="container")
    r = env["start"](CLAUDE, resume="claude-sess-host1")
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "host" and r.json()["isolated"] is False
    assert env["host_calls"] == ["claude-code"]
    r = env["start"](CLAUDE, resume="claude-sess-box1")
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "confirm" and r.json()["isolated"] is True
    inner = env["sandbox_calls"][-1][1]
    assert inner[inner.index("--resume") + 1] == "claude-sess-box1"
    places = {s["session_id"]: s["place"] for s in db.list_chat_sessions(env["data"], "claude-code")}
    assert places["claude-sess-host1"] == "host" and places["claude-sess-box1"] == "container"


def test_switching_modes_moves_between_the_container_and_this_computer(env):
    env["ready"]()
    cid = env["start"](CODEX, mode="full").json()["id"]

    def switch(chat_id: str, mode: str):
        r = env["client"].post(f"/api/agents/{chat_id}/mode", json={"mode": mode}, headers=env["headers"])
        assert r.status_code == 200, r.text
        return r.json()

    to_confirm = switch(cid, "confirm")
    assert to_confirm["mode"] == "confirm" and to_confirm["isolated"] is True
    to_host = switch(to_confirm["id"], "host")
    assert to_host["mode"] == "host" and to_host["isolated"] is False
    assert env["host_calls"] == ["codex"]
    # Back to Confirm with the container gone: refused with the steps, the chat stays.
    env["ready"](False)
    r = env["client"].post(f"/api/agents/{to_host['id']}/mode", json={"mode": "confirm"}, headers=env["headers"])
    assert r.status_code == 403 and EN["ag_confirm_host_hint"] in r.json()["detail"]
    assert env["chats"].get(to_host["id"]) is not None


def test_old_session_rows_read_as_host(tmp_path):
    # A database from before GN-178 has no `place` column: the migration adds it as "host".
    import sqlite3

    data = tmp_path / "data"
    data.mkdir()
    path = data / "baton.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("""CREATE TABLE chat_sessions (
            session_id TEXT NOT NULL, agent TEXT NOT NULL, folder_key TEXT NOT NULL,
            folder_label TEXT NOT NULL, model TEXT NOT NULL, effort TEXT NOT NULL,
            title TEXT NOT NULL, updated_at REAL NOT NULL, PRIMARY KEY(agent, session_id))""")
        conn.execute("INSERT INTO chat_sessions VALUES ('s1', 'codex', 'scratch', 'scratch', 'm', 'low', 't', 1.0)")
    saved = db.get_chat_session(data, "codex", "s1")
    assert saved is not None and saved["place"] == "host"
