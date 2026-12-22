"""Fake Codex `app-server` speaking verified JSON-RPC 2.0 over stdio."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from pathlib import Path



STEP_REPLY = """I need you for this one.

```step-for-you
what: {what}
why: It needs your account, and I must not handle credentials.
where: the scratch folder
run: gh auth login
```"""

def send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def read_msg() -> dict | None:
    line = sys.stdin.readline()
    if not line:
        return None
    try:
        return json.loads(line)
    except ValueError:
        return {}


def mcp_tool_call(server: dict, tool: str, arguments: dict) -> tuple[list, dict]:
    """Start the configured MCP server as Codex does, list its tools and call one."""
    proc = subprocess.Popen([server["command"], *server.get("args", [])], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")

    def rpc(number: int, method: str, params: dict | None = None) -> dict:
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}}) + "\n")
        proc.stdin.flush()
        return json.loads(proc.stdout.readline())

    try:
        rpc(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "fake-codex", "version": "0"}})
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        tools = rpc(2, "tools/list")["result"]["tools"]
        result = rpc(3, "tools/call", {"name": tool, "arguments": arguments})["result"]
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)
    return tools, result


def main() -> None:
    cwd = Path.cwd()
    thread_id = ""
    mcp_servers: dict = {}
    developer_instructions = ""
    approval_policy = "untrusted"
    next_srv_id = 100
    active_turn = ""
    steered: list[str] = []   # input added to the running turn with turn/steer
    turns: list[int] = []     # one per turn started; nothing to compact before the first
    # What a thread runs with: `turn/start` overrides hold for later turns too (0.171.0).
    thread_settings = {"model": "gpt-6.2-astra", "effort": "medium"}

    def ask_approval(method: str, params: dict, answer: str = "decision") -> str:
        nonlocal next_srv_id
        next_srv_id += 1
        rid = next_srv_id
        send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        while True:
            reply = read_msg()
            if reply is None:
                return "cancel"
            if reply.get("method") == "turn/interrupt":
                return "cancel"
            if reply.get("method") == "turn/steer":
                p = reply.get("params") or {}
                if p.get("threadId") != thread_id or p.get("expectedTurnId") != active_turn:
                    send({"jsonrpc": "2.0", "id": reply.get("id"),
                          "error": {"code": -32600, "message": "expected turn is not active"}})
                    continue
                steered.append("".join(i.get("text", "") for i in p.get("input") or [] if i.get("type") == "text"))
                send({"jsonrpc": "2.0", "id": reply.get("id"), "result": {"turnId": active_turn}})
                continue
            if reply.get("id") == rid and "result" in reply:
                return str((reply.get("result") or {}).get(answer) or "decline")

    def refused(rid: int, servers: dict) -> bool:
        """HX-69: it opens nothing with a server that is not well written, and says it with what it was given; one that does not start is told apart."""
        if "refused" in servers:
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": f"invalid config: {servers['refused']}"}})
            return True
        for name, one in servers.items():
            if name.startswith("broken"):
                send({"jsonrpc": "2.0", "method": "mcpServer/startupStatus/updated", "params": {"name": name, "status": "failed", "error": f"exited: {one.get('env')}"}})
        return False

    while True:
        msg = read_msg()
        if msg is None:
            break
        method = msg.get("method")
        params = msg.get("params") or {}
        rid = msg.get("id")

        if method == "initialize":
            send({"jsonrpc": "2.0", "id": rid, "result": {"serverInfo": {"name": "fake-codex", "version": "0.171.0"}}})
            # Emit account notification so tests prove Baton never forwards/stores it.
            send({"jsonrpc": "2.0", "method": "account/updated",
                  "params": {"planType": "SECRET_PLAN_PRO", "email": "SECRET_CODEX@example.com"}})
        elif method == "initialized":
            continue
        elif method == "turn/steer":
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": "no active turn"}})
        elif method == "thread/start":
            mcp_servers = ((params.get("config") or {}).get("mcp_servers") or {})
            if refused(rid, mcp_servers):
                continue
            developer_instructions = str(params.get("developerInstructions") or "")
            pair = (params.get("sandbox"), params.get("approvalPolicy"))
            assert pair in (("read-only", "untrusted"), ("danger-full-access", "never"),
                            ("danger-full-access", "untrusted")), pair
            approval_policy = str(pair[1])
            thread_id = f"codex-thread-{uuid.uuid4().hex[:8]}"
            thread_settings["model"] = params.get("model") or thread_settings["model"]
            send({"jsonrpc": "2.0", "id": rid, "result": {"thread": {"id": thread_id},
                  "model": thread_settings["model"], "reasoningEffort": thread_settings["effort"]}})
        elif method == "config/read":            # HX-69: what his own config.toml has
            send({"jsonrpc": "2.0", "id": rid, "result": {"config": {"mcp_servers": {"mine": {"command": "npx", "env": {"K": "SECRET_OF_HIS_CONFIG"}}}}}})
        elif method == "skills/list":
            send({"jsonrpc": "2.0", "id": rid, "result": {"data": [{"cwd": params["cwds"][0], "errors": [], "skills": [
                {"name": "review-docs", "description": "Long", "shortDescription": "Reads the docs", "enabled": True},
                {"name": "off", "description": "Switched off", "enabled": False}]}]}})
        elif method == "model/list":
            send({"jsonrpc": "2.0", "id": rid, "result": {"data": [
                {"id": "gpt-6.2-astra", "model": "gpt-6.2-astra", "defaultReasoningEffort": "low"},
                {"id": "gpt-6.2-sol", "model": "gpt-6.2-sol", "defaultReasoningEffort": "low"}]}})
        elif method == "thread/resume":
            assert params.get("excludeTurns") is True
            mcp_servers = ((params.get("config") or {}).get("mcp_servers") or {})
            if refused(rid, mcp_servers):
                continue
            developer_instructions = str(params.get("developerInstructions") or "")
            pair = (params.get("sandbox"), params.get("approvalPolicy"))
            assert pair in (("read-only", "untrusted"), ("danger-full-access", "never"),
                            ("danger-full-access", "untrusted")), pair
            approval_policy = str(pair[1])
            thread_id = str(params.get("threadId") or "")
            send({"jsonrpc": "2.0", "id": rid, "result": {"thread": {"id": thread_id}}})
        elif method == "thread/fork":
            # GN-164: a new thread with the old one's memory (codex-cli 0.171.0 `thread/fork`).
            assert params.get("excludeTurns") is True
            pair = (params.get("sandbox"), params.get("approvalPolicy"))
            assert pair in (("read-only", "untrusted"), ("danger-full-access", "never"),
                            ("danger-full-access", "untrusted")), pair
            approval_policy = str(pair[1])
            old = cwd / f".fake-codex-{params.get('threadId')}.txt"
            thread_id = f"codex-fork-{uuid.uuid4().hex[:8]}"
            if old.exists():
                (cwd / f".fake-codex-{thread_id}.txt").write_text(old.read_text(encoding="utf-8"), encoding="utf-8")
            with (cwd / ".fake-codex-forks.txt").open("a", encoding="utf-8") as log:
                log.write(f"{params.get('threadId')} {thread_id} ephemeral={bool(params.get('ephemeral'))} {pair[1]}\n")
            send({"jsonrpc": "2.0", "id": rid, "result": {"thread": {"id": thread_id}}})
        elif method == "thread/compact/start":
            # 0.171.0 (seen 2026-11-29): an empty answer, then a turn of Codex's own.
            if not turns:
                send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32600, "message": "nothing to compact"}})
                continue
            send({"jsonrpc": "2.0", "id": rid, "result": {}})
            turn_id = f"turn-{uuid.uuid4().hex[:6]}"
            send({"jsonrpc": "2.0", "method": "turn/started", "params": {"threadId": thread_id, "turn": {"id": turn_id}}})
            send({"jsonrpc": "2.0", "method": "item/started", "params": {"item": {"type": "contextCompaction", "id": "c1"}}})
            send({"jsonrpc": "2.0", "method": "thread/tokenUsage/updated", "params": {"threadId": thread_id, "tokenUsage": {
                "last": {"totalTokens": 16000}, "total": {"totalTokens": 999999}, "modelContextWindow": 258400}}})
            send({"jsonrpc": "2.0", "method": "item/completed", "params": {"item": {"type": "contextCompaction", "id": "c1"}}})
            send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"id": turn_id, "status": "completed"}}})
        elif method == "turn/start":
            reviewed = params.get("approvalsReviewer") == "auto_review"          # HX-62: its own reviewer, only for this turn
            assert params.get("approvalPolicy") == ("on-request" if reviewed else approval_policy)
            assert not reviewed or params["sandboxPolicy"] == {"type": "workspaceWrite"}
            for key in ("model", "effort"):
                if params.get(key):
                    thread_settings[key] = params[key]
            turns.append(1)
            turn_id = f"turn-{uuid.uuid4().hex[:6]}"
            active_turn = turn_id
            steered.clear()
            send({"jsonrpc": "2.0", "id": rid, "result": {"turn": {"id": turn_id}}})
            items = params.get("input") or []
            text = "".join(i.get("text", "") for i in items if isinstance(i, dict) and i.get("type") == "text").strip()
            state_file = cwd / f".fake-codex-{thread_id}.txt"

            if text.startswith("remember "):
                word = text.split(" ", 1)[1].strip()
                state_file.write_text(word, encoding="utf-8")
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta",
                      "params": {"delta": f"Remembered {word}."}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text == "settings?":
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {
                    "delta": f"Using {thread_settings['model']} at {thread_settings['effort']}."}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text == "recall":
                val = state_file.read_text(encoding="utf-8").strip() if state_file.exists() else "nothing"
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta",
                      "params": {"delta": f"Recalled: {val}."}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text.startswith("step "):
                # It only knows the block from its developer instructions (CH-06).
                known = "```step-for-you" in developer_instructions
                reply = STEP_REPLY.format(what=text.split(" ", 1)[1]) if known else "No step format."
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": reply}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text == "servers?":
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": json.dumps(mcp_servers)}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text.startswith(("tool ", "form ")):
                # HX-69: before a tool of an MCP server Codex asks with an empty form of that server; a server can ask for something of its own too.
                kind, server, tool = text.split(" ")
                item = {"type": "mcpToolCall", "id": f"mcp-{uuid.uuid4().hex[:6]}", "server": server, "tool": tool, "arguments": {"title": "x"}}
                send({"jsonrpc": "2.0", "method": "item/started", "params": {"item": {**item, "status": "inProgress"}}})
                asks = (mcp_servers.get(server) or {}).get("default_tools_approval_mode") == "prompt" and approval_policy != "never"
                given = "accept" if not asks else ask_approval("mcpServer/elicitation/request", {
                    "threadId": thread_id, "turnId": turn_id, "serverName": server, "mode": "form", "message": f'Allow the {server} MCP server to run tool "{tool}"?',
                    "_meta": {"codex_approval_kind": "mcp_tool_call", "tool_name": tool, "tool_params": {"title": "x"}, "persist": ["session", "always"]} if kind == "tool" else None,
                    "requestedSchema": {"type": "object", "properties": {}} if kind == "tool" else {"type": "object", "properties": {"pin": {"type": "string"}}, "required": ["pin"]}}, "action")
                good = given == "accept"
                send({"jsonrpc": "2.0", "method": "item/completed", "params": {"item": {**item, "status": "completed" if good else "failed",
                      **({"result": {"content": [{"type": "text", "text": "made"}]}} if good else {"error": {"message": "user rejected"}})}}})
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": "Used." if good else f"Not used ({given})."}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text == "plan tool":
                # Real Codex 0.171.0 (2026-11-29): its models have no plan tool, but a tool from an
                # MCP server the client configured is called and reported as an `mcpToolCall` item.
                steps = [{"step": "Read the code", "status": "completed"},
                         {"step": "Write the fix", "status": "in_progress"},
                         {"step": "Run the tests", "status": "pending"}]
                server = mcp_servers.get("huo")
                if not server or "mcp__huo__update_plan" not in developer_instructions:   # the name the model sees
                    reply = "No plan tool."
                else:
                    tools, result = mcp_tool_call(server, "update_plan", {"steps": steps})
                    item = {"type": "mcpToolCall", "id": f"exec-{uuid.uuid4().hex[:6]}", "server": "huo",
                            "tool": "update_plan", "arguments": {"steps": steps},
                            "readOnlyHint": tools[0]["annotations"]["readOnlyHint"], "result": None}
                    send({"jsonrpc": "2.0", "method": "item/started", "params": {"item": {**item, "status": "inProgress"}}})
                    send({"jsonrpc": "2.0", "method": "item/completed",
                          "params": {"item": {**item, "status": "completed", "result": result}}})
                    reply = "Planned with " + ",".join(t["name"] for t in tools) + "."
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": reply}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text == "plan":
                # The shape in the schema of codex 0.171.0 (TurnPlanUpdatedNotification).
                send({"jsonrpc": "2.0", "method": "turn/plan/updated", "params": {
                    "threadId": thread_id, "turnId": turn_id, "explanation": None, "plan": [
                        {"step": "Read the code", "status": "completed"},
                        {"step": "Write the fix", "status": "inProgress"},
                        {"step": "Run the tests", "status": "pending"},
                    ]}})
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": "Planned."}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text.startswith("run "):
                cmd = text.split(" ", 1)[1].strip()
                item_id = f"cmd-{uuid.uuid4().hex[:6]}"
                send({"jsonrpc": "2.0", "method": "item/started",
                      "params": {"item": {"id": item_id, "type": "commandExecution", "command": cmd, "status": "inProgress"}}})
                if approval_policy == "never" or reviewed:
                    decision = "accept"
                else:
                    decision = ask_approval("item/commandExecution/requestApproval", {
                        "threadId": thread_id, "turnId": turn_id, "itemId": item_id,
                        "kind": "command", "command": cmd, "cwd": str(cwd), "reason": "Run shell command",
                    })
                if decision == "accept":
                    (cwd / "accepted.txt").write_text(cmd + "\n", encoding="utf-8")
                    send({"jsonrpc": "2.0", "method": "item/commandExecution/outputDelta",
                          "params": {"itemId": item_id, "delta": f"out: {cmd}\n"}})
                    send({"jsonrpc": "2.0", "method": "item/completed",
                          "params": {"item": {"id": item_id, "type": "commandExecution", "command": cmd,
                                              "status": "completed", "exitCode": 0}}})
                    send({"jsonrpc": "2.0", "method": "item/agentMessage/delta",
                          "params": {"delta": f"Executed: {cmd}." + "".join(f" Steered: {s}." for s in steered)}})
                    send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
                else:
                    send({"jsonrpc": "2.0", "method": "item/completed",
                          "params": {"item": {"id": item_id, "type": "commandExecution", "command": cmd,
                                              "status": "declined"}}})
                    send({"jsonrpc": "2.0", "method": "item/agentMessage/delta",
                          "params": {"delta": f"Declined ({decision})."}})
                    send({"jsonrpc": "2.0", "method": "turn/completed",
                          "params": {"turn": {"status": "cancelled" if decision == "cancel" else "completed"}}})
            elif text.startswith("edit "):
                _, name, body = text.split(" ", 2)
                item_id = f"fc-{uuid.uuid4().hex[:6]}"
                target, change = cwd / name, "delete" if body == "delete" else "update" if (cwd / name).exists() else "add"
                send({"jsonrpc": "2.0", "method": "item/started",
                      "params": {"item": {"id": item_id, "type": "fileChange", "changes": [{"path": str(target), "kind": {"type": change}, "diff": ""}],
                                          "status": "inProgress"}}})
                if approval_policy == "never" or reviewed:
                    decision = "accept"
                else:
                    decision = ask_approval("item/fileChange/requestApproval", {
                        "threadId": thread_id, "turnId": turn_id, "itemId": item_id,
                        "changes": [{"path": str(target), "kind": {"type": change}, "diff": ""}], "reason": f"Edit {name}",
                    })
                if decision == "accept":
                    target.write_text(body + "\n", encoding="utf-8")
                    send({"jsonrpc": "2.0", "method": "item/completed",
                          "params": {"item": {"id": item_id, "type": "fileChange", "changes": [{"path": str(target), "kind": {"type": change}, "diff": ""}],
                                              "status": "completed"}}})
                    send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": "Edited."}})
                else:
                    send({"jsonrpc": "2.0", "method": "item/completed",
                          "params": {"item": {"id": item_id, "type": "fileChange", "changes": [{"path": str(target), "kind": {"type": change}, "diff": ""}],
                                              "status": "declined"}}})
                    send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": "Edit declined."}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            elif text == "team":
                # HX-61: a subagent is a thread of its own on the same connection (Codex's app-server
                # protocol). Its turn ends before the conversation's.
                kid, kid_turn = f"kid-{uuid.uuid4().hex[:6]}", "kid-turn"
                tell = lambda method, thread, **rest: send({"jsonrpc": "2.0", "method": method, "params": {"threadId": thread, **rest}})  # noqa: E731
                call = {"id": "spawn-1", "type": "collabAgentToolCall", "tool": "spawnAgent", "senderThreadId": thread_id, "receiverThreadIds": [kid],
                        "prompt": "Look for the routes", "model": "gpt-6-luna", "status": "completed", "agentsStates": {kid: {"status": "running", "message": None}}}
                tell("item/completed", thread_id, item=call)
                send({"jsonrpc": "2.0", "method": "thread/started", "params": {"thread": {"id": kid, "source": {"subAgent": {"thread_spawn": {
                    "parent_thread_id": thread_id, "depth": 1, "agent_nickname": "Scout", "agent_role": "explorer"}}}}}})
                tell("turn/started", kid, turn={"id": kid_turn})
                tell("item/completed", kid, item={"id": "c1", "type": "commandExecution", "command": "rg router", "status": "completed", "exitCode": 0, "aggregatedOutput": "12"})
                tell("item/agentMessage/delta", kid, delta="There are 12 routes.")
                tell("turn/completed", kid, turn={"id": kid_turn, "status": "completed"})
                tell("item/agentMessage/delta", thread_id, delta="Scout found 12.")
                tell("turn/completed", thread_id, turn={"status": "completed"})
            elif text == "env":
                leaked = sorted(k for k in os.environ
                                if k.upper().startswith("BATON_") or k.upper() in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY"))
                reply = "leaked: " + (", ".join(leaked) if leaked else "none")
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta", "params": {"delta": reply}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})
            else:
                send({"jsonrpc": "2.0", "method": "item/reasoning/summaryTextDelta",
                      "params": {"delta": "Thinking…"}})
                send({"jsonrpc": "2.0", "method": "item/agentMessage/delta",
                      "params": {"delta": f"Codex echo: {text}"}})
                # `last` is the latest request; `total` adds up the whole thread and is not the context.
                send({"jsonrpc": "2.0", "method": "thread/tokenUsage/updated", "params": {
                    "threadId": thread_id, "turnId": turn_id, "tokenUsage": {
                        "last": {"totalTokens": 220000 if text == "big" else 15738, "inputTokens": 15733},
                        "total": {"totalTokens": 999999}, "modelContextWindow": 258400}}})
                send({"jsonrpc": "2.0", "method": "turn/completed", "params": {"turn": {"status": "completed"}}})


if __name__ == "__main__":
    main()
