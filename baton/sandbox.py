"""Isolated Docker sandbox for Agents chat ("All permissions" mode).

Runs OpenCode ACP inside a disposable Linux container with:
  - ONLY the chosen folder bind-mounted at `/workspace` and, read-only, what the
    owner attached to this very conversation at `/uploads` (no host profile, no
    other Baton data, no Docker socket, no sibling folders);
  - all Linux capabilities dropped (`--cap-drop=ALL`) and `no-new-privileges`;
  - PID and memory limits (`--pids-limit`, `--memory`);
  - `host.docker.internal` wired to the host gateway so local `llama-server`
    models work without passing any cloud credentials into the container;
  - inline `OPENCODE_CONFIG_CONTENT` only (zero host `BATON_*` or GitHub tokens).
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
import re
import stat
import subprocess
import threading
import time
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import claude_own, programs
from .agents import ALWAYS_DENIED, NO_GIT_CHANGES, OPENCODE_ENV, _rule, with_servers
from .ping import _NO_WINDOW

DEFAULT_SANDBOX_IMAGE = "baton-opencode-sandbox:latest"
DEFAULT_AGENTS_SANDBOX_IMAGE = "baton-agents-sandbox:latest"
CONTAINER_WORKSPACE = "/workspace"
_OPENCODE_ENV = [a for k, v in OPENCODE_ENV.items() for a in ("-e", f"{k}={v}")]
CONTAINER_UPLOADS = "/uploads"          # HX-86: what he attached to this conversation, read-only
CHAT_AGENT_FULL = "baton-chat-full"


@dataclass(frozen=True)
class AgentSandboxProfile:
    """Isolated Docker named auth volume and runtime paths for one CLI agent."""
    volume: str
    mount_dst: str
    env: dict[str, str]
    login_cmd: tuple[str, ...]
    # How the CLI itself says whether it is signed in (GN-67). Baton reads only the
    # exit code (and, for agy, the model names it lists), never the volume's files.
    status_cmd: tuple[str, ...]


# Each CLI gets its own isolated Docker named volume (created when the owner runs
# `baton sandbox-login <agent>`). Baton never reads, stores, or copies credentials
# from the host, and one agent's container never sees another agent's auth volume.
AGENT_SANDBOX_PROFILES: dict[str, AgentSandboxProfile] = {
    "claude-code": AgentSandboxProfile(
        volume="baton-sandbox-claude-auth",
        mount_dst="/home/agent/.claude",
        env={"CLAUDE_CONFIG_DIR": "/home/agent/.claude", "DISABLE_AUTOUPDATER": "1", **claude_own.ENV},
        login_cmd=("claude",),
        # Exit 0 when signed in, 1 and "Not logged in" otherwise (Claude Code 2.1).
        status_cmd=("claude", "auth", "status", "--text"),
    ),
    "codex": AgentSandboxProfile(
        volume="baton-sandbox-codex-auth",
        mount_dst="/home/agent/.codex",
        env={"CODEX_HOME": "/home/agent/.codex"},
        login_cmd=("codex", "login", "--device-auth"),
        # Exit 0 when signed in, 1 and "Not logged in" otherwise (codex-cli 0.171).
        status_cmd=("codex", "login", "status"),
    ),
    "gemini": AgentSandboxProfile(
        volume="baton-sandbox-gemini-auth",
        mount_dst="/home/agent/.gemini",
        env={
            "XDG_CONFIG_HOME": "/home/agent/.gemini/xdg-config",
            "XDG_DATA_HOME": "/home/agent/.gemini/xdg-data",
        },
        login_cmd=("agy",),
        # agy 1.5 has no status command. Without a sign-in it skips fetching the
        # models ("Auth mode is unspecified" in its log) and lists none.
        status_cmd=("agy", "models"),
    ),
    # GN-133: OpenCode keeps its credentials and session database in
    # $XDG_DATA_HOME/opencode. An absolute XDG_DATA_HOME keeps that path on the
    # volume even when the policy sandbox runs it with `--user`/`HOME=/tmp` on Linux.
    # `--standalone` runs OpenCode's server inside the command instead of the
    # background service, which a throwaway container does not have.
    "opencode": AgentSandboxProfile(
        volume="baton-sandbox-opencode-auth",
        mount_dst="/home/agent/.local/share",
        env={"XDG_DATA_HOME": "/home/agent/.local/share"},
        login_cmd=("opencode", "auth", "login", "--standalone"),
        # @opencode/cli 2.4.1 exits 0 signed in or not; the JSON list of
        # integrations is empty ("[]") without a sign-in (checked 2026-12-07).
        status_cmd=("opencode", "auth", "list", "--standalone", "--format", "json"),
    ),
}

# Integrations whose stored sign-in lets OpenCode use OpenCode Go models (GN-133).
OPENCODE_SIGNIN_IDS = ("opencode", "opencode-go")
# The only provider OpenCode may load in an orchestration turn (GN-135): the policy
# config sets `enabled_providers` to it, so models from other providers (Zen's
# pay-as-you-go `opencode/*`, any other key in the volume) do not even load.
OPENCODE_POLICY_PROVIDERS = ("opencode-go",)


def opencode_policy_config(agents: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Inline OpenCode config for an orchestration turn: these agents and only
    the OpenCode Go provider (checked on `@opencode/cli` 2.4.1, 2026-12-07:
    with `--standalone`, `opencode models` then lists only `opencode-go/*`)."""
    return {
        "$schema": "https://opencode.ai/config.json",
        "enabled_providers": list(OPENCODE_POLICY_PROVIDERS),
        "agents": agents,
    }

