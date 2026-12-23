"""Codex backend for Agents chat (`codex app-server`, JSON-RPC 2.0 over stdio).

Uses Codex's verified app-server protocol (checked live on codex-cli 0.171.0):
  - Handshake: `initialize` -> notification `initialized`
  - Session: `thread/start` or `thread/resume` (`excludeTurns: true`) with
    `sandbox: "read-only"` and `approvalPolicy: "untrusted"`; `thread/fork` for
    "Fork from here" and, with `ephemeral: true`, for "Ask aside" (GN-164)
  - Turn: `turn/start` (optional `effort`) and `turn/interrupt` on cancel
  - Approvals: `item/commandExecution/requestApproval`,
    `item/fileChange/requestApproval`, `item/permissions/requestApproval`
    (plus legacy `execCommandApproval`, `applyPatchApproval`) -> answered with
    `{"decision": "accept"}` (allow once, never `acceptForSession`) or
    `{"decision": "decline" | "cancel"}`.

Security invariants:
  - Always uses native `codex.exe` via `find_codex()` and `agent_env()`.
  - Never stores, logs, or forwards `account/*` or `planType` notifications.
  - Note on Windows: an approved command executes with write access as the
    Windows user even when `sandbox: "read-only"` is set. That is why Confirm
    runs in the agent's container (GN-178) with `sandbox: "danger-full-access"`
    (Codex's own sandbox cannot start under `--cap-drop=ALL`) and
    `approvalPolicy: "untrusted"`; "On this computer" (mode "host") keeps the
    host pair above.
"""

from __future__ import annotations

