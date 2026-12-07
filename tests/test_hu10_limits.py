"""HU-10: provider network allowlist, turn caps and one quota admission.

Every test is hermetic: Docker is a recorded fake (or the conftest fake), the
proxy is exercised on 127.0.0.1 sockets, and no provider is ever called.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from test_workflow_bridge import (
    FOLDER_RES,
    OWNER,
    _attempt_request,
    _build_env,
    _folder_task,
    _make_mandate,
    _wait_for_task,
)
from townhall.models import Participant, TurnRequest
from townhall.workflow import Capability, Operation, ProviderEligibility
from townhall.workflow_store import HostOutcome

from baton import colleague_transport, egress, egress_proxy, workflow_bridge
from baton.colleague_transport import ContainedColleagueAdapter, _opencode_config
from baton.egress import EgressError, EgressGateway, EgressRoute, allowlist, judge_probe, provider_hosts


# ------------------------------------------------------------------ the proxy
def test_host_allowed_matches_exact_names_and_dot_suffixes_only():
    allow = ("api.anthropic.com", ".example.org")
    assert egress_proxy.host_allowed("api.anthropic.com", allow)
    assert egress_proxy.host_allowed("API.Anthropic.com.", allow)
    assert egress_proxy.host_allowed("a.example.org", allow)
    assert not egress_proxy.host_allowed("example.org", allow)          # the suffix alone is not a host
    assert not egress_proxy.host_allowed("evil-api.anthropic.com", allow)
    assert not egress_proxy.host_allowed("api.anthropic.com.evil.net", allow)
    assert not egress_proxy.host_allowed("", allow)


@pytest.fixture
def upstream():
    """A local echo server standing in for a provider's API."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)

    def serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                data = conn.recv(1024)
                conn.sendall(b"echo:" + data)

    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()[1]
    srv.close()


def _start_proxy(allow, ports, *, allow_private):
    server = egress_proxy.make_server("127.0.0.1", 0, allow, ports=frozenset(ports), allow_private=allow_private)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _ask(proxy_port: int, request: bytes) -> tuple[str, socket.socket]:
    s = socket.create_connection(("127.0.0.1", proxy_port), timeout=10)
    s.sendall(request)
    status = s.recv(200).split(b"\r\n", 1)[0].decode()
    return status, s


