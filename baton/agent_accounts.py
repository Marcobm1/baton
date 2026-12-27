"""HX-145: ask this computer's CLIs about their sessions without exposing account details."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import tempfile
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from . import agent_health, ping, sandbox
from .agent_updates import AgentUpdates

if TYPE_CHECKING:
    from .routes.deps import AppContext

_log = logging.getLogger(__name__)

PROVIDERS = ("codex", "claude-code", "gemini")


def _gemini(exe: str) -> bool | None:
    """The same zero-turn usage command as ping.fetch_gemini_quota, without writing a snapshot."""
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(
            [exe, "-p", "/usage", "--output-format", "json", "--print-timeout", "10s"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=agent_health.ANSWER_TIMEOUT,
            stdin=subprocess.DEVNULL, env=ping.agent_env(), cwd=work, **ping._NO_WINDOW,
        )
    if result.returncode == 0 and ping.parse_agy_usage(result.stdout):
        return True
    if result.returncode and any(s in (result.stdout + result.stderr).lower() for s in ("not logged in", "not signed in")):
        return False
    return None


def _check(versions: AgentUpdates, agent: str) -> str:
    """A missing program, an explicit sign-out and an inconclusive answer need different actions."""
    try:
        if versions.holds(agent):
            return "unknown"
        exe = versions._exe(agent, again=True)
        if not exe:
            return "missing"
        answer = _gemini(exe) if agent == "gemini" else agent_health.signed_in(agent, exe)
        return {True: "ready", False: "signed-out", None: "unknown"}[answer]
    except Exception as exc:
        # A broken installation or malformed CLI output must not hide the other accounts.
        _log.warning("Could not check the %s session (%s)", agent, type(exc).__name__)
        return "unknown"


async def discover(versions: AgentUpdates, off: list[str]) -> list[dict[str, str]]:
    async def one(agent: str) -> dict[str, str]:
        state = "off" if agent in off else await asyncio.to_thread(_check, versions, agent)
        return {"agent": agent, "state": state}

    return await asyncio.gather(*(one(agent) for agent in PROVIDERS))


def _sandbox(ctx: AppContext, agent: str) -> str:
    """Use the chat's own readiness check. Never expose a command, image or raw error."""
    sandbox.forget_agent_check(agent, ctx.agent_chats.agents_sandbox_image)
    steps = ctx.agent_chats.sandbox_setup(agent)
    if steps == []:
        return "ready"
    return {"login": "signed-out", "install": "unavailable", "start": "unavailable",
            "image": "unavailable"}.get(steps[0]["step"], "unknown")


def _status(ctx: AppContext, agent: str, target: str) -> str:
    try:
        if agent in ctx.agent_prefs["off"]:
            return "off"
        answer = _sandbox(ctx, agent) if target == "sandbox" else _check(ctx.agent_versions, agent)
        # A check may outlive a settings change on another device.
        return "off" if agent in ctx.agent_prefs["off"] else answer
    except Exception as exc:
        _log.warning("Could not check %s for %s (%s)", target, agent, type(exc).__name__)
        return "unknown"


async def stream(ctx: AppContext, active: dict, providers: tuple[str, ...]) -> AsyncIterator[str]:
    """UX-02: each device sees finished probes immediately, even when Docker is slow."""
    async def probe(agent: str, target: str) -> str:
        try:
            state = await asyncio.to_thread(_status, ctx, agent, target)
            return "data: " + json.dumps({"agent": agent, "target": target, "state": state}) + "\n\n"
        finally:
            del active[agent, target]

    pending = set()
    for agent in providers:
        for target in ("pc", "sandbox"):
            key = agent, target
            if key not in active:
                active[key] = asyncio.create_task(probe(agent, target))
            pending.add(active[key])
    # wait() leaves the shared probes running if just one client disconnects.
    while pending:
        done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            yield task.result()