import logging
import secrets
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import __version__, plan_mcp
from .agent_chat import (
    AcpClient,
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
from . import step_output, worker_requests
from .chat_rules import ASK, Ask, Asks
from .chat_settings import SETTINGS_TIMEOUT, SettingsChange, SettingsError
from .chat_commands import OfferedCommands
from .chat_goal import GoalState
from .chat_helpers import Helpers
from .chat_context import ContextState, codex_parts
from .chat_plan import PlanState
from .chat_queue import PromptQueue, QueueError
from .mcp_servers import NONE, Given
from .ping import find_codex
from .sandbox import stop_container
from .task_models import FAST_TIERS

_log = logging.getLogger(__name__)

STEER_TIMEOUT = 15   # seconds for Codex to accept input into the running turn

_APPROVAL_METHODS = frozenset({
    "item/commandExecution/requestApproval",
    "item/fileChange/requestApproval",
    "item/permissions/requestApproval",
    "execCommandApproval",
    "applyPatchApproval",
})


def codex_chat_command(*, binary: str | None = None) -> list[str] | None:
    """Build the argv for an interactive Confirm-mode Codex `app-server`."""
    exe = binary if binary is not None else find_codex()
    return [exe, "app-server"] if exe else None


def _command_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return " ".join(str(x) for x in value)
    return ""


def _server_tool(item: dict[str, Any]) -> str:
    """The tool of an MCP server, by the name the model sees, which is Claude Code's too."""
    return f"mcp__{item.get('server')}__{item.get('tool')}"[:300]


def _codex_tool_kind(item_type: str) -> str:
    if item_type == "commandExecution":
        return "execute"
    if item_type == "fileChange":
        return "edit"
    if item_type in ("fileRead", "webSearch", "imageView"):
        return "read"
    return "other"


def _codex_tool_status(raw_status: str, exit_code: Any = None) -> str:
    low = (raw_status or "").lower()
    if low in ("declined", "failed", "error", "cancelled", "canceled"):
        return "failed"
    if low in ("completed", "done", "succeeded"):
        if isinstance(exit_code, int) and exit_code != 0:
            return "failed"
        return "completed"
    return "in_progress"


def _codex_locations(obj: dict[str, Any]) -> list[str]:
    locs: list[str] = []
    for key in ("path", "file", "file_path"):
        val = obj.get(key)
        if isinstance(val, str) and val and val not in locs:
            locs.append(val)
    for key in ("changes", "files"):
        items = obj.get(key)
        if isinstance(items, list):
            for entry in items:
                if isinstance(entry, str) and entry not in locs:
                    locs.append(entry)
                elif isinstance(entry, dict):
                    p = entry.get("path") or entry.get("file")
                    if isinstance(p, str) and p and p not in locs:
                        locs.append(p)
        elif isinstance(items, dict):
            for p in items:
                if isinstance(p, str) and p and p not in locs:
                    locs.append(p)
    return locs[:20]


@dataclass
class CodexChat(PromptQueue, PlanState, ContextState, GoalState, SettingsChange, OfferedCommands, Helpers, Asks):
    """One interactive Codex conversation over `codex app-server` JSON-RPC 2.0."""

    hint = worker_requests.CHAT_HINT        # what Huo adds to its instructions; `AgentChats` gives today's
    id: str
    folder: Path
    folder_label: str
    model: str
    effort: str
    mode: str = "confirm"
    agent: str = "codex"
    folder_key: str = ""
    resume_id: str = ""
    on_session: Callable[[str, str], None] | None = None
    created: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    busy: bool = False
    alive: bool = True
    session_id: str = ""
    resumed: bool = False
    session_cwd: str = ""
    container_name: str = ""
    isolated: bool = False
    permission_timeout: float = PERMISSION_TIMEOUT
    turn_timeout: float = TURN_TIMEOUT
    fork: bool = False          # GN-164: `resume_id` is forked into a new thread
    read_only: bool = False     # GN-164: an aside; every approval is declined
    servers: Given = NONE       # HX-69: his MCP servers for this conversation

    helper_rows = True          # HX-61

    def __post_init__(self) -> None:
        self.events: list[dict] = []
        self.cond = threading.Condition()
        self.pending: dict[str, Permission] = {}
        self.tools: dict[str, dict] = {}
        self.client: AcpClient | None = None
        self._turn_done = threading.Event()
        self._turn_id = ""
        self._saw_delta = False
        self._cancelled = False
        self._title = ""
        self._default_effort = ""   # the effort Codex started with (its config)
        self._tier = ""             # HX-74: sent only once he has chosen a speed
        self._turn_effort = ""      # sent when the owner went back to "default" (GN-46)
        self._queue_init()
        self._plan_init()
        self._context_init()
        self._goal_init()
        self._helpers_init()
        self._child_tools: dict[str, dict[str, dict]] = {}
        self._changes: dict[str, tuple[str, ...]] = {}      # HX-62: the files of each change it asked for
        self._reviewed = False                              # its own reviewer answered in some turn of this session
        self._server_asks: set[str] = set()                 # HX-69: the cards about a tool of an MCP server
        self._servers_told: set[str] = set()                # the ones that did not start, told once

    # ------------------------------------------------------------ events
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

    def _policy(self) -> tuple[str, str, str]:
        cwd = self.session_cwd or str(self.folder)
        if self.mode == "full" and not self.isolated:
            raise AcpError("Codex full permissions requires an isolated Docker container.")
        if self.isolated:
            # Inside --cap-drop=ALL Docker, nested Landlock/userns sandboxing is unavailable;
            # Docker itself is the isolation boundary. Confirm in the container (GN-178)
            # keeps `untrusted`, so every command and edit still asks first.
            # An aside (GN-164) always asks, so Baton can decline: never "never".
            full = self.mode == "full" and not self.read_only
            return cwd, "danger-full-access", ("never" if full else "untrusted")
        return cwd, "read-only", "untrusted"

    def _reviewer(self) -> dict[str, Any]:
        """HX-62: who answers in this turn and, in Codex, in the next ones: so going back is said too."""
        if self.level == "auto" and "auto" in self.levels():
            self._reviewed = True
            return {"approvalPolicy": "on-request", "approvalsReviewer": "auto_review", "sandboxPolicy": {"type": "workspaceWrite"}}
        if not (self._reviewed or self.resumed):
            return {}
        return {"approvalsReviewer": "user", **({} if self.isolated else {"sandboxPolicy": {"type": "readOnly"}})}

    # ------------------------------------------------------------- start
    def start(self, command: list[str], env: dict[str, str]) -> None:
        cwd, sandbox_mode, approval = self._policy()
        self.client = AcpClient(command, self.folder, env, self._on_message, self._on_exit)
        req = self.client.request
        req("initialize", {"clientInfo": {"name": "baton", "version": __version__}}, START_TIMEOUT)
        self.client.notify("initialized", {})
        # Codex's models have no plan tool of their own, so Baton adds one through MCP
        # (CH-03). Not inside the container: this computer's Python is not there.
        plan = {} if self.isolated else {plan_mcp.SERVER: {"command": sys.executable, "args": [str(Path(plan_mcp.__file__).resolve())]}}
        # When to use the plan tool, and how to hand the owner a step (CH-06). Nothing else.
        extra: dict[str, Any] = {"developerInstructions": self.hint if self.isolated else plan_mcp.HINT + "\n\n" + self.hint}
        usual = {**extra, **({"config": {"mcp_servers": plan}} if plan else {})}
        self._leave_its_own()
        if self.servers.servers:
            mine = {s.name: s.codex(asks=not self.servers.unasked) for s in self.servers.servers}
            try:
                # The second one: how long the first request to the model waits for them (1 s by itself).
                res = self._open({**extra, "config": {"mcp_servers": {**plan, **mine}, "mcp_optional_startup_grace_ms": 10_000}}, cwd, sandbox_mode, approval)
            except AcpError as exc:
                self.emit("notice", key="mcp_n_refused", what=self.servers.hide(exc))
                self.servers = NONE
                res = self._open(usual, cwd, sandbox_mode, approval)
        else:
            res = self._open(usual, cwd, sandbox_mode, approval)
        self.resumed = bool(self.resume_id) and not (self.fork or self.read_only)
        # The effort Codex chose itself (its config): what "default" goes back to (GN-46).
        self._default_effort = str(res.get("reasoningEffort") or "") if not self.resumed else ""
        thread = res.get("thread") if isinstance(res.get("thread"), dict) else {}
        forked = bool(self.resume_id) and (self.fork or self.read_only)
        sid = str(thread.get("id") or res.get("threadId") or ("" if forked else self.resume_id) or "")
        if not sid or (forked and sid == self.resume_id):
            raise AcpError("Codex did not open a thread.")
        if self.read_only:
            self.session_id = sid      # an aside is never saved for resume
        else:
            self._record_session(sid)
        if self.resumed:
            self.emit("notice", key="ag_resumed", session=sid[:12])
        elif forked:
            self.emit("notice", key="ag_forked", session=self.resume_id[:12])
        if not self.read_only:
            threading.Thread(target=self._ask_skills, daemon=True).start()     # the chat does not wait for it

    def _open(self, extra: dict[str, Any], cwd: str, sandbox_mode: str, approval: str) -> dict:
        """A new thread, the one it goes on with, or a fork of it."""
        req = self.client.request
        if self.resume_id and (self.fork or self.read_only):
            # A new thread with the old one's turns (GN-164); the old one is left as it was.
            # An aside's is ephemeral: Codex saves nothing of it.
            return req("thread/fork", {
                "threadId": self.resume_id,
                "cwd": cwd,
                "sandbox": sandbox_mode,
                "approvalPolicy": approval,
                "excludeTurns": True,
                "ephemeral": self.read_only,
                **extra,
            }, START_TIMEOUT)
        if self.resume_id:
            return req("thread/resume", {
                "threadId": self.resume_id,
                "cwd": cwd,
                "sandbox": sandbox_mode,
                "approvalPolicy": approval,
                "excludeTurns": True,
                **extra,
            }, START_TIMEOUT)
        params: dict[str, Any] = {
            "cwd": cwd,
            "sandbox": sandbox_mode,
            "approvalPolicy": approval,
            **extra,
        }
        if self.model:
            params["model"] = self.model
        if self.read_only:
            params["ephemeral"] = True      # one side of a comparison (HX-06): Codex saves nothing of it
        return req("thread/start", params, START_TIMEOUT)

    def _leave_its_own(self) -> None:
        """HX-69: Codex mixes what it is told with the config.toml of its own. A server of the same name and the
        other kind would be half of each, and Codex would open nothing: then its own stays and he is told."""
        if not self.servers.servers:
            return
        try:
            got = self.client.request("config/read", {"includeLayers": False, "cwd": self.session_cwd or str(self.folder)}, SETTINGS_TIMEOUT)
        except AcpError as exc:
            _log.info("Codex did not say which MCP servers it has (%s)", type(exc).__name__)      # an older one: `start` goes on without his if they clash
            return
        own = (got.get("config") or {}).get("mcp_servers") if isinstance(got.get("config"), dict) else None
        own = own if isinstance(own, dict) else {}
        clash = {s.name for s in self.servers.servers if isinstance(own.get(s.name), dict) and own[s.name].get("url" if s.kind == "program" else "command")}
        for name in sorted(clash):
            self.emit("notice", key="mcp_n_own", name=name)
        self.servers = self.servers.without(clash)

    def _ask_skills(self) -> None:
        """HX-25: the skills Codex finds for this folder (`skills/list`), for the "/" menu."""
        try:
            res = self.client.request("skills/list", {"cwds": [self.session_cwd or str(self.folder)]}, SETTINGS_TIMEOUT)
        except AcpError as exc:
            _log.info("Codex did not list its skills (%s)", type(exc).__name__)
            return
        found = res.get("data") if isinstance(res, dict) else None
        self.offer_commands([skill for entry in found or [] if isinstance(entry, dict)
                             for skill in entry.get("skills") or []])

    # ----------------------------------------------------------- settings
    def _apply_settings(self, model: str, effort: str) -> dict:
        # Nothing to send now: `turn/start` carries both. Only "default" needs a value,
        # because leaving `effort` out keeps the one set before.
        if effort == "default" and effort != self.effort:
            back = self._default_effort or self._model_default(model)
            if not back:
                raise SettingsError("ag_settings_failed", "Codex did not say its default reasoning effort.")
            self._turn_effort = back
        return {"model": model, "effort": effort}

    def _apply_speed(self, fast: bool) -> None:
        # `turn/start` carries it, for that turn and the next ones; "default" is the usual speed.
        tier = self._fast_tier(self.model) if fast else "default"
        if not tier:
            raise SettingsError("agm_err_fast")
        self._tier = tier

    def _fast_tier(self, model: str) -> str:
        """The faster service Codex lists for `model` (`model/list`), or ""."""
        for entry in self.client.request("model/list", {}, SETTINGS_TIMEOUT).get("data") or []:
            if isinstance(entry, dict) and model in (entry.get("id"), entry.get("model")):
                tiers = [t.get("id") for t in entry.get("serviceTiers") or [] if isinstance(t, dict)] or entry.get("additionalSpeedTiers") or []
                return next((t for t in FAST_TIERS if t in tiers), "")
        return ""

    def _model_default(self, model: str) -> str:
        """The default reasoning effort Codex lists for `model` (`model/list`)."""
        res = self.client.request("model/list", {}, SETTINGS_TIMEOUT)
        for entry in res.get("data") or []:
            if isinstance(entry, dict) and model in (entry.get("id"), entry.get("model")):
                return str(entry.get("defaultReasoningEffort") or "")
        return ""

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
        self._saw_delta = False
        self._turn_id = ""
        try:
            if self._cancelled:             # his Stop came while the picture of the files was taken
                self.emit("done", reason="cancelled")
                return
            cwd, _sandbox_mode, approval = self._policy()
            params: dict[str, Any] = {
                "threadId": self.session_id,
                "input": [{"type": "text", "text": text}],
                "approvalPolicy": approval,
                "cwd": cwd,
            }
            # Both hold "for this turn and subsequent turns": a change between turns (GN-46)
            # reaches Codex here, and stays in the thread when it is resumed.
            if self.model:
                params["model"] = self.model
            if self.effort and self.effort != "default":
                params["effort"] = self.effort
            elif self._turn_effort:
                params["effort"] = self._turn_effort
            if self._tier:
                params["serviceTier"] = self._tier
            params.update(self._reviewer())
            res = self.client.request("turn/start", params, START_TIMEOUT)
            turn = res.get("turn") if isinstance(res.get("turn"), dict) else {}
            self._turn_id = str(turn.get("id") or res.get("turnId") or "")
            if self._cancelled:             # and before the turn had a name to stop it by
                self.cancel()
            if not self._turn_done.wait(self.turn_timeout):
                if self.alive:
                    self.cancel()
                    self.emit("error", text=f"Codex did not finish the turn in {self.turn_timeout:.0f} s.")
        except AcpError as exc:
            if self.alive:
                self.emit("error", text=str(exc)[:1000])
        finally:
            self._resolve_all("cancelled")
            if self._cancelled or not self.alive:
                self.helpers_end()
            self._record_session(self.session_id)
            self._finish_turn()

    # ------------------------------------------------------------ compact
    def can_compact(self) -> bool:
        return bool(self.session_id)

    def _compact_turn(self) -> None:
        """`thread/compact/start` answers at once and Codex then runs a turn of its own:
        `turn/started`, a `contextCompaction` item, `turn/completed`."""
        self._turn_done.clear()
        self._saw_delta = False
        self._turn_id = ""
        try:
            self.client.request("thread/compact/start", {"threadId": self.session_id}, START_TIMEOUT)
            if not self._turn_done.wait(self.turn_timeout):
                if self.alive:
                    self.cancel()
                    self.emit("error", text=f"Codex did not finish compacting in {self.turn_timeout:.0f} s.")
        except AcpError as exc:
            if self.alive:
                self.emit("error", text=str(exc)[:1000])
        finally:
            self._compact_end(cancelled=self._cancelled)
            self._finish_turn()

    def steer(self, text: str, child: str = "") -> bool:
        """Add `text` to the running turn (`turn/steer`), so "Send now" does not lose it. `child`: to a subagent's."""
        turn_id = str(self.helpers.get(child, {}).get("turn_id") or "") if child else self._turn_id
        if not (self.client and self.busy and turn_id):
            return False
        try:
            self.client.request("turn/steer", {
                "threadId": child or self.session_id,
                "expectedTurnId": turn_id,
                "input": [{"type": "text", "text": text}],
            }, STEER_TIMEOUT)
            return True
        except AcpError as exc:
            # An older Codex, or the turn ended meanwhile: the caller interrupts instead.
            _log.warning("Codex did not take the message into the running turn (%s)", type(exc).__name__)
            return False

    def cancel(self) -> None:
        if self.client and self.busy:
            self._cancelled = True
            self._resolve_all("cancelled")
            if self._turn_id:
                try:
                    self.client.notify("turn/interrupt", {
                        "threadId": self.session_id,
                        "turnId": self._turn_id,
                    })
                except Exception:  # silent: the app-server may already be gone while cancelling
                    pass

    def close(self) -> None:
        with self.cond:
            was = self.alive
            self.alive = False
            self.cond.notify_all()
        self._queue_clear()
        self._turn_done.set()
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
        self._turn_done.set()
        self._resolve_all("cancelled")
        self.helpers_end()
        if was:
            self.emit("error", text=("Codex stopped. " + stderr).strip()[:1500])
            self.emit("closed")

    # ----------------------------------------------------- Codex -> Baton
    def _on_message(self, msg: dict) -> None:
        method = str(msg.get("method") or "")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        rid = msg.get("id")
        child = self._child_of(params)

        # Never log, store, or forward account / plan notifications.
        if method.startswith("account/"):
            return

        if rid is not None:
            if method in _APPROVAL_METHODS:
                self._approval(rid, method, params, child)
            elif method == "mcpServer/elicitation/request":
                self._server_approval(rid, params, child)
            else:
                self.client.respond(rid, error={"code": -32601, "message": f"{method} is not offered by Baton"})
            return

        if child:
            self._child_message(child, method, params)
            return
        if method == "item/agentMessage/delta":
            delta = str(params.get("delta") or "")
            if delta:
                self._saw_delta = True
                self.emit("text", text=delta)
        elif method in ("item/reasoning/textDelta", "item/reasoning/summaryTextDelta"):
            delta = str(params.get("delta") or "")
            if delta:
                self.emit("thought", text=delta)
        elif method == "turn/started":
            # A turn Codex starts itself (compacting) has no `turn/start` answer to take its id from.
            turn = params.get("turn") if isinstance(params.get("turn"), dict) else {}
            if not self._turn_id:
                self._turn_id = str(turn.get("id") or "")
                if self._cancelled:         # stopped before it had a name
                    self.cancel()
        elif method == "thread/tokenUsage/updated":
            # {tokenUsage: {last: {totalTokens, ...}, total, modelContextWindow}}: `last` is
            # the latest request, which is what the context holds now.
            usage = params.get("tokenUsage") if isinstance(params.get("tokenUsage"), dict) else {}
            last = usage.get("last") if isinstance(usage.get("last"), dict) else {}
            self.set_context(last.get("totalTokens"), usage.get("modelContextWindow"), codex_parts(last))
        elif method == "mcpServer/startupStatus/updated":
            name = str(params.get("name") or "")
            if params.get("status") == "failed" and name in self.servers.names and name not in self._servers_told:
                self._servers_told.add(name)
                why = str(params.get("error") or "")
                signin = bool(params.get("failureReason")) or "mcp login" in why or "401" in why
                self.emit("notice", key="mcp_n_signin" if signin else "mcp_n_failed", name=name, what=self.servers.hide(why))
        elif method == "turn/plan/updated":
            # {plan: [{step, status: pending | inProgress | completed}], explanation}
            self.set_plan(params.get("plan"))
        elif method in ("item/started", "item/completed"):
            self._handle_item(method, params)
        elif method == "item/commandExecution/outputDelta":
            tid = str(params.get("itemId") or "")
            delta = str(params.get("delta") or "")
            if tid and delta:
                with self.cond:
                    t = self.tools.setdefault(tid, {
                        "id": tid, "name": "command", "title": "command", "kind": "execute",
                        "status": "in_progress", "input": "", "output": "", "locations": [], "diffs": [],
                    })
                    t["output"] = _clip((t["output"] + delta), 20000)
                    snap = dict(t)
                self.emit("tool", **snap)
        elif method == "turn/completed":
            turn = params.get("turn") if isinstance(params.get("turn"), dict) else {}
            if not self._saw_delta:
                for item in turn.get("items") or []:
                    if isinstance(item, dict) and item.get("type") == "agentMessage":
                        txt = str(item.get("text") or "")
                        if txt:
                            self._saw_delta = True
                            self.emit("text", text=txt)
            status = str(turn.get("status") or "end_turn")
            if status == "failed":
                err = turn.get("error")
                emsg = err.get("message") if isinstance(err, dict) else str(err or "Codex turn failed")
                self.emit("error", text=str(emsg)[:1000])
            self.emit("done", reason="cancelled" if self._cancelled else status)
            self._turn_done.set()

    # --------------------------------------------------------- subagents (HX-61)
    def _child_of(self, params: dict) -> str:
        """The thread of a subagent, when the message is about one and not about the conversation."""
        thread = params.get("thread") if isinstance(params.get("thread"), dict) else {}
        ident = str(params.get("threadId") or thread.get("id") or "")
        return ident if ident and self.session_id and ident != self.session_id else ""

    def _child_message(self, child: str, method: str, params: dict) -> None:
        """What a subagent says and does. The end of its turn is not the end of the conversation's."""
        if method == "thread/started":
            source = (params.get("thread") or {}).get("source")
            spawn = ((source.get("subAgent") or {}).get("thread_spawn") or {}) if isinstance(source, dict) and isinstance(source.get("subAgent"), dict) else {}
            if spawn:
                parent = str(spawn.get("parent_thread_id") or "")
                self.helper_start(child, title=str(spawn.get("agent_nickname") or ""), kind=str(spawn.get("agent_role") or ""), parent=parent if parent in self.helpers else "")
            return
        if child not in self.helpers and not (method.startswith(("item/", "turn/")) and self.helper_start(child)):
            return
        turn = params.get("turn") if isinstance(params.get("turn"), dict) else {}
        item = params.get("item") if isinstance(params.get("item"), dict) else {}
        if method == "turn/started":
            self.helper_start(child, turn_id=str(turn.get("id") or ""), again=True)
        elif method == "turn/completed":
            status = str(turn.get("status") or "completed")
            error = turn.get("error") if isinstance(turn.get("error"), dict) else {}
            self.helper_end(child, {"interrupted": "stopped", "failed": "failed"}.get(status, "completed"), str(error.get("message") or self.helpers[child].get("_said") or ""))
        elif method == "item/agentMessage/delta":
            self.helper_step(child, "text", text=str(params.get("delta") or ""))
        elif method in ("item/reasoning/textDelta", "item/reasoning/summaryTextDelta"):
            self.helper_step(child, "thought", text=str(params.get("delta") or ""))
        elif method == "item/completed" and item.get("type") == "agentMessage":
            self.helper_step(child, "text", text="\n\n")
        elif method == "thread/tokenUsage/updated":
            usage = params.get("tokenUsage") if isinstance(params.get("tokenUsage"), dict) else {}
            total = usage.get("total") if isinstance(usage.get("total"), dict) else {}
            self.helper_moves(child, tokens=total.get("totalTokens") if isinstance(total.get("totalTokens"), int) else 0)
        elif method in ("item/started", "item/completed"):
            self._note_changes(item)
            snap = self._codex_step(item, method, self._child_tools.setdefault(child, {}))
            if snap:
                self.helper_step(child, "tool", **snap)

    def _spawned(self, item: dict) -> None:
        """`collabAgentToolCall` and `subAgentActivity`: the conversation opens subagents, or asks after them."""
        if item.get("type") == "subAgentActivity":
            ident, kind = str(item.get("agentThreadId") or ""), item.get("kind")
            if ident and ident != self.session_id and kind == "started":
                self.helper_start(ident, title=str(item.get("agentPath") or "").rsplit("/", 1)[-1])
            elif kind in ("interrupted", "completed"):
                self.helper_end(ident, {"interrupted": "stopped"}.get(str(kind), "completed"))
            return
        threads = [str(x) for x in item.get("receiverThreadIds") or [] if isinstance(x, str)]
        if item.get("tool") == "spawnAgent":
            prompt = str(item.get("prompt") or "")
            for ident in threads:
                self.helper_start(ident, title="" if self.helpers.get(ident, {}).get("title") else " ".join(prompt.split())[:120], kind=str(item.get("model") or ""), prompt=prompt)
        states = item.get("agentsStates") if isinstance(item.get("agentsStates"), dict) else {}
        for ident, state in states.items():
            status = {"interrupted": "stopped", "completed": "completed", "errored": "failed", "shutdown": "stopped", "notFound": "failed"}.get(str((state or {}).get("status") or ""), "")
            if status and ident in self.helpers:
                self.helper_end(ident, status, str(state.get("message") or ""))

    def can_stop_helper(self, one: dict[str, Any]) -> bool:
        return bool(self.alive and one["status"] == "running" and one.get("turn_id"))

    def stop_helper(self, ident: str) -> bool:
        one = self.helpers.get(ident)
        if one is None or not self.can_stop_helper(one) or self.client is None:
            return False
        try:
            self.client.request("turn/interrupt", {"threadId": ident, "turnId": one["turn_id"]}, STEER_TIMEOUT)
        except AcpError as exc:
            _log.info("Codex did not stop a subagent (%s)", type(exc).__name__)
            return False
        return True

    def _handle_item(self, method: str, params: dict) -> None:
        item = params.get("item") if isinstance(params.get("item"), dict) else {}
        itype = str(item.get("type") or "")
        if itype in ("collabAgentToolCall", "subAgentActivity"):
            self._spawned(item)
            return
        if itype == "agentMessage":
            if method == "item/completed" and not self._saw_delta:
                txt = str(item.get("text") or "")
                if txt:
                    self._saw_delta = True
                    self.emit("text", text=txt)
            return
        if itype == "contextCompaction":
            if method == "item/completed":
                self._compacted(after=self.context["used"])
            return
        if itype == "mcpToolCall" and item.get("server") == plan_mcp.SERVER and item.get("tool") == plan_mcp.TOOL:
            # Baton's own plan tool: the steps are in the call Codex reports. Panel, not a row.
            args = item.get("arguments") if isinstance(item.get("arguments"), dict) else {}
            if isinstance(args.get("steps"), list):
                self.set_plan(args["steps"])
            return
        self._note_changes(item)
        snap = self._codex_step(item, method, self.tools)
        if snap:
            self.emit("tool", **snap)

    def _note_changes(self, item: dict) -> None:
        """The approval of a change names no file: they come before, with the change itself. One that
        deletes a file, or that is told in another way, has no list and always asks."""
        if item.get("type") != "fileChange" or not isinstance(item.get("changes"), list):
            return
        paths: list[str] = []
        for one in item["changes"]:
            kind = one.get("kind") if isinstance(one, dict) else None
            kind = kind if isinstance(kind, dict) else {"type": kind}
            moved = kind.get("move_path")
            if kind.get("type") not in ("add", "update") or not isinstance(one.get("path"), str) or not isinstance(moved, str | None):
                self._changes.pop(str(item.get("id") or ""), None)
                return
            paths += [one["path"], *([moved] if moved else [])]
        self._changes[str(item.get("id") or "")] = tuple(paths)

    def _ask_of(self, params: dict, command: str, is_file: bool) -> Ask:
        """HX-62: what Codex asks, when it is only that: not more network, nor writing in another folder."""
        if is_file:
            return ASK if params.get("grantRoot") else Ask("edit", paths=self._changes.get(str(params.get("itemId") or ""), ()))
        if not command or params.get("networkApprovalContext") or params.get("additionalPermissions") or params.get("approvalId"):
            return ASK
        return Ask("command", command, cwd=str(params.get("cwd") or ""))

    def _codex_step(self, item: dict, method: str, tools: dict[str, dict]) -> dict | None:
        """A step as the page draws it, kept in `tools`; None for what is not one."""
        itype = str(item.get("type") or "")
        if itype not in ("commandExecution", "fileChange", "mcpToolCall", "webSearch", "toolCall", "imageView", "imageGeneration"):
            return None
        tid = str(item.get("id") or secrets.token_hex(4))
        cmd = _command_text(item.get("command"))
        status = _codex_tool_status(
            str(item.get("status") or ("completed" if method == "item/completed" else "in_progress")),
            item.get("exitCode"),
        )
        locs = _codex_locations(item)
        name, title, given = itype, (cmd or (locs[0] if locs else "") or itype)[:300], cmd
        seen: Any = None                        # HX-94: the pictures it brings
        if itype == "imageView" and locs and not self.container_name:
            seen = step_output.of_file(locs[0], self.folder)
        elif itype == "imageGeneration":
            title = str(item.get("revisedPrompt") or itype)[:300]
            seen = [{"type": "image", "data": item.get("result")}]
        out = str(item.get("aggregatedOutput") or item.get("output") or "")
        if itype == "mcpToolCall":              # HX-69: "github: create_issue", what it was given and what it said
            name, title = _server_tool(item), f"{item.get('server')}: {item.get('tool')}"[:300]
            given = _as_text(item["arguments"]) if item.get("arguments") else ""
            result, error = item.get("result"), item.get("error")
            parts = result.get("content") if isinstance(result, dict) else None
            seen = parts
            out = "\n".join(str(p.get("text") or "") for p in parts or [] if isinstance(p, dict) and p.get("text")) or (str(error.get("message") or "") if isinstance(error, dict) else "")
        t = tools.setdefault(tid, {
            "id": tid, "name": name[:300], "title": title, "kind": _codex_tool_kind(itype),
            "status": status, "input": _clip(given, 5000) if given else "",
            "output": "", "locations": locs, "diffs": [],
        })
        t["status"] = status
        if title:
            t["title"] = title
        if locs:
            t["locations"] = locs
        step_output.add(getattr(self, "upload_dir", None), t, out, seen)
        return dict(t)

    def _approval(self, rid: Any, method: str, params: dict, child: str = "") -> None:
        if not self.alive:
            self.client.respond(rid, {"decision": "cancel"})
            return
        if self.read_only:
            # An aside (GN-164) is read-only: declined at once, with no card for the owner.
            self.client.respond(rid, {"decision": "decline"})
            self.emit("notice", key="aside_declined", tool=method.split("/")[1] if "/" in method else method)
            return
        command = _command_text(params.get("command"))
        reason = str(params.get("reason") or "")
        locs = _codex_locations(params)
        tid = str(params.get("itemId") or "")
        is_file = "fileChange" in method or "Patch" in method
        kind = "edit" if is_file else "execute"
        title = (command or reason or (locs[0] if locs else "") or method)[:300]
        ask = self._ask_of(params, command, is_file) if "permissions" not in method else ASK
        if self.goes_on(ask):
            known = (self._child_tools.get(child, {}) if child else self.tools).get(tid)
            if known is not None:
                known["unasked"] = True
            self.client.respond(rid, {"decision": "accept"})
            if known is not None:
                self.helper_step(child, "tool", **known) if child else self.emit("tool", **known)
            return

        perm = Permission(
            id=secrets.token_urlsafe(16), rpc_id=rid, allow="accept", deny="decline",
            expires=time.time() + self.permission_timeout, ask=ask, offers=self.offers(ask), child=child,
        )
        perm.timer = threading.Timer(self.permission_timeout, self.answer, args=(perm.id, False, "timeout"))
        perm.timer.daemon = True
        safe_input = {k: v for k, v in params.items() if k not in ("threadId", "turnId")}
        with self.cond:
            self.pending[perm.id] = perm
            self.emit(
                "permission",
                id=perm.id,
                tool=tid,
                title=title,
                kind=kind,
                command=command,
                input=_clip(_as_text(safe_input), 5000) if safe_input else "",
                locations=locs,
                diffs=[],
                can_allow=True,
                always=perm.offers,
                expires=perm.expires,
                **({"helper": self.helpers[child]["title"] or self.helpers[child]["kind"]} if child in self.helpers else {}),
            )
            perm.timer.start()

    def _server_approval(self, rid: Any, params: dict, child: str = "") -> None:
        """HX-69: Codex asks before a tool of an MCP server with a form of that server, empty when it is only this.
        Anything else a server asks for (a form of its own, a page to open) is not shown, so it is told no."""
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        form = params.get("requestedSchema") if isinstance(params.get("requestedSchema"), dict) else {}
        server, tool = str(params.get("serverName") or ""), str(meta.get("tool_name") or "")
        if self.read_only or not self.alive:
            self.client.respond(rid, {"action": "decline" if self.alive else "cancel"})
            if self.alive:
                self.emit("notice", key="aside_declined", tool=(tool or server)[:60])
            return
        if meta.get("codex_approval_kind") != "mcp_tool_call" or params.get("mode") == "url" or form.get("required"):
            self.client.respond(rid, {"action": "cancel"})
            self.emit("notice", key="mcp_n_asked", name=server[:60])
            return
        name = _server_tool({"server": server, "tool": tool})
        steps = self._child_tools.get(child, {}) if child else self.tools
        running = [t for t in steps.values() if t["status"] == "in_progress" and t["name"].startswith(name)]
        step = running[-1] if running and (tool or len(running) == 1) else None
        if step is not None and not tool:       # an older Codex names it only in the text of the question
            name, tool = step["name"], step["name"][len(name):]
        ask = Ask("tool", name) if server and tool else ASK
        if self.goes_on(ask):
            if step is not None:
                step["unasked"] = True
                self.helper_step(child, "tool", **step) if child else self.emit("tool", **step)
            self.client.respond(rid, {"action": "accept", "content": {}})
            return
        perm = Permission(id=secrets.token_urlsafe(16), rpc_id=rid, allow="accept", deny="decline",
                          expires=time.time() + self.permission_timeout, ask=ask, offers=self.offers(ask), child=child)
        perm.timer = threading.Timer(self.permission_timeout, self.answer, args=(perm.id, False, "timeout"))
        perm.timer.daemon = True
        given = meta.get("tool_params")
        with self.cond:
            self.pending[perm.id] = perm
            self._server_asks.add(perm.id)
            self.emit("permission", id=perm.id, tool=step["id"] if step else "", title=(f"{server}: {tool}" if tool else str(params.get("message") or server))[:300],
                      kind="other", command="", input=_clip(_as_text(given), 5000) if given else "", locations=[], diffs=[], can_allow=True,
                      always=perm.offers, expires=perm.expires,
                      **({"helper": self.helpers[child]["title"] or self.helpers[child]["kind"]} if child in self.helpers else {}))
            perm.timer.start()

    def answer(self, permission_id: str, allow: bool, why: str = "", note: str = "") -> bool:
        with self.cond:
            perm = self.pending.pop(permission_id, None)
            if perm is None:
                return False
            note = " ".join(str(note or "").split())[:500]
            if why == "cancelled":
                decision = "cancel"
            elif allow:
                # Allow once only: NEVER acceptForSession or execpolicy amendments.
                decision, why = "accept", "allowed"
            else:
                decision, why = "decline", (why or "denied")
            note = note if why == "denied" else ""
            self.last_active = time.time()
            # Record before answering Codex (GN-77): otherwise `turn/completed` can
            # reach `_finish_turn()` before `permission_done` is in `events`.
            self.emit("permission_done", id=permission_id, outcome=why, **({"note": note} if note else {}))
            self.helpers_answered()
        if perm.timer:
            perm.timer.cancel()
        if note:
            # HX-92: Codex's answer has no room for a reason. It goes into the turn that asked, before the answer lets it
            # go on; if that turn does not take it, it waits as his next message.
            said = f"The user denied what you just asked permission for. The user's note: {note}"
            if not self.steer(said, perm.child) and not (perm.child and self.steer(said)):
                try:
                    self.submit(said, note=note)
                except QueueError as exc:
                    _log.warning("The note of a denial did not reach Codex (%s)", exc.key)
        if self.client and permission_id in self._server_asks:
            self._server_asks.discard(permission_id)
            self.client.respond(perm.rpc_id, {"action": decision, **({"content": {}} if decision == "accept" else {})})      # never `persist`
        elif self.client:
            self.client.respond(perm.rpc_id, {"decision": decision})
        return True

    def _resolve_all(self, why: str) -> None:
        with self.cond:
            ids = list(self.pending)
        for pid in ids:
            self.answer(pid, False, why)
