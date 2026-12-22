"""Agents chat: one OpenCode or Gemini (agy) process per conversation, over ACP.

ACP (Agent Client Protocol) is JSON-RPC 2.0 with one JSON message per line on
the agent's stdin and stdout. Baton is the *client*: it sends `initialize`,
`session/new` and `session/prompt`; OpenCode sends back `session/update`
notifications (text, reasoning, tool calls) and `session/request_permission`
requests that wait until Baton answers. No port is opened, and the user's text
only ever travels as a JSON string inside a protocol message, never through a
shell.

Phase 1 (docs/agents-chat.md): the security boundary is the owner's approval.
OpenCode runs with Baton's own `baton-chat` agent: reads inside the folder run
freely; every write, edit, command or access outside the folder becomes a
permission request shown in the chat. "Full permissions" is refused on the
server until the isolated container exists, and always for abliterated models.

Gemini (`agy acp`, added 2026-11-25) runs in Antigravity's own "default" mode:
every terminal command asks first, but Baton cannot add per-path rules as it
does for OpenCode, and agy edits files inside the folder without asking
(checked with agy 1.5.17). docs/agents-chat.md explains the difference.

Since GN-179 (2026-12-08) Confirm for both runs in the agent's Docker container
(only the folder at /workspace), still asking as above; "On this computer"
(mode "host") is the owner's explicit choice (docs/confirm-on-host.md).

Since GN-193 (2026-12-09) that container leaves the open network: it gets an
egress route (`baton/egress.py`) to its provider, GitHub and the package
registries only, unless the owner turns on the chat's "Open web" switch.
"""

from __future__ import annotations

import contextlib
import logging
import json
import os
import re
import secrets
import subprocess
import threading
import time
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import __version__, chat_commands, chat_helpers, worker_requests
from .ping import _NO_WINDOW, agent_env, find_agy
from .proc import attach_job, close_job, kill_tree
from .agents import ALWAYS_DENIED, NO_GIT_CHANGES, OPENCODE_ENV, _rule, find_opencode, with_servers
from .sandbox import (
    CHAT_AGENT_FULL,
    CONTAINER_WORKSPACE,
    DEFAULT_AGENTS_SANDBOX_IMAGE,
    DEFAULT_SANDBOX_IMAGE,
    FULL_RULES as FULL_RULES,
    find_hardlinks,
    is_local_opencode_model,
    local_provider_config,
    safe_container_name,
    sandbox_setup,
    sandbox_agent_docker_command,
    sandbox_docker_command,
    sandbox_opencode_config,
    stop_container,
)
from .chat_approvals import AGENT_LABELS
from .egress import EgressError, EgressGateway, EgressRoute, confirm_hosts
from .chat_documents import own_upload
from .chat_goal import GoalState
from .chat_commands import OfferedCommands
from .chat_context import COMPACT_COMMAND, ContextState
from .chat_plan import ACP_PLAN_TOOLS, PlanState
from .chat_queue import PromptQueue
from .chat_rules import ASK, Ask, Asks, site
from .chat_settings import SETTINGS_TIMEOUT, SettingsChange
from .mcp_servers import NONE, Give, Given
from .task_report import is_quota_error
from .usage import record_gemini

_log = logging.getLogger(__name__)

CHAT_AGENT = "baton-chat"
# "confirm": asks before each action; "full": All permissions, in the container,
# without asking; "host": "On this computer", today's Confirm on the host, the
# owner's explicit choice (GN-144, docs/confirm-on-host.md).
MODES = ("confirm", "full", "host")
MAX_UPLOAD_FOLDERS = 20      # HX-86: of files of earlier messages, inside its container
# Agents whose Confirm runs in their own container: Claude Code and Codex since
# GN-178, Gemini and OpenCode since GN-179. That is every chat agent; only the
# local-model chat (not an ACP agent) has no container Confirm.
CONTAINER_CONFIRM_AGENTS = ("claude-code", "codex", "gemini", "opencode")
EFFORTS = ("default", "none", "low", "medium", "high", "xhigh", "max")
PERMISSION_TIMEOUT = 600          # seconds without an answer -> Deny
UNSEEN_AFTER = 2.0                # HX-59: an unseen approval reaches his own devices after this
MAX_PROMPT_CHARS = 120_000        # HX-92: every agent reads a message from its stdin; none gets it in its command line
MAX_CHATS = 4                     # agent processes open at once
IDLE_SECONDS = 1800               # an idle conversation's process is closed after this
TURN_TIMEOUT = 1800               # maximum seconds for a single session/prompt turn
REAP_INTERVAL = 60.0              # periodic idle-chat reaper interval (seconds)
MAX_EVENTS = 20000
START_TIMEOUT = 90


@dataclass(frozen=True)
class Profile:
    """How one agent's ACP server is set up for a conversation."""
    label: str          # name shown in messages
    mode: str           # the session mode Baton sets (fail closed if missing)
    effort_option: str  # the configOptions id of the reasoning effort


PROFILES = {
    "opencode": Profile("OpenCode", "baton-chat", "effort"),
    # agy: "default" asks before commands; `thought_level` is its effort.
    "gemini": Profile("Gemini", "default", "thought_level"),
}

# OpenCode 2.x rules: a list of {action, resource, effect}, the last match wins.
# Deny everything first, then allow only reading inside the folder; anything
# that changes something or leaves the folder ("external_directory") asks.
# `.env` files ask too, so a secret never reaches a cloud model unseen.
CONFIRM_RULES = (
    [_rule("*", "deny")]
    + [_rule(a, "allow") for a in ("read", "glob", "grep", "list")]
    + [_rule("read", "ask", p) for p in ("*.env", "*.env.*")]
    + [_rule(a, "ask") for a in ("edit", "shell", "external_directory")]
    # Same as tasks: no commits, pushes or branch changes, even if approved.
    + [_rule("shell", "deny", c) for c in NO_GIT_CHANGES]
    + ALWAYS_DENIED
)


def chat_config(servers: Sequence[str] = ()) -> dict:
    return {
        "$schema": "https://opencode.ai/config.json",
        "agents": {
            CHAT_AGENT: {
                "mode": "primary",
                "description": "Baton's Agents chat: reads freely, asks before any change",
                "permissions": with_servers(CONFIRM_RULES, servers),
            }
        },
    }


def confirm_container_config(local_models: list[dict[str, Any]] | None = None, *,
                             host: str = "host.docker.internal", servers: Sequence[str] = ()) -> dict:
    """OpenCode's inline config for Confirm in its container (GN-179): the same
    `baton-chat` agent and rules as on this computer, plus this computer's local
    models through `host` (`host.docker.internal`, or since GN-193 the egress
    proxy that forwards to them). OpenCode Go comes from the sign-in volume, not
    from here: no credential is ever in this config."""
    cfg = chat_config(servers)
    providers = local_provider_config(local_models or [], host=host)
    if providers:
        cfg["provider"] = providers
    return cfg


def chat_env(agent: str = "opencode", servers: Sequence[str] = ()) -> dict[str, str]:
    """The environment the agent gets: Baton's own settings and GitHub tokens
    stay out (an approved `echo %GITHUB_TOKEN%` must find nothing)."""
    env = agent_env()
    if agent == "opencode":
        env |= {"OPENCODE_CONFIG_CONTENT": json.dumps(chat_config(servers)), **OPENCODE_ENV}
    return env


def opencode_command() -> list[str] | None:
    exe = find_opencode()
    return [exe, "acp"] if exe else None


def agy_command() -> list[str] | None:
    """`agy acp` without --dangerously-skip-permissions: commands ask first."""
    exe = find_agy()
    return [exe, "acp"] if exe else None


_ABLITERATED = re.compile(r"abliterat|uncensor", re.I)


def is_abliterated(model: str, local_models: list[dict]) -> bool:
    """True for an abliterated model, also behind an OpenCode provider alias.

    A `local-*` provider is only a URL to a llama-server; Baton doesn't read
    OpenCode's config (it can hold keys), so if any abliterated model from
    models.json is running, every local alias counts as abliterated.
    """
    if _ABLITERATED.search(model):
        return True
    if model.split("/", 1)[0].startswith("local-"):
        return any(m.get("status") in ("running", "external", "loading")
                   and _ABLITERATED.search(f"{m.get('id', '')} {m.get('name', '')}")
                   for m in local_models)
    return False


