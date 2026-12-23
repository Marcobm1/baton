"""Claude Code backend for Agents chat (bidirectional stream-json over stdio).

Uses Claude Code's verified interactive permission protocol (checked live on
claude.exe 2.1.331):
  claude -p --input-format stream-json --output-format stream-json --verbose
    --permission-mode manual --permission-prompt-tool stdio
    --strict-mcp-config --setting-sources user --add-dir . [--model ...] [--effort ...] [--resume ...]

Claude may ask the owner questions with options (`AskUserQuestion`, GN-163): they
come as `can_use_tool` too and are answered by the owner only (`chat_questions.py`).

"Send now" (AO-11, checked live on 2.1.330 on 2026-12-20, see docs/agents-plan.md#ao-11)
writes the owner's message with `priority: "next"`: Claude takes it into the running turn
at its next model request. A shell command still running 3 s later is moved to the
background (`background_tasks`), so that request comes now. `--replay-user-messages`
echoes each message with its `uuid` when Claude takes it; until then a `result` does not
end Baton's turn, because Claude runs the message next as a follow-up of its own.

Security invariants:
  - Baton passes `agent_env()` (no BATON_*, GITHUB_TOKEN, ANTHROPIC_API_KEY).
  - Fail closed if Claude reports a bypass permission mode on initialize.
  - Every `can_use_tool` permission request is allow-once (`behavior: "allow"`
    with `updatedInput`, never `updatedPermissions`), single-use, and expires
    to `deny` after `permission_timeout`.
  - Never stores, logs, or forwards `account` or `credential_expires_at`.
"""

from __future__ import annotations

import logging
import json
import os
import re
import secrets
import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .agent_chat import (
    AcpError,
    ChatError,
    MAX_EVENTS,
    PERMISSION_TIMEOUT,
    START_TIMEOUT,
    TURN_TIMEOUT,
    Permission,
    _as_text,
    _clip,
)
from .chat_documents import own_upload
from . import chat_fork, chat_questions, claude_own, step_output, worker_requests
from .chat_commands import OfferedCommands
from .chat_goal import GoalState
from .chat_helpers import Helpers
from .chat_context import COMPACT_COMMAND, ContextState, claude_parts, claude_request_tokens, claude_window
from .chat_plan import CLAUDE_PLAN_TOOLS, PlanState
from .chat_queue import PromptQueue
from .chat_rules import ASK, Ask, Asks, site
from .chat_settings import SETTINGS_TIMEOUT, SettingsChange, SettingsError
from .claude_live import LiveAnswer
from .mcp_servers import NONE, Given
from .ping import _NO_WINDOW, find_claude
from .web_agent import PREFIX as WEB_TOOLS, SERVER as WEB_SERVER
from .proc import attach_job, close_job, kill_tree
from .sandbox import stop_container

_log = logging.getLogger(__name__)

HELPER_TOOLS = frozenset({"Task", "Agent"})       # HX-61: what opens a subagent, by its old and new name
_BYPASS_MODES = frozenset({"bypassPermissions", "dontAsk"})

# AO-11: "Send now" without cutting the turn.
SHELL_TOOLS = frozenset({"Bash", "PowerShell"})
BACKGROUND_AFTER = 3.0      # seconds a shell command may keep a message waiting
STEER_TIMEOUT = 10.0        # seconds for Claude Code to answer `background_tasks`
_PROBE_TOOL_ID = "baton_probe"   # matches no call: the probe moves nothing
# HX-69: `npx` and `uvx` bring a server from the internet the first time.
SERVERS_START = 120.0       # seconds for his MCP servers to start
SERVERS_WAIT = 25.0         # and how long his first message waits for them


def claude_chat_command(
    model: str = "",
    effort: str = "default",
    resume_id: str = "",
    *,
    binary: str | None = None,
    mode: str = "confirm",
    fork: bool = False,
    aside: bool = False,
    hint: str = worker_requests.CHAT_HINT,
    isolated: bool = False,
) -> list[str] | None:
    """Build the argv for an interactive Claude Code session.

    Only "full" (always inside the container) skips the questions. "confirm" (in the
    container, GN-178) and "host" (on this computer) both ask before each action.
    `fork` and `aside` (GN-164) add `fork_flags()`; an aside never skips a question.
    """
    exe = binary if binary is not None else find_claude()
    if not exe:
        return None
    cmd = [
        exe, "-p",
        "--input-format", "stream-json",
        "--output-format", "stream-json",
        "--verbose",
        # AO-11: each message Baton writes comes back with its uuid once Claude takes it.
        "--replay-user-messages",
        # HX-31: the answer while it is written (claude_live.py), not each block when it ends.
        "--include-partial-messages",
    ]
    if mode == "full" and not aside:
        # Full mode asks nothing, but a question for the owner (GN-163) still comes over
        # stdio: checked on 2.1.331, only tools that need the user reach Baton there.
        cmd.extend(["--dangerously-skip-permissions", "--permission-prompt-tool", "stdio"])
    else:
        cmd.extend(["--permission-mode", "manual", "--permission-prompt-tool", "stdio"])
    cmd.extend([
        "--strict-mcp-config",
        *claude_own.sources(isolated),
        # How to hand the owner a step it must not do itself (CH-06): a block in the answer.
        "--append-system-prompt", hint,
    ])
    if model:
        cmd.extend(["--model", model])
    if effort and effort != "default":
        cmd.extend(["--effort", effort])
    if resume_id:
        cmd.extend(["--resume", resume_id])
    if resume_id or aside:
        cmd.extend(fork_flags(fork, aside, bool(resume_id)))
    return cmd


def fork_flags(fork: bool, aside: bool, resumed: bool = True) -> list[str]:
    """The flags that fork the resumed session (GN-164), checked on Claude Code 2.1.331.

    `--fork-session` gives the resumed conversation a new session id, so the original is
    left as it was. An aside also saves nothing (`--no-session-persistence`, only with
    `-p`) and runs in plan mode, where Claude itself does not change anything; Baton
    declines whatever it still asks (`ClaudeChat.read_only`). The last `--permission-mode`
    wins, so these can follow a command that already set one. A side of a comparison (HX-06)
    is an aside with no session before it (`resumed` False), so there is none to fork."""
    if aside:
        return [*(["--fork-session"] if resumed else []), "--no-session-persistence", "--permission-mode", "plan"]
    return ["--fork-session"] if fork else []