# Allowed inside the isolated Docker container only: read, edit, and run shell
# commands in /workspace without asking, while still denying git push/commit,
# gh/sudo, external_directory, and OpenCode meta-tools as defense-in-depth.
FULL_RULES = (
    [_rule("*", "deny")]
    + [_rule(a, "allow") for a in ("read", "glob", "grep", "list", "edit", "shell")]
    + [_rule("shell", "deny", c) for c in NO_GIT_CHANGES]
    + ALWAYS_DENIED
)


def find_hardlinks(folder: Path, *, limit: int = 3) -> list[str]:
    """Return relative paths of regular files with st_nlink > 1 inside `folder`.

    A pre-existing hardlink inside the mounted workspace (on NTFS or POSIX)
    shares an inode with a file outside `/workspace` and remains readable from
    inside a bind-mounted Docker container. Refusing Full permissions when any
    hardlink is present closes that host-side exposure.

    Note: calls `os.lstat(entry.path)` rather than `entry.stat()`, because on
    Windows `DirEntry.stat()` reads `WIN32_FIND_DATA` where `st_nlink` is 0.
    """
    found: list[str] = []
    root = Path(os.path.realpath(folder))
    stack = [root]
    while stack and len(found) < limit:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            st = os.lstat(entry.path)
                            if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
                                found.append(os.path.relpath(entry.path, root))
                                if len(found) >= limit:
                                    break
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def is_local_opencode_model(model: str) -> bool:
    """True for OpenCode `local-*` models backed by a host llama-server (no credentials)."""
    provider = (model or "").split("/", 1)[0].strip().lower()
    return provider.startswith("local-") and "/" in (model or "")


_docker_probe_lock = threading.Lock()
_docker_probe_cache: dict[tuple[str, str, str, int], tuple[float, bool]] = {}
_DOCKER_OK_TTL = 20.0
_DOCKER_MISS_TTL = 5.0


def clear_docker_probe_cache() -> None:
    """Drop cached Docker availability results (e.g. after building an image or signing in)."""
    with _docker_probe_lock:
        _docker_probe_cache.clear()


def _cached_docker_probe(kind: str, arg: str, exe: str, fn) -> bool:
    key = (kind, arg, exe, id(subprocess.run))
    now = time.monotonic()
    with _docker_probe_lock:
        hit = _docker_probe_cache.get(key)
        if hit is not None and now < hit[0]:
            return hit[1]
    result = bool(fn())
    ttl = _DOCKER_OK_TTL if result else _DOCKER_MISS_TTL
    with _docker_probe_lock:
        if len(_docker_probe_cache) > 64:
            _docker_probe_cache.clear()
        _docker_probe_cache[key] = (time.monotonic() + ttl, result)
    return result


def find_docker() -> str | None:
    return programs.which("docker")


