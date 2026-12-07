"""OpenCode gets its own sandbox sign-in volume, like Claude Code and Codex (GN-133).

`opencode auth list` exits 0 whether or not it is signed in (@opencode/cli 2.4.1,
checked 2026-12-07), so Baton reads its JSON list of integrations: `[]` means no
sign-in. No real Docker here: `subprocess.run` is replaced by a fake CLI answer.
"""
import json
import subprocess
import threading
from pathlib import Path

import pytest

from baton import agent_chat, sandbox
from baton.config import Settings

from test_sandbox_signin import FakeDocker, _use

IMAGE = "baton-opencode-sandbox:latest"
STATUS = ["opencode", "auth", "list", "--standalone", "--format", "json"]
SIGNED_IN = json.dumps([{"id": "opencode", "name": "OpenCode",
                         "connections": [{"type": "credential", "id": "x", "label": "Personal", "method": "oauth"}]}])


@pytest.fixture(autouse=True)
def _fresh_cache():
    sandbox.forget_signin_checks()
    yield
    sandbox.forget_signin_checks()


@pytest.fixture
def docker_ready(monkeypatch):
    monkeypatch.setattr(sandbox, "find_docker", lambda: "docker")
    monkeypatch.setattr(sandbox, "docker_running", lambda: True)
    monkeypatch.setattr(sandbox, "docker_available", lambda image: True)
    monkeypatch.setattr(sandbox, "docker_volume_exists", lambda volume: True)


def test_the_profile_keeps_opencode_data_on_its_own_volume():
    profile = sandbox.AGENT_SANDBOX_PROFILES["opencode"]
    assert profile.volume == "baton-sandbox-opencode-auth"
    assert profile.env == {"XDG_DATA_HOME": profile.mount_dst}
    assert profile.login_cmd == ("opencode", "auth", "login", "--standalone")
    others = {p.volume for a, p in sandbox.AGENT_SANDBOX_PROFILES.items() if a != "opencode"}
    assert profile.volume not in others


def test_the_check_asks_the_cli_in_a_throwaway_container():
    profile = sandbox.AGENT_SANDBOX_PROFILES["opencode"]
    cmd = sandbox.sandbox_signin_command("opencode", IMAGE, container_name="baton-signin-x", docker_bin="docker")
    assert cmd[cmd.index(IMAGE) + 1:] == STATUS
    mounts = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--mount"]
    assert mounts == [f"type=volume,src={profile.volume},dst={profile.mount_dst}"]
    assert "-e" in cmd and f"XDG_DATA_HOME={profile.mount_dst}" in cmd
    assert "-it" not in cmd and "/workspace" not in " ".join(cmd)


@pytest.mark.parametrize("code, out, expected", [
    (0, SIGNED_IN, True),
    (0, json.dumps([{"id": "opencode-go", "connections": [{"type": "credential"}]}]), True),
    (0, "[]", False),                                               # signed out
    (0, json.dumps([{"id": "opencode", "connections": []}]), False),
    (0, json.dumps([{"id": "anthropic", "connections": [{"type": "credential"}]}]), False),
    (0, "No authenticated integrations\n", None),                   # not JSON: could not ask
    (0, json.dumps({"id": "opencode"}), None),
    (1, "", None),                                                  # the CLI failed
    (125, "", None),                                                # Docker could not start it
])
def test_the_json_list_says_whether_it_is_signed_in(monkeypatch, code, out, expected):
    fake = _use(monkeypatch, FakeDocker(code, out))
    assert sandbox.agent_signed_in("opencode", IMAGE) is expected
    cmd, kwargs = fake.calls[0]
    assert cmd[-len(STATUS):] == STATUS
    assert kwargs["stdin"] is subprocess.DEVNULL and kwargs["stderr"] is subprocess.DEVNULL


def test_signed_in_signed_out_and_no_volume_in_the_orchestration_setup(monkeypatch, docker_ready):
    fake = _use(monkeypatch, FakeDocker(0, SIGNED_IN))
    assert sandbox.sandbox_setup("opencode", IMAGE, signin=True) == []

    sandbox.forget_signin_checks()
    fake.stdout = "[]"
    assert sandbox.sandbox_setup("opencode", IMAGE, signin=True) == [
        {"step": "login", "command": "baton sandbox-login opencode"}]

    sandbox.forget_signin_checks()
    fake.calls.clear()
    monkeypatch.setattr(sandbox, "docker_volume_exists", lambda volume: False)
    assert sandbox.sandbox_setup("opencode", IMAGE, signin=True) == [
        {"step": "login", "command": "baton sandbox-login opencode"}]
    assert fake.calls == []   # no container without a volume


