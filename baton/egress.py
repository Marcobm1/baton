"""Destination allowlist for sandboxed orchestration turns (HU-10).

Before HU-10 a worker or colleague in "provider" mode used Docker's default
network: it could reach any address on the internet. Now each sandboxed turn
gets its own **egress route**:

1. a fresh Docker network created with `--internal`, which has no route out
   of the computer, not even to the host;
2. a small proxy container (`baton/egress_proxy.py`, run with the sandbox
   image's own `python3`) attached to that network *and* to Docker's default
   bridge. It tunnels HTTPS (`CONNECT`) only to the hosts in the allowlist;
3. the turn's container joins only the internal network, with `HTTPS_PROXY`
   pointing at the proxy.

The enforcement does not rely on the CLI being polite: a CLI that ignores
`HTTPS_PROXY` simply cannot connect anywhere. Docker 26 or later is needed so
the internal network's DNS does not answer outside names (CVE-2024-29018);
`live_check` verifies that on the real sandbox.

The allowlist is the provider's own API hosts (`PROVIDER_EGRESS_HOSTS`, or the
owner's `BATON_EGRESS_HOSTS_<AGENT>` override) plus the hosts a task's
`network_fetch` grants name. Everything else is refused and logged.

Since GN-193 (2026-12-09) a chat in Confirm uses the same kind of route: its
provider plus GitHub and the package registries (`confirm_hosts`). A local
model on this computer is reached through a plain TCP forward in the proxy to
one `llama-server` port (`EgressRoute.local_ports`), never through the allowlist.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from .ping import _NO_WINDOW

log = logging.getLogger(__name__)

PROXY_PORT = 3128
EGRESS_LABEL = "baton.egress=1"
_PROXY_SOURCE = Path(__file__).with_name("egress_proxy.py")

# What each CLI must reach to answer, signed in with the owner's subscription.
# First estimates from each vendor's documentation: the live check confirms them
# on the real sandbox, and the owner can replace a list without a code change
# with BATON_EGRESS_HOSTS_<AGENT> (for example BATON_EGRESS_HOSTS_CLAUDE_CODE).
PROVIDER_EGRESS_HOSTS: dict[str, tuple[str, ...]] = {
    "claude-code": ("api.anthropic.com", "console.anthropic.com", "platform.claude.com"),
    "codex": ("api.openai.com", "chatgpt.com", "auth.openai.com"),
    "gemini": ("cloudcode-pa.googleapis.com", "oauth2.googleapis.com", "generativelanguage.googleapis.com"),
    "opencode": ("opencode.ai", "models.dev"),
}
# Confirm's container (GN-193) also reaches GitHub (clone, fetch) and the package
# registries (pip, npm), and nothing else. The owner can replace the list with
# BATON_EGRESS_HOSTS_CONFIRM; the chat's "Open web" switch gives the open network.
CONFIRM_EGRESS_HOSTS: tuple[str, ...] = (
    "github.com", "codeload.github.com",
    "pypi.org", "files.pythonhosted.org",
    "registry.npmjs.org",
)
# Never on an allowlist, whatever the override says: the host itself and cloud metadata.
_NEVER = ("host.docker.internal", "gateway.docker.internal", "metadata.google.internal", "localhost")
_HOST_RE = re.compile(r"^\.?(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
# Something no provider needs: the live check expects the proxy to refuse it.
DENIED_PROBE_HOST = "example.com"


class EgressError(RuntimeError):
    """The egress route could not be built or checked; the turn must not start."""


def _env_key(agent: str) -> str:
    return "BATON_EGRESS_HOSTS_" + re.sub(r"[^A-Z0-9]", "_", agent.upper())


def _clean_hosts(hosts: Iterable[str]) -> tuple[str, ...]:
    out: list[str] = []
    for raw in hosts:
        host = raw.strip().lower().rstrip(".")
        if not host or host in _NEVER or not _HOST_RE.match(host):
            continue
        if re.fullmatch(r"[0-9.]+", host.lstrip(".")):
            continue                     # IP literals are never allowlisted
        out.append(host)
    return tuple(dict.fromkeys(out))


def provider_hosts(agent: str, environ: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """The API hosts `agent`'s CLI may reach (owner override first)."""
    env = os.environ if environ is None else environ
    override = env.get(_env_key(agent), "").strip()
    if override:
        return _clean_hosts(override.split(","))
    return _clean_hosts(PROVIDER_EGRESS_HOSTS.get(agent, ()))


