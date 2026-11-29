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

Standard library only.
"""

from __future__ import annotations

import json
import sys
from typing import Any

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


def answer(message: dict[str, Any]) -> dict[str, Any] | None:
    """The reply to one JSON-RPC message, or None for a notification."""
    if "id" not in message:
        return None
    method = message.get("method")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    def result(value: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": message["id"], "result": value}

    if method == "initialize":
        return result({"protocolVersion": str(params.get("protocolVersion") or PROTOCOL),
                       "capabilities": {"tools": {}},
                       "serverInfo": {"name": SERVER, "version": "1"}})
    if method == "ping":
        return result({})
    if method == "tools/list":
        return result({"tools": [TOOL_SPEC]})
    if method == "tools/call":
        if params.get("name") != TOOL:
            return result({"content": [{"type": "text", "text": "Unknown tool."}], "isError": True})
        steps = (params.get("arguments") or {}).get("steps") if isinstance(params.get("arguments"), dict) else None
        if not isinstance(steps, list) or not steps:
            return result({"content": [{"type": "text", "text": "Send 'steps': a list of {step, status}."}],
                           "isError": True})
        return result({"content": [{"type": "text", "text": "Plan shown to the owner."}], "isError": False})
    return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "Method not found"}}


def main() -> int:
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = answer(message) if isinstance(message, dict) else None
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