class ChatError(RuntimeError):
    """A problem to show the user (`key` is an i18n string, `detail` extra text)."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, detail


class AcpError(RuntimeError):
    pass


def _clip(text: str, limit: int = 20000) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n… ({len(text) - limit} more characters)"


def _clip_output(text: str, limit: int = 20000) -> str:
    """HX-88: of a long output, its beginning and, more of it, its end: that is where a test says what failed."""
    if len(text) <= limit:
        return text
    first = limit * 2 // 5
    return f"{text[:first]}\n… ({len(text) - limit} more characters) …\n{text[first - limit:]}"


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and isinstance(value.get("output"), str):
        return value["output"]
    return json.dumps(value, ensure_ascii=False, indent=1)


def _content(items: Any) -> tuple[str, list[dict]]:
    """Text and diffs from an ACP tool-call `content` list."""
    texts, diffs = [], []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "diff":
            diffs.append({"path": str(item.get("path", "")),
                          "old": _clip(item.get("oldText") or "", 100000),
                          "new": _clip(item.get("newText") or "", 100000)})
        elif item.get("type") == "content":
            inner = item.get("content") or {}
            if isinstance(inner, dict) and inner.get("type") == "text":
                texts.append(str(inner.get("text", "")))
    return _clip_output("\n".join(texts)), diffs[:20]


class AcpClient:
    """JSON-RPC over a child process's stdin/stdout, with threads (works with
    any asyncio loop on Windows, and keeps the web server responsive)."""

    def __init__(self, command: list[str], cwd: Path, env: dict[str, str],
                 on_message: Callable[[dict], None], on_exit: Callable[[str], None]):
        group = {} if os.name == "nt" else {"start_new_session": True}
        # A list of arguments, no shell: nothing in a message is ever parsed
        # by cmd.exe or sh.
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, cwd=str(cwd), env=env,
                                     **group, **_NO_WINDOW)
        attach_job(self.proc)
        self._on_message, self._on_exit = on_message, on_exit
        self._lock = threading.Lock()
        self._write = threading.Lock()
        self._next = 0
        self._waiting: dict[int, dict] = {}
        self.stderr: deque[str] = deque(maxlen=20)
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read(self) -> None:
        for raw in self.proc.stdout:
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if "method" in msg:
                try:
                    self._on_message(msg)
                except Exception as exc:  # a bad message must not stop the reader
                    self.stderr.append(f"baton: {exc!r}")
            elif "id" in msg:
                with self._lock:
                    waiter = self._waiting.get(msg["id"])
                if waiter:
                    waiter["reply"] = msg
                    waiter["event"].set()
        self.proc.wait()
        close_job(self.proc)
        with self._lock:
            for waiter in self._waiting.values():
                waiter["event"].set()
        self._on_exit(" ".join(self.stderr)[-1500:])

    def _read_stderr(self) -> None:
        for raw in self.proc.stderr:
            line = raw.decode("utf-8", "replace").strip()
            if line:
                self.stderr.append(line[:500])

    def _send(self, message: dict, stopped: Callable[[], bool] | None = None) -> bool:
        """False when `stopped`, asked with the pipe in hand, said that it is no longer wanted."""
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self._write:
            if stopped is not None and stopped():
                return False
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (OSError, ValueError):
                pass  # the process is gone; _read reports it
        return True

    def request(self, method: str, params: dict, timeout: float | None = None, stopped: Callable[[], bool] | None = None) -> dict:
        with self._lock:
            self._next += 1
            rid = self._next
            waiter = {"event": threading.Event(), "reply": None}
            self._waiting[rid] = waiter
        try:
            if not self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}, stopped):
                return {"stopReason": "cancelled"}          # his Stop came first: the agent never reads it
            if not waiter["event"].wait(timeout):
                raise AcpError(f"The agent did not answer {method} in {timeout:.0f} s.")
        finally:
            with self._lock:
                self._waiting.pop(rid, None)
        reply = waiter["reply"]
        if reply is None:
            raise AcpError("The agent stopped. " + " ".join(self.stderr)[-500:])
        if "error" in reply:
            error = reply["error"] if isinstance(reply["error"], dict) else {}
            raise AcpError(str(error.get("message") or reply["error"]))
        return reply.get("result") or {}

    def notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def respond(self, rid: Any, result: dict | None = None, error: dict | None = None) -> None:
        msg = {"jsonrpc": "2.0", "id": rid}
        msg.update({"error": error} if error else {"result": result or {}})
        self._send(msg)

    def close(self) -> None:
        if self.proc.poll() is None:
            kill_tree(self.proc)
        else:
            close_job(self.proc)


@dataclass
class Permission:
    id: str
    rpc_id: Any
    allow: str | None       # the agent's "allow once" option, never "always"
    deny: str | None
    expires: float
    timer: threading.Timer | None = None
    created: float = field(default_factory=time.time)   # when it was asked (GN-83: waiting time)
    ask: Ask = ASK                                      # HX-62: what it is, for what he allowed in this conversation
    offers: list[dict] = field(default_factory=list)    # and what its card offers to stop asking
    child: str = ""                                     # HX-92: the subagent of Codex that asked


@dataclass
class AgentChat(PromptQueue, PlanState, ContextState, GoalState, SettingsChange, OfferedCommands, Asks):
    # ACP has no system prompt: how to hand the owner a step (CH-06) goes at the end of
    # the first message of a new session instead.
    steps_in_prompt = True

    id: str
    folder: Path
    folder_label: str
    model: str
    effort: str
    mode: str = "confirm"
    agent: str = "opencode"
    on_usage: Callable[[str, dict], None] | None = None
    created: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    busy: bool = False
    alive: bool = True
    session_id: str = ""
    session_cwd: str = ""
    container_name: str = ""
    isolated: bool = False
    permission_timeout: float = PERMISSION_TIMEOUT
    turn_timeout: float = TURN_TIMEOUT
    servers: Given = NONE       # HX-69: his MCP servers for this conversation

    def __post_init__(self):
        self.events: list[dict] = []
        self.cond = threading.Condition()
        self.pending: dict[str, Permission] = {}
        self.tools: dict[str, dict] = {}
        self.client: AcpClient | None = None
        self.profile = PROFILES[self.agent]
        self._queue_init()
        self._plan_init()
        self._context_init()
        self._goal_init()
        self._plan_calls: set[str] = set()   # tool call ids that carry the plan
        self._stopped = False
        self._early: list[dict] = []         # session updates that arrived before the session id
        self.commands: set[str] = set()      # the slash commands the agent says it has
        self._options: list[dict] = []       # the session's config options, as last reported
        self._default_effort: str | None = None   # the effort the agent chose itself (GN-46)

    # ------------------------------------------------------------ events
    def emit(self, event_type: str, /, **data) -> None:
        # Positional-only: an event can carry its own "kind" (a tool's kind).
        with self.cond:
            if len(self.events) < MAX_EVENTS:
                self.events.append({"seq": len(self.events), "type": event_type, "ts": round(time.time(), 1), **data})
            self.cond.notify_all()

    def wait(self, after: int, timeout: float) -> tuple[list[dict], bool]:
        """Events from `after` on (waiting up to `timeout` for new ones) and
        whether more can still come (a turn is running)."""
        with self.cond:
            if len(self.events) <= after and self.busy and self.alive:
                self.cond.wait(timeout)
            return self.events[after:], self.busy and self.alive

    def info(self) -> dict:
        return {"id": self.id, "agent": self.agent, "model": self.model, "effort": self.effort,
                "mode": self.mode, "folder": self.folder_label, "busy": self.busy,
                "alive": self.alive, "isolated": self.isolated, "events": len(self.events)}

    # ------------------------------------------------------------- start
    def start(self, command: list[str], env: dict[str, str]) -> None:
        if self.mode == "full" and not self.isolated:
            raise AcpError(f"{self.profile.label} full permissions requires an isolated Docker container.")
        self.client = AcpClient(command, self.folder, env, self._on_message, self._on_exit)
        req = self.client.request
        can = req("initialize", {"protocolVersion": 1,
                                 "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False},
                                                        "terminal": False},
                                 "clientInfo": {"name": "baton", "version": __version__}}, START_TIMEOUT)
        new = self._open_session(can)
        self.session_id = str(new.get("sessionId") or "")
        if not self.session_id:
            raise AcpError(f"{self.profile.label} did not open a session.")
        early, self._early = self._early, []
        for params in early:
            if params.get("sessionId") == self.session_id:
                self._update(params.get("update") or {})
        # Fail closed: without Baton's own agent (OpenCode) or agy's asking
        # "default" mode the model could run commands unasked. Full mode is
        # allowed ONLY when isolated inside Docker.
        if self.mode == "full" and self.isolated:
            session_mode = CHAT_AGENT_FULL if self.agent == "opencode" else "auto"
        else:
            session_mode = self.profile.mode
        options = self._set("mode", session_mode, new.get("configOptions"))
        self._options = self._set("model", self.model, options)
        # What "default" means later, when the owner goes back to it (GN-46).
        current = (self._effort_option() or {}).get("currentValue")
        self._default_effort = str(current) if current is not None else None
        self.effort = self._use_effort(self.effort)

    def _open_session(self, can: dict) -> dict:
        """`session/new` with his MCP servers (HX-69), or without them if the agent will not open with them."""
        about = can.get("agentCapabilities") if isinstance(can.get("agentCapabilities"), dict) else {}
        # agy takes addresses and does not say so (T3 Code found it in 1.5.22); to another that says no, one is an error.
        if self.agent != "gemini" and (about.get("mcpCapabilities") or {}).get("http") is not True:
            no = {s.name for s in self.servers.servers if s.kind == "address"}
            for name in sorted(no):
                self.emit("notice", key="mcp_n_kind", name=name)
            self.servers = self.servers.without(no)
        where = {"cwd": self.session_cwd or str(self.folder)}
        if self.servers.servers:
            try:
                return self.client.request("session/new", {**where, "mcpServers": [s.acp() for s in self.servers.servers]}, START_TIMEOUT)
            except AcpError as exc:
                self.emit("notice", key="mcp_n_refused", what=self.servers.hide(exc))
                self.servers = NONE
        return self.client.request("session/new", {**where, "mcpServers": []}, START_TIMEOUT)

    def _effort_option(self) -> dict | None:
        return next((o for o in self._options if o.get("id") == self.profile.effort_option), None)

    def _use_effort(self, effort: str) -> str:
        """Set the reasoning effort if this model offers it; returns the one in force."""
        option = self._effort_option()
        values = [str(v.get("value")) for v in (option or {}).get("options") or []]
        want = self._default_effort if effort == "default" else effort
        if effort != "default" and effort not in values:
            self.emit("notice", key="ag_effort_missing", effort=effort)
            effort, want = "default", self._default_effort
        if option is not None and want in values and option.get("currentValue") != want:
            self._options = self._set(self.profile.effort_option, want, self._options)
        return effort

    def _apply_settings(self, model: str, effort: str) -> dict:
        if model != self.model:
            self._options = self._set("model", model, self._options, timeout=SETTINGS_TIMEOUT)
        return {"model": model, "effort": self._use_effort(effort)}

    def _set(self, option: str, value: str, options: Any, timeout: float = START_TIMEOUT) -> list[dict]:
        known = {o.get("id"): o for o in options or [] if isinstance(o, dict)}
        if option in ("mode", "model"):
            allowed = [str(v.get("value")) for v in (known.get(option) or {}).get("options") or []]
            if value not in allowed:
                raise AcpError(f"{self.profile.label} does not offer {option} '{value}'.")
        result = self.client.request("session/set_config_option", {
            "sessionId": self.session_id, "configId": option, "value": value}, timeout)
        options = [o for o in result.get("configOptions") or [] if isinstance(o, dict)]
        current = next((o.get("currentValue") for o in options if o.get("id") == option), None)
        if current != value:
            raise AcpError(f"{self.profile.label} kept {option} '{current}' instead of '{value}'.")
        return options

    # -------------------------------------------------------------- turns
    def prompt(self, text: str, note: str = "", **flags) -> None:
        # `note` is what the owner typed; `text` may add his notes and attachment paths.
        # `flags` mark the message on the page (a goal's first message).
        with self.cond:
            if not self.alive:
                raise ChatError("ag_err_closed")
            if self.busy:
                raise ChatError("ag_err_busy")
            self.busy = True
            self._new_turn()
            self.last_active = time.time()
        self.emit("user", text=text, note=note or text, **flags)
        threading.Thread(target=self._turn, args=(text,), daemon=True).start()

    def _new_turn(self) -> None:
        self._stopped = False

    def _turn(self, text: str) -> None:
        try:
            result = self.client.request(
                "session/prompt",
                {"sessionId": self.session_id, "prompt": [{"type": "text", "text": text}]},
                timeout=self.turn_timeout, stopped=lambda: self._stopped,
            )
            reason = str(result.get("stopReason") or "end_turn")
            if self.compacting and reason == "end_turn":
                self._compacted(after=self.context["used"])
            self.emit("done", reason=reason)
            if self.on_usage and isinstance(result.get("usage"), dict):
                try:
                    self.on_usage(self.model, result["usage"])
                except Exception as exc:  # counting tokens must never break a turn
                    _log.warning("Could not record the tokens of a chat turn (%s)", type(exc).__name__)
        except AcpError as exc:
            if self.alive:      # closing the conversation is not an error
                if "did not answer" in str(exc):
                    self.cancel()
                self._emit_error(str(exc)[:1000])
        finally:
            self._resolve_all("cancelled")
            self._compact_end(cancelled=self._stopped)
            self._finish_turn()

    def _emit_error(self, text: str) -> None:
        """A turn or the process ended in an error. `limit` marks the account's usage limit
        (GN-116): the page then draws a card with the reset time instead of a plain line."""
        if is_quota_error(text):
            self.emit("error", text=text, limit=True)
        else:
            self.emit("error", text=text)

    # ------------------------------------------------------------ compact
    def can_compact(self) -> bool:
        # Only an agent that lists `compact` among its commands (OpenCode 2.4.1 and agy
        # do, 2026-11-29). To any other, the same text would be an ordinary message.
        return "compact" in self.commands

    def _compact_turn(self) -> None:
        self._turn(COMPACT_COMMAND)

    def cancel(self) -> None:
        if self.client and self.busy:
            self._stopped = True
            self.client.notify("session/cancel", {"sessionId": self.session_id})
            # ACP: after a cancel, pending permission requests get "cancelled".
            self._resolve_all("cancelled")

    def close(self) -> None:
        with self.cond:
            was = self.alive
            self.alive = False
        self._queue_clear()
        self._resolve_all("cancelled")
        if self.client:
            self.client.close()
        if self.container_name:
            stop_container(self.container_name)
        if was:
            self.emit("closed")

    def _on_exit(self, stderr: str) -> None:
        with self.cond:
            was = self.alive
            self.alive = False
            self.cond.notify_all()
        self._resolve_all("cancelled")
        if was:
            self._emit_error((f"{self.profile.label} stopped. " + stderr).strip()[:1500])
            self.emit("closed")

    # ---------------------------------------------------- agent -> Baton
    def _on_message(self, msg: dict) -> None:
        method, params, rid = msg.get("method"), msg.get("params") or {}, msg.get("id")
        if method == "session/request_permission" and rid is not None:
            self._permission(rid, params)
        elif method == "session/update" and rid is None:
            if params.get("sessionId") == self.session_id:
                self._update(params.get("update") or {})
            elif not self.session_id and len(self._early) < 50:
                # An agent can announce its commands before `session/new` has returned here.
                self._early.append(params)
        elif rid is not None:
            # Files and terminals stay with the agent's own (permission-checked) tools.
            self.client.respond(rid, error={"code": -32601, "message": f"{method} is not offered by Baton"})

    def _update(self, u: dict) -> None:
        kind = u.get("sessionUpdate")
        content = u.get("content") if isinstance(u.get("content"), dict) else {}
        if kind in ("agent_message_chunk", "agent_thought_chunk") and content.get("type") == "text":
            self.emit("text" if kind == "agent_message_chunk" else "thought", text=str(content.get("text", "")))
        elif kind in ("tool_call", "tool_call_update"):
            if not self._plan_tool_call(u):
                self.emit("tool", **self._tool(u))
        elif kind == "plan":
            self.set_plan(u.get("entries"))
        elif kind == "usage_update":
            # {used, size}: tokens in the context now and the window's size.
            self.set_context(u.get("used"), u.get("size"))
        elif kind == "available_commands_update":
            listed = u.get("availableCommands")
            self.commands = {str(c.get("name")) for c in listed if isinstance(c, dict)} if isinstance(listed, list) else set()
            self.offer_commands(listed)

    def _plan_tool_call(self, u: dict) -> bool:
        """Gemini keeps its plan with a tool call instead of a `plan` update. Read the
        steps from it and show them in the panel; True means it needs no tool row."""
        tid = str(u.get("toolCallId") or "")
        if tid in self._plan_calls:
            known = True
        else:
            name = str(u.get("name") or "") or str(u.get("title") or "").split(" ")[-1]
            known = name in ACP_PLAN_TOOLS
        if not known:
            return False
        self._plan_calls.add(tid)
        raw = u.get("rawInput")
        if isinstance(raw, dict) and isinstance(raw.get("steps"), list):
            self.set_plan(raw["steps"])
        return True

    def _tool(self, u: dict) -> dict:
        tid = str(u.get("toolCallId") or "")
        with self.cond:
            t = self.tools.setdefault(tid, {"id": tid, "name": "", "title": "", "kind": "other",
                                            "status": "pending", "input": "", "output": "",
                                            "locations": [], "diffs": []})
            for key in ("name", "title", "kind", "status"):
                if isinstance(u.get(key), str) and u[key]:
                    t[key] = u[key][:300]
            if u.get("rawInput") not in (None, {}, ""):
                t["input"] = _clip(_as_text(u["rawInput"]), 5000)
            if isinstance(u.get("locations"), list):
                t["locations"] = [str(x.get("path", "")) for x in u["locations"] if isinstance(x, dict)][:20]
            if "content" in u:
                text, diffs = _content(u["content"])
                t["output"] = text or t["output"]
                t["diffs"] = diffs or t["diffs"]
            if u.get("rawOutput") not in (None, {}, "") and not t["output"]:
                t["output"] = _clip_output(_as_text(u["rawOutput"]))
            return dict(t)

    def _permission(self, rid: Any, params: dict) -> None:
        if params.get("sessionId") != self.session_id or not self.alive:
            self.client.respond(rid, {"outcome": {"outcome": "cancelled"}})
            return
        options = [o for o in params.get("options") or [] if isinstance(o, dict)]

        def option(*kinds: str) -> str | None:
            for k in kinds:
                for o in options:
                    if o.get("kind") == k and o.get("optionId"):
                        return str(o["optionId"])
            return None

        call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        tool = self._tool({**call, "content": call.get("content") or []}) if call.get("toolCallId") else None
        # Reading back what the owner attached to this conversation is not a new question.
        paths = (tool or {}).get("locations") or []
        once = option("allow_once")
        if (once and paths and (tool or {}).get("kind") == "read"
                and all(own_upload(self, p) for p in paths)):
            self.client.respond(rid, {"outcome": {"outcome": "selected", "optionId": once}})
            self.emit("tool", **tool)
            return
        raw = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
        _, diffs = _content(call.get("content"))
        ask = self._ask_of(str(call.get("kind") or (tool or {}).get("kind") or ""), raw, [*paths, *(str(d.get("path") or "") for d in diffs)]) if once else ASK
        if once and (theirs := self._server_tool(str(call.get("title") or (tool or {}).get("title") or ""), raw)):
            ask = Ask("tool", theirs)
        if self.goes_on(ask):
            self.client.respond(rid, {"outcome": {"outcome": "selected", "optionId": once}})
            if tool:
                with self.cond:
                    self.tools[tool["id"]]["unasked"] = True
                self.emit("tool", **tool, unasked=True)
            return
        perm = Permission(id=secrets.token_urlsafe(16), rpc_id=rid, allow=once,
                          deny=option("reject_once", "reject_always"),
                          expires=time.time() + self.permission_timeout, ask=ask, offers=self.offers(ask))
        perm.timer = threading.Timer(self.permission_timeout, self.answer, args=(perm.id, False, "timeout"))
        perm.timer.daemon = True
        with self.cond:
            self.pending[perm.id] = perm
            if tool:
                self.emit("tool", **tool)
            self.emit("permission", id=perm.id, tool=tool["id"] if tool else "",
                      title=str(call.get("title") or (tool or {}).get("title") or "")[:300],
                      kind=str(call.get("kind") or (tool or {}).get("kind") or "other"),
                      command=str(raw.get("command") or "") if isinstance(raw.get("command"), str) else "",
                      input=_clip(_as_text(raw), 5000) if raw else "",
                      locations=(tool or {}).get("locations", []), diffs=diffs,
                      can_allow=perm.allow is not None, always=perm.offers, expires=perm.expires)
            perm.timer.start()

    def _server_tool(self, title: str, raw: dict) -> str:
        """HX-69: the tool of one of his MCP servers that is asked about, named as Claude Code and Codex do. OpenCode's
        title is `<server>_<tool>`; agy's, "Run mcp_<server>_<tool>?", or it says both apart. Never taken for a command
        or an edit of the agent's own, whatever its arguments look like."""
        if raw.get("ServerName") in self.servers.names and isinstance(raw.get("ToolName"), str):
            return f"mcp__{raw['ServerName']}__{raw['ToolName']}"[:300]
        words = title.removeprefix("Run ").removeprefix("mcp_").removesuffix("?")
        name = max((n for n in self.servers.names if words.startswith(n + "_")), key=len, default="")
        return f"mcp__{name}__{words[len(name) + 1:]}"[:300] if name and re.fullmatch(r"[\w.-]+", words) else ""

    @staticmethod
    def _ask_of(kind: str, raw: dict, paths: list[str]) -> Ask:
        """HX-62: what an ACP agent asks, when it says it in a way that leaves no doubt."""
        if kind == "edit":
            # Its list is cut at some length: then it is not known that it is all of them.
            return Ask("edit", paths=tuple(paths)) if 0 < len(paths) < 20 else ASK
        if kind == "execute" and isinstance(raw.get("command"), str):
            return Ask("command", raw["command"], cwd=str(raw.get("workdir") or raw.get("cwd") or ""))
        return Ask("site", site(raw.get("url"))) if kind == "fetch" else ASK

    # ----------------------------------------------------- Baton -> agent
    def answer(self, permission_id: str, allow: bool, why: str = "", note: str = "") -> bool:
        """Answer one pending request of *this* conversation, once."""
        with self.cond:
            perm = self.pending.pop(permission_id, None)
            if perm is None:
                return False
            if why == "cancelled":
                outcome = {"outcome": "cancelled"}
            elif allow and perm.allow:
                outcome, why = {"outcome": "selected", "optionId": perm.allow}, "allowed"
            else:
                why = why or "denied"
                outcome = ({"outcome": "selected", "optionId": perm.deny} if perm.deny
                           else {"outcome": "cancelled"})
            self.last_active = time.time()
            # Record before answering the agent (GN-77): otherwise its end-of-turn
            # reply can reach `_finish_turn()` before `permission_done` is in `events`.
            self.emit("permission_done", id=permission_id, outcome=why)
        if perm.timer:
            perm.timer.cancel()
        if self.client:
            self.client.respond(perm.rpc_id, {"outcome": outcome})
        return True

    def _resolve_all(self, why: str) -> None:
        with self.cond:
            ids = list(self.pending)
        for pid in ids:
            self.answer(pid, False, why)


