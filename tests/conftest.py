"""Setup shared by every test: keep the suite independent of this computer.

Huo runs the whole suite on the owner's PC before every self-update. Since
GN-46/GN-65 that PC has the agents' Docker image and signed-in volumes, so the
real ``sandbox_setup()`` said "ready" there and tests that expect All
permissions to be unavailable failed only on that PC, blocking updates (GN-70).

The PC also has Codex's own session logs in ``~/.codex``. ``Settings`` reads
them by default, so a Codex chat goal saw the owner's real quota and stopped
with "quota" whenever his Codex window was under 10 % (GN-98).
"""

import os
from pathlib import Path

import pytest

from baton import agent_chat, config, egress, ping, plain_report, quotas


def _host_codex_homes() -> set[Path]:
    homes = {Path(config.Settings.codex_home), Path.home() / ".codex"}
    if os.environ.get("CODEX_HOME"):
        homes.add(Path(os.environ["CODEX_HOME"]))
    return {p.resolve() for p in homes}


_HOST_CODEX_HOMES = _host_codex_homes()


@pytest.fixture(autouse=True)
def _host_sandbox_not_ready(monkeypatch):
    # As on a computer with Docker but no sandbox image built. A test that needs
    # a ready sandbox injects ``sandbox_command`` / ``agent_sandbox_command`` or
    # patches this name again; tests of ``baton.sandbox`` itself are unaffected.
    monkeypatch.setattr(agent_chat, "sandbox_setup",
                        lambda agent, image: [{"step": "image", "command": ""}])


@pytest.fixture(autouse=True)
def _host_docker_not_watched(monkeypatch):
    # GN-103: the minute tick asks the Docker engine whether it answers. No test may
    # ask this computer's Docker (or raise an alert about it): "no Docker here".
    # Tests of the watch inject their own probe.
    from baton import docker_watch

    monkeypatch.setattr(docker_watch, "engine_state", lambda: "absent")


@pytest.fixture(autouse=True)
def _host_docker_hidden_from_egress(monkeypatch):
    # HU-10: a managed worker or colleague opens an egress route (a Docker network
    # and a proxy container) before it starts. No test may touch the host's Docker:
    # every docker command the gateway runs "succeeds" here and the proxy says it
    # is ready. Tests of the gateway itself inject their own ``run``.
    import subprocess

    calls: list[list[str]] = []

    def fake_docker(argv):
        calls.append(list(argv))
        out = "egress-proxy ready\n" if len(argv) > 1 and argv[1] == "logs" else ""
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

    monkeypatch.setattr(egress, "_run_docker", fake_docker)
    return calls


@pytest.fixture(autouse=True)
def _host_codex_logs_hidden(monkeypatch):
    # As on a computer where Codex never ran: the host's Codex home reads no
    # quota windows. A test that wants readings writes logs under its own
    # ``tmp_path`` (or patches ``quotas.all_windows``), which still work.
    real = quotas.codex_windows

    def codex_windows(codex_home, *args, **kwargs):
        if Path(codex_home).resolve() in _HOST_CODEX_HOMES:
            return []
        return real(codex_home, *args, **kwargs)

    monkeypatch.setattr(quotas, "codex_windows", codex_windows)
    monkeypatch.setattr(ping, "codex_windows", codex_windows)


@pytest.fixture(autouse=True)
def _host_models_hidden_from_plain_reports(monkeypatch):
    # GN-99: a finished task's Telegram report is rewritten by a real model CLI
    # (Claude Code, Codex, OpenCode). No test may call one: every model "fails"
    # here, so the report goes out unchanged. Tests of the rewrite inject a runner.
    def no_model(entry, report, **kwargs):
        raise plain_report.RewriteError("no real model in tests")

    monkeypatch.setattr(plain_report, "run_model", no_model)
