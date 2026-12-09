"""GN-193: agent-guard inside the Docker sandboxes; Confirm leaves the open network.

Two halves (docs/agent-guard.md, "Layer 4"):

1. The agents' images bake the guard in system places owned by root:
   `/etc/gitconfig` points every repository at the pre-push hook, whose system
   allowlist approves nothing; Claude Code gets the PreToolUse hook and deny
   rules as managed settings; Codex gets it as a managed hook in
   `requirements.toml`. `image_setup` writes them into a temporary root here.
2. Confirm's container gets the HU-10 egress route (provider hosts, GitHub and
   the package registries) instead of Docker's open network, unless the owner
   turns on the chat's "Open web" switch, off by default and shown on the chat.

No Docker here: `tests/conftest.py` fakes every docker command the egress
gateway runs and returns them, and a fake `docker` wrapper runs the fake CLIs.
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import agent_chat, agent_guard as g, chat_handover, egress, egress_proxy, github, web
from baton.config import Settings
from baton.egress import EgressGateway, EgressRoute
from baton.sandbox import sandbox_agent_docker_command, sandbox_docker_command
from baton.web import create_app
from test_agents_phase2 import CLAUDE_CATALOG, CODEX_CATALOG, FAKE_CLAUDE, FAKE_CODEX, _wait

ROOT = Path(__file__).resolve().parents[1]
HOOK = Path(g.__file__).with_name("git_hooks") / "pre-push"
CLAUDE = {"agent": "claude-code", "model": "claude-sonnet-4-6", "effort": "low"}
CODEX = {"agent": "codex", "model": "gpt-6.2-sol", "effort": "low"}


# --- 1. the guard baked into the images ---------------------------------------

def test_image_setup_writes_the_guard_into_system_places(tmp_path):
    done = g.image_setup(tmp_path)
    assert len(done) == 5
    guard = tmp_path / "etc" / "agent-guard"
    assert (guard / "agent_guard.py").read_bytes() == Path(g.__file__).read_bytes()
    hook = (guard / "hooks" / "pre-push").read_bytes()
    assert hook.startswith(b"#!/bin/sh\n") and b"\r\n" not in hook
    # Nothing approved: the container has no GitHub credentials, so a push is the attack.
    assert g.parse_allowlist((guard / "allowed-remotes.txt").read_text(encoding="utf-8")) == []

    gitconfig = (tmp_path / "etc" / "gitconfig").read_text(encoding="utf-8")
    assert "[core]\n\thooksPath = /etc/agent-guard/hooks\n" in gitconfig

    command = "python3 -I /etc/agent-guard/agent_guard.py hook --agent"
    managed = json.loads((tmp_path / "etc" / "claude-code" / "managed-settings.json").read_text(encoding="utf-8"))
    group = managed["hooks"]["PreToolUse"][0]
    assert group["matcher"] == g.CLAUDE_MATCHER
    assert group["hooks"][0]["command"] == f"{command} claude-code"
    assert managed["permissions"]["deny"] == g.CLAUDE_DENY
    assert g.INSTRUCTIONS_BEGIN in (tmp_path / "etc" / "claude-code" / "CLAUDE.md").read_text(encoding="utf-8")

    requirements = tomllib.loads((tmp_path / "etc" / "codex" / "requirements.toml").read_text(encoding="utf-8"))
    codex_group = requirements["hooks"]["PreToolUse"][0]
    assert codex_group["matcher"] == "*"
    assert codex_group["hooks"][0] == {"type": "command", "command": f"{command} codex", "timeout": 15}
    assert (tmp_path / "etc" / "codex" / "rules" / "agent-guard.rules").read_text(encoding="utf-8") == g.CODEX_RULES


def test_image_setup_keeps_an_existing_gitconfig_and_runs_twice(tmp_path):
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "gitconfig").write_text("[safe]\n\tdirectory = /workspace\n", encoding="utf-8")
    g.image_setup(tmp_path)
    g.image_setup(tmp_path)
    text = (etc / "gitconfig").read_text(encoding="utf-8")
    assert text.startswith("[safe]\n\tdirectory = /workspace\n")
    assert text.count("hooksPath") == 1


def test_the_installed_copy_runs_image_setup_standalone(tmp_path):
    # The Dockerfile runs the copy in /etc/agent-guard with `python3 -I`: no Baton installed.
    guard = tmp_path / "etc" / "agent-guard"
    (guard / "hooks").mkdir(parents=True)
    script = guard / "agent_guard.py"
    script.write_bytes(Path(g.__file__).read_bytes())
    (guard / "hooks" / "pre-push").write_bytes(HOOK.read_bytes().replace(b"\n", b"\r\n"))
    r = subprocess.run([sys.executable, "-I", str(script), "image-setup", "--root", str(tmp_path)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "managed PreToolUse hook" in r.stdout
    assert b"\r\n" not in (guard / "hooks" / "pre-push").read_bytes()     # CRLF checkout fixed
    assert (tmp_path / "etc" / "codex" / "requirements.toml").exists()


@pytest.mark.parametrize("dockerfile", ["agents-sandbox.Dockerfile", "opencode-sandbox.Dockerfile"])
def test_both_images_bake_the_guard_as_root(dockerfile):
    text = (ROOT / "docker" / dockerfile).read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines()]
    copy_script = lines.index("COPY baton/agent_guard.py /etc/agent-guard/agent_guard.py")
    copy_hook = lines.index("COPY baton/git_hooks/pre-push /etc/agent-guard/hooks/pre-push")
    setup = lines.index("RUN python3 -I /etc/agent-guard/agent_guard.py image-setup")
    user = lines.index("USER agent")
    # Written while still root, so the agent can read the files but not change them.
    assert copy_script < setup and copy_hook < setup < user


def test_the_build_context_keeps_the_guard_files():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    assert "baton" not in ignored and not any(p.startswith("baton/") for p in ignored)


# --- the pre-push hook prefers the image's system allowlist --------------------

def _git(*args, cwd=None, check=True):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60)
    if check and r.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {r.stderr}")
    return r


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_a_system_allowlist_wins_over_the_users(tmp_path, monkeypatch):
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("[user]\n\tname = Test\n\temail = test@example.com\n"
                         "[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    user_home = tmp_path / "user-guard"
    user_home.mkdir()
    monkeypatch.setenv(g.GUARD_HOME_ENV, str(user_home))
    # The user's list approves everything, as an agent pointing AGENT_GUARD_HOME at its own would.
    (user_home / g.ALLOW_FILE).write_text("* *\n", encoding="utf-8")
    system_allow = tmp_path / "system" / g.ALLOW_FILE
    system_allow.parent.mkdir()
    # The hook's fixed /etc path, moved into this test's folder.
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    text = HOOK.read_bytes().replace(b"\r\n", b"\n")
    assert b"system_allow=/etc/agent-guard/allowed-remotes.txt" in text
    text = text.replace(b"/etc/agent-guard/allowed-remotes.txt", system_allow.as_posix().encode())
    (hooks / "pre-push").write_bytes(text)
    (hooks / "pre-push").chmod(0o755)
    _git("config", "--global", "core.hooksPath", hooks.as_posix())

    repo = tmp_path / "project"
    _git("init", "-q", str(repo))
    (repo / "a.txt").write_text("x\n", encoding="utf-8")
    _git("add", ".", cwd=repo)
    _git("commit", "-q", "-m", "first", cwd=repo)
    target = tmp_path / "copy.git"
    _git("init", "-q", "--bare", str(target))
    _git("remote", "add", "backup", target.as_posix(), cwd=repo)

    # No system list (an ordinary computer): the user's list decides.
    assert _git("push", "backup", "main", cwd=repo, check=False).returncode == 0
    # The image's list, which approves nothing, wins whatever the user's says.
    system_allow.write_text(g.IMAGE_ALLOW, encoding="utf-8", newline="\n")
    r = _git("push", "backup", "main:other", cwd=repo, check=False)
    assert r.returncode != 0 and "BLOQUEADO" in r.stderr
    assert "other" not in _git("for-each-ref", cwd=target).stdout


# --- 2. Confirm's network: docker arguments ----------------------------------

ROUTE = EgressRoute(network="baton-sandbox-x-net", proxy_name="baton-sandbox-x-egress",
                    hosts=("api.anthropic.com", "github.com"))


def test_the_agent_container_goes_behind_the_route(tmp_path):
    argv = sandbox_agent_docker_command("claude-code", tmp_path, "img", ["claude"], container_name="c",
                                        docker_bin="docker", network_args=ROUTE.docker_args())
    i = argv.index("--network")
    assert argv[i + 1] == "baton-sandbox-x-net" and i < argv.index("img")
    assert "HTTPS_PROXY=http://baton-sandbox-x-egress:3128" in argv
    # Without a route ("Open web"): Docker's default network, as before.
    plain = sandbox_agent_docker_command("claude-code", tmp_path, "img", ["claude"], container_name="c",
                                         docker_bin="docker")
    assert "--network" not in plain and not any("PROXY" in a for a in plain)


def test_the_opencode_container_behind_the_route_has_no_host_gateway(tmp_path):
    route = EgressRoute(network="n", proxy_name="p", hosts=("opencode.ai",), local_ports=(8080,))
    argv = sandbox_docker_command(tmp_path, "img", "{}", container_name="c", docker_bin="docker",
                                  signin_volume=True, network_args=route.docker_args())
    assert "--add-host=host.docker.internal:host-gateway" not in argv
    assert argv[argv.index("--network") + 1] == "n"
    # A local model is plain HTTP to the proxy's forward: it must not go through the tunnel.
    assert "NO_PROXY=p" in argv and "no_proxy=p" in argv
    plain = sandbox_docker_command(tmp_path, "img", "{}", container_name="c", docker_bin="docker")
    assert "--add-host=host.docker.internal:host-gateway" in plain and "--network" not in plain


def test_confirm_hosts_are_github_and_the_package_registries():
    hosts = egress.confirm_hosts({})
    assert {"github.com", "pypi.org", "files.pythonhosted.org", "registry.npmjs.org"} <= set(hosts)
    # The owner can replace the list; the host itself is never on it.
    assert egress.confirm_hosts({"BATON_EGRESS_HOSTS_CONFIRM": "github.com, host.docker.internal"}) == ("github.com",)


def test_the_proxy_forwards_only_the_given_local_ports():
    gw = EgressGateway(run=lambda argv: subprocess.CompletedProcess(argv, 0, "", ""), docker_bin="docker")
    route = EgressRoute(network="n", proxy_name="p", hosts=("opencode.ai",), local_ports=(8080, 8081))
    argv = gw.proxy_command(route, "img")
    assert "--add-host=host.docker.internal:host-gateway" in argv
    assert argv[argv.index("--forward") + 1] == "8080,8081"
    plain = gw.proxy_command(ROUTE, "img")
    assert "--forward" not in plain and not any(a.startswith("--add-host") for a in plain)
    # Junk, the proxy's own port and out-of-range numbers never become a forward.
    assert egress.clean_ports([8080, "8081", "x", 3128, 0, 70000, None, 8080]) == (8080, 8081)


def test_the_proxy_forward_carries_bytes_to_the_local_port():
    upstream = socket.socket()
    upstream.bind(("127.0.0.1", 0))
    upstream.listen(1)
    port = upstream.getsockname()[1]

    def echo():
        conn, _ = upstream.accept()
        with conn:
            conn.sendall(b"pong:" + conn.recv(100))

    threading.Thread(target=echo, daemon=True).start()
    fwd = egress_proxy.make_forward_server("127.0.0.1", 0, "127.0.0.1", port)
    threading.Thread(target=fwd.serve_forever, daemon=True).start()
    try:
        with socket.create_connection(fwd.server_address, timeout=5) as client:
            client.sendall(b"ping")
            assert client.recv(100) == b"pong:ping"
    finally:
        fwd.shutdown()
        fwd.server_close()
        upstream.close()


def test_handover_names_the_open_web_place():
    assert chat_handover.place("confirm", True) == "confirm-web"
    assert chat_handover.place("confirm", False) == "confirm"
    assert chat_handover.place("full", True) == "full-web"  # GN-200
    assert chat_handover.place("host", True) == "host"
    assert "open internet" in chat_handover.MODES["confirm-web"]
    assert "GitHub" in chat_handover.MODES["confirm"]


# --- 2. Confirm's network: the chat ------------------------------------------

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
            return client.post("/api/agents", json={"folder": "scratch", "mode": "confirm", **body, **more},
                               headers=headers)

        def calls(verb: str) -> list[list[str]]:
            return [c for c in docker if len(c) > 2 and c[1] == verb]

        yield {"client": client, "chats": chats, "headers": headers, "start": start, "docker": docker,
               "calls": calls, "page": page}


def _proxy_allow(argv: list[str]) -> set[str]:
    return set(argv[argv.index("--allow") + 1].split(","))


@pytest.mark.parametrize("body,provider", [(CLAUDE, "api.anthropic.com"), (CODEX, "api.openai.com")])
def test_confirm_opens_an_allowlist_route_by_default_and_closes_it(env, body, provider):
    r = env["start"](body)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "confirm" and info["open_web"] is False and info["egress"] == "allowlist"
    created = env["calls"]("network")
    assert any(c[2] == "create" and "--internal" in c for c in created)
    proxy = next(c for c in env["calls"]("run") if "--allow" in c)
    assert {provider, "github.com", "pypi.org", "registry.npmjs.org"} <= _proxy_allow(proxy)
    assert not ({"example.com", "gitcopies.com"} & _proxy_allow(proxy))

    chat = env["chats"].get(info["id"])
    route = chat.egress_route
    assert route.network.endswith("-net")
    env["chats"].close(info["id"])
    # The proxy and the internal network go with the chat.
    assert ["rm", "-f", route.proxy_name] in [c[1:] for c in env["docker"]]
    assert ["network", "rm", route.network] in [c[1:] for c in env["docker"]]


def test_open_web_starts_without_a_route_and_shows_on_the_chat(env):
    r = env["start"](CLAUDE, open_web=True)
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["open_web"] is True and info["egress"] == ""
    assert not any(c[2] == "create" for c in env["calls"]("network"))


def test_only_exactly_true_turns_open_web_on(env):
    r = env["start"](CLAUDE, open_web="yes")
    assert r.status_code == 200 and r.json()["open_web"] is False


def test_open_web_means_nothing_on_this_computer(env):
    r = env["start"](CLAUDE, open_web=True, mode="host")
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["mode"] == "host" and info["open_web"] is False and info["egress"] == ""
    assert env["calls"]("network") == []


def test_a_route_that_cannot_open_refuses_confirm(env, monkeypatch):
    def broken(argv):
        return subprocess.CompletedProcess(argv, 1, "", "no network for you")

    monkeypatch.setattr(egress, "_run_docker", broken)
    r = env["start"](CLAUDE)
    assert r.status_code == 502
    assert "network" in r.json()["detail"]
    assert env["chats"].open_chats() == []          # never on the open network instead


def test_switching_open_web_starts_a_new_container_and_says_so(env):
    info = env["start"](CLAUDE).json()
    old_route = env["chats"].get(info["id"]).egress_route
    url = f"/api/agents/{info['id']}/mode"
    r = env["client"].post(url, json={"mode": "confirm", "open_web": True}, headers=env["headers"])
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["id"] != info["id"] and new["open_web"] is True and new["egress"] == ""
    assert ["network", "rm", old_route.network] in [c[1:] for c in env["docker"]]
    chat = env["chats"].get(new["id"])
    _wait(lambda: any(e.get("type") == "open_web" for e in chat.events))
    assert [e for e in chat.events if e.get("type") == "open_web"][-1]["on"] is True
    assert not any(e.get("type") == "mode" for e in chat.events)

    # Same mode and switch again: nothing restarts.
    same = env["client"].post(f"/api/agents/{new['id']}/mode", json={"mode": "confirm"}, headers=env["headers"])
    assert same.json()["id"] == new["id"] and same.json()["open_web"] is True
    # Back off: a new container behind a route.
    off = env["client"].post(f"/api/agents/{new['id']}/mode", json={"mode": "confirm", "open_web": False},
                             headers=env["headers"]).json()
    assert off["open_web"] is False and off["egress"] == "allowlist"


def test_the_real_docker_command_puts_claude_behind_the_route(tmp_path, _host_docker_hidden_from_egress):
    chats = agent_chat.AgentChats(agents_sandbox_image="baton-agents-sandbox:latest")
    command, cname, cwd, route = chats._wrap_agent_sandbox("claude-code", tmp_path, "abc", ["claude"], egress=True)
    assert route is not None and cname == "baton-sandbox-abc"
    assert command[command.index("--network") + 1] == route.network == "baton-sandbox-abc-net"
    assert f"HTTPS_PROXY={route.proxy_url}" in command
    command, _, _, none = chats._wrap_agent_sandbox("claude-code", tmp_path, "def", ["claude"])
    assert none is None and "--network" not in command


def test_opencode_confirm_with_a_local_model_reaches_it_through_the_proxy(tmp_path, _host_docker_hidden_from_egress):
    seen: dict = {}

    def fake_sandbox(folder, cname, config_json):
        seen["config"] = json.loads(config_json)
        return None                                # stop before starting anything

    chats = agent_chat.AgentChats(sandbox_command=fake_sandbox, sandbox_image="baton-opencode-sandbox:latest")
    chats.confirm_setup = lambda agent, model="": []
    local = [{"id": "qwen", "name": "Qwen", "port": 8080, "family_key": "qwen"}]
    with pytest.raises(agent_chat.ChatError):
        chats.create(tmp_path, "x", "local-qwen/qwen", "default", "confirm", "opencode", local_models=local)
    base = seen["config"]["provider"]["local-qwen"]["options"]["baseURL"]
    assert base.endswith("-egress:8080/v1") and "host.docker.internal" not in base
    proxy = next(c for c in _host_docker_hidden_from_egress if "--forward" in c)
    assert proxy[proxy.index("--forward") + 1] == "8080"
    # The route is removed when the chat cannot start.
    assert any(c[1:3] == ["network", "rm"] for c in _host_docker_hidden_from_egress)


def test_the_page_has_the_switch_strings_and_the_badge(env):
    assert "data-open-web-badge" in env["page"]
    for lang in ("en", "es"):
        from baton.i18n import strings
        t = strings(lang)
        for key in ("label", "state_on", "state_off", "desc_on", "desc_off", "on", "off", "badge"):
            assert t["ag_open_web_" + key]
        assert t["ag_confirm_egress"]
    js = (ROOT / "baton" / "static" / "agents-chat.js").read_text(encoding="utf-8")
    assert "open_web" in js and 'role", "switch"' in js
