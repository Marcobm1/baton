"""Tools the owner writes himself, kept in `<data dir>/tools/*.py` (CH-11).

Three rules shape this file:

- **Reading a tool never runs it.** What a tool is called, what it says it
  does and what arguments it takes are read from the file's text with `ast`.
  That is why the decorator's arguments must be literal values.
- **A tool is off until the owner enables it**, and what he enables is one
  exact version of the file (its SHA-256). Edit the file and its tools are off
  again until he has looked at the new version.
- **A tool runs in its own process** (`baton/user_tool_host.py`), with the
  environment agents get and a time limit. Baton's own process never imports
  the file.

A tool's `risk` is what its author says it does. `write` and `command` tools
ask the owner every time. Baton cannot check that a `read` tool only reads.
"""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .ping import _NO_WINDOW, agent_env
from .proc import kill_tree
from .tool_registry import ASKS_ALWAYS, RISKS, Tool, ToolContext, arg_title

_log = logging.getLogger(__name__)

NAME_RE = re.compile(r"[a-z][a-z0-9_]{2,39}")
MAX_FILES = 50
MAX_FILE_BYTES = 200_000
MAX_TOOLS = 40
MAX_TIMEOUT = 300
DEFAULT_TIMEOUT = 30
MAX_RESULT_CHARS = 60_000
KINDS = {"read": "read", "network": "fetch", "write": "edit", "command": "execute"}


class UserToolError(ValueError):
    """A tool file or a request about one that cannot be accepted."""


@dataclass(frozen=True)
class Declared:
    """One tool as its file declares it."""

    name: str
    description: str
    risk: str = "read"
    parameters: dict[str, Any] = field(default_factory=dict)
    required: tuple[str, ...] = ()
    needs_workspace: bool = False
    timeout: int = DEFAULT_TIMEOUT
    line: int = 0
    error: str = ""            # why this one cannot be used (the rest of the file still can)

    def schema(self) -> dict[str, Any]:
        parameters: dict[str, Any] = {"type": "object", "properties": dict(self.parameters)}
        if self.required:
            parameters["required"] = list(self.required)
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": parameters}}


@dataclass(frozen=True)
class ToolFile:
    name: str                  # file name, e.g. git_status.py
    path: Path
    sha256: str = ""
    source: str = ""
    tools: tuple[Declared, ...] = ()
    error: str = ""            # why the whole file cannot be read


def _literal(node: ast.AST, what: str) -> Any:
    try:
        return ast.literal_eval(node)
    except ValueError as exc:
        raise UserToolError(f"{what} must be a literal value (no variables or calls).") from exc


