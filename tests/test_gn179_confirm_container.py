"""GN-179: Confirm runs in the agent's container for Gemini and OpenCode.

As GN-178 did for Claude Code and Codex (docs/confirm-on-host.md): Confirm
starts the same container as All permissions, but the agent keeps asking
(agy's "default" mode, OpenCode's `baton-chat` rules). "On this computer"
(mode "host") is the owner's explicit choice, never a silent fallback; a work
folder stays on this computer. OpenCode Go signs in through the GN-133 volume.

No Docker here: fake `docker` wrappers (``sandbox_command`` for OpenCode,
``agent_sandbox_command`` for Gemini) run the fake ACP agent and record what
Baton would have run inside the container.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import agent_chat, github, sandbox, web
from baton.config import Settings
from baton.i18n import strings
from baton.web import create_app

FAKE_ACP = Path(__file__).with_name("fake_acp_agent.py")
MODELS = ["opencode-go/glm-5.3", "local-inkling/inkling-2-mini"]
GEMINI_CATALOG = {"gemini-3.8-flash": {"label": "Gemini 3.8 Flash", "efforts": ["low", "high"]}}
EN = strings("en")
OPENCODE = {"agent": "opencode", "model": "opencode-go/glm-5.3", "effort": "low"}
GEMINI = {"agent": "gemini", "model": "gemini-3.8-flash", "effort": "low"}


def _wait(check, seconds: float = 15) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("timed out")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "opencode_models", lambda: MODELS)
    monkeypatch.setattr(web, "find_opencode", lambda: "opencode")
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(web, "catalog", lambda agent: GEMINI_CATALOG if agent == "gemini" else {})
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_gn179")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    app = create_app(Settings(
        data_dir=tmp_path / "data", lang="en", self_update=False, sandbox_image="",
        agents_sandbox_image="", chat_scratch=str(scratch), work_folders=[("Desk", str(desktop))],
    ))
    chats = app.state.agent_chats
    host_calls: list[str] = []
    opencode_boxes: list[dict] = []
    agent_boxes: list[tuple[str, list[str]]] = []

    def host_opencode():
        host_calls.append("opencode")
        return [sys.executable, str(FAKE_ACP)]

    def host_gemini():
        host_calls.append("gemini")
        return [sys.executable, str(FAKE_ACP), "--gemini"]

    def fake_opencode_docker(folder: Path, cname: str, cfg_json: str) -> list[str]:
        # What would run as `docker run ... baton-opencode-sandbox opencode acp`.
        opencode_boxes.append(json.loads(cfg_json))
        return [sys.executable, str(FAKE_ACP)]

    def fake_agent_docker(agent: str, folder: Path, cname: str, inner: list[str]) -> list[str]:
        agent_boxes.append((agent, list(inner)))
        return [sys.executable, str(FAKE_ACP), "--gemini"]

    chats.command = host_opencode
    chats.gemini_command = host_gemini

    def ready(on: bool = True) -> None:
        chats.sandbox_command = fake_opencode_docker if on else None
        chats.agent_sandbox_command = fake_agent_docker if on else None

    with TestClient(app) as client:
        page = client.get("/chat?agent=opencode").text
        headers = {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}

        def start(body: dict, **more):
            return client.post("/api/agents", json={"folder": "scratch", "mode": "confirm", **body, **more},
                               headers=headers)

        yield {
            "client": client, "chats": chats, "headers": headers, "scratch": scratch, "start": start,
            "ready": ready, "host_calls": host_calls, "opencode_boxes": opencode_boxes,
            "agent_boxes": agent_boxes,
        }


def _say(env, cid: str, text: str):
    r = env["client"].post(f"/api/agents/{cid}/prompt", json={"text": text}, headers=env["headers"])
    assert r.status_code == 202, r.text
    return env["chats"].get(cid)


def _answer(env, cid: str, chat, allow: bool) -> None:
    _wait(lambda: bool(chat.pending))
    pid = next(iter(chat.pending))
    r = env["client"].post(f"/api/agents/{cid}/permission", json={"id": pid, "allow": allow}, headers=env["headers"])
    assert r.status_code == 200, r.text
    _wait(lambda: not chat.busy)


def test_opencode_confirm_runs_in_its_container_with_the_baton_chat_rules(env):
    env["ready"]()
    r = env["start"](OPENCODE)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "confirm" and info["isolated"] is True
    assert env["host_calls"] == []                       # nothing started on this computer
    cfg = env["opencode_boxes"][-1]
    # The asking `baton-chat` agent and rules, never the All permissions agent.
    assert set(cfg["agents"]) == {"baton-chat"}
    assert cfg["agents"]["baton-chat"]["permissions"] == agent_chat.CONFIRM_RULES
    assert "ghp_secret_gn179" not in json.dumps(cfg)
    # It still asks: an edit waits for the owner, and a denied one is not written.
    chat = _say(env, info["id"], "write no.txt body")
    _answer(env, info["id"], chat, allow=False)
    assert not (env["scratch"] / "no.txt").exists()
    chat = _say(env, info["id"], "write yes.txt body")
    _answer(env, info["id"], chat, allow=True)
    assert (env["scratch"] / "yes.txt").read_text().strip() == "body"


def test_gemini_confirm_runs_in_its_container_in_the_asking_mode(env):
    env["ready"]()
    r = env["start"](GEMINI)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "confirm" and info["isolated"] is True
    assert env["host_calls"] == []
    agent, inner = env["agent_boxes"][-1]
    assert (agent, inner) == ("gemini", ["agy", "acp"])  # no --dangerously-skip-permissions
    chat = _say(env, info["id"], "hello")
    _wait(lambda: not chat.busy)
    text = "".join(e["text"] for e in chat.events if e["type"] == "text")
    assert text.endswith("mode default)")                # Baton moved agy off "auto"
    # A command still asks.
    chat = _say(env, info["id"], "run echo hi")
    _answer(env, info["id"], chat, allow=False)


@pytest.mark.parametrize("body", [OPENCODE, GEMINI], ids=["opencode", "gemini"])
def test_not_ready_refuses_with_the_steps_and_never_falls_back_to_this_computer(env, body):
    env["ready"](False)
    r = env["start"](body)
    assert r.status_code == 403
    detail = r.json()["detail"]
    assert EN["ag_confirm_host_hint"] in detail
    assert env["host_calls"] == [] and not env["opencode_boxes"] and not env["agent_boxes"]
    # "On this computer" is the owner's explicit choice, and works without Docker.
    r = env["start"](body, mode="host")
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "host" and r.json()["isolated"] is False
    assert env["host_calls"] == [body["agent"]]


@pytest.mark.parametrize("body", [OPENCODE, GEMINI], ids=["opencode", "gemini"])
def test_a_work_folder_keeps_confirm_on_this_computer(env, body):
    env["ready"]()
    r = env["start"](body, folder="folder:desk")
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "host" and r.json()["isolated"] is False
    assert not env["opencode_boxes"] and not env["agent_boxes"]   # the Desktop is never mounted


def test_hardlinks_refuse_confirm_in_the_container(env, tmp_path):
    env["ready"]()
    outside = tmp_path / "outside.txt"
    outside.write_text("SIBLING\n", encoding="utf-8")
    os.link(str(outside), str(env["scratch"] / "hl.txt"))
    for body in (OPENCODE, GEMINI):
        r = env["start"](body)
        assert r.status_code == 403 and EN["ag_confirm_hardlink"] in r.json()["detail"]
    assert not env["opencode_boxes"] and not env["agent_boxes"]


def test_switching_opencode_between_this_computer_and_the_container(env):
    env["ready"]()
    cid = env["start"](OPENCODE, mode="host").json()["id"]
    r = env["client"].post(f"/api/agents/{cid}/mode", json={"mode": "confirm"}, headers=env["headers"])
    assert r.status_code == 200, r.text
    assert r.json()["mode"] == "confirm" and r.json()["isolated"] is True
    assert len(env["opencode_boxes"]) == 1


def test_opencode_readiness_asks_for_the_sign_in_only_for_cloud_models(env, monkeypatch):
    # Confirm with an OpenCode Go model needs the GN-133 sign-in; a local model does not.
    asked: list[tuple[str, bool]] = []

    def fake_setup(agent, image, *, signin=None):
        asked.append((agent, signin))
        return [{"step": "login", "command": "baton sandbox-login opencode"}] if signin else []

    monkeypatch.setattr(agent_chat, "sandbox_setup", fake_setup)
    chats = env["chats"]
    assert chats.confirm_setup("opencode", "opencode-go/glm-5.3")[0]["step"] == "login"
    assert chats.confirm_setup("opencode", "local-inkling/inkling-2-mini") == []
    assert chats.confirm_setup("opencode") != []        # an unknown model counts as a cloud one
    assert asked == [("opencode", True), ("opencode", False), ("opencode", True)]
    r = env["start"](OPENCODE)
    assert r.status_code == 403
    assert "baton sandbox-login opencode" in r.json()["detail"]
    assert EN["ag_confirm_host_hint"] in r.json()["detail"]
    assert env["host_calls"] == []


def test_the_opencode_confirm_container_mounts_its_sign_in_volume(tmp_path):
    cfg = json.dumps(agent_chat.confirm_container_config([]))
    argv = sandbox.sandbox_docker_command(tmp_path, "img", cfg, container_name="c", docker_bin="docker",
                                          signin_volume=True)
    profile = sandbox.AGENT_SANDBOX_PROFILES["opencode"]
    assert f"type=volume,src={profile.volume},dst={profile.mount_dst}" in argv
    assert f"XDG_DATA_HOME={profile.mount_dst}" in argv
    assert "--cap-drop=ALL" in argv and argv[-2:] == ["opencode", "acp"]
    # All permissions (local models only) keeps leaving the volume out.
    plain = sandbox.sandbox_docker_command(tmp_path, "img", cfg, container_name="c", docker_bin="docker")
    assert not any(a.startswith("type=volume") for a in plain)


def test_the_confirm_config_carries_local_models_but_no_credentials():
    local = [{"id": "inkling-2-mini", "family_key": "inkling", "port": 8091, "name": "Inkling"}]
    cfg = agent_chat.confirm_container_config(local)
    assert cfg["agents"]["baton-chat"]["permissions"] == agent_chat.CONFIRM_RULES
    base = cfg["provider"]["local-inkling"]["options"]["baseURL"]
    assert base == "http://host.docker.internal:8091/v1"
    assert "apiKey" not in json.dumps(cfg)
    assert "provider" not in agent_chat.confirm_container_config([])


@pytest.mark.parametrize("agent", ["opencode", "gemini"])
def test_the_page_offers_this_computer_for_gemini_and_opencode(env, agent):
    page = env["client"].get(f"/chat?agent={agent}").text
    assert 'data-container-confirm="1"' in page
    assert '<input type="radio" name="ag-mode" value="host" data-mode>' in page
    assert '<input type="radio" name="ag-mode" value="confirm" checked data-mode>' in page
    assert "data-confirm-setup=" in page
