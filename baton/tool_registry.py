"""A registry of the tools a local model can call (CH-10).

A tool used to be spread over three places in `local_harness.py`: its JSON
schema in `tool_schemas()`, its title in `_tool_title()` and its call in
`_dispatch_tool()`, plus a branch in the permission check. Forgetting one of
them gave a tool the model could see but not run, or run but not ask for.

Here a tool is one record, and the harness asks the registry instead of
matching names:

    @TOOLS.tool(
        name="calculate", kind="utility", risk="read",
        description="Evaluate a mathematical expression accurately ...",
        parameters={"expression": {"type": "string", "description": "..."}},
        required=["expression"],
        title_from="expression",
    )
    def _calculate(args, ctx):
        return safe_calculate(str(args.get("expression") or ""))

What each field is for:

- `name`, `description`, `parameters`, `required`: what the model is told.
  They become the OpenAI-style function schema sent to llama-server.
- `kind`: how the chat draws the call (read, search, edit, execute ...).
- `risk`: what the tool can do. `read` and `network` run freely; `write` and
  `command` change the machine, so they cannot be registered without a
  `confirm` step. That rule lives here, not in each tool, so a new tool cannot
  skip the owner's Allow or Deny by accident.
- `needs_workspace`: the tool works on files of the chosen folder and is not
  offered, nor run, without one.
- `confirm`: called before the tool runs. It returns what to show the owner
  (a diff, a command) or None to run without asking; it may raise to refuse.
- `handoff`: nothing runs at all. The owner answers it (Done or Skip on a card,
  CH-06), the harness waits for that like it waits for an approval, and the
  function only turns his answer (`ctx.answer`) into text for the model.
- the decorated function: runs the tool and returns text for the model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

RISKS = ("read", "network", "write", "command")
ASKS_ALWAYS = ("write", "command")   # these risks need the owner's answer every time


@dataclass(frozen=True)
class ToolContext:
    """What a tool may use while it runs: the turn it belongs to and the harness settings."""

    run: Any
    manager: Any
    answer: str = ""        # a handoff tool's answer from the owner: done, skipped or timeout


Handler = Callable[[dict[str, Any], ToolContext], str]
Confirm = Callable[[dict[str, Any], ToolContext, str], "dict[str, Any] | None"]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    handler: Handler
    kind: str = "tool"
    risk: str = "read"
    parameters: dict[str, Any] = field(default_factory=dict)
    required: tuple[str, ...] = ()
    needs_workspace: bool = False
    confirm: Confirm | None = None
    title: Callable[[dict[str, Any]], str] | None = None
    handoff: bool = False

    def schema(self) -> dict[str, Any]:
        """The function definition the model receives."""
        parameters: dict[str, Any] = {"type": "object", "properties": dict(self.parameters)}
        if self.required:
            parameters["required"] = list(self.required)
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": parameters}}

    def describe(self, args: dict[str, Any]) -> str:
        """One line for the chat: the tool and the argument that matters."""
        return self.title(args) if self.title else self.name


def arg_title(name: str, key: str, limit: int = 80, default: str = "") -> Callable[[dict[str, Any]], str]:
    """A title made of the tool's name and one argument, cut to `limit` characters."""
    return lambda args: f"{name}: {str(args.get(key) or default)[:limit]}"


class ToolRegistry:
    """Tools by name, in the order they were added (the order the model sees)."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def add(self, tool: Tool) -> Tool:
        if not tool.name or tool.name in self._tools:
            raise ValueError(f"Tool name {tool.name!r} is empty or already registered.")
        if tool.risk not in RISKS:
            raise ValueError(f"Tool {tool.name}: risk must be one of {', '.join(RISKS)}.")
        if tool.handoff and (tool.risk != "read" or tool.confirm is not None):
            raise ValueError(f"Tool {tool.name}: a handoff tool runs nothing, so it is read-only and asks nothing.")
        if tool.risk in ASKS_ALWAYS and tool.confirm is None:
            raise ValueError(f"Tool {tool.name}: a {tool.risk} tool must have a confirm step.")
        unknown = [key for key in tool.required if key not in tool.parameters]
        if unknown:
            raise ValueError(f"Tool {tool.name}: required {unknown} are not in its parameters.")
        self._tools[tool.name] = tool
        return tool

    def tool(self, *, name: str, description: str, kind: str = "tool", risk: str = "read",
             parameters: dict[str, Any] | None = None, required: list[str] | tuple[str, ...] = (),
             needs_workspace: bool = False, confirm: Confirm | None = None, handoff: bool = False,
             title_from: str = "", title_limit: int = 80, title_default: str = "") -> Callable[[Handler], Handler]:
        """Decorator: register the function below as a tool."""
        def register(handler: Handler) -> Handler:
            self.add(Tool(
                name=name, description=description, handler=handler, kind=kind, risk=risk,
                parameters=parameters or {}, required=tuple(required), needs_workspace=needs_workspace,
                confirm=confirm, handoff=handoff,
                title=arg_title(name, title_from, title_limit, title_default) if title_from else None,
            ))
            return handler
        return register

    def with_extra(self, extra: list[Tool]) -> "ToolRegistry":
        """A copy with more tools at the end. One whose name is taken is left out:
        an added tool never replaces an existing one."""
        copy = ToolRegistry()
        copy._tools = dict(self._tools)
        for tool in extra:
            if tool.name not in copy._tools:
                copy.add(tool)
        return copy

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def available(self, *, has_workspace: bool) -> list[Tool]:
        return [t for t in self._tools.values() if has_workspace or not t.needs_workspace]

    def schemas(self, *, has_workspace: bool) -> list[dict[str, Any]]:
        return [t.schema() for t in self.available(has_workspace=has_workspace)]