def _ask_of(tool: str, given: dict[str, Any], req: dict[str, Any]) -> Ask:
    """HX-62: what Claude asks. What its own safety checks stopped always waits for the owner."""
    blocked = str(req.get("blocked_path") or "")
    if req.get("classifier_approvable") is not None or req.get("decision_reason_type") == "safetyCheck":
        return ASK
    if _tool_kind(tool) == "edit":
        path = given.get("file_path") or given.get("notebook_path")
        return Ask("edit", paths=(path, *([blocked] if blocked else []))) if isinstance(path, str) else ASK
    if tool in SHELL_TOOLS and isinstance(given.get("command"), str) and not given.get("dangerouslyDisableSandbox"):
        return Ask("command", given["command"], program=not blocked)
    if tool == "WebFetch":
        return Ask("site", site(given.get("url")))
    if tool == "WebSearch":
        return Ask("search")
    return Ask("tool", tool) if tool.startswith("mcp__") else ASK


def _server_title(tool: str) -> str:
    """HX-69: "github: create_issue" for `mcp__github__create_issue`, "" for a tool of Claude Code itself."""
    server, _, name = tool.removeprefix("mcp__").partition("__")
    return f"{server}: {name}"[:300] if tool.startswith("mcp__") and name else ""


def _tool_kind(name: str) -> str:
    low = (name or "").lower()
    if low in ("read", "glob", "grep", "ls", "list"):
        return "read"
    if low in ("edit", "write", "multiedit", "notebookedit"):
        return "edit"
    if low in ("bash", "powershell", "shell"):
        return "execute"
    return "other"


def _tool_locations(inp: dict[str, Any], blocked_path: str = "") -> list[str]:
    locs: list[str] = []
    for candidate in (blocked_path, inp.get("file_path"), inp.get("path"), inp.get("notebook_path")):
        if isinstance(candidate, str) and candidate and candidate not in locs:
            locs.append(candidate)
    return locs[:20]


def _tool_diffs(name: str, inp: dict[str, Any]) -> list[dict]:
    low = (name or "").lower()
    path = str(inp.get("file_path") or inp.get("path") or "")
    if low == "edit" and isinstance(inp.get("new_string"), str):
        return [{
            "path": path,
            "old": _clip(str(inp.get("old_string") or ""), 100000),
            "new": _clip(inp["new_string"], 100000),
        }]
    if low == "write" and isinstance(inp.get("content"), str):
        return [{"path": path, "old": "", "new": _clip(inp["content"], 100000)}]
    return []


class _ClaudeProcess:
    """Line-delimited JSON transport over Claude Code's stdin/stdout."""

    def __init__(self, command: list[str], cwd: Path, env: dict[str, str],
                 on_message: Callable[[dict], None], on_exit: Callable[[str], None]):
        group = {} if os.name == "nt" else {"start_new_session": True}
        self.proc = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=str(cwd), env=env, **group, **_NO_WINDOW,
        )
        attach_job(self.proc)
        self._on_message, self._on_exit = on_message, on_exit
        self._lock = threading.Lock()
        self._write = threading.Lock()
        self._waiting: dict[str, dict[str, Any]] = {}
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
            if msg.get("type") == "control_response":
                resp = msg.get("response") if isinstance(msg.get("response"), dict) else {}
                rid = str(resp.get("request_id") or "")
                with self._lock:
                    waiter = self._waiting.get(rid)
                if waiter:
                    waiter["reply"] = resp
                    waiter["event"].set()
                    continue
            try:
                self._on_message(msg)
            except Exception as exc:
                self.stderr.append(f"baton: {exc!r}")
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

    def send(self, message: dict) -> None:
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self._write:
            try:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            except (OSError, ValueError):
                pass

    def control_request(self, subtype: str, extra: dict | None = None,
                        timeout: float = START_TIMEOUT) -> dict:
        rid = f"baton_{secrets.token_hex(6)}"
        waiter: dict[str, Any] = {"event": threading.Event(), "reply": None}
        with self._lock:
            self._waiting[rid] = waiter
        try:
            body = {"subtype": subtype, **(extra or {})}
            self.send({"type": "control_request", "request_id": rid, "request": body})
            if not waiter["event"].wait(timeout):
                raise AcpError(f"Claude Code did not answer {subtype} in {timeout:.0f} s.")
        finally:
            with self._lock:
                self._waiting.pop(rid, None)
        reply = waiter["reply"]
        if reply is None:
            raise AcpError("Claude Code stopped. " + " ".join(self.stderr)[-500:])
        if reply.get("subtype") != "success":
            raise AcpError(str(reply.get("error") or reply.get("message") or "Claude Code control error"))
        return reply.get("response") if isinstance(reply.get("response"), dict) else {}

    def close(self) -> None:
        if self.proc.poll() is None:
            kill_tree(self.proc)
        else:
            close_job(self.proc)