def test_proxy_tunnels_allowed_hosts_and_refuses_everything_else(upstream):
    server = _start_proxy(("localhost",), {upstream}, allow_private=True)
    port = server.server_address[1]
    try:
        status, s = _ask(port, f"CONNECT localhost:{upstream} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        assert " 200 " in status
        s.sendall(b"hello")
        assert s.recv(100) == b"echo:hello"
        s.close()
        # Unlisted host: refused before any lookup (no network needed).
        status, s = _ask(port, f"CONNECT example.com:{upstream} HTTP/1.1\r\n\r\n".encode())
        assert " 403 " in status
        s.close()
        # Listed host, wrong port.
        status, s = _ask(port, b"CONNECT localhost:22 HTTP/1.1\r\n\r\n")
        assert " 403 " in status
        s.close()
        # Plain HTTP (no tunnel) is never forwarded.
        status, s = _ask(port, b"GET http://localhost/ HTTP/1.1\r\nHost: localhost\r\n\r\n")
        assert " 405 " in status
        s.close()
    finally:
        server.shutdown()
        server.server_close()


def test_proxy_refuses_a_listed_name_that_points_at_a_private_address(upstream):
    server = _start_proxy(("localhost",), {upstream}, allow_private=False)
    try:
        status, s = _ask(server.server_address[1], f"CONNECT localhost:{upstream} HTTP/1.1\r\n\r\n".encode())
        assert " 403 " in status
        s.close()
    finally:
        server.shutdown()
        server.server_close()


def test_proxy_source_runs_as_a_standalone_script():
    """It is passed to `python3 -I -c` in the container: no Baton imports allowed."""
    src = Path(egress_proxy.__file__).read_text(encoding="utf-8")
    assert "from baton" not in src and "from ." not in src
    r = subprocess.run([sys.executable, "-I", "-c", src, "--help"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "--allow" in r.stdout


# ---------------------------------------------------------------- allowlists
def test_allowlist_is_the_provider_api_plus_granted_hosts_and_never_the_host():
    assert "api.anthropic.com" in provider_hosts("claude-code", {})
    assert "api.openai.com" in provider_hosts("codex", {})
    assert provider_hosts("unknown", {}) == ()
    env = {"BATON_EGRESS_HOSTS_CLAUDE_CODE": "api.anthropic.com, host.docker.internal, 10.0.0.1, bad host"}
    assert provider_hosts("claude-code", env) == ("api.anthropic.com",)
    assert allowlist("opencode", ["docs.python.org", "localhost"], {}) == ("opencode.ai", "models.dev",
                                                                           "docs.python.org")


def test_route_puts_the_container_on_the_internal_network_behind_the_proxy():
    route = EgressRoute("r-net", "r-egress", ("api.openai.com",))
    args = route.docker_args()
    assert args[:2] == ["--network", "r-net"]
    assert "HTTPS_PROXY=http://r-egress:3128" in args and "NODE_USE_ENV_PROXY=1" in args


# ------------------------------------------------------------------- gateway
class RecordingDocker:
    def __init__(self, *, fail: str = "", ready: bool = True, probe: dict | None = None):
        self.calls: list[list[str]] = []
        self.fail = fail
        self.ready = ready
        self.probe = probe

    def __call__(self, argv):
        self.calls.append(list(argv))
        verb = " ".join(argv[1:3])
        rc, out = 0, ""
        if self.fail and verb.startswith(self.fail):
            rc = 1
        if argv[1] == "logs":
            out = ("egress-proxy ready {}\n" if self.ready else "") + '{"event": "deny", "host": "example.com"}\n'
        if argv[1] == "run" and "-d" not in argv and self.probe is not None:
            out = json.dumps(self.probe) + "\n"
        return subprocess.CompletedProcess(argv, rc, stdout=out, stderr="")


def test_gateway_builds_an_internal_network_and_a_hardened_proxy():
    docker = RecordingDocker()
    gw = EgressGateway(run=docker, docker_bin="docker", sleep=lambda s: None, environ={})
    route = gw.open("claude-code", "baton-policy-t1", "img:1", ["docs.python.org"])
    assert route == EgressRoute("baton-policy-t1-net", "baton-policy-t1-egress",
                                ("api.anthropic.com", "console.anthropic.com", "platform.claude.com",
                                 "docs.python.org"))
    verbs = [c[1:3] for c in docker.calls]
    assert verbs[0] == ["ps", "-aq"] and verbs[1] == ["network", "ls"]          # first use sweeps leftovers
    create = next(c for c in docker.calls if c[1:3] == ["network", "create"])
    assert "--internal" in create and create[-1] == "baton-policy-t1-net"
    proxy = next(c for c in docker.calls if c[1] == "run")
    for flag in ("--cap-drop=ALL", "--read-only", "--security-opt=no-new-privileges:true"):
        assert flag in proxy
    assert proxy[proxy.index("--network") + 1] == "baton-policy-t1-net"
    assert proxy[proxy.index("--allow") + 1] == ",".join(route.hosts)
    assert ["docker", "network", "connect", "bridge", "baton-policy-t1-egress"] in docker.calls
    docker.calls.clear()
    gw.close(route)
    assert docker.calls == [["docker", "rm", "-f", "baton-policy-t1-egress"],
                            ["docker", "network", "rm", "baton-policy-t1-net"]]


@pytest.mark.parametrize("fail,ready", [("network create", True), ("network connect", True), ("", False)])
def test_gateway_fails_closed_and_cleans_up(fail, ready):
    docker = RecordingDocker(fail=fail, ready=ready)
    gw = EgressGateway(run=docker, docker_bin="docker", sleep=lambda s: None, ready_attempts=2, environ={})
    with pytest.raises(EgressError):
        gw.open("codex", "c1", "img")
    assert ["docker", "rm", "-f", "c1-egress"] in docker.calls
    assert ["docker", "network", "rm", "c1-net"] in docker.calls


def test_gateway_refuses_a_provider_with_no_known_hosts():
    with pytest.raises(EgressError, match="No allowed destinations"):
        EgressGateway(run=RecordingDocker(), environ={}).open("mystery", "m1", "img")


GOOD_PROBE = {
    "allowed": {"api.anthropic.com": "HTTP/1.1 200 Connection established"},
    "denied": {"example.com": "HTTP/1.1 403 Forbidden"},
    "direct": {"1.1.1.1:443": "blocked OSError", "8.8.8.8:53": "blocked TimeoutError"},
    "outside_dns": False,
}


def test_live_check_records_evidence_and_judges_the_probe():
    docker = RecordingDocker(probe=GOOD_PROBE)
    gw = EgressGateway(run=docker, docker_bin="docker", sleep=lambda s: None,
                       environ={"BATON_EGRESS_HOSTS_CLAUDE_CODE": "api.anthropic.com"})
    record = egress.live_check("claude-code", "img", gw, name="chk")
    assert record["ok"] is True and record["problems"] == [] and record["hosts"] == ["api.anthropic.com"]
    assert record["proxy_log"] == ['{"event": "deny", "host": "example.com"}']
    probe = next(c for c in docker.calls if c[1] == "run" and "-d" not in c)
    assert probe[probe.index("--network") + 1] == "chk-net" and "--cap-drop=ALL" in probe
    assert ["docker", "network", "rm", "chk-net"] in docker.calls            # the route is closed

    leaky = {**GOOD_PROBE, "denied": {"example.com": "HTTP/1.1 200 Connection established"},
             "direct": {"1.1.1.1:443": "connected"}, "outside_dns": True}
    problems = judge_probe(leaky)
    assert len(problems) == 3
    assert any("example.com" in p for p in problems) and any("1.1.1.1" in p for p in problems)


# ------------------------------------------------------- workers: egress + caps
class FakeGateway:
    def __init__(self):
        self.opened: list[tuple] = []
        self.closed: list[EgressRoute | None] = []

    def open(self, agent, name, image, extra_hosts=()):
        route = EgressRoute(f"{name}-net", f"{name}-egress", (*egress.provider_hosts(agent, {}), *extra_hosts))
        self.opened.append((agent, name, image, tuple(extra_hosts)))
        return route

    def close(self, route):
        self.closed.append(route)


def test_worker_reaches_only_its_provider_and_granted_hosts_and_the_route_closes(tmp_path):
    script = "import pathlib; pathlib.Path('summary.md').write_text('Total: 12')"
    clock, _, _, store, _, bridge, calls, _, _, _ = _build_env(tmp_path, script_code=script)
    gw = FakeGateway()
    bridge.egress_gateway = gw
    caps = (Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "summary.md"),
            Capability(Operation.NETWORK_FETCH, FOLDER_RES, "docs.python.org"))
    bridge.register_mandate(_make_mandate(clock, caps), registered_by=OWNER)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1), _folder_task(caps=caps))
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "done", done.message
    call = calls[0]
    assert call["egress_mode"] == "provider"
    assert call["egress_route"].hosts == ("api.anthropic.com", "console.anthropic.com", "platform.claude.com",
                                          "docs.python.org")
    assert gw.opened[0][3] == ("docs.python.org",)
    assert gw.closed == [call["egress_route"]]                    # closed when the run ended
    # Claude enforces the mandate's turn cap itself.
    inner = call["inner_cmd"]
    assert inner[inner.index("--max-turns") + 1] == "4"