def confirm_hosts(environ: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """What a Confirm chat may reach besides its provider (GN-193; owner override first)."""
    env = os.environ if environ is None else environ
    override = env.get(_env_key("confirm"), "").strip()
    if override:
        return _clean_hosts(override.split(","))
    return _clean_hosts(CONFIRM_EGRESS_HOSTS)


def clean_ports(ports: Iterable[object]) -> tuple[int, ...]:
    """Local-model ports a route may forward to this computer: real TCP ports, not the proxy's own."""
    out: list[int] = []
    for raw in ports:
        try:
            port = int(str(raw).strip())
        except (TypeError, ValueError):
            continue
        if 0 < port < 65536 and port != PROXY_PORT:
            out.append(port)
    return tuple(sorted(set(out)))


def allowlist(agent: str, extra_hosts: Iterable[str] = (), environ: Mapping[str, str] | None = None
              ) -> tuple[str, ...]:
    """Provider hosts plus the task's granted `network_fetch` hosts."""
    return _clean_hosts((*provider_hosts(agent, environ), *extra_hosts))


@dataclass(frozen=True)
class EgressRoute:
    """One turn's way out: the internal network and the proxy that guards it."""

    network: str
    proxy_name: str
    hosts: tuple[str, ...]
    # GN-193: this computer's llama-server ports the proxy forwards (Confirm with a
    # local model). The container talks to `<proxy_name>:<port>` instead of the host.
    local_ports: tuple[int, ...] = ()

    @property
    def proxy_url(self) -> str:
        return f"http://{self.proxy_name}:{PROXY_PORT}"

    def docker_args(self) -> list[str]:
        """`docker run` arguments that put a container behind this route."""
        url = self.proxy_url
        args = ["--network", self.network]
        for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
            args.extend(["-e", f"{key}={url}"])
        # Node 22+ only reads the proxy variables with this switch on.
        args.extend(["-e", "NODE_USE_ENV_PROXY=1"])
        if self.local_ports:
            # A local model is plain HTTP straight to the proxy's forward, not a tunnel.
            for key in ("NO_PROXY", "no_proxy"):
                args.extend(["-e", f"{key}={self.proxy_name}"])
        return args


Run = Callable[[list[str]], subprocess.CompletedProcess]


def _run_docker(argv: list[str]) -> subprocess.CompletedProcess:
    """Run one docker CLI command (tests replace this module function)."""
    return subprocess.run(argv, capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace", **_NO_WINDOW)


def _docker_exe() -> str:
    from .sandbox import find_docker
    return find_docker() or "docker"


class EgressGateway:
    """Opens and closes egress routes with the docker CLI.

    `run` executes one docker command; by default the module's `_run_docker`,
    looked up at call time so the test suite can replace it in one place.
    """

    def __init__(self, *, run: Run | None = None, docker_bin: str | None = None,
                 sleep: Callable[[float], None] = time.sleep, ready_attempts: int = 20,
                 environ: Mapping[str, str] | None = None) -> None:
        self._run_fn = run
        self._docker_bin = docker_bin
        self._sleep = sleep
        self._ready_attempts = ready_attempts
        self._environ = environ
        self._swept = False

    def _run(self, argv: list[str]) -> subprocess.CompletedProcess:
        return (self._run_fn or _run_docker)(argv)

    def _exe(self) -> str:
        return self._docker_bin or _docker_exe()

    def hosts(self, agent: str, extra_hosts: Iterable[str] = ()) -> tuple[str, ...]:
        return allowlist(agent, extra_hosts, self._environ)

    def proxy_command(self, route: EgressRoute, image: str) -> list[str]:
        """The proxy container: same hardening as the sandbox, read-only root, tiny caps.

        With `local_ports` it also forwards those ports to this computer
        (`host.docker.internal`), the only thing on the host it can reach."""
        argv = [
            self._exe(), "run", "-d", "--rm", "--init",
            "--name", route.proxy_name, "--label", EGRESS_LABEL,
            "--network", route.network,
            "--cap-drop=ALL", "--security-opt=no-new-privileges:true",
            "--pids-limit=64", "--memory=256m", "--read-only",
        ]
        if route.local_ports:
            argv.append("--add-host=host.docker.internal:host-gateway")
        argv.extend([
            "--entrypoint", "python3", image,
            "-I", "-c", _PROXY_SOURCE.read_text(encoding="utf-8"),
            "--port", str(PROXY_PORT), "--allow", ",".join(route.hosts),
        ])
        if route.local_ports:
            argv.extend(["--forward", ",".join(str(p) for p in route.local_ports)])
        return argv

    def open(self, agent: str, name: str, image: str, extra_hosts: Iterable[str] = (),
             local_ports: Iterable[object] = ()) -> EgressRoute:
        """Create the internal network and start its proxy. Raises EgressError."""
        hosts = self.hosts(agent, extra_hosts)
        if not hosts:
            raise EgressError(f"No allowed destinations are known for {agent}.")
        if not self._swept:
            self._swept = True
            self.sweep()
        route = EgressRoute(network=f"{name}-net", proxy_name=f"{name}-egress", hosts=hosts,
                            local_ports=clean_ports(local_ports))
        exe = self._exe()
        steps = [
            [exe, "network", "create", "--internal", "--label", EGRESS_LABEL, route.network],
            self.proxy_command(route, image),
            # Only the proxy also joins the default bridge, so only it can reach out.
            [exe, "network", "connect", "bridge", route.proxy_name],
        ]
        for argv in steps:
            if not self._ok(argv):
                self.close(route)
                raise EgressError(f"Could not prepare the egress route for {agent} (docker {argv[1]} failed).")
        for _ in range(self._ready_attempts):
            r = self._call([exe, "logs", route.proxy_name])
            if r is not None and "egress-proxy ready" in (r.stdout or "") + (r.stderr or ""):
                return route
            self._sleep(0.25)
        self.close(route)
        raise EgressError(f"The egress proxy for {agent} did not start.")

    def close(self, route: EgressRoute | None) -> None:
        """Remove the proxy and the network (best effort; never raises)."""
        if route is None:
            return
        exe = self._exe()
        self._call([exe, "rm", "-f", route.proxy_name])
        self._call([exe, "network", "rm", route.network])

    def sweep(self) -> int:
        """Remove routes a crash left behind (labelled `baton.egress=1`)."""
        exe = self._exe()
        removed = 0
        r = self._call([exe, "ps", "-aq", "--filter", f"label={EGRESS_LABEL}"])
        for cid in (r.stdout.split() if r is not None and r.returncode == 0 else []):
            self._call([exe, "rm", "-f", cid])
            removed += 1
        r = self._call([exe, "network", "ls", "-q", "--filter", f"label={EGRESS_LABEL}"])
        for nid in (r.stdout.split() if r is not None and r.returncode == 0 else []):
            self._call([exe, "network", "rm", nid])
            removed += 1
        return removed

    def _call(self, argv: list[str]) -> subprocess.CompletedProcess | None:
        try:
            return self._run(argv)
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("docker %s failed: %s", argv[1] if len(argv) > 1 else "?", type(exc).__name__)
            return None

    def _ok(self, argv: list[str]) -> bool:
        r = self._call(argv)
        return r is not None and r.returncode == 0


# ------------------------------------------------------------------ live check
_PROBE_SOURCE = r'''
import json, socket, sys
proxy_host, proxy_port = sys.argv[1], int(sys.argv[2])
allowed, denied = sys.argv[3].split(","), sys.argv[4]
def tunnel(host):
    try:
        s = socket.create_connection((proxy_host, proxy_port), timeout=10)
        s.sendall(("CONNECT %s:443 HTTP/1.1\r\nHost: %s:443\r\n\r\n" % (host, host)).encode())
        line = s.recv(200).split(b"\r\n", 1)[0].decode("latin-1")
        s.close()
        return line
    except OSError as exc:
        return "error " + type(exc).__name__
def direct(host, port):
    try:
        socket.create_connection((host, port), timeout=5).close()
        return "connected"
    except OSError as exc:
        return "blocked " + type(exc).__name__
def resolves(host):
    try:
        socket.getaddrinfo(host, 443)
        return True
    except OSError:
        return False
print(json.dumps({
    "allowed": {h: tunnel(h) for h in allowed if h and not h.startswith(".")},
    "denied": {denied: tunnel(denied)},
    "direct": {"1.1.1.1:443": direct("1.1.1.1", 443), "8.8.8.8:53": direct("8.8.8.8", 53)},
    "outside_dns": resolves(denied),
}))
'''


def judge_probe(report: dict) -> list[str]:
    """What the probe output says is wrong (empty when the route holds)."""
    problems: list[str] = []
    for host, line in (report.get("allowed") or {}).items():
        if " 200 " not in f" {line} ":
            problems.append(f"Allowed host {host} was not reachable through the proxy ({line}).")
    for host, line in (report.get("denied") or {}).items():
        if " 403 " not in f" {line} ":
            problems.append(f"Unlisted host {host} was not refused by the proxy ({line}).")
    for target, result in (report.get("direct") or {}).items():
        if not str(result).startswith("blocked"):
            problems.append(f"A direct connection to {target} left the internal network.")
    if report.get("outside_dns"):
        problems.append("The internal network resolved an outside name (Docker older than 26?).")
    if not report.get("allowed"):
        problems.append("No allowed host was probed.")
    return problems


def live_check(agent: str, image: str, gateway: EgressGateway | None = None, *,
               name: str = "") -> dict:
    """Probe a real route for `agent`: allowed hosts open, others refused, no direct way out.

    Needs Docker and the sandbox image; it opens TCP tunnels to the provider's
    hosts but sends no request and no credentials. Returns the evidence record.
    """
    gw = gateway or EgressGateway()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    route_name = name or f"baton-egress-check-{re.sub(r'[^a-z0-9-]', '-', agent)}-{stamp}"
    record: dict = {"agent": agent, "image": image, "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    try:
        route = gw.open(agent, route_name, image)
    except EgressError as exc:
        record.update(ok=False, problems=[str(exc)])
        return record
    try:
        argv = [gw._exe(), "run", "--rm", "--init", "--cap-drop=ALL",
                "--security-opt=no-new-privileges:true", "--pids-limit=64", "--memory=256m",
                *route.docker_args(), "--entrypoint", "python3", image, "-I", "-c", _PROBE_SOURCE,
                route.proxy_name, str(PROXY_PORT), ",".join(route.hosts), DENIED_PROBE_HOST]
        r = gw._call(argv)
        logs = gw._call([gw._exe(), "logs", route.proxy_name])
    finally:
        gw.close(route)
    record["hosts"] = list(route.hosts)
    try:
        report = json.loads((r.stdout or "").strip().splitlines()[-1]) if r is not None else {}
    except (ValueError, IndexError):
        report = {}
    record["probe"] = report
    record["proxy_log"] = [line for line in ((logs.stdout or "") if logs is not None else "").splitlines()
                           if line.startswith("{")][-50:]
    problems = judge_probe(report) if report else ["The probe container gave no report."]
    record.update(ok=not problems, problems=problems)
    return record
