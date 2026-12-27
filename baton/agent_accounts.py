"""HX-145: ask this computer's CLIs about their sessions without exposing account details."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import tempfile

from . import agent_health, ping
from .agent_updates import AgentUpdates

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
