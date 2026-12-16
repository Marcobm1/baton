"""GN-181: the local harness's approved `run_command` runs in a container.

No network (`--network=none`), only the chosen folder mounted writable at
`/workspace`, no sign-in volume. When Docker or the image is missing it
refuses and runs nothing on this computer. No Docker here: a fake `docker`
(`fake_docker.py`) records its argv and "runs" the command.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from baton import local_harness
from baton.local_harness import CommandSandbox, HarnessRun, LocalHarnessManager, ToolError, run_command_exec
from baton.sandbox import CONTAINER_WORKSPACE

FAKE_DOCKER = Path(__file__).with_name("fake_docker.py")


class FakeSandbox(CommandSandbox):
    """The real argv, handed to `fake_docker.py` instead of `docker`."""

    def __init__(self, *, ready: bool = True, steps: list[dict[str, str]] | None = None) -> None:
        super().__init__("img", docker_bin="docker")
        self.steps = [] if ready else (steps or [{"step": "start", "command": ""}])
        self.argvs: list[list[str]] = []
        self.stopped: list[str] = []

    def missing(self) -> list[dict[str, str]]:
        return list(self.steps)

    def argv(self, folder: Path, command: str, container_name: str, *, open_web: bool = False) -> list[str]:
        real = super().argv(folder, command, container_name, open_web=open_web)
        self.argvs.append(real)
        return [sys.executable, str(FAKE_DOCKER), *real[1:]]

    def stop(self, container_name: str) -> None:
        self.stopped.append(container_name)


def _run(tmp_path: Path, box: CommandSandbox) -> HarnessRun:
    return HarnessRun(model_id="m", model_name="M", workspace=tmp_path, command_sandbox=box)


def _mounts(argv: list[str]) -> list[str]:
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--mount"]


def test_argv_has_no_network_and_only_the_folder_mounted(tmp_path: Path):
    argv = CommandSandbox("img", docker_bin="docker").argv(tmp_path, "pytest -q", "baton-harness-x")
    assert argv[:2] == ["docker", "run"]
    assert "--network=none" in argv
    assert not any(a.startswith("--network=") and a != "--network=none" for a in argv)
    assert not any(a.startswith("--add-host") for a in argv)   # no way back to the host
    assert _mounts(argv) == [f"type=bind,src={os.path.realpath(tmp_path)},dst={CONTAINER_WORKSPACE}"]
    assert "--cap-drop=ALL" in argv and "--security-opt=no-new-privileges:true" in argv
    assert argv[argv.index("--name") + 1] == "baton-harness-x"
    env = [argv[i + 1] for i, a in enumerate(argv) if a == "-e"]
    assert not any(e.split("=", 1)[0].startswith(("BATON_", "GITHUB_", "GH_", "OPENCODE")) for e in env)
    # The command is one argument after the image; only the container's sh reads it.
    assert argv[-4:] == ["img", "sh", "-c", "pytest -q"]


def test_approved_command_runs_through_docker_without_secrets(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BATON_ACCESS_KEY", "super-secret-access-key")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_super_secret_token")
    box = FakeSandbox()
    out = run_command_exec(tmp_path, 'echo "hi there"', run=_run(tmp_path, box))
    assert out.startswith("Exit code: 0")
    assert 'RAN=echo "hi there"' in out          # quotes survive: no cmd.exe on the way
    assert "ENV=STRIPPED STRIPPED" in out
    argv = json.loads(next(line[5:] for line in out.splitlines() if line.startswith("ARGV=")))
    assert "--network=none" in argv and argv[-1] == 'echo "hi there"'
    assert len(box.argvs) == 1 and box.stopped == []


def test_exit_code_is_reported(tmp_path: Path):
    out = run_command_exec(tmp_path, "exit 3", run=_run(tmp_path, FakeSandbox()))
    assert out.startswith("Exit code: 3")


def test_not_ready_refuses_and_runs_nothing(tmp_path: Path):
    box = FakeSandbox(ready=False, steps=[{"step": "image", "command": "docker build -f x -t img ."}])
    with pytest.raises(ToolError) as err:
        run_command_exec(tmp_path, "echo hi", run=_run(tmp_path, box))
    text = str(err.value)
    assert "no network" in text and "docker build -f x -t img ." in text
    assert "Nothing ran on this computer." in text
    assert box.argvs == []


def test_docker_not_running_says_start_it(tmp_path: Path):
    with pytest.raises(ToolError, match="Docker Desktop is not running"):
        run_command_exec(tmp_path, "echo hi", run=_run(tmp_path, FakeSandbox(ready=False)))


def test_readiness_checks_docker_and_image_but_no_signin(monkeypatch):
    seen = []

    def fake_setup(agent, image, *, signin=None):
        seen.append((agent, image, signin))
        return []

    monkeypatch.setattr(local_harness, "sandbox_setup", fake_setup)
    assert CommandSandbox("my-image").missing() == []
    assert seen == [("claude-code", "my-image", False)]


def test_tests_never_see_a_ready_host_container():
    # conftest hides this computer's Docker: the default sandbox is "not ready".
    assert LocalHarnessManager().command_sandbox.missing()


def test_timeout_removes_the_container(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(local_harness, "COMMAND_TIMEOUT", 1)
    box = FakeSandbox()
    out = run_command_exec(tmp_path, "sleep 20", run=_run(tmp_path, box))
    assert out.startswith("Command timed out after 1s")
    name = box.argvs[0][box.argvs[0].index("--name") + 1]
    assert name.startswith("baton-harness-") and box.stopped == [name]


def test_hardlinks_in_the_folder_are_refused(tmp_path: Path):
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    try:
        os.link(tmp_path / "a.txt", tmp_path / "b.txt")
    except OSError:
        pytest.skip("no hardlinks on this file system")
    box = FakeSandbox()
    with pytest.raises(ToolError, match="hardlinks"):
        run_command_exec(tmp_path, "echo hi", run=_run(tmp_path, box))


def test_manager_hands_its_sandbox_to_each_run(tmp_path: Path):
    box = FakeSandbox()
    run = LocalHarnessManager(command_sandbox=box).create(model_id="m", model_name="M", workspace=tmp_path)
    assert run.command_sandbox is box