def docker_available(image: str = DEFAULT_SANDBOX_IMAGE) -> bool:
    """True only if Docker daemon is reachable AND the sandbox image exists locally."""
    if not image:
        return False
    exe = find_docker()
    if not exe:
        return False

    def _probe() -> bool:
        try:
            r = subprocess.run(
                [exe, "image", "inspect", image],
                capture_output=True, text=True, timeout=10,
                stdin=subprocess.DEVNULL, **_NO_WINDOW,
            )
            return r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    return _cached_docker_probe("image", image, exe, _probe)


def docker_volume_exists(volume: str) -> bool:
    """True only if Docker daemon is reachable AND the named volume exists."""
    if not volume:
        return False
    exe = find_docker()
    if not exe:
        return False

    def _probe() -> bool:
        try:
            r = subprocess.run(
                [exe, "volume", "inspect", volume],
                capture_output=True, text=True, timeout=10,
                stdin=subprocess.DEVNULL, **_NO_WINDOW,
            )
            return r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    return _cached_docker_probe("volume", volume, exe, _probe)


def docker_running() -> bool:
    """True if the Docker engine answers (Docker Desktop is started), not just installed."""
    exe = find_docker()
    if not exe:
        return False

    def _probe() -> bool:
        try:
            r = subprocess.run(
                [exe, "version", "--format", "{{.Server.Version}}"],
                capture_output=True, text=True, timeout=10,
                stdin=subprocess.DEVNULL, **_NO_WINDOW,
            )
            return r.returncode == 0 and bool(r.stdout.strip())
        except (OSError, subprocess.SubprocessError):
            return False

    return _cached_docker_probe("running", "", exe, _probe)


def sandbox_setup(agent: str, image: str, *, signin: bool | None = None) -> list[dict[str, str]]:
    """What is still missing before All permissions can start for `agent`, in the
    order to fix it (GN-46). Empty when everything is ready.

    Each step is `{"step": <name>, "command": <what to run>}`: `install` (no
    Docker on this computer), `start` (Docker Desktop is not running), `image`
    (the sandbox image is not built), `login` (the agent is not signed in inside
    the sandbox: no volume, or its own CLI says so, GN-67) and `signin_check`
    (the CLI could not be asked). Only the first missing ones are listed: without
    a running Docker, the image and the login cannot be checked yet.

    `signin` says whether the sign-in counts. By default it does for every agent
    with an auth volume except OpenCode: its chat sandbox runs local models with
    no credentials, so only the policy sandbox asks for OpenCode's (GN-133).
    """
    profile = AGENT_SANDBOX_PROFILES.get(agent)
    if signin is None:
        signin = agent != "opencode"
    if agent != "opencode" and profile is None:
        return [{"step": "unsupported", "command": ""}]
    if not find_docker():
        return [{"step": "install", "command": ""}]
    if not docker_running():
        return [{"step": "start", "command": ""}]
    steps: list[dict[str, str]] = []
    if not image or not docker_available(image):
        dockerfile = "opencode-sandbox" if agent == "opencode" else "agents-sandbox"
        steps.append({"step": "image",
                      "command": f"docker build -f docker/{dockerfile}.Dockerfile -t {image or 'IMAGE'} ."})
    if profile is not None and signin:
        login = f"baton sandbox-login {agent}"
        if not docker_volume_exists(profile.volume):
            steps.append({"step": "login", "command": login})
        elif not steps:
            # A volume can exist without a sign-in: an unfinished `codex login
            # --device-auth` left one on 2026-11-30 and the turn failed with 401 (GN-67).
            signed_in = agent_signed_in(agent, image)
            if signed_in is False:
                steps.append({"step": "login", "command": login})
            elif signed_in is None:
                steps.append({"step": "signin_check", "command": login})
    return steps


def setup_text(t: dict[str, str], steps: list[dict[str, str]]) -> str:
    """The missing steps as one sentence each, in the page's language."""
    lines = []
    for item in steps:
        text = t.get(f"ag_setup_{item['step']}", item["step"])
        lines.append(text.replace("{command}", item.get("command") or ""))
    return " ".join(lines)


def agent_sandbox_available(agent: str, image: str = DEFAULT_AGENTS_SANDBOX_IMAGE) -> bool:
    """True when the multi-CLI Docker sandbox image exists and the agent is signed in there."""
    if agent not in AGENT_SANDBOX_PROFILES or not image:
        return False
    return not sandbox_setup(agent, image)


# ---- Is the agent signed in inside its volume? (GN-67) ----------------------

