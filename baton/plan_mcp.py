"""A one-tool MCP server so Codex can show its plan (CH-03).

Codex's protocol can report a plan, but the models installed today are given
no tool that produces one. Codex does let a client add tools through MCP, so
Baton starts this for each Codex chat:

    python -m baton.plan_mcp

It offers a single tool, `update_plan`, and does nothing with it: the answer
is always "shown". The plan reaches the chat another way. Codex reports every
tool call to its client, with its arguments, and Baton reads the steps from
that report (`chat_codex.py`). So this process needs no way to reach Baton,
holds no secret, opens no port and reads no file. It speaks MCP's stdio
transport: one JSON-RPC message per line.

Standard library only, and no import of Huo's: Codex starts this file by its path. The server of the
conversations (`chats_mcp.py`, HX-78) speaks with `reply`, `messages` and `say` too.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, Iterator

SERVER = "huo"                  # the name Codex knows this server by
TOOL = "update_plan"
PROTOCOL = "2025-06-18"
# Said to Codex when a chat starts. Without it the model has the tool and seldom
# thinks of using it, and it must be told the name it actually sees: Codex lists
# an MCP tool as mcp__<server>__<tool> (seen with gpt-6-luna on 2026-11-29; told
# only "update_plan", the model answered that no such tool was available).
LISTED_AS = f"mcp__{SERVER}__{TOOL}"
HINT = (f"You have a tool to show the owner your plan: {LISTED_AS} (the {TOOL} tool of the MCP server "
        f"'{SERVER}'). When a job has three or more steps, call it before you start and again whenever a "
        "step starts or ends, so the owner can follow your progress. Send the whole list each time. "
        "Skip it for simple questions.")

TOOL_SPEC = {
    "name": TOOL,
    "title": "Show the plan",
    "description": "Show the owner your plan for a job with several steps, and keep it up to date as you work. "
                   "Send the whole list every time. It only displays the plan; it runs nothing. "
                   "Use it for work with three or more steps, not for simple questions.",
    "inputSchema": {
        "type": "object",
        "required": ["steps"],
        "properties": {"steps": {
            "type": "array",
            "description": "Every step, in order, each with its current status.",
            "items": {"type": "object", "required": ["step", "status"], "properties": {
                "step": {"type": "string", "description": "What this step does, in a few words."},
                "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
            }},
        }},
    },
    # It changes nothing anywhere, which is what lets a client run it without asking.
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
}


def _shown(name: str, given: dict[str, Any]) -> tuple[str, bool]:
    """(what the tool answers, whether it failed)."""
    if name != TOOL:
        return "Unknown tool.", True
    steps = given.get("steps")
    if not isinstance(steps, list) or not steps:
        return "Send 'steps': a list of {step, status}.", True
    return "Plan shown to the owner.", False


def reply(message: dict[str, Any], *, name: str, tools: list[dict[str, Any]], call: Callable[[str, dict[str, Any]], tuple[str, bool]],
          instructions: str = "") -> dict[str, Any] | None:
    """The reply of an MCP server with these tools to one JSON-RPC message, or None for a notification."""
    if "id" not in message:
        return None
    method = message.get("method")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    def result(value: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": message["id"], "result": value}

    if method == "initialize":
        return result({"protocolVersion": str(params.get("protocolVersion") or PROTOCOL),
                       "capabilities": {"tools": {}},
                       "serverInfo": {"name": name, "version": "1"}, **({"instructions": instructions} if instructions else {})})
    if method == "ping":
        return result({})
    if method == "tools/list":
        return result({"tools": tools})
    if method == "tools/call":
        given = params.get("arguments")
        text, failed = call(str(params.get("name") or ""), given if isinstance(given, dict) else {})
        return result({"content": [{"type": "text", "text": text}], "isError": failed})
    return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "Method not found"}}


def answer(message: dict[str, Any]) -> dict[str, Any] | None:
    return reply(message, name=SERVER, tools=[TOOL_SPEC], call=_shown)


def messages() -> Iterator[dict[str, Any]]:
    """What the client sends, one JSON-RPC message a line, until it closes."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")         # MCP is UTF-8; a pipe on Windows is not by itself
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if isinstance(message, dict):
            yield message


def say(answered: dict[str, Any] | None) -> None:
    if answered is not None:
        sys.stdout.write(json.dumps(answered) + "\n")
        sys.stdout.flush()


def main() -> int:
    for message in messages():
        say(answer(message))
    return 0


if __name__ == "__main__":
    sys.exit(main())