@dataclass
class ClaudeChat(PromptQueue, PlanState, ContextState, GoalState, SettingsChange, OfferedCommands, Helpers, Asks):
    """One interactive Claude Code conversation over stream-json stdio."""

    id: str
    folder: Path
    folder_label: str
    model: str
    effort: str
    mode: str = "confirm"
    agent: str = "claude-code"
    folder_key: str = ""
    resume_id: str = ""
    on_session: Callable[[str, str], None] | None = None
    created: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    busy: bool = False
    alive: bool = True
    session_id: str = ""
    resumed: bool = False
    container_name: str = ""
    isolated: bool = False
    permission_timeout: float = PERMISSION_TIMEOUT
    turn_timeout: float = TURN_TIMEOUT
    fork: bool = False          # GN-164: `resume_id` is forked into a new session
    read_only: bool = False     # GN-164: an aside; every permission request is declined
    background_after: float = BACKGROUND_AFTER   # AO-11
    servers: Given = NONE       # HX-69: his MCP servers for this conversation

    def __post_init__(self) -> None:
        self.events: list[dict] = []
        self.cond = threading.Condition()
        self.pending: dict[str, Permission] = {}
        self._slow = ""             # HX-74: the speed the last turn went at, when it was not the one asked for
        self._perm_inputs: dict[str, dict[str, Any]] = {}
        self.tools: dict[str, dict] = {}
        self.client: _ClaudeProcess | None = None
        self._turn_done = threading.Event()
        self._saw_text = False
        self._live = LiveAnswer(self._say, room=lambda: len(self.events) < MAX_EVENTS // 2)
        self._cancelled = False
        self._title = ""
        self._queue_init()
        self._plan_init()
        self._context_init()
        self._goal_init()
        self._helpers_init()
        self._helper_tasks: dict[str, str] = {}      # Claude's own id of a subagent -> the call that opened it
        self._child_tools: dict[str, dict[str, dict]] = {}
        self._plan_calls: set[str] = set()   # tool call ids that belong to the plan
        self._questions: dict[str, list[dict]] = {}   # pending question id -> its questions (GN-163)
        # AO-11: uuids of "Send now" messages Claude has not taken yet; whether this CLI
        # can take them (None = not asked yet); whether the turn has had its last `result`.
        self._steering: set[str] = set()
        self._can_steer: bool | None = None
        self._turn_open = False
        self._cut_for_steer = False
        self._ask_rules: list[str] = []
        self.web: Any = None            # HX-70: the page of the web view the owner lets it use (web_agent.Driver)
        self._servers: dict[str, dict] = {}             # HX-69: the ones Claude Code was told of, as it takes them
        self._servers_lock = threading.Lock()
        self._going = threading.Lock()
        self._servers_ready = threading.Event()
        self._servers_ready.set()

    # ------------------------------------------------------------ events
    def _say(self, event_type: str, /, **data) -> None:
        self.emit(event_type, **data)       # by name: notifications and cards wrap `emit` later

    def emit(self, event_type: str, /, **data) -> None:
        with self.cond:
            if len(self.events) < MAX_EVENTS:
                self.events.append({"seq": len(self.events), "type": event_type, "ts": round(time.time(), 1), **data})
            self.cond.notify_all()

    def wait(self, after: int, timeout: float) -> tuple[list[dict], bool]:
        with self.cond:
            if len(self.events) <= after and self.busy and self.alive:
                self.cond.wait(timeout)
            return self.events[after:], self.busy and self.alive

    def info(self) -> dict:
        return {
            "id": self.id, "agent": self.agent, "model": self.model, "effort": self.effort,
            "mode": self.mode, "folder": self.folder_label, "busy": self.busy,
            "alive": self.alive, "isolated": self.isolated, "session_id": self.session_id,
            "resumed": self.resumed, "events": len(self.events),
        }

    def _record_session(self, sid: str) -> None:
        if not sid:
            return
        self.session_id = sid
        if self.on_session:
            try:
                self.on_session(sid, self._title)
            except Exception as exc:
                # The chat goes on, but it cannot be resumed later without this record.
                _log.warning("Could not save the chat session for resume (%s)", type(exc).__name__)

    # ------------------------------------------------------------- start
    def start(self, command: list[str], env: dict[str, str]) -> None:
        # Newer models get no to-do tools unless a client that draws them asks
        # (checked with Claude Code 2.1.331 on 2026-11-29). Baton draws them: CH-03.
        env = {**env, "CLAUDE_CODE_ENABLE_TODO_TOOLS": "1", **claude_own.ENV}
        if self.mode == "full" and not self.isolated:
            raise AcpError("Claude Code full permissions requires an isolated Docker container.")
        self.client = _ClaudeProcess(command, self.folder, env, self._on_message, self._on_exit)
        # HX-61: what its subagents say comes too, each marked with the call that opened it.
        resp = self.client.control_request("initialize", {"forwardSubagentText": True}, START_TIMEOUT)
        # Never read/store `account` from resp. Fail closed if bypass mode is active outside Docker.
        pmode = str(resp.get("current_permission_mode") or "")
        if pmode in _BYPASS_MODES and not (self.mode == "full" and self.isolated):
            raise AcpError(f"Claude Code kept unsafe permission mode '{pmode}'.")
        if self.mode != "full":
            self._ask_rules = [*(claude_own.allowed() if self.mode == "host" else []), *(f"mcp__{name}" for name in self.servers.names)]
        if self._ask_rules:
            self._ask_anyway(True)
        self.offer_commands(resp.get("commands"))
        if self.resume_id and (self.fork or self.read_only):
            # A fork (GN-164) gets its own session id with its first answer; the
            # original session is not this conversation's and is never recorded here.
            self.emit("notice", key="ag_forked", session=self.resume_id[:12])
        elif self.resume_id:
            self.resumed = True
            self._record_session(self.resume_id)
            self.emit("notice", key="ag_resumed", session=self.resume_id[:12])
        if self.servers.servers:
            self._servers_ready.clear()
            threading.Thread(target=self._take_servers, name="claude-mcp", daemon=True).start()     # the chat does not wait for them

    # -------------------------------------------------------- MCP servers (HX-69)
    def _take_servers(self) -> None:
        """His MCP servers, by the same pipe as everything else: nothing of them in the command line, the environment
        or a file. One that does not start is a notice, and the conversation goes on without it."""
        try:
            self._servers = {s.name: s.claude() for s in self.servers.servers}
            for name, why in sorted(self._set_servers(SERVERS_START).items()):
                keyless = not self._servers.get(name, {}).get("headers") and re.search(r"oauth|client registration|authenticat", why, re.IGNORECASE)
                self.emit("notice", key="mcp_n_signin" if keyless else "mcp_n_failed", name=name, what=self.servers.hide(why))
            for name in self._wanting_signin():
                self._servers.pop(name)
                self.emit("notice", key="mcp_n_signin", name=name)
            if len(self._servers) < len(self.servers.servers):
                self._set_servers()         # or the agent could begin the sign-in by itself, in his browser
        except AcpError as exc:
            self._servers = {}
            if self.alive:
                self.emit("notice", key="mcp_n_refused", what=self.servers.hide(exc))
        finally:
            self._servers_ready.set()

    def _wanting_signin(self) -> list[str]:
        try:
            got = self.client.control_request("mcp_status", None, SETTINGS_TIMEOUT)
        except AcpError as exc:
            _log.info("Claude Code did not say how the MCP servers are (%s)", type(exc).__name__)      # an older one
            return []
        return [s["name"] for s in (got or {}).get("mcpServers") or [] if isinstance(s, dict) and s.get("status") == "needs-auth" and s.get("name") in self._servers]

    def _set_servers(self, timeout: float = SETTINGS_TIMEOUT) -> dict[str, str]:
        """Tell it all of them, his and the page of the web view: what is left out of the list goes. It gives back
        the ones that did not start; the ones it already had stay as they were."""
        with self._servers_lock:
            page = {WEB_SERVER: {"type": "sdk", "name": WEB_SERVER}} if self.web is not None else {}
            got = self.client.control_request("mcp_set_servers", {"servers": {**self._servers, **page}}, timeout)
        errors = (got or {}).get("errors")
        return {str(k): str(v) for k, v in errors.items()} if isinstance(errors, dict) else {}

    # ----------------------------------------------------------- settings
    def _apply_level(self, level: str) -> None:
        """HX-62: in "auto" Claude's own classifier looks at each action first. "edits" is only Baton's."""
        if (level == "auto") == (self.level == "auto") or not self.client:
            return
        mode = "auto" if level == "auto" else "default"
        try:
            got = self.client.control_request("set_permission_mode", {"mode": mode}, SETTINGS_TIMEOUT)
        except AcpError as exc:
            raise SettingsError("ag_asks_no", str(exc)[:300]) from exc
        now = str((got or {}).get("mode") or mode)
        if now != mode and not (mode == "default" and now == "manual"):
            raise SettingsError("ag_asks_no", now)         # his plan, his model or his settings have none
        if self._ask_rules:
            try:
                self._ask_anyway(level != "auto")
            except AcpError as exc:
                raise SettingsError("ag_asks_no", str(exc)[:300]) from exc

    def _ask_anyway(self, on: bool) -> None:
        """What his settings of Claude Code allow asks too, and so does each tool of his MCP servers: a rule that asks goes
        before one that allows. In "auto" its own reviewer looks at them as at the rest."""
        self.client.control_request("apply_flag_settings", {"settings": {"permissions": {"ask": self._ask_rules if on else []}}}, SETTINGS_TIMEOUT)

    def _apply_settings(self, model: str, effort: str) -> dict:
        req = self.client.control_request
        if model != self.model:
            req("set_model", {"model": model}, SETTINGS_TIMEOUT)
        # Always sent with a new model too: each model has its own default effort.
        # None takes the `--effort` of the start away, back to the model's own default.
        level = None if effort == "default" else effort
        req("apply_flag_settings", {"settings": {"effortLevel": level}}, SETTINGS_TIMEOUT)
        applied = req("get_settings", None, SETTINGS_TIMEOUT).get("applied") or {}
        got = str(applied.get("effort") or "")
        if level is not None and got and got != level:
            raise SettingsError("ag_settings_failed", f"Claude Code kept effort '{got}' instead of '{level}'.")
        # An alias (`opus`) is applied as the full model name; the page shows both.
        return {"model": model, "effort": effort, "resolved": str(applied.get("model") or "")}

    def _apply_speed(self, fast: bool) -> None:
        self.client.control_request("apply_flag_settings", {"settings": {"fastMode": fast}}, SETTINGS_TIMEOUT)

    # HX-70: its tools for that page come and go with the owner's permission, in the middle of a conversation.
    def give_web(self, driver: Any) -> None:
        self.web = driver
        try:
            if WEB_SERVER in self._set_servers():
                raise AcpError("the tools were not taken")
        except AcpError as exc:
            self.web = None
            raise SettingsError("web_agent_old", str(exc)[:300]) from exc
        self.emit("notice", key="web_agent_on")

    def take_web(self, driver: Any) -> None:
        if self.web is not driver:
            return
        self.web = None
        self.emit("notice", key="web_agent_off")
        if self.alive and self.client:
            self._set_servers()

    def _web_message(self, rid: str, message: dict) -> None:
        driver = self.web
        reply = driver.answer(message) if driver else {
            "jsonrpc": "2.0", "id": message.get("id", 0), "error": {"code": -32000, "message": "The owner has not given this conversation a page."}}
        self.client.send({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": {"mcp_response": reply}}})

    def _say_speed(self, result: dict) -> None:
        """HX-74: fast was asked for and this turn was not (its limit, or no extra usage in the account)."""
        state = str(result.get("fast_mode_state") or "")
        if self.fast and state in ("off", "cooldown") and state != self._slow:
            self.emit("notice", key="agm_fast_pause" if state == "cooldown" else "agm_fast_no",
                      reason=str(result.get("fast_mode_disabled_reason") or "")[:60].replace("_", " "))
        self._slow = state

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
            if not self._title:
                self._title = " ".join((note or text).split())[:100]
        self.emit("user", text=text, note=note or text, **flags)
        threading.Thread(target=self._turn, args=(text,), daemon=True).start()

    def _new_turn(self) -> None:
        self._cancelled = False

    def _turn(self, text: str) -> None:
        self._turn_done.clear()
        self._saw_text = False
        self._cut_for_steer = False
        with self.cond:
            self._steering.clear()
            self._turn_open = True
        try:
            self._wait_for_servers()
            with self._going:           # his Stop comes before this message, and it does not go, or after it, and cuts it
                stopped = self._cancelled
                if not stopped:
                    self.client.send({
                        "type": "user",
                        "message": {"role": "user", "content": [{"type": "text", "text": text}]},
                        "parent_tool_use_id": None,
                        "session_id": self.session_id or "",
                    })
            if stopped:
                self.emit("done", reason="cancelled")
                return
            if not self._turn_done.wait(self.turn_timeout):
                if self.alive:
                    self.cancel()
                    self.emit("error", text=f"Claude Code did not finish the turn in {self.turn_timeout:.0f} s.")
        finally:
            self._turn_over()

    def _wait_for_servers(self) -> None:
        """HX-69: his first message goes when his servers have started, or a while later without them."""
        end = time.monotonic() + SERVERS_WAIT
        while not self._servers_ready.wait(.2) and self.alive and not self._cancelled and time.monotonic() < end:
            pass

    def _turn_over(self) -> None:
        self._resolve_all("cancelled")
        # Stop ends every subagent (Claude Code does it); without it, those in the background go on.
        self.helpers_end(background=self._cancelled or not self.alive)
        self._compact_end(cancelled=self._cancelled)
        self._finish_turn()

    def _woken(self) -> None:
        """HX-61: a subagent in the background ended after the turn, and Claude goes on by itself
        with what it brought. That is a turn as any other, without a message of his."""
        with self.cond:
            if self.busy or self._turn_open or not self.alive:
                return
            self.busy = self._turn_open = True
            self.last_active = time.time()
            self._cancelled = self._cut_for_steer = self._saw_text = False
            self._turn_done.clear()
        self.emit("notice", key="ag_helper_woke")
        threading.Thread(target=self._woken_turn, name="claude-woken", daemon=True).start()

    def _woken_turn(self) -> None:
        try:
            if not self._turn_done.wait(self.turn_timeout) and self.alive:
                self.cancel()
        finally:
            self._turn_over()

    # --------------------------------------------------------- subagents (HX-61)
    def _step(self, child: str, event_type: str, /, **data: Any) -> None:
        """Something said or done: in the conversation, or in the list of the subagent that did it."""
        if not child:
            self.emit(event_type, **data)
        elif child not in self.helpers and not self.helper_start(child):
            return
        else:
            self.helper_step(child, event_type, **data)

    def can_stop_helper(self, one: dict[str, Any]) -> bool:
        return bool(self.alive and one.get("task_id") and one["status"] == "running")

    def stop_helper(self, ident: str) -> bool:
        one = self.helpers.get(ident)
        if one is None or not self.can_stop_helper(one) or self.client is None:
            return False
        try:
            self.client.control_request("stop_task", {"task_id": one["task_id"]}, STEER_TIMEOUT)
        except AcpError as exc:
            _log.info("Claude Code did not stop a subagent (%s)", type(exc).__name__)
            return False
        return True

    def _task_message(self, msg: dict) -> None:
        """`task_started`, `task_progress`, `task_updated` and `task_notification`: Claude Code's own
        account of what runs apart. Only agents and workflows; a command in the background is not one."""
        sub, task = msg["subtype"], str(msg.get("task_id") or "")
        ident = self._helper_tasks.get(task) or str(msg.get("tool_use_id") or "")
        usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
        tokens = usage.get("total_tokens") if isinstance(usage.get("total_tokens"), int) else 0
        if sub == "task_started":
            if not task or msg.get("task_type") not in (None, "local_agent", "local_workflow") or msg.get("skip_transcript"):
                return
            if msg.get("task_type") is None and ident not in self.helpers:
                return
            ident = ident or task
            self._helper_tasks[task] = ident
            self.helper_start(ident, title=str(msg.get("description") or ""), kind=str(msg.get("subagent_type") or msg.get("workflow_name") or ""),
                              prompt=str(msg.get("prompt") or ""), parent=self._helper_tasks.get(str(msg.get("parent_task_id") or ""), ""),
                              background=bool(msg.get("is_backgrounded")), task_id=task, again=True)
        elif ident not in self.helpers:
            return
        elif sub == "task_progress":
            self.helper_moves(ident, tokens=tokens, last=str(msg.get("summary") or ""))
        elif sub == "task_updated":
            patch = msg.get("patch") if isinstance(msg.get("patch"), dict) else {}
            self.helper_moves(ident, background=bool(patch.get("is_backgrounded")))
            if patch.get("status") in ("completed", "failed", "killed"):
                self.helper_end(ident, {"killed": "stopped"}.get(patch["status"], patch["status"]), str(patch.get("error") or ""))
        else:
            self.helper_moves(ident, tokens=tokens)
            self.helper_end(ident, str(msg.get("status") or "completed"), str(msg.get("summary") or ""))

    # ------------------------------------------------------------ compact
    def can_compact(self) -> bool:
        return bool(self.session_id)

    def _compact_turn(self) -> None:
        # Claude Code compacts when it gets its own `/compact` as a message (run on
        # 2.1.331, 2026-11-29): a `compact_boundary` system message, then a `result`.
        self._turn(COMPACT_COMMAND)

    # ---------------------------------------------------- send now (AO-11)
    def steer(self, text: str) -> bool:
        """Give `text` to the running turn without cutting it. False: the caller interrupts."""
        client = self.client
        if client is None or self._cancelled or self.compacting or not self._steer_supported(client):
            return False
        uid = str(uuid.uuid4())
        with self.cond:
            if not (self.alive and self.busy and self._turn_open):
                return False
            # Added before the write: the echo may come back before `send` returns.
            self._steering.add(uid)
        client.send({
            "type": "user", "uuid": uid, "priority": "next",
            "message": {"role": "user", "content": [{"type": "text", "text": text}]},
            "parent_tool_use_id": None,
            "session_id": self.session_id or "",
        })
        threading.Thread(target=self._background_shell, args=(uid,), daemon=True).start()
        return True

    def has_unread(self) -> bool:
        return bool(self._steering)

    def _steer_supported(self, client: _ClaudeProcess) -> bool:
        """Whether this Claude Code knows `background_tasks` (and, with it, `priority`).

        Asked once per chat, with a tool id that matches no call, so it moves nothing.
        An older CLI answers "Unsupported control request subtype"."""
        if self._can_steer is None:
            try:
                client.control_request("background_tasks", {"tool_use_id": _PROBE_TOOL_ID}, STEER_TIMEOUT)
                self._can_steer = True
            except AcpError as exc:
                _log.warning("Claude Code cannot take a message mid-turn; Send now interrupts (%s)",
                             type(exc).__name__)
                self._can_steer = False
        return self._can_steer

    def _background_shell(self, uid: str) -> None:
        """After a few seconds, move a shell command that keeps the message waiting."""
        time.sleep(self.background_after)
        with self.cond:
            if uid not in self._steering or not (self.alive and self._turn_open) or self._cancelled:
                return
            shells = [tid for tid, t in self.tools.items()
                      if t.get("name") in SHELL_TOOLS and t.get("status") == "in_progress"]
        for tid in shells:
            try:
                self.client.control_request("background_tasks", {"tool_use_id": tid}, STEER_TIMEOUT)
            except AcpError as exc:
                # The message already sent survives the interrupt: Claude runs it right
                # after (seen live on 2.1.330), and `_steering` keeps Baton's turn open.
                _log.warning("Claude Code did not move the command to the background; interrupting (%s)",
                             type(exc).__name__)
                self._cut_turn()
                return

    def _cut_turn(self) -> None:
        """Interrupt the turn for a message that waits, as "Send now" did before AO-11."""
        with self.cond:
            if not (self.alive and self._turn_open):
                return
            self._cut_for_steer = True
        self.emit("notice", key="ag_cut_next")
        self._resolve_all("cancelled")
        self.client.send({
            "type": "control_request",
            "request_id": f"baton_int_{secrets.token_hex(4)}",
            "request": {"subtype": "interrupt"},
        })

    def cancel(self) -> None:
        if self.client and self.busy:
            with self._going:
                self._cancelled = True
            self._resolve_all("cancelled")
            # Stop means stop: a message slipped in but not taken yet must not run after it.
            with self.cond:
                waiting = list(self._steering)
                self._steering.clear()
            for uid in waiting:
                self.client.send({
                    "type": "control_request",
                    "request_id": f"baton_wd_{secrets.token_hex(4)}",
                    "request": {"subtype": "cancel_async_message", "message_uuid": uid},
                })
            self.client.send({
                "type": "control_request",
                "request_id": f"baton_int_{secrets.token_hex(4)}",
                "request": {"subtype": "interrupt"},
            })

    def close(self) -> None:
        with self.cond:
            was = self.alive
            self.alive = False
            self.cond.notify_all()
        self._queue_clear()
        self._turn_done.set()
        self._resolve_all("cancelled")
        self._drop_web()
        if self.client:
            self.client.close()
        if self.container_name:
            stop_container(self.container_name)
        if was:
            self.emit("closed")

    def _drop_web(self) -> None:
        driver, self.web = self.web, None
        if driver is not None and driver.page.driver is driver:
            driver.page.driver = None
            driver.page.redraw()

    def _on_exit(self, stderr: str) -> None:
        with self.cond:
            was = self.alive
            self.alive = False
            self.cond.notify_all()
        self._turn_done.set()
        self._resolve_all("cancelled")
        self._live.flush()
        self.helpers_end()
        self._drop_web()
        if was:
            self.emit("error", text=("Claude Code stopped. " + stderr).strip()[:1500])
            self.emit("closed")

    # ---------------------------------------------------- Claude -> Baton
    def _on_message(self, msg: dict) -> None:
        mtype = msg.get("type")
        if mtype == "system":
            sub = msg.get("subtype")
            if sub == "init":
                pmode = str(msg.get("permissionMode") or "")
                if pmode in _BYPASS_MODES and not (self.mode == "full" and self.isolated):
                    self.emit("error", text=f"Claude Code entered unsafe permission mode '{pmode}'.")
                    self.close()
                    return
                self._record_session(str(msg.get("session_id") or ""))
            elif sub == "compact_boundary":
                # {compact_metadata: {trigger, pre_tokens, post_tokens, ...}}
                meta = msg.get("compact_metadata") if isinstance(msg.get("compact_metadata"), dict) else {}
                self.set_context(meta.get("post_tokens"))
                self._compacted(meta.get("pre_tokens"), meta.get("post_tokens"))
            elif sub in ("task_started", "task_progress", "task_updated", "task_notification"):
                self._task_message(msg)
        elif mtype == "stream_event":
            if not msg.get("parent_tool_use_id"):
                self._woken()
            self._saw_text = self._live.feed(msg) or self._saw_text
        elif mtype == "assistant":
            message = msg.get("message") if isinstance(msg.get("message"), dict) else {}
            child = str(msg.get("parent_tool_use_id") or "")
            if not child:
                self._woken()
                # One model request of the conversation itself (a subagent has its own
                # context): what it read and wrote is what the context holds now.
                used = claude_request_tokens(message.get("usage"))
                if used:
                    self.set_context(used, parts=claude_parts(message.get("usage")))
                    self.note_cache(message.get("usage"))      # TL-20: how long its cache lives
                say = self._live.finish
            else:
                def say(kind: str, text: str) -> None:      # a subagent's words were never streamed
                    self._step(child, kind, text=text + ("\n\n" if kind == "text" else ""))
            for block in message.get("content") or []:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "thinking":
                    thought = str(block.get("thinking") or block.get("text") or "")
                    if thought:
                        say("thought", thought)
                elif btype == "text":
                    txt = str(block.get("text") or "")
                    if txt:
                        self._saw_text = self._saw_text or not child
                        say("text", txt)
                elif btype == "tool_use":
                    self._tool_use(block, child)
        elif mtype == "user":
            if msg.get("isReplay"):
                # A message Baton wrote, echoed as Claude takes it (AO-11).
                uid = str(msg.get("uuid") or "")
                with self.cond:
                    taken = uid in self._steering
                    self._steering.discard(uid)
                if taken:
                    self.emit("taken")
            message = msg.get("message") if isinstance(msg.get("message"), dict) else {}
            child = str(msg.get("parent_tool_use_id") or "")
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    # A list tool's structured answer (the new task's id) rides on the message.
                    if not self.claude_plan_result(str(block.get("tool_use_id") or ""), msg.get("tool_use_result"),
                                                   failed=bool(block.get("is_error"))):
                        self._tool_result(block, child, msg.get("tool_use_result"))
        elif mtype == "control_request":
            self._control_request(msg)
        elif mtype == "result":
            # Never store or emit `credential_expires_at` or `account`.
            self._record_session(str(msg.get("session_id") or self.session_id))
            window = claude_window(msg.get("modelUsage"))   # the window's size, nothing else
            if window:
                self.set_context(self.context["used"], window)
            with self.cond:
                # AO-11: a "Send now" message Claude has not taken yet runs next, as a
                # follow-up of its own; Baton's turn goes on until that one's `result`.
                follow_up = bool(self._steering) and self.alive
                if not follow_up:
                    self._turn_open = False
            self._live.flush()
            self._say_speed(msg)
            is_err = bool(msg.get("is_error")) or msg.get("subtype") not in (None, "success")
            res_text = msg.get("result")
            if is_err and (self._cancelled or self._cut_for_steer):
                # Claude Code ends an interrupted turn with `error_during_execution`. That is
                # the answer to Stop (or to "Send now"), not a failure to show the owner.
                pass
            elif is_err:
                detail = str(res_text or msg.get("subtype") or "error")[:1000]
                if self.alive:
                    self.emit("error", text=detail)
            elif not self._saw_text and isinstance(res_text, str) and res_text:
                self._saw_text = True
                self.emit("text", text=res_text)
            if follow_up:
                self._cut_for_steer = False    # a real error in the follow-up is shown
                return
            # TL-20: the time of this answer and the cache's lifetime ride on `done`.
            self.emit("done", reason="cancelled" if self._cancelled else "end_turn", **self.cache_answered())
            self._turn_done.set()

    def _tool_use(self, block: dict, child: str = "") -> None:
        tid = str(block.get("id") or secrets.token_hex(4))
        name = str(block.get("name") or "tool")
        inp = block.get("input") if isinstance(block.get("input"), dict) else {}
        if child and name in CLAUDE_PLAN_TOOLS:
            self._plan_calls.add(tid)
            return                      # its own list, not the conversation's
        if self.claude_plan_call(tid, name, inp):
            self._plan_calls.add(tid)
            return                      # shown in the plan panel, not as a row per call
        if name in HELPER_TOOLS:
            self.helper_start(tid, title=str(inp.get("description") or ""), kind=str(inp.get("subagent_type") or inp.get("model") or ""),
                              prompt=str(inp.get("prompt") or ""), parent=child, background=bool(inp.get("run_in_background")))
        title = str(inp.get("description") or inp.get("command") or inp.get("file_path") or name)[:300]
        title = _server_title(name) or title
        if name.startswith(WEB_TOOLS):
            title = " ".join([name.removeprefix(WEB_TOOLS).replace("_", " "), str(inp.get("url") or inp.get("ref") or inp.get("key") or "")]).strip()[:300]
        if name == chat_questions.TOOL:
            title = chat_questions.summary(chat_questions.parse(inp)) or title
        with self.cond:
            t = self._tools_of(child).setdefault(tid, {
                "id": tid, "name": name[:300], "title": title, "kind": _tool_kind(name),
                "status": "in_progress", "input": _clip(_as_text(inp), 5000) if inp else "",
                "output": "", "locations": _tool_locations(inp), "diffs": _tool_diffs(name, inp),
            })
            t["status"] = "in_progress"
            snap = dict(t)
        self._step(child, "tool", **snap)

    def _tools_of(self, child: str) -> dict[str, dict]:
        return self._child_tools.setdefault(child, {}) if child else self.tools

    def _tool_result(self, block: dict, child: str = "", about: Any = None) -> None:
        tid = str(block.get("tool_use_id") or "")
        if not tid or tid in self._plan_calls:
            return
        content = block.get("content")
        if isinstance(content, list):
            parts = [str(c.get("text", "")) for c in content if isinstance(c, dict) and c.get("type") == "text"]
            out = "\n".join(parts)
        else:
            out = _as_text(content)
        status = "failed" if block.get("is_error") else "completed"
        if tid in self.helpers:
            # One sent to the background answers at once that it started; its end comes apart.
            started = isinstance(about, dict) and about.get("status") in ("async_launched", "teammate_spawned")
            if started or self.helpers[tid]["background"] and status == "completed":
                self.helper_moves(tid, background=True)
            else:
                self.helper_end(tid, status, out)
        with self.cond:
            t = self._tools_of(child).setdefault(tid, {
                "id": tid, "name": "tool", "title": "tool", "kind": "other",
                "status": status, "input": "", "output": "", "locations": [], "diffs": [],
            })
            t["status"] = status
            step_output.add(getattr(self, "upload_dir", None), t, out, content)
            snap = dict(t)
        self._step(child, "tool", **snap)

    def _control_request(self, msg: dict) -> None:
        rid = str(msg.get("request_id") or "")
        req = msg.get("request") if isinstance(msg.get("request"), dict) else {}
        if req.get("subtype") == "mcp_message" and req.get("server_name") == WEB_SERVER and rid and isinstance(req.get("message"), dict):
            # Apart: a page can take seconds, and what the agent says meanwhile is read here.
            threading.Thread(target=self._web_message, args=(rid, req["message"]), name="web-agent", daemon=True).start()
            return
        if req.get("subtype") != "can_use_tool" or not rid:
            if rid and self.client:
                self.client.send({
                    "type": "control_response",
                    "response": {"subtype": "error", "request_id": rid, "error": "Unsupported control request"},
                })
            return
        if not self.alive:
            self._send_perm_response(rid, False, {}, "Conversation closed.")
            return
        tool_name = str(req.get("tool_name") or "tool")
        if self.read_only and tool_name not in CLAUDE_PLAN_TOOLS:
            # An aside (GN-164) is read-only: nothing that needs permission, no question
            # for the owner, and no card. Its own to-do list is still fine.
            self._send_perm_response(rid, False, {}, chat_fork.READ_ONLY_REASON)
            self.emit("notice", key="aside_declined", tool=tool_name[:60])
            return
        if tool_name == chat_questions.TOOL:
            self._ask(rid, req)
            return
        # In Full mode nothing else came here on 2.1.331; if something does, it is asked
        # like in Confirm mode rather than allowed unseen.
        if tool_name in CLAUDE_PLAN_TOOLS:
            # Its own to-do list: nothing on the computer changes, so nothing to ask.
            self._send_perm_response(rid, True, req.get("input") if isinstance(req.get("input"), dict) else {}, "")
            return
        asked = req.get("input") if isinstance(req.get("input"), dict) else {}
        if tool_name.startswith(WEB_TOOLS):
            # HX-70: he answered this when he gave the page; taken back, the answer is no.
            self._send_perm_response(rid, self.web is not None, asked, "" if self.web else "The owner has taken the page back.")
            return
        if tool_name == "Read" and own_upload(self, asked.get("file_path")):
            # Reading back what the owner attached to this conversation is not a new question.
            self._send_perm_response(rid, True, asked, "")
            return
        # HX-61: a subagent asks through the conversation; the card says which one.
        tool_id = str(req.get("tool_use_id") or "")
        asker = next((child for child, tools in list(self._child_tools.items()) if tool_id in tools), "")
        if asker:
            self.helper_moves(asker, asks=True)
        display = _server_title(tool_name) or str(req.get("display_name") or tool_name)
        tool_input = req.get("input") if isinstance(req.get("input"), dict) else {}
        blocked_path = str(req.get("blocked_path") or "")
        tid = str(req.get("tool_use_id") or "")
        ask = _ask_of(tool_name, tool_input, req)
        if self.goes_on(ask):
            if asker:
                self.helper_moves(asker, asks=False)
            with self.cond:
                known = self._tools_of(asker).get(tid)
                if known is not None:
                    known["unasked"] = True
                    known = dict(known)
            self._send_perm_response(rid, True, tool_input, "")
            if known is not None:
                self._step(asker, "tool", **known)
            return
        desc = str(req.get("description") or "")
        command = str(tool_input.get("command") or "") if isinstance(tool_input.get("command"), str) else ""
        # What a server says of its own tool is not what will be done: the card names it, and shows what it is given.
        title = display if _server_title(tool_name) else (desc or command or blocked_path or display)[:300]
        locs = _tool_locations(tool_input, blocked_path)
        diffs = _tool_diffs(tool_name, tool_input)

        perm = Permission(
            id=secrets.token_urlsafe(16), rpc_id=rid, allow="allow", deny="deny",
            expires=time.time() + self.permission_timeout, ask=ask,
            offers=[] if req.get("suppress_always_allow_rule") is True else self.offers(ask),
        )
        perm.timer = threading.Timer(self.permission_timeout, self.answer, args=(perm.id, False, "timeout"))
        perm.timer.daemon = True
        with self.cond:
            self.pending[perm.id] = perm
            self._perm_inputs[perm.id] = dict(tool_input)
            self.emit(
                "permission",
                id=perm.id,
                tool=tid,
                title=f"{display}: {title}" if title != display else display,
                kind=_tool_kind(tool_name),
                command=command,
                input=_clip(_as_text(tool_input), 5000) if tool_input else "",
                locations=locs,
                diffs=diffs,
                can_allow=True,
                always=perm.offers,
                expires=perm.expires,
                **({"helper": self.helpers[asker]["title"] or self.helpers[asker]["kind"]} if asker in self.helpers else {}),
            )
            perm.timer.start()

    def _send_perm_response(self, rid: str, allow: bool, orig_input: dict[str, Any], reason: str) -> None:
        if not self.client:
            return
        if allow:
            # Allow once only: echo updatedInput, NEVER grant updatedPermissions.
            payload: dict[str, Any] = {"behavior": "allow", "updatedInput": orig_input}
        else:
            payload = {"behavior": "deny", "message": reason or "Denied by user."}
        self.client.send({
            "type": "control_response",
            "response": {"subtype": "success", "request_id": rid, "response": payload},
        })

    # ---------------------------------------------------------- questions
    def _ask(self, rid: str, req: dict) -> None:
        """Claude asks the owner (GN-163): a card with options, never answered by itself."""
        tool_input = req.get("input") if isinstance(req.get("input"), dict) else {}
        questions = chat_questions.parse(tool_input)
        if not questions:
            self._send_perm_response(rid, False, {}, "Baton could not show these questions. Ask in plain text instead.")
            return
        perm = Permission(
            id=secrets.token_urlsafe(16), rpc_id=rid, allow="allow", deny="deny",
            expires=time.time() + self.permission_timeout,
        )
        # Same clock as an approval: no answer in time is a denial, never a guess.
        perm.timer = threading.Timer(self.permission_timeout, self.answer, args=(perm.id, False, "timeout"))
        perm.timer.daemon = True
        with self.cond:
            self.pending[perm.id] = perm
            self._perm_inputs[perm.id] = dict(tool_input)
            self._questions[perm.id] = questions
            self.emit(
                "question",
                id=perm.id,
                tool=str(req.get("tool_use_id") or ""),
                title=chat_questions.summary(questions),
                questions=questions,
                expires=perm.expires,
            )
            perm.timer.start()

    def reply(self, question_id: str, replies: Any) -> bool:
        """The owner's answers to one question card. False when it is no longer pending;
        `chat_questions.AnswerError` (nothing changes) when they do not fit the questions."""
        with self.cond:
            questions = self._questions.get(question_id)
            if questions is None or question_id not in self.pending:
                return False
            answers = chat_questions.build_answers(questions, replies)
            perm = self.pending.pop(question_id)
            orig_input = self._perm_inputs.pop(question_id, {})
            self._questions.pop(question_id, None)
            self.last_active = time.time()
            self.emit("permission_done", id=question_id, outcome="replied", answers=answers)
        if perm.timer:
            perm.timer.cancel()
        # What Claude Code expects (checked on 2.1.331): its own input plus `answers`.
        self._send_perm_response(str(perm.rpc_id), True, {**orig_input, "answers": answers}, "")
        return True

    # ------------------------------------------------------------ answers
    def answer(self, permission_id: str, allow: bool, why: str = "", note: str = "") -> bool:
        """Answer one request. `note` (GN-167) is the owner's reason for a denial; it goes to Claude.

        A question (GN-163) takes no Allow: only `reply()` answers it. Here it can only be
        skipped by the owner, time out or be cancelled."""
        questions = getattr(self, "_questions", {})
        with self.cond:
            asked = permission_id in questions
            if asked and allow:
                return False
            perm = self.pending.pop(permission_id, None)
            orig_input = self._perm_inputs.pop(permission_id, {})
            questions.pop(permission_id, None)
            if perm is None:
                return False
            note = " ".join(str(note or "").split())[:500]
            if why == "cancelled":
                send_allow, msg = False, "Cancelled by user."
            elif asked:
                why = why or "skipped"
                send_allow = False
                msg = ("The user did not answer in time." if why == "timeout"
                       else "The user chose not to answer.")
                if note and why == "skipped":
                    msg += " The user's note: " + note
            elif allow:
                why, send_allow, msg = "allowed", True, ""
            else:
                why = why or "denied"
                send_allow = False
                msg = "Timed out waiting for approval." if why == "timeout" else "Denied by user."
                if note and why == "denied":
                    msg += " The user's note: " + note
            self.last_active = time.time()
            # Record before answering Claude (GN-77): otherwise its `result` can
            # reach `_finish_turn()` before `permission_done` is in `events`.
            self.emit("permission_done", id=permission_id, outcome=why, **({"note": note} if note and why == "denied" else {}))
            self.helpers_answered()
        if perm.timer:
            perm.timer.cancel()
        self._send_perm_response(str(perm.rpc_id), send_allow, orig_input, msg)
        return True

    def _resolve_all(self, why: str) -> None:
        with self.cond:
            ids = list(self.pending)
        for pid in ids:
            self.answer(pid, False, why)