SIGNED_IN_TTL = 300      # a "yes" is asked again after 5 minutes, in the background
NOT_SIGNED_IN_TTL = 20   # a "no" or "could not ask" soon, so a new sign-in shows quickly
SIGNIN_CHECK_TIMEOUT = 60
_AGY_MODEL_LINE = re.compile(r"gemini-[\w.-]+(\t|$)")
_signin_cache: dict[tuple[str, str], tuple[float, bool | None]] = {}
_signin_locks: dict[tuple[str, str], threading.Lock] = {}
_signin_guard = threading.Lock()
_log = logging.getLogger(__name__)


def sandbox_signin_command(
    agent: str,
    image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
    *,
    container_name: str,
    docker_bin: str | None = None,
) -> list[str]:
    """Throwaway `docker run` that asks the CLI whether it is signed in (GN-67).

    Same hardening as the login container: no host folder, only this agent's
    own auth volume, no terminal and nothing on standard input.
    """
    profile = AGENT_SANDBOX_PROFILES.get(agent)
    if profile is None:
        raise ValueError(f"Unsupported sandbox agent: {agent!r}")
    exe = docker_bin or find_docker() or "docker"
    args = [
        exe, "run", "--rm", "--init",
        "--name", container_name,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--pids-limit=256",
        "--memory=1g",
        "--mount", f"type=volume,src={profile.volume},dst={profile.mount_dst}",
    ]
    for k, v in profile.env.items():
        args.extend(["-e", f"{k}={v}"])
    args.append(image)
    args.extend(profile.status_cmd)
    return args