def test_a_worker_whose_route_cannot_open_never_starts(tmp_path):
    clock, _, briefs, store, _, bridge, calls, _, _, _ = _build_env(tmp_path, script_code="pass")

    class BrokenGateway(FakeGateway):
        def open(self, *a, **k):
            raise EgressError("docker network create failed")

    bridge.egress_gateway = BrokenGateway()
    bridge.register_mandate(_make_mandate(clock, _folder_task().capabilities), registered_by=OWNER)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1), _folder_task())
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "failed" and "Sandbox not started" in done.message
    assert not calls and not (briefs / "summary.md").exists()


def test_opencode_worker_gets_the_turn_cap_as_agent_steps(tmp_path):
    clock, _, _, store, _, bridge, calls, _, _, _ = _build_env(tmp_path, script_code="pass")
    bridge.egress_gateway = FakeGateway()
    providers = (ProviderEligibility("worker", "opencode", ("public",)),)
    bridge.register_mandate(_make_mandate(clock, _folder_task().capabilities, providers=providers,
                                          cost={"quota_percent:opencode": 20}), registered_by=OWNER)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1, worker_id="opencode"), _folder_task(),
                               model="opencode-go/glm-5.3")
    _wait_for_task(store, rec.queue_task_id)
    config = json.loads(calls[0]["opencode_config_json"])
    assert config["agents"]["baton-policy-rw"]["steps"] == 4


