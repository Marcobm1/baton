"""All permissions asks the agent's own CLI whether it is signed in (GN-67).

On 2026-11-30 Codex's auth volume existed after an unfinished `codex login
--device-auth`; Baton offered All permissions and the turn failed with 401.
No real Docker here: `subprocess.run` is replaced by a fake that answers as
the CLIs did on Marco's PC (exit 0 signed in, exit 1 "Not logged in").
"""
import subprocess
import threading
import time

import pytest
from fastapi.testclient import TestClient

from baton import agent_chat, sandbox
from baton.i18n import strings

import test_agents_phase2 as phase2

EN = strings("en")
IMAGE = "baton-agents-sandbox:latest"
_REAL_RUN = subprocess.run


class FakeDocker:
    """Records every sign-in `docker run` and answers with the given exit code and
    output. Anything else (the app's own git calls) runs for real: `subprocess`
    is one module shared by the whole app."""

    def __init__(self, returncode=0, stdout="", raises=None):
        self.returncode, self.stdout, self.raises = returncode, stdout, raises
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, cmd, *args, **kwargs):
        if not any(str(a).startswith("baton-signin-") for a in cmd):
            return _REAL_RUN(cmd, *args, **kwargs)
        self.calls.append((list(cmd), kwargs))
        if self.raises is not None:
            raise self.raises
        return subprocess.CompletedProcess(cmd, self.returncode, self.stdout, None)


@pytest.fixture(autouse=True)
def _fresh_cache():
    sandbox.forget_signin_checks()
    yield
    sandbox.forget_signin_checks()


@pytest.fixture
def docker_ready(monkeypatch):
    """Docker running, image built and the agent's volume present."""
    monkeypatch.setattr(sandbox, "find_docker", lambda: "docker")
    monkeypatch.setattr(sandbox, "docker_running", lambda: True)
    monkeypatch.setattr(sandbox, "docker_available", lambda image: True)
    monkeypatch.setattr(sandbox, "docker_volume_exists", lambda volume: True)


def _use(monkeypatch, fake):
    monkeypatch.setattr(sandbox.subprocess, "run", fake)
    return fake


@pytest.mark.parametrize("agent, status", [
    ("claude-code", ["claude", "auth", "status", "--text"]),
    ("codex", ["codex", "login", "status"]),
    ("gemini", ["agy", "models"]),
])
def test_the_check_asks_the_cli_in_a_throwaway_container(agent, status):
    profile = sandbox.AGENT_SANDBOX_PROFILES[agent]
    cmd = sandbox.sandbox_signin_command(agent, IMAGE, container_name="baton-signin-x", docker_bin="docker")
    assert cmd[:3] == ["docker", "run", "--rm"] and cmd[-len(status):] == status
    assert cmd[cmd.index(IMAGE) + 1:] == status
    for flag in ("--cap-drop=ALL", "--security-opt=no-new-privileges:true", "--pids-limit=256"):
        assert flag in cmd
    # Only its own volume: no host folder, no other agent's volume, no terminal.
    mounts = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--mount"]
    assert mounts == [f"type=volume,src={profile.volume},dst={profile.mount_dst}"]
    assert "-it" not in cmd and "-i" not in cmd and "/workspace" not in " ".join(cmd)


@pytest.mark.parametrize("agent, code, out, expected", [
    ("codex", 0, "", True),
    ("codex", 1, "", False),          # "Not logged in": the 2026-11-30 volume
    ("claude-code", 0, "", True),
    ("claude-code", 1, "", False),
    ("codex", 125, "", None),         # Docker could not start the container
    ("claude-code", 127, "", None),   # command missing in an old image
    ("gemini", 0, "Fetching available models...\ngemini-4-neon-high\tGemini 4 Neon (High)\n", True),
    ("gemini", 0, "Fetching available models...\n", False),   # agy lists none without a sign-in
    ("gemini", 2, "", None),
])
def test_the_exit_code_says_whether_it_is_signed_in(monkeypatch, agent, code, out, expected):
    fake = _use(monkeypatch, FakeDocker(code, out))
    assert sandbox.agent_signed_in(agent, IMAGE) is expected
    _cmd, kwargs = fake.calls[0]
    assert kwargs["stdin"] is subprocess.DEVNULL and kwargs["timeout"] == sandbox.SIGNIN_CHECK_TIMEOUT
    # Claude's and Codex's answers can name the account: never kept.
    if agent != "gemini":
        assert kwargs["stdout"] is subprocess.DEVNULL
    assert kwargs["stderr"] is subprocess.DEVNULL