def _ask_signed_in(agent: str, image: str) -> bool | None:
    """Run the CLI's own status command once: True signed in, False not, None
    when it could not be asked (Docker error, missing command, timeout)."""
    name = f"baton-signin-{agent}-{uuid.uuid4().hex[:8]}"
    cmd = sandbox_signin_command(agent, image, container_name=name)
    gemini = agent == "gemini"
    reads_output = agent in ("gemini", "opencode")
    try:
        r = subprocess.run(
            cmd,
            # Only agy's model names and OpenCode's integration ids are read. Claude's
            # and Codex's answers can name the account, so they are thrown away and
            # only the exit code counts.
            stdout=subprocess.PIPE if reads_output else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace",
            timeout=SIGNIN_CHECK_TIMEOUT, stdin=subprocess.DEVNULL, **_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        _log.warning("Sign-in check for %s took over %s s", agent, SIGNIN_CHECK_TIMEOUT)
        # Killing `docker run` leaves the container running; remove it by name.
        stop_container(name)
        return None
    except (OSError, subprocess.SubprocessError) as exc:
        _log.warning("Sign-in check for %s could not run (%s)", agent, type(exc).__name__)
        return None
    if gemini:
        if r.returncode != 0:
            _log.warning("Sign-in check for gemini ended with exit code %s", r.returncode)
            return None
        return any(_AGY_MODEL_LINE.match(line.strip("\r\n ")) for line in (r.stdout or "").splitlines())
    if agent == "opencode":
        if r.returncode != 0:
            _log.warning("Sign-in check for opencode ended with exit code %s", r.returncode)
            return None
        return _opencode_signed_in(r.stdout or "")
    if r.returncode == 0:
        return True
    if r.returncode == 1:
        return False
    # 125-127: Docker could not start the container, or the command is missing.
    _log.warning("Sign-in check for %s ended with exit code %s", agent, r.returncode)
    return None


def _opencode_signed_in(output: str) -> bool | None:
    """True when `opencode auth list --format json` lists an OpenCode sign-in with at
    least one connection, False for none, None for an answer that is not that list.
    Only the integration ids are looked at; labels and methods are ignored."""
    try:
        data = json.loads(output)
    except ValueError:
        _log.warning("Sign-in check for opencode did not answer with JSON")
        return None
    if not isinstance(data, list):
        _log.warning("Sign-in check for opencode answered with an unexpected shape")
        return None
    return any(
        isinstance(item, dict) and item.get("id") in OPENCODE_SIGNIN_IDS and bool(item.get("connections"))
        for item in data
    )


def _refresh_signed_in(agent: str, image: str) -> bool | None:
    key = (agent, image)
    with _signin_guard:
        lock = _signin_locks.setdefault(key, threading.Lock())
    with lock:
        # Another caller may have asked while this one waited for the lock.
        expires, value = _signin_cache.get(key, (0.0, None))
        if time.monotonic() < expires:
            return value
        value = _ask_signed_in(agent, image)
        ttl = SIGNED_IN_TTL if value else NOT_SIGNED_IN_TTL
        _signin_cache[key] = (time.monotonic() + ttl, value)
        return value


def _refresh_in_background(agent: str, image: str) -> None:
    try:
        _refresh_signed_in(agent, image)
    except Exception as exc:
        _log.warning("Background sign-in check for %s failed (%s)", agent, type(exc).__name__)


def agent_signed_in(agent: str, image: str = DEFAULT_AGENTS_SANDBOX_IMAGE) -> bool | None:
    """Whether `agent` is signed in inside its sandbox volume, as its own CLI
    reports in a throwaway container (GN-67). Never reads the volume's files.

    Cached: a "yes" for 5 minutes, then kept while a background thread asks
    again, so a page waits for Docker only the first time; a "no" or None
    (could not ask) for 20 seconds, so a sign-in just finished shows up quickly.
    """
    key = (agent, image)
    expires, value = _signin_cache.get(key, (0.0, None))
    if time.monotonic() < expires:
        return value
    if value:
        lock = _signin_locks.get(key)
        if lock is None or not lock.locked():
            threading.Thread(target=_refresh_in_background, args=(agent, image), daemon=True,
                             name=f"signin-{agent}").start()
        return value
    return _refresh_signed_in(agent, image)


def forget_agent_check(agent: str, image: str) -> None:
    """An explicit account retry should see a login just completed, even after a cached miss."""
    profile = AGENT_SANDBOX_PROFILES[agent]
    with _signin_guard:
        _signin_cache.pop((agent, image), None)
    relevant = {("running", ""), ("image", image), ("volume", profile.volume)}
    with _docker_probe_lock:
        for key in list(_docker_probe_cache):
            if key[:2] in relevant:
                del _docker_probe_cache[key]


def forget_signin_checks() -> None:
    """Drop every cached answer (used by tests)."""
    _signin_cache.clear()


def local_provider_config(local_models: list[dict[str, Any]], *,
                          host: str = "host.docker.internal") -> dict[str, dict[str, Any]]:
    """Build OpenCode OpenAI-compatible provider entries for local llama-server models."""
    providers: dict[str, dict[str, Any]] = {}
    for m in local_models or []:
        port = m.get("port")
        mid = str(m.get("id") or "").strip()
        if not port or not mid:
            continue
        name = str(m.get("name") or mid)
        family = str(m.get("family_key") or "").strip()
        keys = [f"local-{mid}"]
        if family:
            keys.append(f"local-{family}")
        for key in keys:
            options: dict[str, Any] = {"baseURL": f"http://{host}:{port}/v1"}
            if host not in ("localhost", "127.0.0.1"):
                # llama-server started with `--cors-origins localhost` (Marco's models.json)
                # answers 403 "Cross-origin request not allowed" to any other Host name,
                # which OpenCode reports as "Authentication required" (seen 2026-11-30).
                # The request does reach this computer's own llama-server through Docker;
                # saying so in the Host header passes that check and leaves it in place
                # for web pages. llama-server still listens on 127.0.0.1 only.
                options["headers"] = {"Host": f"localhost:{port}"}
            prov = providers.setdefault(key, {
                "npm": "@ai-sdk/openai-compatible",
                "name": key,
                "options": options,
                "models": {},
            })
            prov["models"][mid] = {"name": name}
    return providers


def sandbox_opencode_config(local_models: list[dict[str, Any]], *,
                            mode: str = "full",
                            host: str = "host.docker.internal", servers: Sequence[str] = ()) -> dict[str, Any]:
    """Inline OpenCode config injected into the isolated container. `servers` (HX-69): his MCP servers it was given."""
    agent_name = CHAT_AGENT_FULL if mode == "full" else "baton-chat"
    rules = with_servers(FULL_RULES, servers, "allow") if mode == "full" else None
    cfg: dict[str, Any] = {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            agent_name: {
                "mode": "primary",
                "description": "Baton isolated Docker sandbox (All permissions inside /workspace)",
                "permissions": rules,
            }
        },
    }
    providers = local_provider_config(local_models, host=host)
    if providers:
        cfg["provider"] = providers
    return cfg


