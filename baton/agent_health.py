"""HX-93: what keeps an agent from working on this computer, and the order that puts it right.

Three things are told: its program is not here, it does not start, or nobody is signed in. Only the official
program is asked, with its own command (`claude auth status`, `codex login status`): Huo opens no file with a
sign-in. Their answer also has his e-mail and his plan; a yes or a no is all that is kept of it, and none of it
goes to the log. Antigravity and OpenCode have no such command, so for them the sign-in is "not known", which is
not a problem to tell.

What he has to run is written here. A page only names the agent, and nothing runs by itself.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from typing import Any

from . import agent_updates
from .agent_updates import PACKAGES, WINGET, WORDS, AgentUpdates
from .ping import _NO_WINDOW, agent_env

_log = logging.getLogger(__name__)

STATUS = {"claude-code": ("auth", "status", "--json"), "codex": ("login", "status")}
SIGN_IN = {"claude-code": "claude auth login", "codex": "codex login"}
PAGES = {"claude-code": "https://code.claude.com/docs/en/setup", "codex": "https://developers.openai.com/codex/cli",
         "gemini": "https://antigravity.google/docs", "opencode": "https://opencode.ai/docs/"}
ANSWER_TIMEOUT = 20
KEEP = 600                  # seconds an answer without problems is good for
KEEP_BAD = 45               # one with a problem is looked at again sooner: he may be putting it right
FORCED_GAP = 5


def signed_in(agent: str, exe: str) -> bool | None:
    """What its program says. None: it has no such command, or its answer is not one this knows."""
    if agent not in STATUS:
        return None
    try:
        ran = subprocess.run([exe, *STATUS[agent]], capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=ANSWER_TIMEOUT, stdin=subprocess.DEVNULL, env=agent_env(), **_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        _log.info("%s did not say whether it is signed in (%s)", agent, type(exc).__name__)
        return None
    if agent == "claude-code":
        try:
            said = json.loads(ran.stdout)
        except ValueError:                      # silent: an older one has no such command
            return None
        yes = said.get("loggedIn") if isinstance(said, dict) else None
        # With another provider (Bedrock, a gateway of a company) it is that one that lets him in.
        return yes if isinstance(yes, bool) and (yes or said.get("apiProvider", "firstParty") == "firstParty") else None
    words = (ran.stdout + ran.stderr).lower()
    if "not logged in" in words:
        return False
    return True if ran.returncode == 0 and "logged in" in words else None


def state_of(agent: str, exe: str, version: str = "") -> str:
    """"" when nothing is wrong that can be told, "missing", "broken" or "signed-out"."""
    if not exe:
        return "missing"
    if not (version or agent_updates.read_version(exe)):
        return "broken"
    return "signed-out" if signed_in(agent, exe) is False else ""


def order(agent: str, state: str, known: dict[str, Any] | None = None, *, windows: bool = os.name == "nt") -> str:
    """What to run in a terminal of this computer, or "" when only its own page says it."""
    if state == "signed-out":
        return SIGN_IN.get(agent, "")
    if state == "broken" and (known or {}).get("how") == "npm":
        return str(known["command"])
    if windows and agent in WINGET:
        return f"winget install --id {WINGET[agent]} --exact"
    return f"npm install -g {PACKAGES[agent]}" if agent in PACKAGES else ""


class AgentHealth:
    """What is known of each agent. Asked in a thread of its own: no page waits for a program."""

    def __init__(self, versions: AgentUpdates):
        self.versions = versions
        self._lock = threading.Lock()
        self._seen: dict[str, dict[str, Any]] = {}
        self._asking: set[str] = set()

    def look(self, agent: str, *, force: bool = False) -> None:
        exe = self.versions._exe(agent, again=force)
        with self._lock:
            seen = self._seen.get(agent)
            age = time.monotonic() - seen["at"] if seen and seen["exe"] == exe else None
            good_for = FORCED_GAP if force else KEEP_BAD if seen and seen["state"] else KEEP
            # An installer at work leaves its program half written.
            if agent in self._asking or self.versions.at_work(agent) or (age is not None and age < good_for):
                return
            if not exe:
                self._seen[agent] = {"exe": "", "state": "missing", "at": time.monotonic()}
                return
            self._asking.add(agent)
        threading.Thread(target=self._ask, args=(agent, exe, force), daemon=True, name=f"health-{agent}").start()

    def _ask(self, agent: str, exe: str, force: bool) -> None:
        try:
            # The version read before is not one it says now: with a problem, or when he asks, it is started again.
            again = force or bool((self._seen.get(agent) or {}).get("state"))
            state = state_of(agent, exe, "" if again else self.versions._read(agent))
            with self._lock:
                self._seen[agent] = {"exe": exe, "state": state, "at": time.monotonic()}
        except Exception as exc:
            _log.warning("Could not look at what is wrong with %s (%s)", agent, type(exc).__name__)
        finally:
            with self._lock:
                self._asking.discard(agent)

    def known(self, agent: str) -> dict[str, Any]:
        """{"state", "asking"} now, without running anything."""
        if agent not in WORDS:
            return {"state": "", "asking": False}
        exe, seen = self.versions._exe(agent), self._seen.get(agent) or {}
        state = "missing" if not exe else seen["state"] if seen.get("exe") == exe else ""
        return {"state": "" if self.versions.at_work(agent) else state, "asking": agent in self._asking}