def _declared(call: ast.Call, line: int, taken: set[str]) -> Declared:
    if call.args:
        raise UserToolError("@tool takes named arguments only.")
    known = {"name", "description", "risk", "parameters", "required", "needs_workspace", "timeout"}
    values: dict[str, Any] = {}
    for kw in call.keywords:
        if kw.arg not in known:
            raise UserToolError(f"@tool does not take '{kw.arg}'.")
        values[kw.arg] = _literal(kw.value, kw.arg)
    name = values.get("name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise UserToolError("name must be 3-40 characters: lowercase letters, digits and _, starting with a letter.")
    try:
        description = values.get("description")
        if not isinstance(description, str) or not 10 <= len(description.strip()) <= 1000:
            raise UserToolError("description must say what the tool does, in 10 to 1000 characters.")
        risk = values.get("risk", "read")
        if risk not in RISKS:
            raise UserToolError(f"risk must be one of {', '.join(RISKS)}.")
        parameters = values.get("parameters", {})
        if (not isinstance(parameters, dict) or len(parameters) > 20
                or not all(isinstance(k, str) and isinstance(v, dict) for k, v in parameters.items())):
            raise UserToolError("parameters must map each argument's name to its JSON schema (at most 20).")
        try:
            json.dumps(parameters)
        except (TypeError, ValueError) as exc:
            raise UserToolError("parameters must be plain JSON values.") from exc
        required = values.get("required", ())
        if not isinstance(required, (list, tuple)) or not all(r in parameters for r in required):
            raise UserToolError("required must list names that are in parameters.")
        timeout = values.get("timeout", DEFAULT_TIMEOUT)
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= MAX_TIMEOUT:
            raise UserToolError(f"timeout must be a whole number of seconds from 1 to {MAX_TIMEOUT}.")
        needs_workspace = values.get("needs_workspace", False)
        if not isinstance(needs_workspace, bool):
            raise UserToolError("needs_workspace must be True or False.")
        if name in taken:
            raise UserToolError("another tool already has this name.")
    except UserToolError as exc:
        return Declared(name=name, description=str(values.get("description") or "")[:1000], line=line, error=str(exc))
    return Declared(name=name, description=description.strip(), risk=risk, parameters=parameters,
                    required=tuple(required), needs_workspace=needs_workspace, timeout=timeout, line=line)


def _is_tool_decorator(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    target = node.func
    return (isinstance(target, ast.Name) and target.id == "tool") or (
        isinstance(target, ast.Attribute) and target.attr == "tool"
        and isinstance(target.value, ast.Name) and target.value.id == "user_tool")


def read_tool_file(path: Path, taken: set[str]) -> ToolFile:
    """What a file declares, from its text alone. Nothing in it is executed."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return ToolFile(path.name, path, error=f"Could not read the file ({type(exc).__name__}).")
    if len(raw) > MAX_FILE_BYTES:
        return ToolFile(path.name, path, error=f"The file is larger than {MAX_FILE_BYTES // 1000} kB.")
    digest = hashlib.sha256(raw).hexdigest()
    try:
        source = raw.decode("utf-8")
        tree = ast.parse(source)
    except (UnicodeDecodeError, SyntaxError, ValueError) as exc:
        detail = f"line {exc.lineno}: {exc.msg}" if isinstance(exc, SyntaxError) else type(exc).__name__
        return ToolFile(path.name, path, sha256=digest, error=f"Not valid Python ({detail}).")
    tools: list[Declared] = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for decorator in node.decorator_list:
            if not _is_tool_decorator(decorator):
                continue
            try:
                found = _declared(decorator, node.lineno, taken)
            except UserToolError as exc:
                return ToolFile(path.name, path, sha256=digest, source=source,
                                error=f"line {node.lineno}: {exc}")
            if not found.error:
                taken.add(found.name)
            tools.append(found)
    if not tools:
        return ToolFile(path.name, path, sha256=digest, source=source, error="No @tool function in this file.")
    return ToolFile(path.name, path, sha256=digest, source=source, tools=tuple(tools))


class UserTools:
    """The tools folder, what the owner has enabled in it, and how a tool is run."""

    def __init__(self, data_dir: Path, *, builtin: tuple[str, ...] | list[str] = ()) -> None:
        self.folder = Path(data_dir) / "tools"
        self.state_path = Path(data_dir) / "tools.json"
        self.builtin = tuple(builtin)
        self._lock = threading.Lock()

    # ----------------------------------------------------------- reading
    def files(self) -> list[ToolFile]:
        if not self.folder.is_dir():
            return []
        taken = set(self.builtin)   # a tool of the owner's never replaces one of Baton's
        paths = sorted(p for p in self.folder.glob("*.py") if p.is_file() and not p.name.startswith("_"))
        return [read_tool_file(p, taken) for p in paths[:MAX_FILES]]

    def _state(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            _log.warning("Could not read %s (%s); every tool is treated as off", self.state_path.name,
                         type(exc).__name__)
            return {}
        return data if isinstance(data, dict) else {}

    def status(self, file: ToolFile, tool: Declared, state: dict | None = None) -> str:
        """"on", "off", "changed" (the file was edited after enabling) or "error"."""
        if file.error or tool.error:
            return "error"
        entry = (self._state() if state is None else state).get(file.name) or {}
        if tool.name not in (entry.get("enabled") or []):
            return "off"
        return "on" if entry.get("sha256") == file.sha256 else "changed"

    def overview(self) -> list[dict[str, Any]]:
        """Everything the settings page shows."""
        state = self._state()
        return [{"file": f, "tools": [{"tool": t, "status": self.status(f, t, state)} for t in f.tools]}
                for f in self.files()]

    # ---------------------------------------------------------- enabling
    def set_enabled(self, file_name: str, tool_name: str, sha256: str, enabled: bool) -> None:
        """Turn one tool on or off. `sha256` is the version the owner was looking at."""
        with self._lock:
            file = next((f for f in self.files() if f.name == file_name), None)
            tool = next((t for t in file.tools if t.name == tool_name), None) if file else None
            if file is None or tool is None:
                raise UserToolError("Unknown tool.")
            state = self._state()
            entry = state.get(file.name) or {}
            names = set(entry.get("enabled") or []) if entry.get("sha256") == file.sha256 else set()
            if enabled:
                if file.error or tool.error:
                    raise UserToolError(file.error or tool.error)
                if sha256 != file.sha256:
                    raise UserToolError("The file changed while you were looking at it. Read it again.")
                if sum(len(e.get("enabled") or []) for e in state.values()) >= MAX_TOOLS:
                    raise UserToolError(f"At most {MAX_TOOLS} tools can be on at once.")
                names.add(tool.name)
            else:
                names.discard(tool.name)
            if names:
                state[file.name] = {"sha256": file.sha256, "enabled": sorted(names)}
            else:
                state.pop(file.name, None)
            self.folder.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp, self.state_path)

    def enabled(self) -> list[Tool]:
        """The tools that are on, as records the local harness can use."""
        state = self._state()
        if not state:
            return []
        return [self._record(f, t) for f in self.files() for t in f.tools if self.status(f, t, state) == "on"]

    # ----------------------------------------------------------- running
    def _record(self, file: ToolFile, tool: Declared) -> Tool:
        def handler(args: dict[str, Any], ctx: ToolContext) -> str:
            return self.run(file, tool, args, workspace=getattr(ctx.run, "workspace", None), turn=ctx.run)

        def confirm(args: dict[str, Any], ctx: ToolContext, pretty_input: str) -> dict[str, Any]:
            # The owner sees the tool, the file it comes from and the exact arguments.
            return {"kind": KINDS[tool.risk], "title": f"{tool.name} ({file.name})", "input": pretty_input}

        first = next(iter(tool.parameters), "")
        return Tool(name=tool.name, description=tool.description, handler=handler, kind=KINDS[tool.risk],
                    risk=tool.risk, parameters=dict(tool.parameters), required=tool.required,
                    needs_workspace=tool.needs_workspace,
                    confirm=confirm if tool.risk in ASKS_ALWAYS else None,
                    title=arg_title(tool.name, first) if first else None)

    def run(self, file: ToolFile, tool: Declared, args: dict[str, Any], *,
            workspace: Path | None = None, turn: Any = None) -> str:
        """Run the tool in its own process and return its text, or raise UserToolError."""
        if tool.needs_workspace and workspace is None:
            raise UserToolError(f"Tool '{tool.name}' needs a folder and none is selected.")
        call = json.dumps({"args": args, "workspace": str(workspace or ""), "sha256": file.sha256})
        group = {} if os.name == "nt" else {"start_new_session": True}
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "baton.user_tool_host", str(file.path), tool.name],
                cwd=str(workspace or self.folder), env=agent_env(), text=True, encoding="utf-8", errors="replace",
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **group, **_NO_WINDOW)
        except OSError as exc:
            raise UserToolError(f"Could not start the tool ({type(exc).__name__}).") from exc
        if turn is not None:
            turn.set_active_proc(proc)
        got: dict[str, str] = {}

        def pump() -> None:
            try:
                got["out"], got["err"] = proc.communicate(call)
            except (OSError, ValueError):
                got.setdefault("out", "")   # killed while its pipes were being read

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        deadline = time.monotonic() + tool.timeout
        stopped = ""
        try:
            while reader.is_alive():
                if turn is not None and turn.cancelled.is_set():
                    stopped = "Tool cancelled by user."
                elif time.monotonic() >= deadline:
                    stopped = f"Tool '{tool.name}' was stopped after {tool.timeout} s."
                if stopped:
                    kill_tree(proc)
                    break
                reader.join(0.05)
        finally:
            if turn is not None:
                turn.set_active_proc(None)
            reader.join(2.0)
        if not stopped and turn is not None and turn.cancelled.is_set():
            stopped = "Tool cancelled by user."     # the turn's own cancel stopped the process first
        if stopped:
            raise UserToolError(stopped)
        try:
            answer = json.loads(got.get("out") or "")
        except ValueError:
            tail = (got.get("err") or "").strip().splitlines()[-1:] or ["no output"]
            raise UserToolError(f"Tool '{tool.name}' ended without a result ({tail[0][:300]}).") from None
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise UserToolError(str((answer or {}).get("error") or "The tool failed.")[:2000])
        text = str(answer.get("result") or "")
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "\n… [result cut]"
        return text or "(the tool returned nothing)"