def safe_container_name(chat_id: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_.-]+", "-", chat_id).strip("-")[:40] or "session"
    return f"baton-sandbox-{slug}"


# Git refuses a repository owned by another user ("dubious ownership"). From inside
# the container, a folder mounted from Windows belongs to root while the agent runs
# as an ordinary user, so even `git status` failed (seen on Marco's PC, 2026-11-30).
# Only the mounted folder, the one the owner chose, is marked safe. Passed as
# environment, so it needs no image rebuild and no file in the folder.
GIT_SAFE_WORKSPACE = (
    "-e", "GIT_CONFIG_COUNT=1",
    "-e", "GIT_CONFIG_KEY_0=safe.directory",
    "-e", f"GIT_CONFIG_VALUE_0={CONTAINER_WORKSPACE}",
)


def _uploads_args(uploads: Sequence[Path]) -> list[str]:
    """HX-86: each folder with files of this conversation, at `/uploads/<its name>`."""
    return [a for folder in uploads if "," not in (src := os.path.realpath(folder))
            for a in ("--mount", f"type=bind,src={src},dst={CONTAINER_UPLOADS}/{folder.name},readonly")]


def sandbox_docker_command(
    folder: Path,
    image: str,
    config_json: str,
    *,
    container_name: str,
    cmd: list[str] | None = None,
    docker_bin: str | None = None,
    signin_volume: bool = False,
    network_args: list[str] | None = None,
    uploads: Sequence[Path] = (),
) -> list[str]:
    """Hardened `docker run` argv (never passed through a shell).

    `signin_volume` also mounts OpenCode's own sign-in volume (GN-133), so
    Confirm in the container (GN-179) can use OpenCode Go models. All
    permissions runs local models only and leaves it out.

    `network_args` puts the container behind an egress route (GN-193,
    `EgressRoute.docker_args()`): no `host.docker.internal`, local models go
    through the route's forward. Without it the container has Docker's default
    (open) network and reaches this computer's llama-server directly.
    """
    exe = docker_bin or find_docker() or "docker"
    src = os.path.realpath(folder)
    args = [
        exe, "run", "--rm", "-i", "--init",
        "--name", container_name,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--pids-limit=256",
        "--memory=4g",
    ]
    if network_args is None:
        args.append("--add-host=host.docker.internal:host-gateway")
    else:
        args.extend(network_args)
    if hasattr(os, "getuid") and hasattr(os, "getgid"):
        # Match host UID/GID on Linux so --cap-drop=ALL can write to /workspace
        # and created files keep host ownership instead of root.
        args.extend(["--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp"])
    args.extend(["--mount", f"type=bind,src={src},dst={CONTAINER_WORKSPACE}", *_uploads_args(uploads)])
    profile = AGENT_SANDBOX_PROFILES["opencode"] if signin_volume else None
    if profile is not None:
        args.extend(["--mount", f"type=volume,src={profile.volume},dst={profile.mount_dst}"])
    args.extend([
        "-w", CONTAINER_WORKSPACE,
        *GIT_SAFE_WORKSPACE,
        *[a for k, v in (profile.env.items() if profile else ()) for a in ("-e", f"{k}={v}")],
        "-e", f"OPENCODE_CONFIG_CONTENT={config_json}", *_OPENCODE_ENV,
        image,
        *(cmd or ["opencode", "acp"]),
    ])
    return args


