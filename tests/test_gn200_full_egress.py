"""GN-200: All permissions leaves Docker's open network, as Confirm did in GN-193.

A chat in All permissions (Claude Code, Codex, Gemini, OpenCode with a local
model) now opens the same egress route as Confirm: an internal Docker network
and an allowlist proxy to its provider, GitHub and the package registries. The
per-chat "Open web" switch, off by default, gives it Docker's default network.

No Docker here: `tests/conftest.py` fakes every docker command the egress
gateway runs (`_host_docker_hidden_from_egress`) and records it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import agent_chat, chat_handover, egress, github, web
from baton.config import Settings
from baton.web import create_app
from test_agents_phase2 import CLAUDE_CATALOG, CODEX_CATALOG, FAKE_CLAUDE, FAKE_CODEX, _wait

ROOT = Path(__file__).resolve().parents[1]
CLAUDE = {"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low"}
CODEX = {"agent": "codex", "model": "gpt-6.2-sol", "effort": "low"}


@pytest.fixture()
def env(tmp_path, monkeypatch, _host_docker_hidden_from_egress):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "find_claude", lambda: "claude")
    monkeypatch.setattr(web, "find_codex", lambda: "codex")
    monkeypatch.setattr(
        web, "catalog",
        lambda agent: CLAUDE_CATALOG if agent == "claude-code" else (CODEX_CATALOG if agent == "codex" else {}),
    )
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    app = create_app(Settings(
        data_dir=tmp_path / "data", lang="en", self_update=False, sandbox_image="",
        agents_sandbox_image="", chat_scratch=str(scratch),
    ))
    chats = app.state.agent_chats
    chats.claude_command = lambda model, effort, resume: [sys.executable, str(FAKE_CLAUDE), "--model", model]
    chats.codex_command = lambda: [sys.executable, str(FAKE_CODEX)]

    def fake_docker(agent: str, folder: Path, cname: str, inner: list[str]) -> list[str]:
        if agent == "claude-code":
            return [sys.executable, str(FAKE_CLAUDE), *inner[1:]]
        return [sys.executable, str(FAKE_CODEX)]

    chats.agent_sandbox_command = fake_docker
    docker = _host_docker_hidden_from_egress

    with TestClient(app) as client:
        page = client.get("/chat?agent=claude-code").text
        headers = {"X-Baton-CSRF": page.split('data-csrf="')[1].split('"')[0]}

        def start(body: dict, **more):
            return client.post("/api/agents", json={"folder": "scratch", "mode": "full", **body, **more},
                               headers=headers)

        def switch(chat_id: str, body: dict):
            return client.post(f"/api/agents/{chat_id}/mode", json=body, headers=headers)

        def calls(verb: str) -> list[list[str]]:
            return [c for c in docker if len(c) > 2 and c[1] == verb]

        yield {"client": client, "chats": chats, "start": start, "switch": switch, "docker": docker,
               "calls": calls}


def _proxy_allow(argv: list[str]) -> set[str]:
    return set(argv[argv.index("--allow") + 1].split(","))


# --- the chat -----------------------------------------------------------------

@pytest.mark.parametrize("body,provider", [(CLAUDE, "api.anthropic.com"), (CODEX, "api.openai.com")])
def test_all_permissions_opens_an_allowlist_route_by_default_and_closes_it(env, body, provider):
    r = env["start"](body)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "full" and info["open_web"] is False and info["egress"] == "allowlist"
    assert any(c[2] == "create" and "--internal" in c for c in env["calls"]("network"))
    proxy = next(c for c in env["calls"]("run") if "--allow" in c)
    assert {provider, "github.com", "pypi.org", "registry.npmjs.org"} <= _proxy_allow(proxy)
    assert not ({"example.com", "gitcopies.com"} & _proxy_allow(proxy))

    route = env["chats"].get(info["id"]).egress_route
    env["chats"].close(info["id"])
    assert ["rm", "-f", route.proxy_name] in [c[1:] for c in env["docker"]]
    assert ["network", "rm", route.network] in [c[1:] for c in env["docker"]]


def test_open_web_gives_all_permissions_the_open_network_and_shows_it(env):
    r = env["start"](CLAUDE, open_web=True)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "full" and info["open_web"] is True and info["egress"] == ""
    assert env["calls"]("network") == []


def test_only_exactly_true_turns_open_web_on(env):
    r = env["start"](CODEX, open_web=1)
    assert r.status_code == 200 and r.json()["open_web"] is False and r.json()["egress"] == "allowlist"


def test_a_route_that_cannot_open_refuses_all_permissions(env, monkeypatch):
    monkeypatch.setattr(egress, "_run_docker", lambda argv: subprocess.CompletedProcess(argv, 1, "", "no"))
    r = env["start"](CLAUDE)
    assert r.status_code == 502
    assert "network" in r.json()["detail"]
    assert env["chats"].open_chats() == []          # never on the open network instead


def test_the_switch_follows_a_mode_change_and_toggles_in_all_permissions(env):
    info = env["start"](CLAUDE, mode="confirm", open_web=True).json()
    assert info["open_web"] is True
    # Confirm with Open web -> All permissions: the switch stays as it was.
    full = env["switch"](info["id"], {"mode": "full"}).json()
    assert full["mode"] == "full" and full["open_web"] is True and full["egress"] == ""
    # Off in All permissions: a new container behind a route, and the chat says so.
    off = env["switch"](full["id"], {"mode": "full", "open_web": False})
    assert off.status_code == 200, off.text
    off = off.json()
    assert off["id"] != full["id"] and off["open_web"] is False and off["egress"] == "allowlist"
    chat = env["chats"].get(off["id"])
    _wait(lambda: any(e.get("type") == "open_web" for e in chat.events))
    assert [e for e in chat.events if e.get("type") == "open_web"][-1]["on"] is False
    # To this computer: no container, so no switch and no route.
    host = env["switch"](off["id"], {"mode": "host", "open_web": True}).json()
    assert host["mode"] == "host" and host["open_web"] is False and host["egress"] == ""


# --- the other agents ---------------------------------------------------------

def test_gemini_all_permissions_opens_the_route_and_closes_it_when_it_cannot_start(
        tmp_path, _host_docker_hidden_from_egress):
    chats = agent_chat.AgentChats(agents_sandbox_image="baton-agents-sandbox:latest")
    seen: list[list[str]] = []

    def no_sandbox(agent, folder, cname, inner):
        seen.append(inner)
        return []                                   # stop before starting anything

    chats.agent_sandbox_command = no_sandbox
    with pytest.raises(agent_chat.ChatError):
        chats.create(tmp_path, "x", "gemini-4-neon", "default", "full", "gemini")
    assert seen and "--dangerously-skip-permissions" in seen[0]
    docker = _host_docker_hidden_from_egress
    proxy = next(c for c in docker if "--allow" in c)
    assert "cloudcode-pa.googleapis.com" in _proxy_allow(proxy) and "github.com" in _proxy_allow(proxy)
    assert any(c[1:3] == ["network", "rm"] for c in docker)


def test_the_real_docker_command_for_all_permissions_is_behind_the_route(tmp_path, _host_docker_hidden_from_egress):
    chats = agent_chat.AgentChats(agents_sandbox_image="baton-agents-sandbox:latest")
    command, _, _, route = chats._wrap_agent_sandbox("codex", tmp_path, "full1", ["codex", "app-server"],
                                                     egress=True)
    assert route is not None
    assert command[command.index("--network") + 1] == route.network
    assert f"HTTPS_PROXY={route.proxy_url}" in command
    assert not any(a.startswith("--add-host") for a in command)


def test_opencode_all_permissions_reaches_its_local_model_through_the_proxy(
        tmp_path, _host_docker_hidden_from_egress):
    seen: dict = {}

    def fake_sandbox(folder, cname, config_json):
        seen["config"] = json.loads(config_json)
        return None                                 # stop before starting anything

    chats = agent_chat.AgentChats(sandbox_command=fake_sandbox, sandbox_image="baton-opencode-sandbox:latest")
    local = [{"id": "qwen", "name": "Qwen", "port": 8080, "family_key": "qwen"}]
    with pytest.raises(agent_chat.ChatError) as err:
        chats.create(tmp_path, "x", "local-qwen/qwen", "default", "full", "opencode", local_models=local)
    assert err.value.key == "ag_full_off"
    base = seen["config"]["provider"]["local-qwen"]["options"]["baseURL"]
    assert base.endswith("-egress:8080/v1") and "host.docker.internal" not in base
    proxy = next(c for c in _host_docker_hidden_from_egress if "--forward" in c)
    assert proxy[proxy.index("--forward") + 1] == "8080"
    assert any(c[1:3] == ["network", "rm"] for c in _host_docker_hidden_from_egress)

    # With "Open web" the container reaches llama-server on this computer directly.
    _host_docker_hidden_from_egress.clear()
    with pytest.raises(agent_chat.ChatError):
        chats.create(tmp_path, "x", "local-qwen/qwen", "default", "full", "opencode", local_models=local,
                     open_web=True)
    assert seen["config"]["provider"]["local-qwen"]["options"]["baseURL"] == "http://host.docker.internal:8080/v1"
    assert _host_docker_hidden_from_egress == []


# --- what the agent and the page are told -------------------------------------

def test_handover_and_page_name_the_switch_for_all_permissions():
    assert chat_handover.place("full", True) == "full-web"
    assert "open internet" in chat_handover.MODES["full-web"]
    assert "GitHub" in chat_handover.MODES["full"]
    js = (ROOT / "baton" / "static" / "agents-chat.js").read_text(encoding="utf-8")
    assert 'chat.mode === "full"' in js and 'mode.value === "full"' in js