def test_gemini_is_refused_without_an_enforced_turn_cap(tmp_path):
    """Codex was refused here too until GN-101 (tests/test_gn101_codex_turns.py)."""
    clock, _, _, _, _, bridge, _, _, _, _ = _build_env(tmp_path)
    bridge.automation_allowed = lambda agent: True
    providers = (ProviderEligibility("worker", "gemini", ("public",)),)
    bridge.register_mandate(_make_mandate(clock, _folder_task().capabilities, providers=providers,
                                          cost={"quota_percent:gemini": 20}), registered_by=OWNER)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1, worker_id="gemini"), _folder_task())
    assert rec.outcome == HostOutcome.REFUSED and "no turn cap Baton can enforce" in rec.reason
    assert "no turn cap" in bridge.colleague_denial("gemini")
    assert bridge.colleague_denial("claude-code") is None
    assert bridge.colleague_denial("codex") is None
    assert set(workflow_bridge.TURN_CAP_ENFORCEMENT) == {"claude-code", "codex", "opencode"}


def test_colleague_turn_caps_match_and_reach_each_cli():
    assert colleague_transport.COLLEAGUE_MAX_TURNS == workflow_bridge.COLLEAGUE_MAX_TURNS
    config = json.loads(_opencode_config(3))
    assert all(agent["steps"] == 3 for agent in config["agents"].values())


# ------------------------------------------------------- one quota admission
def _quota_env(tmp_path, left: float):
    clock, _, _, _, runner, bridge, _, _, _, _ = _build_env(tmp_path)
    runner.dispatch = lambda: None                 # attempts stay queued and keep their reservation
    bridge.quota_left = lambda agent: left
    bridge.register_mandate(_make_mandate(clock, (
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "a.md"),
        Capability(Operation.WRITE_ARTIFACT, FOLDER_RES, "b.md"),
    )), registered_by=OWNER)
    return bridge


def test_a_colleague_counts_worker_reservations_before_the_floor(tmp_path):
    """The HU-04 example: 29 % left, floor 25 %, a worker holds 4 %: no colleague turn."""
    bridge = _quota_env(tmp_path, 29.0)
    assert bridge.colleague_denial("claude-code") is None          # 29 - 25 = 4 covers a 3 % turn
    worker = bridge.submit_attempt(_attempt_request("a", 1), _folder_task("a", out_path="a.md"))
    assert worker.outcome is None
    denial = bridge.colleague_denial("claude-code")
    assert denial and "4% held" in denial and "needs 3%" in denial
    refused, release = bridge.admit_colleague("claude-code")
    assert refused == denial
    release()                                                     # harmless when nothing was held


def test_a_colleague_turn_in_flight_holds_quota_against_workers(tmp_path):
    bridge = _quota_env(tmp_path, 31.0)                           # 6 % above the floor
    denial, release = bridge.admit_colleague("claude-code")      # holds 3 %
    assert denial is None
    blocked = bridge.submit_attempt(_attempt_request("a", 1), _folder_task("a", out_path="a.md"))
    assert blocked.outcome == HostOutcome.REFUSED and "3% held" in blocked.reason
    second, release_second = bridge.admit_colleague("claude-code")   # 3 % still fits
    assert second is None
    third, _ = bridge.admit_colleague("claude-code")
    assert third and "6% held" in third
    release()
    release_second()
    admitted = bridge.submit_attempt(_attempt_request("b", 1), _folder_task("b", out_path="b.md"))
    assert admitted.outcome is None and admitted.queue_task_id


def test_the_colleague_adapter_releases_its_hold_whatever_happens(tmp_path):
    released: list[str] = []

    def admit(provider, model):
        return None, lambda: released.append(provider)

    def broken_builder(*a, **k):
        raise ValueError("hardlinks")

    request = TurnRequest("s", "review_result", 1, Participant("claude-code", "Claude", "claude-code", ""), "s", "u")
    adapter = ContainedColleagueAdapter("claude-code", admit=admit, scratch_dir=tmp_path,
                                        command_builder=broken_builder, egress=FakeGateway())
    assert "could not be built" in adapter.run_turn(request).error

    class BrokenGateway(FakeGateway):
        def open(self, *a, **k):
            raise EgressError("no network")

    adapter = ContainedColleagueAdapter("claude-code", admit=admit, scratch_dir=tmp_path,
                                        command_builder=broken_builder, egress=BrokenGateway())
    assert "network route" in adapter.run_turn(request).error
    assert released == ["claude-code", "claude-code"]