def sandbox_agent_docker_command(
    agent: str,
    folder: Path,
    image: str,
    cmd: list[str],
    *,
    container_name: str,
    docker_bin: str | None = None,
    network_args: list[str] | None = None,
    uploads: Sequence[Path] = (),
) -> list[str]:
    """Hardened `docker run` argv for Claude Code, Codex, or Gemini inside Docker.

    Mounts ONLY the canonical workspace folder at `/workspace`, the files of this
    conversation read-only at `/uploads`, and the single agent's dedicated Docker
    named auth volume (never host profiles, other Baton data, other agents'
    volumes, Docker socket, or host secrets).

    `network_args` puts the container behind an egress route (Confirm, GN-193);
    without it the container gets Docker's default network.
    """
    profile = AGENT_SANDBOX_PROFILES.get(agent)
    if profile is None:
        raise ValueError(f"Unsupported sandbox agent: {agent!r}")
    exe = docker_bin or find_docker() or "docker"
    src = os.path.realpath(folder)
    args = [
        exe, "run", "--rm", "-i", "--init",
        "--name", container_name,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--pids-limit=256",
        "--memory=4g",
        *(network_args or []),
        "--mount", f"type=bind,src={src},dst={CONTAINER_WORKSPACE}",
        *_uploads_args(uploads),
        "--mount", f"type=volume,src={profile.volume},dst={profile.mount_dst}",
        "-w", CONTAINER_WORKSPACE,
        *GIT_SAFE_WORKSPACE,
    ]
    for k, v in profile.env.items():
        args.extend(["-e", f"{k}={v}"])
    args.append(image)
    args.extend(cmd)
    return args


_FORBIDDEN_SANDBOX_ENV_PREFIXES = ("BATON_", "GITHUB_", "GH_")


def sandbox_policy_docker_command(
    agent: str,
    folder: Path,
    cmd: list[str],
    *,
    container_name: str,
    read_only: bool = True,
    egress_mode: str = "none",
    image: str = "",
    pids_limit: int = 256,
    memory_limit: str = "4g",
    opencode_config_json: str = "",
    extra_env: dict[str, str] | None = None,
    docker_bin: str | None = None,
    egress_route: Any = None,
) -> list[str]:
    """Hardened `docker run` argv for policy-governed tasks (HU-01 / DS-03 check 5).

    Enforces:
      - hardlink refusal on the mounted workspace;
      - read-only `/workspace` mount whenever no write/delete grant applies;
      - explicit egress mode: `none` -> `--network=none`; `provider` -> the
        internal network and allowlist proxy of `egress_route` (HU-10,
        `baton.egress`). `provider` without a route is refused: the default
        Docker network would reach the whole internet;
      - dropped Linux capabilities, `no-new-privileges`, PID and memory caps;
      - allowlisted environment only (rejects `BATON_*`, `GITHUB_*`, `GH_*`);
      - dedicated single-agent auth volume (plus the inline config for OpenCode).
    """
    if egress_mode not in ("none", "provider"):
        raise ValueError(f"Unsupported sandbox egress mode: {egress_mode!r}")
    if egress_mode == "provider" and egress_route is None:
        raise ValueError("Provider egress needs an allowlist route (HU-10); refusing the open default network.")
    if pids_limit <= 0:
        raise ValueError("pids_limit must be positive")
    hardlinks = find_hardlinks(folder)
    if hardlinks:
        raise ValueError(f"Refusing sandbox mount with hardlinks in workspace: {', '.join(hardlinks)}")

    profile = AGENT_SANDBOX_PROFILES.get(agent)
    if agent != "opencode" and profile is None:
        raise ValueError(f"Unsupported policy sandbox agent: {agent!r}")
    resolved_image = image or (DEFAULT_SANDBOX_IMAGE if agent == "opencode" else DEFAULT_AGENTS_SANDBOX_IMAGE)
    exe = docker_bin or find_docker() or "docker"
    src = os.path.realpath(folder)
    mount_spec = f"type=bind,src={src},dst={CONTAINER_WORKSPACE}" + (",readonly" if read_only else "")

    args = [
        exe, "run", "--rm", "-i", "--init",
        "--name", container_name,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        f"--pids-limit={pids_limit}",
        f"--memory={memory_limit}",
    ]
    if egress_mode == "none":
        args.append("--network=none")
    else:
        args.extend(egress_route.docker_args())
    if agent == "opencode" and hasattr(os, "getuid") and hasattr(os, "getgid"):
        args.extend(["--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp"])
    args.extend(["--mount", mount_spec])
    if profile is not None:
        args.extend(["--mount", f"type=volume,src={profile.volume},dst={profile.mount_dst}"])
    args.extend(["-w", CONTAINER_WORKSPACE, *GIT_SAFE_WORKSPACE])
    if profile is not None:
        for k, v in profile.env.items():
            args.extend(["-e", f"{k}={v}"])
    if agent == "opencode" and opencode_config_json:
        args.extend(["-e", f"OPENCODE_CONFIG_CONTENT={opencode_config_json}", *_OPENCODE_ENV])
    for k, v in (extra_env or {}).items():
        upper = k.upper()
        if upper.startswith(_FORBIDDEN_SANDBOX_ENV_PREFIXES) or "TOKEN" in upper or "SECRET" in upper or "KEY" in upper:
            raise ValueError(f"Forbidden environment variable for sandbox: {k!r}")
        args.extend(["-e", f"{k}={v}"])
    args.append(resolved_image)
    args.extend(cmd)
    return args