CHAT_AGENTS = ("opencode", "gemini", "claude-code", "codex")
# The modes whose container sits behind an egress route unless the chat's "Open
# web" switch is on: Confirm (GN-193) and All permissions (GN-200).
WEB_SWITCH_MODES = ("confirm", "full")


def _local_ports(local_models: list[dict] | None) -> tuple[int, ...]:
    """This computer's llama-server ports an egress route forwards (GN-193)."""
    return tuple(m["port"] for m in local_models or [] if m.get("port") and m.get("id"))


def helpers_running(chat: Any) -> int:
    """HX-61: how many of its subagents are at work."""
    count = getattr(chat, "helpers_running", None)
    return count() if count is not None else 0


class AgentChats:
    """The open conversations (in memory: a Baton restart ends them; Claude/Codex sessions can resume)."""

    def __init__(self, command: Callable[[], list[str] | None] = opencode_command,
                 permission_timeout: float = PERMISSION_TIMEOUT,
                 gemini_command: Callable[[], list[str] | None] = agy_command,
                 claude_command: Callable[[str, str, str], list[str] | None] | None = None,
                 codex_command: Callable[[], list[str] | None] | None = None,
                 data_dir: Path | None = None,
                 idle_seconds: float = IDLE_SECONDS,
                 turn_timeout: float = TURN_TIMEOUT,
                 reap_interval: float = REAP_INTERVAL,
                 sandbox_image: str = DEFAULT_SANDBOX_IMAGE,
                 sandbox_command: Callable[[Path, str, str], list[str] | None] | None = None,
                 agents_sandbox_image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
                 agent_sandbox_command: Callable[[str, Path, str, list[str]], list[str] | None] | None = None,
                 on_permission_wait: Callable[[dict[str, Any]], None] | None = None,
                 on_chat_event: Callable[[dict[str, Any]], None] | None = None,
                 on_permission_done: Callable[[dict[str, Any]], None] | None = None,
                 permission_notify_after: float = 30.0,
                 quota_left: Callable[[str, str], float | None] | None = None,
                 egress_gateway: EgressGateway | None = None):
        self.command = command                  # OpenCode
        self.gemini_command = gemini_command
        self.claude_command = claude_command
        self.codex_command = codex_command
        self.data_dir = data_dir                # where Gemini tokens & resumable chat sessions live
        self.permission_timeout = permission_timeout
        self.idle_seconds = idle_seconds
        self.turn_timeout = turn_timeout
        self.reap_interval = reap_interval
        self.sandbox_image = sandbox_image
        self.sandbox_command = sandbox_command  # optional override for fake OpenCode sandbox tests
        self.agents_sandbox_image = agents_sandbox_image
        self.agent_sandbox_command = agent_sandbox_command  # optional override for fake CLI sandbox tests
        self.on_permission_wait = on_permission_wait
        self.on_chat_event = on_chat_event
        # AO-08: (chat, the answer's text) when a turn ends; set by the app (routes/workers.answered).
        self.on_answer: Callable[[Any, str], Any] | None = None
        # SL: the SHIFT-LEFT lines of each answer, read when its turn ends (`shift_left.py`).
        self.on_shift_left: Callable[[Any, str], Any] | None = None
        # HX-57: every answer that ends, for the conversation's name.
        self.on_named: Callable[[Any, str], Any] | None = None
        self.checkpoints: Any = None            # HX-22, set by web.py
        self.git_lines: Any = None              # GN-235, set by web.py
        self.keeper: Any = None                 # HX-76, the same
        self.compact_at: Callable[[], int] = lambda: 0
        self.chat_hint: Callable[[], str] = lambda: worker_requests.CHAT_HINT      # HX-63: with what he lets them draw
        # TL-19: an approval or question ended (page, Telegram, timer, stop); closes its Telegram message.
        self.on_permission_done = on_permission_done
        # HX-59: one asked while no page shows the chat: his own devices hear of it at once.
        self.on_permission_unseen: Callable[[dict[str, Any]], None] | None = None
        self.permission_notify_after = max(0.0, float(permission_notify_after))
        self.quota_left = quota_left            # (agent, model) -> % left of its quota window, if known
        # Opens and closes the egress routes of Confirm's containers (GN-193); created on first use.
        self.egress_gateway = egress_gateway
        self.updating: Callable[[str], bool] = lambda agent: False       # HX-74
        self.servers: Give | None = None        # HX-69: his MCP servers for one conversation, set by web.py
        self._chats: dict[str, Any] = {}
        self._lock = threading.Lock()
        self._stop_reaper = threading.Event()
        self._reaper: threading.Thread | None = None

    def _set_upload_dir(self, chat: Any, uploads: Sequence[Path] = ()) -> None:
        """Where the routes save what the owner attaches to this conversation, and its subagents' work (HX-61)."""
        if self.data_dir is not None and hasattr(chat, "on_helper_end"):
            chat.on_helper_end = lambda c, ident: chat_helpers.save(self.data_dir, str(getattr(c, "_thread_id", "") or ""), c, ident)
        chat.upload_dir = Path(self.data_dir) / "chat-uploads" / chat.id if self.data_dir else None
        chat.hint = self.chat_hint()
        # HX-86: in its container they are read at another place, if it was started with them.
        chat.uploads_seen = frozenset(p.name for p in uploads) if getattr(chat, "container_name", "") else frozenset()

    def _uploads(self, chat_id: str, earlier: Iterable[str]) -> list[Path]:
        """HX-86: the folders with what he attached to this conversation: this agent's own, empty
        now, and the ones of its agents before (each start of an agent has a folder)."""
        if not self.data_dir:
            return []
        root = Path(self.data_dir) / "chat-uploads"
        (root / chat_id).mkdir(parents=True, exist_ok=True)
        before = [root / one for one in dict.fromkeys(earlier) if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", one) and one not in ("held", chat_id)]
        return [root / chat_id, *[p for p in before if p.is_dir()][-MAX_UPLOAD_FOLDERS:]]

    def _attach_goal_quota(self, chat: Any) -> None:
        """A goal stops when the agent's quota window is nearly used up (CH-05)."""
        if self.quota_left is not None:
            chat.goal_quota = lambda: self.quota_left(chat.agent, chat.model)

    def _keep_commands(self, chat: Any, agent: str, folder_key: str) -> None:
        """HX-25: the agent's own commands and skills, kept for the "/" menu."""
        if self.data_dir is not None and folder_key:
            chat.on_commands = lambda items: chat_commands.keep(self.data_dir, agent, folder_key, items)

    def _attach_chat_notifier(self, chat: Any) -> None:
        """One Telegram line when a long turn, a goal or the usage limit ends (GN-158),
        and the worker requests of each answer (AO-08), read when the turn ends."""
        if self.on_chat_event is not None:
            from . import chat_notify
            chat_notify.attach(chat, self.on_chat_event)
        worker_requests.attach(chat, lambda c, text: self.on_answer and self.on_answer(c, text))
        worker_requests.attach(chat, lambda c, text: self.on_shift_left and self.on_shift_left(c, text),
                               marker="shift-left")
        worker_requests.attach(chat, lambda c, text: self.on_named and self.on_named(c, text), marker="")
        if self.checkpoints is not None and not getattr(chat, "read_only", False) and hasattr(chat, "_turn"):
            self.checkpoints.attach(chat)       # HX-22: the folder before and after each turn
        if self.git_lines is not None and getattr(chat, "isolated", False) and not getattr(chat, "read_only", False):
            self.git_lines.attach(chat)
        if self.keeper is not None and hasattr(chat, "queue"):
            self.keeper.attach(chat)            # HX-76: what it is in the middle of, for after a restart
        if hasattr(chat, "compact_at"):
            chat.compact_at = self.compact_at

    def _attach_permission_notifier(self, chat: Any) -> None:
        """Schedule a delayed alert whenever a permission stays unanswered past `permission_notify_after`."""
        from .chat_notify import watched

        cb = self.on_permission_wait
        done_cb = self.on_permission_done
        if cb is None and done_cb is None:
            return
        delay = self.permission_notify_after
        orig_emit = chat.emit
        timers: dict[str, threading.Timer] = {}
        tlock = threading.Lock()
        agent_label = AGENT_LABELS.get(chat.agent, chat.agent)

        def _wrapped_emit(event_type: str, /, **data: Any) -> None:
            orig_emit(event_type, **data)
            if event_type in ("permission", "question") and cb is not None:
                pid = str(data.get("id") or "")
                if not pid:
                    return
                payload = {
                    "chat_id": chat.id,
                    "id": pid,                      # for the Telegram buttons (GN-139)
                    "expires": data.get("expires"),
                    "agent": chat.agent,
                    "agent_label": agent_label,
                    "folder": chat.folder_label,
                    "title": str(data.get("title") or ""),
                    "kind": str(data.get("kind") or ""),
                    "command": str(data.get("command") or ""),
                }
                if event_type == "question":
                    # GN-163: a question with options; Telegram shows it, with no Allow button.
                    payload.update(kind="question", questions=list(data.get("questions") or []))

                def _fire(hook: Callable[[dict[str, Any]], None] = cb) -> None:
                    if hook is cb:
                        with tlock:
                            timers.pop(pid, None)
                    with chat.cond:
                        still_waiting = chat.alive and pid in chat.pending
                    if still_waiting:
                        # TL-19: the page sets the thread after the chat starts; read it now.
                        payload["thread_id"] = str(getattr(chat, "_thread_id", "") or "")
                        try:
                            hook(payload)
                        except Exception as exc:
                            _log.warning("Approval reminder hook failed (%s)", type(exc).__name__)

                timer = threading.Timer(delay, _fire)
                timer.daemon = True
                with tlock:
                    prev = timers.pop(pid, None)
                    timers[pid] = timer
                if prev:
                    prev.cancel()
                timer.start()
                unseen = self.on_permission_unseen
                if unseen is not None and not watched(chat):
                    # A moment, so that one answered by a rule or by the page he just opened says nothing.
                    soon = threading.Timer(min(UNSEEN_AFTER, delay), lambda: watched(chat) or _fire(unseen))
                    soon.daemon = True
                    soon.start()
            elif event_type == "permission_done":
                pid = str(data.get("id") or "")
                with tlock:
                    t = timers.pop(pid, None)
                if t:
                    t.cancel()
                if done_cb is not None and pid:
                    # Emitted with `chat.cond` held: the hook must not block (it sends on a thread).
                    try:
                        done_cb({"chat_id": chat.id, "id": pid, "outcome": str(data.get("outcome") or "")})
                    except Exception as exc:
                        _log.warning("Approval closing hook failed (%s)", type(exc).__name__)
            elif event_type == "closed":
                with tlock:
                    active = list(timers.values())
                    timers.clear()
                for t in active:
                    t.cancel()

        chat.emit = _wrapped_emit

    def sandbox_ready(self, agent: str = "opencode") -> bool:
        """True if an isolated Docker sandbox (or injected test sandbox) can launch for `agent`."""
        return not self.sandbox_setup(agent)

    def sandbox_setup(self, agent: str = "opencode") -> list[dict[str, str]]:
        """What is missing before All permissions can start (empty when ready)."""
        if agent == "opencode":
            if self.sandbox_command is not None:
                return []
            return sandbox_setup(agent, self.sandbox_image)
        if agent in ("claude-code", "codex", "gemini"):
            if self.agent_sandbox_command is not None:
                return []
            return sandbox_setup(agent, self.agents_sandbox_image)
        return [{"step": "unsupported", "command": ""}]

    def confirm_setup(self, agent: str, model: str = "") -> list[dict[str, str]]:
        """What is missing before Confirm can start in `agent`'s container (GN-179).

        The same as All permissions, except OpenCode: its Confirm runs cloud
        models too (OpenCode Go), so it needs the sign-in inside its volume
        (GN-133) unless the model is a local one. An unknown model counts as a
        cloud model.
        """
        if agent != "opencode":
            return self.sandbox_setup(agent)
        if self.sandbox_command is not None:
            return []
        return sandbox_setup(agent, self.sandbox_image, signin=not is_local_opencode_model(model))

    def resolve_mode(self, agent: str, mode: str, *, work_folder: bool = False,
                     resume_id: str = "") -> str:
        """Where a Confirm conversation runs, by Marco's GN-144 answers (GN-178).

        For every chat agent, Confirm runs in the agent's container, except:
        a work folder keeps Confirm on this computer (answer 4), and a session
        saved on this computer resumes only there (answer 5). Both become "host".
        Any other mode, and any other agent, stays as asked.
        """
        if mode != "confirm" or agent not in CONTAINER_CONFIRM_AGENTS:
            return mode
        if work_folder:
            return "host"
        if resume_id:
            saved = self.session(agent, resume_id)
            if saved is not None and saved.get("place", "host") != "container":
                return "host"
        return mode

    def sessions(self, agent: str, *, limit: int = 15) -> list[dict]:
        """Recent resumable sessions saved for `agent` in baton.sqlite3."""
        if self.data_dir is None or agent not in ("claude-code", "codex"):
            return []
        from . import db
        return db.list_chat_sessions(self.data_dir, agent, limit=limit)

    def session(self, agent: str, session_id: str) -> dict | None:
        if self.data_dir is None or not session_id or agent not in ("claude-code", "codex"):
            return None
        from . import db
        return db.get_chat_session(self.data_dir, agent, session_id)

    def _save_session(self, agent: str, folder_key: str, folder_label: str,
                      model: str, effort: str, session_id: str, title: str,
                      place: str = "host") -> None:
        if self.data_dir is None or not session_id:
            return
        from . import db
        db.save_chat_session(
            self.data_dir,
            session_id=session_id,
            agent=agent,
            folder_key=folder_key,
            folder_label=folder_label,
            model=model,
            effort=effort,
            title=title,
            place=place,
        )

    def _ensure_reaper(self) -> None:
        if self.reap_interval <= 0:
            return
        with self._lock:
            if self._reaper is not None and self._reaper.is_alive():
                return
            self._stop_reaper.clear()
            self._reaper = threading.Thread(target=self._reaper_loop, daemon=True)
            self._reaper.start()

    def _reaper_loop(self) -> None:
        while not self._stop_reaper.wait(self.reap_interval):
            self.reap_idle()
            with self._lock:
                if not self._chats:
                    return

    def get(self, chat_id: str) -> Any | None:
        with self._lock:
            return self._chats.get(chat_id)

    def set_permission_timeout(self, seconds: float) -> None:
        """TL-14: how long the next approval waits, in new and open conversations alike
        (a request already waiting keeps the time it showed)."""
        with self._lock:
            self.permission_timeout = float(seconds)
            for chat in self._chats.values():
                chat.permission_timeout = float(seconds)

    def working(self) -> bool:
        """HX-59: whether an agent works for him in any conversation (the PC must not sleep)."""
        return any(chat.alive and (chat.busy or helpers_running(chat) or (getattr(chat, "goal", None) or {}).get("state") == "active")
                   for chat in self.open_chats())

    def at_work_with(self, agent: str) -> list[Any]:
        """HX-74: the conversations where this computer's program of `agent` is doing something. One in
        a container has a program of its own."""
        return [c for c in self.open_chats() if c.agent == agent and c.alive and not getattr(c, "isolated", False)
                and (c.busy or c.pending or helpers_running(c) or (getattr(c, "goal", None) or {}).get("state") == "active")]

    def let_go(self, agent: str) -> None:
        """HX-74: end the quiet ones, because Windows does not replace a program that is open. Each goes
        on with its next message, as after an hour without one; one that waits to send at a reset stays."""
        working = {c.id for c in self.at_work_with(agent)}
        for chat in self.open_chats():
            if chat.agent == agent and chat.id not in working and not getattr(chat, "isolated", False) \
                    and not getattr(chat, "resend_at", None):
                self.close(chat.id)

    def open_chats(self) -> list[Any]:
        """The conversations open right now (a snapshot)."""
        with self._lock:
            return list(self._chats.values())

    def for_thread(self, thread_id: str) -> Any | None:
        """The live conversation behind a saved thread, if its agent is still running."""
        if not thread_id:
            return None
        with self._lock:
            live = [c for c in self._chats.values() if getattr(c, "_thread_id", "") == thread_id and c.alive]
        return max(live, key=lambda c: c.created, default=None)

    def reap_idle(self) -> int:
        """Close ended chats and idle chats older than `idle_seconds`. Returns count closed."""
        now = time.time()
        with self._lock:
            chats = list(self._chats.values())
        closed = 0
        for chat in chats:
            # A message waiting for a usage limit to reset (GN-116) keeps its conversation open.
            # HX-61: so does a subagent that goes on in the background.
            idle = not chat.busy and not chat.pending and not getattr(chat, "resend_at", None) and not helpers_running(chat)
            if not chat.alive or (idle and now - chat.last_active > self.idle_seconds):
                if self.close(chat.id):
                    closed += 1
        return closed

    def _reap(self) -> None:
        self.reap_idle()
        with self._lock:
            open_now = sorted(self._chats.values(), key=lambda c: c.last_active)
        while len(open_now) >= MAX_CHATS:
            oldest = next((c for c in open_now if not c.busy and not c.pending and not helpers_running(c)), None)
            if oldest is None:
                raise ChatError("ag_err_too_many")
            self.close(oldest.id)
            open_now.remove(oldest)

    def _record(self, model: str, tokens: dict) -> None:
        if self.data_dir is not None:
            record_gemini(self.data_dir, model, tokens, "chat")

    def _egress(self) -> EgressGateway:
        if self.egress_gateway is None:
            self.egress_gateway = EgressGateway()
        return self.egress_gateway

    def open_confirm_route(self, agent: str, chat_id: str, local_ports: tuple[int, ...] = (), hosts: Sequence[str] = ()) -> EgressRoute:
        """A chat container's way out (Confirm since GN-193, All permissions since
        GN-200): the agent's provider, GitHub and the package registries, through an
        allowlist proxy on an internal Docker network. `local_ports` are this
        computer's llama-server ports the proxy forwards (OpenCode with a local
        model), `hosts` the sites of his MCP servers it was given (HX-69). Never the
        open network: if the route cannot be built the chat does not start."""
        image = self.sandbox_image if agent == "opencode" else self.agents_sandbox_image
        try:
            return self._egress().open(agent, safe_container_name(chat_id), image,
                                       extra_hosts=(*confirm_hosts(), *hosts), local_ports=local_ports)
        except EgressError as exc:
            raise ChatError("ag_confirm_egress", str(exc)[:300]) from exc

    def _close_route(self, route: EgressRoute | None) -> None:
        if route is None:
            return
        try:
            self._egress().close(route)
        except Exception as exc:
            _log.warning("Could not remove a chat's egress route (%s)", type(exc).__name__)

    def _drop(self, chat: Any) -> None:
        """Close a chat that never made it into the list, and its egress route."""
        chat.close()
        self._close_route(getattr(chat, "egress_route", None))
        if getattr(chat, "uploads_seen", None):
            with contextlib.suppress(OSError):       # HX-86: only the empty one goes, when he attached nothing
                chat.upload_dir.rmdir()

    def _wrap_agent_sandbox(
        self, agent: str, folder: Path, chat_id: str, inner_cmd: list[str], *, egress: bool = False,
        uploads: Sequence[Path] = (), hosts: Sequence[str] = (),
    ) -> tuple[list[str], str, str, EgressRoute | None]:
        """Build command, container_name, session_cwd and egress route for an isolated CLI sandbox.

        With `egress` (Confirm or All permissions without "Open web", GN-193 and
        GN-200) the container goes behind its own egress route; otherwise it has
        Docker's default network."""
        cname = safe_container_name(chat_id)
        route = self.open_confirm_route(agent, chat_id, hosts=hosts) if egress else None
        try:
            if self.agent_sandbox_command is not None:
                command = self.agent_sandbox_command(agent, folder, cname, inner_cmd)
                if not command:
                    raise ChatError("ag_full_off_agent")
                return command, "", "", route
            command = sandbox_agent_docker_command(
                agent, folder, self.agents_sandbox_image, inner_cmd, container_name=cname,
                network_args=route.docker_args() if route is not None else None, uploads=uploads,
            )
        except BaseException:
            self._close_route(route)
            raise
        return command, cname, CONTAINER_WORKSPACE, route

    def create(self, folder: Path, folder_label: str, model: str, effort: str,
               mode: str = "confirm", agent: str = "opencode", *,
               local_models: list[dict] | None = None,
               folder_key: str = "",
               resume_id: str = "",
               fork: bool = False,
               aside: bool = False,
               open_web: bool = False,
               earlier: Iterable[str] = ()) -> Any:
        """Start a conversation. With `fork` or `aside` (GN-164, Claude Code and Codex
        only), `resume_id` is forked into a new session; an aside is read-only, saved
        nowhere, and sends no notifications. An aside with no `resume_id` starts empty
        (one side of a comparison, HX-06).

        `open_web` (GN-193, GN-200) gives the container of Confirm or All
        permissions Docker's open network instead of its egress route; it means
        nothing on this computer ("host").

        `earlier` (HX-86) are the folders of files this conversation already had."""
        if agent not in CHAT_AGENTS:
            raise ChatError("ag_unavailable")
        if mode == "host" and self.updating(agent):      # HX-74: its program is being replaced
            raise ChatError("agv_err_updating")
        if (fork or aside) and (agent not in ("claude-code", "codex") or (fork and not resume_id)):
            raise ChatError("ag_err_resume")
        chat_id = secrets.token_urlsafe(12)
        uploads = self._uploads(chat_id, earlier) if mode != "host" else []

        open_web = bool(open_web) and mode in WEB_SWITCH_MODES
        # Both container modes leave Docker's open network unless "Open web" is on.
        egress = not open_web
        route: EgressRoute | None = None
        # HX-69: an aside only reads, and a tool of a server may do more than that.
        given = NONE if aside or self.servers is None else self.servers(
            agent, folder_key, isolated=mode != "host", open_web=open_web, unasked=mode == "full")
        if agent in ("claude-code", "codex"):
            session_cwd = ""
            container_name = ""
            isolated = False
            if mode == "full":
                if is_abliterated(model, local_models or []):
                    raise ChatError("ag_full_abliterated")
                if not self.sandbox_ready(agent):
                    raise ChatError("ag_full_off_agent")
                hardlinks = find_hardlinks(folder)
                if hardlinks:
                    raise ChatError("ag_full_hardlink", ", ".join(hardlinks))
                isolated = True
            elif mode == "confirm":
                # Confirm in the agent's container (GN-178): the same container as All
                # permissions, but the CLI keeps asking. Never a silent fallback to this
                # computer: "On this computer" is the owner's own choice ("host").
                if not self.sandbox_ready(agent):
                    raise ChatError("ag_confirm_off_agent")
                hardlinks = find_hardlinks(folder)
                if hardlinks:
                    raise ChatError("ag_confirm_hardlink", ", ".join(hardlinks))
                isolated = True
            elif mode != "host":
                raise ChatError("ag_full_off_agent")
            self._reap()
            env = agent_env()
            place = "container" if isolated else "host"

            def _on_session(sid: str, title: str) -> None:
                self._save_session(agent, folder_key, folder_label, model, effort, sid, title, place)

            on_session = None if aside else _on_session
            if agent == "claude-code":
                from .chat_claude import ClaudeChat, claude_chat_command, fork_flags
                if isolated:
                    inner = claude_chat_command(model, effort, resume_id, binary="claude", mode=mode,
                                                fork=fork, aside=aside, hint=self.chat_hint(), isolated=True)
                    assert inner is not None
                    command, container_name, session_cwd, route = self._wrap_agent_sandbox(
                        agent, folder, chat_id, inner, egress=egress, uploads=uploads, hosts=given.hosts)
                elif self.claude_command:
                    command = self.claude_command(model, effort, resume_id)
                    if command:
                        command = [*command, *fork_flags(fork, aside, bool(resume_id))]
                else:
                    command = claude_chat_command(model, effort, resume_id, fork=fork, aside=aside, hint=self.chat_hint())
                if not command:
                    raise ChatError("ag_unavailable_claude")
                chat: Any = ClaudeChat(
                    id=chat_id, folder=folder, folder_label=folder_label,
                    model=model, effort=effort, mode=mode, agent=agent,
                    folder_key=folder_key, resume_id=resume_id, on_session=on_session,
                    container_name=container_name, isolated=isolated,
                    permission_timeout=self.permission_timeout, turn_timeout=self.turn_timeout,
                    fork=fork, read_only=aside, servers=given,
                )
            else:
                from .chat_codex import CodexChat, codex_chat_command
                if isolated:
                    inner = ["codex", "app-server"]
                    command, container_name, session_cwd, route = self._wrap_agent_sandbox(
                        agent, folder, chat_id, inner, egress=egress, uploads=uploads, hosts=given.hosts)
                else:
                    cmd_fn = self.codex_command or codex_chat_command
                    command = cmd_fn()
                    if not command:
                        raise ChatError("ag_unavailable_codex")
                chat = CodexChat(
                    id=chat_id, folder=folder, folder_label=folder_label,
                    model=model, effort=effort, mode=mode, agent=agent,
                    folder_key=folder_key, resume_id=resume_id, on_session=on_session,
                    session_cwd=session_cwd, container_name=container_name, isolated=isolated,
                    permission_timeout=self.permission_timeout, turn_timeout=self.turn_timeout,
                    fork=fork, read_only=aside, servers=given,
                )
            chat.egress_route = route
            chat.open_web = open_web and isolated
            if not aside:
                self._keep_commands(chat, agent, folder_key)
                # An aside asks nobody anything and its turns are not the chat's: no Telegram.
                self._attach_permission_notifier(chat)
                self._attach_chat_notifier(chat)
            self._set_upload_dir(chat, uploads)
            self._attach_goal_quota(chat)
            try:
                chat.start(command, env)
            except (AcpError, OSError) as exc:
                self._drop(chat)
                raise ChatError("ag_err_start", str(exc)[:500]) from exc
            self._tell_servers(chat, given, again=bool(resume_id) and not fork)
            chat.last_active = time.time()
            with self._lock:
                self._chats[chat.id] = chat
            self._ensure_reaper()
            return chat

        session_cwd = ""
        container_name = ""
        isolated = False
        if mode == "full":
            if is_abliterated(model, local_models or []):
                raise ChatError("ag_full_abliterated")
            if agent == "gemini":
                if not self.sandbox_ready("gemini"):
                    raise ChatError("ag_full_off_agent")
                hardlinks = find_hardlinks(folder)
                if hardlinks:
                    raise ChatError("ag_full_hardlink", ", ".join(hardlinks))
                inner = ["agy", "acp", "--dangerously-skip-permissions"]
                command, container_name, session_cwd, route = self._wrap_agent_sandbox(
                    agent, folder, chat_id, inner, egress=egress, uploads=uploads, hosts=given.hosts)
                env = agent_env()
                isolated = True
            else:
                if agent != "opencode" or not self.sandbox_ready("opencode"):
                    raise ChatError("ag_full_off")
                if not is_local_opencode_model(model):
                    raise ChatError("ag_full_local_only")
                hardlinks = find_hardlinks(folder)
                if hardlinks:
                    raise ChatError("ag_full_hardlink", ", ".join(hardlinks))
                # GN-200: as Confirm (GN-193), the local model is reached through the
                # route's forward to its llama-server port.
                ports = _local_ports(local_models)
                route = self.open_confirm_route(agent, chat_id, ports, given.hosts) if egress else None
                host = route.proxy_name if route is not None else "host.docker.internal"
                config_json = json.dumps(sandbox_opencode_config(local_models or [], mode="full", host=host, servers=given.names))
                if self.sandbox_command is not None:
                    command = self.sandbox_command(folder, safe_container_name(chat_id), config_json)
                    env = {**agent_env(), "OPENCODE_CONFIG_CONTENT": config_json}
                else:
                    container_name = safe_container_name(chat_id)
                    command = sandbox_docker_command(
                        folder, self.sandbox_image, config_json, container_name=container_name,
                        network_args=route.docker_args() if route is not None else None, uploads=uploads,
                    )
                    env = agent_env()
                    session_cwd = CONTAINER_WORKSPACE
                if not command:
                    self._close_route(route)
                    raise ChatError("ag_full_off")
                isolated = True
        elif mode == "confirm":
            # Confirm in the agent's container (GN-179): the same container as All
            # permissions, but the agent keeps asking (agy's "default" mode, OpenCode's
            # `baton-chat` rules). Never a silent fallback to this computer.
            if self.confirm_setup(agent, model):
                raise ChatError("ag_confirm_off_agent")
            hardlinks = find_hardlinks(folder)
            if hardlinks:
                raise ChatError("ag_confirm_hardlink", ", ".join(hardlinks))
            if agent == "gemini":
                # No --dangerously-skip-permissions: start() sets agy's asking "default" mode.
                command, container_name, session_cwd, route = self._wrap_agent_sandbox(
                    agent, folder, chat_id, ["agy", "acp"], egress=egress, uploads=uploads, hosts=given.hosts)
                env = agent_env()
            else:
                # GN-193: behind the egress route a local model is reached through the
                # proxy's forward to its llama-server port, not host.docker.internal.
                ports = _local_ports(local_models)
                route = self.open_confirm_route(agent, chat_id, ports, given.hosts) if egress else None
                host = route.proxy_name if route is not None else "host.docker.internal"
                config_json = json.dumps(confirm_container_config(local_models or [], host=host, servers=given.names))
                if self.sandbox_command is not None:
                    command = self.sandbox_command(folder, safe_container_name(chat_id), config_json)
                    env = {**agent_env(), "OPENCODE_CONFIG_CONTENT": config_json}
                else:
                    # OpenCode Go signs in through its own volume (GN-133), never the host's.
                    container_name = safe_container_name(chat_id)
                    command = sandbox_docker_command(
                        folder, self.sandbox_image, config_json,
                        container_name=container_name, signin_volume=True,
                        network_args=route.docker_args() if route is not None else None, uploads=uploads,
                    )
                    env = agent_env()
                    session_cwd = CONTAINER_WORKSPACE
                if not command:
                    self._close_route(route)
                    raise ChatError("ag_confirm_off_agent")
            isolated = True
        elif mode == "host":
            # "On this computer": the agent runs here, as the owner, and asks first.
            command = (self.gemini_command if agent == "gemini" else self.command)()
            if not command:
                raise ChatError("ag_unavailable_gemini" if agent == "gemini" else "ag_unavailable")
            env = chat_env(agent, given.names)
        else:
            raise ChatError("ag_full_off")
        try:
            self._reap()
        except ChatError:
            self._close_route(route)
            raise
        chat = AgentChat(id=chat_id, folder=folder, folder_label=folder_label,
                         model=model, effort=effort, mode=mode, agent=agent,
                         on_usage=self._record if agent == "gemini" else None,
                         session_cwd=session_cwd, container_name=container_name,
                         isolated=isolated,
                         permission_timeout=self.permission_timeout,
                         turn_timeout=self.turn_timeout, servers=given)
        chat.egress_route = route
        chat.open_web = open_web and isolated
        self._attach_permission_notifier(chat)
        self._attach_chat_notifier(chat)
        self._set_upload_dir(chat, uploads)
        self._attach_goal_quota(chat)
        try:
            chat.start(command, env)
        except (AcpError, OSError) as exc:
            self._drop(chat)
            raise ChatError("ag_err_start", str(exc)[:500]) from exc
        self._tell_servers(chat, given)
        chat.last_active = time.time()
        with self._lock:
            self._chats[chat.id] = chat
        self._ensure_reaper()
        return chat

    @staticmethod
    def _tell_servers(chat: Any, given: Given, again: bool = False) -> None:
        """HX-69: which of his MCP servers it does not have, and why."""
        for one in given.notices(again):
            chat.emit("notice", **one)

    def close(self, chat_id: str) -> bool:
        with self._lock:
            chat = self._chats.pop(chat_id, None)
        if chat:
            self._drop(chat)
        return chat is not None

    def close_all(self) -> None:
        self._stop_reaper.set()
        with self._lock:
            ids = list(self._chats)
        for cid in ids:
            self.close(cid)