def test_an_empty_volume_shows_the_login_step_on_the_page(tmp_path, monkeypatch, docker_ready):
    # The task's check: a volume without a finished sign-in shows the login step,
    # and All permissions is refused on the server too.
    monkeypatch.setattr(agent_chat, "sandbox_setup", sandbox.sandbox_setup)
    fake = _use(monkeypatch, FakeDocker(1))
    app, _scratch = phase2._make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        page = client.get("/chat?agent=codex").text
        login = EN["ag_setup_login"].replace("{command}", "baton sandbox-login codex")
        assert login in page
        assert 'data-sandbox-ready="0"' in page
        assert any(c[-3:] == ["codex", "login", "status"] for c, _ in fake.calls)
        csrf = page.split('data-csrf="')[1].split('"')[0]
        r = client.post("/api/agents", json={"agent": "codex", "folder": "scratch", "mode": "full",
                                             "model": "gpt-6.2-sol", "effort": "low"},
                        headers={"X-Baton-CSRF": csrf})
        assert r.status_code == 403 and r.json()["detail"] == login


def test_a_signed_in_volume_offers_all_permissions(tmp_path, monkeypatch, docker_ready):
    monkeypatch.setattr(agent_chat, "sandbox_setup", sandbox.sandbox_setup)
    _use(monkeypatch, FakeDocker(0))
    app, _scratch = phase2._make_app(tmp_path, monkeypatch)
    with TestClient(app) as client:
        page = client.get("/chat?agent=codex").text
        assert 'data-sandbox-ready="1"' in page
        assert EN["ag_setup_login"].split(" (")[0] not in page


def test_no_container_runs_when_the_volume_is_missing(monkeypatch, docker_ready):
    monkeypatch.setattr(sandbox, "docker_volume_exists", lambda volume: False)
    fake = _use(monkeypatch, FakeDocker(0))
    assert [s["step"] for s in sandbox.sandbox_setup("codex", IMAGE)] == ["login"]
    assert fake.calls == []


def test_answers_are_cached_a_no_for_less_time_than_a_yes(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(sandbox.time, "monotonic", lambda: clock[0])
    fake = _use(monkeypatch, FakeDocker(1))
    assert sandbox.agent_signed_in("codex", IMAGE) is False
    assert sandbox.agent_signed_in("codex", IMAGE) is False
    assert len(fake.calls) == 1
    # The owner finishes `baton sandbox-login codex`: seen within NOT_SIGNED_IN_TTL.
    fake.returncode = 0
    clock[0] += sandbox.NOT_SIGNED_IN_TTL + 1
    assert sandbox.agent_signed_in("codex", IMAGE) is True
    assert len(fake.calls) == 2
    clock[0] += sandbox.SIGNED_IN_TTL - 5
    assert sandbox.agent_signed_in("codex", IMAGE) is True
    assert len(fake.calls) == 2


def test_an_expired_yes_is_kept_while_it_is_asked_again_in_the_background(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(sandbox.time, "monotonic", lambda: clock[0])
    fake = _use(monkeypatch, FakeDocker(0))
    assert sandbox.agent_signed_in("codex", IMAGE) is True
    started, go = [], threading.Event()
    real_refresh = sandbox._refresh_in_background

    def held_refresh(agent, image):
        started.append((agent, image))
        go.wait(10)
        real_refresh(agent, image)
    monkeypatch.setattr(sandbox, "_refresh_in_background", held_refresh)
    clock[0] += sandbox.SIGNED_IN_TTL + 1
    fake.returncode = 1
    # The page does not wait for Docker: it gets the last answer at once...
    assert sandbox.agent_signed_in("codex", IMAGE) is True
    assert len(fake.calls) == 1
    # ...and the background check stores the new one.
    go.set()
    for _ in range(6000):
        if sandbox._signin_cache[("codex", IMAGE)][1] is False:
            break
        time.sleep(0.01)
    assert started == [("codex", IMAGE)] and len(fake.calls) == 2
    assert sandbox.agent_signed_in("codex", IMAGE) is False


def test_a_hung_check_is_stopped_and_says_it_could_not_ask(monkeypatch):
    stopped = []
    monkeypatch.setattr(sandbox, "stop_container", stopped.append)
    _use(monkeypatch, FakeDocker(raises=subprocess.TimeoutExpired("docker", 60)))
    assert sandbox.agent_signed_in("codex", IMAGE) is None
    assert len(stopped) == 1 and stopped[0].startswith("baton-signin-codex-")
    text = sandbox.setup_text(EN, [{"step": "signin_check", "command": "baton sandbox-login codex"}])
    assert "baton sandbox-login codex" in text and "{command}" not in text


def test_docker_not_found_is_not_a_crash(monkeypatch):
    _use(monkeypatch, FakeDocker(raises=FileNotFoundError("docker")))
    assert sandbox.agent_signed_in("claude-code", IMAGE) is None