def test_the_chat_sandbox_still_needs_no_opencode_sign_in(monkeypatch, docker_ready):
    # All permissions in /chat runs local models with no credentials: unchanged.
    monkeypatch.setattr(sandbox, "docker_volume_exists", lambda volume: False)
    fake = _use(monkeypatch, FakeDocker(0, "[]"))
    assert sandbox.sandbox_setup("opencode", IMAGE) == []
    monkeypatch.setattr(agent_chat, "sandbox_setup", sandbox.sandbox_setup)
    manager = agent_chat.AgentChats.__new__(agent_chat.AgentChats)
    manager.sandbox_command, manager.sandbox_image = None, IMAGE
    assert manager.sandbox_setup("opencode") == []
    assert fake.calls == []


def test_the_orchestration_probe_asks_for_the_sign_in(monkeypatch, docker_ready):
    from baton import workflow_bridge

    seen = []
    monkeypatch.setattr(workflow_bridge, "sandbox_setup",
                        lambda agent, image, **kw: (seen.append((agent, image, kw)), [])[1])
    bridge = workflow_bridge.PolicyExecutionBridge.__new__(workflow_bridge.PolicyExecutionBridge)
    bridge.opencode_sandbox_image, bridge.sandbox_image = IMAGE, "agents:latest"
    bridge._sandbox_missing, bridge._sandbox_lock = {}, threading.Lock()  # GN-135
    assert bridge._default_sandbox_ready("opencode") is True
    assert seen == [("opencode", IMAGE, {"signin": True})]


def test_the_policy_sandbox_mounts_the_volume_and_keeps_the_config(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    profile = sandbox.AGENT_SANDBOX_PROFILES["opencode"]
    cmd = sandbox.sandbox_policy_docker_command(
        "opencode", ws, ["opencode", "run"], container_name="c",
        opencode_config_json='{"x": 1}', docker_bin="docker",
    )
    assert f"type=volume,src={profile.volume},dst={profile.mount_dst}" in cmd
    assert f"XDG_DATA_HOME={profile.mount_dst}" in cmd
    assert 'OPENCODE_CONFIG_CONTENT={"x": 1}' in cmd
    assert IMAGE in cmd
    joined = " ".join(cmd)
    for agent, other in sandbox.AGENT_SANDBOX_PROFILES.items():
        if agent != "opencode":
            assert other.volume not in joined


def test_cli_sandbox_login_opencode_uses_the_opencode_image(monkeypatch, capsys):
    from baton import __main__ as cli

    monkeypatch.setattr(cli, "_settings", lambda: Settings())
    monkeypatch.setattr(sandbox, "find_docker", lambda: "docker")
    monkeypatch.setattr(sandbox, "docker_available", lambda img: False)
    assert cli.main(["sandbox-login", "opencode"]) == 1
    assert "docker build -f docker/opencode-sandbox.Dockerfile -t baton-opencode-sandbox:latest" in capsys.readouterr().err

    ran: list[list[str]] = []

    class _Done:
        returncode = 0

    monkeypatch.setattr(sandbox, "docker_available", lambda img: True)
    monkeypatch.setattr(cli.subprocess, "run", lambda cmd: (ran.append(cmd), _Done())[1])
    assert cli.main(["sandbox-login", "opencode"]) == 0
    assert ran[0][-4:] == ["opencode", "auth", "login", "--standalone"]
    assert IMAGE in ran[0] and "-it" in ran[0]
    assert "type=volume,src=baton-sandbox-opencode-auth,dst=/home/agent/.local/share" in ran[0]


def test_the_image_gives_the_agent_its_data_folder():
    text = (Path(__file__).parents[1] / "docker" / "opencode-sandbox.Dockerfile").read_text(encoding="utf-8")
    assert "/home/agent/.local/share" in text and "chown -R agent:agent /home/agent/.local" in text
