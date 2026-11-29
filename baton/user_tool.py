"""What a file in the tools folder imports to declare a tool (CH-11).

    from baton.user_tool import tool

    @tool(name="git_status", description="...", risk="read")
    def git_status(args, ctx):
        return "text for the model"

Baton never imports a tool file into its own process. It reads the
decorator's arguments as plain text (so they must be literal values), and it
runs the function in a separate process: `baton/user_tool_host.py`. There the
decorator only has to remember which function carries which name.

Standard library only: a tool file must import this module and nothing else of
Baton's.
"""

from __future__ import annotations

from typing import Any, Callable

FUNCTIONS: dict[str, Callable[[dict[str, Any], Any], Any]] = {}


def tool(*, name: str, **declared: Any) -> Callable[[Callable], Callable]:
    """Register the function below under `name`. The other arguments
    (description, risk, parameters, required, needs_workspace, timeout) are read
    by Baton from the file's text; here they are accepted and ignored."""
    def register(function: Callable) -> Callable:
        FUNCTIONS[name] = function
        return function
    return register