def sandbox_check_docker_command(
    folder: Path,
    cmd: list[str],
    *,
    container_name: str,
    image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
    pids_limit: int = 256,
    memory_limit: str = "4g",
    extra_env: dict[str, str] | None = None,
    docker_bin: str | None = None,
    read_only: bool = True,
    network: str = "none",
) -> list[str]:
    """`docker run` argv for one owner-defined named check (GN-129).

    Stricter than a worker's container: no network at all (`--network=none`),
    the attempt's staging copy mounted read-only (a check cannot change what is
    published), no sign-in volume and no provider configuration, dropped Linux
    capabilities, `no-new-privileges`, PID and memory caps. `cmd` is the
    owner's argument list; it never goes through a shell.

    `read_only=False` mounts the folder writable: the local harness's approved
    `run_command` (GN-181) uses this same container, so a command may change the
    chosen folder but nothing else and reach no network. On Linux it then runs as
    the host user, so `--cap-drop=ALL` can still write and files keep their owner.

    `network="bridge"` is only for the local AI's own folder when the owner turned
    its internet on (Docker's default network); everything else keeps `none`.
    """
    if not cmd:
        raise ValueError("A named check needs a command.")
    if network not in ("none", "bridge"):
        raise ValueError(f"Unsupported network for a check container: {network!r}")
    hardlinks = find_hardlinks(folder)
    if hardlinks:
        raise ValueError(f"Refusing sandbox mount with hardlinks in workspace: {', '.join(hardlinks)}")
    exe = docker_bin or find_docker() or "docker"
    src = os.path.realpath(folder)
    args = [
        exe, "run", "--rm", "-i", "--init",
        "--name", container_name,
        f"--network={network}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        f"--pids-limit={pids_limit}",
        f"--memory={memory_limit}",
    ]
    if not read_only and hasattr(os, "getuid") and hasattr(os, "getgid"):
        args.extend(["--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp"])
    args.extend([
        "--mount", f"type=bind,src={src},dst={CONTAINER_WORKSPACE}" + (",readonly" if read_only else ""),
        "-w", CONTAINER_WORKSPACE, *GIT_SAFE_WORKSPACE,
    ])
    for k, v in (extra_env or {}).items():
        upper = k.upper()
        if upper.startswith(_FORBIDDEN_SANDBOX_ENV_PREFIXES) or "TOKEN" in upper or "SECRET" in upper or "KEY" in upper:
            raise ValueError(f"Forbidden environment variable for sandbox: {k!r}")
        args.extend(["-e", f"{k}={v}"])
    args.append(image)
    args.extend(cmd)
    return args


def sandbox_login_command(
    agent: str,
    image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
    *,
    docker_bin: str | None = None,
) -> list[str]:
    """Interactive one-time `docker run -it` command to sign in inside an agent's auth volume.

    Mounts NO host workspace or host profile; only the agent's dedicated Docker named volume.
    """
    profile = AGENT_SANDBOX_PROFILES.get(agent)
    if profile is None:
        raise ValueError(f"Unsupported sandbox agent: {agent!r}")
    exe = docker_bin or find_docker() or "docker"
    args = [
        exe, "run", "--rm", "-it", "--init",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--pids-limit=256",
        "--memory=4g",
        "--mount", f"type=volume,src={profile.volume},dst={profile.mount_dst}",
    ]
    for k, v in profile.env.items():
        args.extend(["-e", f"{k}={v}"])
    args.append(image)
    args.extend(profile.login_cmd)
    return args


def stop_container(container_name: str) -> None:
    """Best-effort container cleanup when closing or cancelling a sandboxed chat."""
    if not container_name:
        return
    exe = find_docker()
    if not exe:
        return
    try:
        subprocess.run(
            [exe, "rm", "-f", container_name],
            capture_output=True, text=True, timeout=10,
            stdin=subprocess.DEVNULL, **_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        pass
