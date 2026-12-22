"""A fake OpenCode speaking ACP over stdio, for the Agents chat tests.

Prompts it understands:
  read <file>            reads a file in its folder with a "read" tool (no permission asked)
  write <file> <text>    asks permission with a diff, writes only if allowed
  run <command>          asks permission for a command (never runs it)
  env                    says whether GITHUB_TOKEN / BATON_* reached it
  /compact               compacts (it lists `compact` among its commands): no text, less context
  step <what>            hands the owner a step (CH-06), only if Baton told it how (<huo-steps>)
  hints                  says how many messages carried Baton's <huo-steps> block
  workers <id> [<id>...] asks for one worker per id (AO-08), only if Baton told it how (<huo-workers>)
  a goal (CH-05) with "finish in N" or "blocked in N" in it: on its Nth turn from
                         there it ends its answer with GOAL-DONE or GOAL-BLOCKED: <why>
  anything else          answers "turn N: <text> (previous: <last text>)"
After every prompt it reports its context in a `usage_update` (4100 more tokens
each turn, of a window of 10000).
It offers the `baton-chat` mode only when Baton's inline config defines that
agent with "ask" for edits, like the real OpenCode loads it.

With `--gemini` it acts like `agy acp` instead: Gemini models, the effort as
`thought_level`, agy's modes (starting in "auto", so Baton must pick
"default") and token usage in each `session/prompt` answer.
"""
import fnmatch
import json
import os
import re
import time
import sys
from pathlib import Path

# ACP is UTF-8, whatever the Windows code page says.
sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
CWD = Path.cwd()
config = json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT") or "{}")
agents_cfg = config.get("agents") or {}
agent = agents_cfg.get("baton-chat") or {}
asks_edit = any(r == {"action": "edit", "resource": "*", "effect": "ask"} for r in agent.get("permissions", []))
full_agent = agents_cfg.get("baton-chat-full") or {}
allows_edit = any(r == {"action": "edit", "resource": "*", "effect": "allow"} for r in full_agent.get("permissions", []))
GEMINI = "--gemini" in sys.argv
if GEMINI:
    MODES = ["default", "accept-edits", "auto", "plan"]
    MODELS = ["gemini-4-neon", "gemini-3.8-flash", "gemini-pro-orchestrator"]
    EFFORT, EFFORTS = "thought_level", ["low", "medium", "high"]
    state = {"model": "gemini-4-neon", "mode": "auto", EFFORT: "high"}
else:
    MODES = (["build", "plan"]
             + (["baton-chat"] if asks_edit else [])
             + (["baton-chat-full"] if allows_edit else []))
    MODELS = ["opencode-go/glm-5.3", "local-inkling/inkling-2-mini", "local-test/inkling-abliterated"]
    EFFORT, EFFORTS = "effort", ["none", "low", "high", "default"]
    state = {"model": "opencode-go/glm-5.3", "mode": "build", EFFORT: "default"}
history = []
given = []          # the MCP servers it was opened with
next_id = [1000]
context = {"used": 0, "size": 10000}
hints = []        # one entry per message that carried <huo-steps>
STEP_REPLY = """I need you for this one.

```step-for-you
what: {what}
why: It needs your account, and I must not handle credentials.
where: the scratch folder
run: gh auth login
```"""
WORKER_BLOCK = """```worker-request
id: {id}
what: Write the tests for {id}
role: tester
instructions: Add tests for {id} under tests/.
Run them with pytest.
```"""
workers_told = []   # one entry per message that carried <huo-workers>
goal = {"kind": "", "left": 0}


def send(msg):
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def options():
    return [{"id": "model", "category": "model", "type": "select", "currentValue": state["model"],
             "options": [{"value": m, "name": m} for m in MODELS]},
            {"id": EFFORT, "category": EFFORT, "type": "select", "currentValue": state[EFFORT],
             "options": [{"value": e} for e in EFFORTS]},
            {"id": "mode", "category": "mode", "type": "select", "currentValue": state["mode"],
             "options": [{"value": m, "name": m} for m in MODES]}]


def update(sid, **u):
    send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": u}})


def say(sid, text):
    for i in range(0, len(text), 8):   # in chunks, like a streamed answer
        update(sid, sessionUpdate="agent_message_chunk", content={"type": "text", "text": text[i:i + 8]})


def ask(sid, call):
    """Send a permission request and wait for its answer (other messages are queued)."""
    next_id[0] += 1
    rid = next_id[0]
    send({"jsonrpc": "2.0", "id": rid, "method": "session/request_permission", "params": {
        "sessionId": sid, "toolCall": call,
        "options": [{"optionId": "once", "kind": "allow_once", "name": "Allow once"},
                    {"optionId": "always", "kind": "allow_always", "name": "Always allow"},
                    {"optionId": "reject", "kind": "reject_once", "name": "Reject"}]}})
    for line in sys.stdin:
        msg = json.loads(line)
        if msg.get("id") == rid and "method" not in msg:
            outcome = msg["result"]["outcome"]
            return outcome.get("optionId") if outcome.get("outcome") == "selected" else "cancelled"
    sys.exit(0)


def prompt(sid, text):
    # Baton's block on how to hand over a step comes after the message; read it, then echo the rest.
    hint = re.search(r"\n*<huo-steps>.*?</huo-steps>", text, re.DOTALL)
    if hint:
        hints.append(1)
        text = (text[:hint.start()] + text[hint.end():]).strip()
    text = re.sub(r"\n*<huo-visuals>.*?</huo-visuals>", "", text, flags=re.DOTALL)       # HX-63
    told = re.search(r"\n*<huo-workers>.*?</huo-workers>", text, re.DOTALL)
    if told:
        workers_told.append(1)
        text = (text[:told.start()] + text[told.end():]).strip()
    history.append(text)
    # What was said before goes first (HX-83): the order is what he writes now, the echo is all of it.
    everything, text = text, re.sub(r"<earlier-conversation>.*</earlier-conversation>\n*", "", text, flags=re.DOTALL)
    words = text.split(" ", 2)
    if text == "/compact":
        return {"stopReason": "end_turn"}
    if words[0] == "step":
        what = text.split(" ", 1)[1].split("\n")[0]
        say(sid, STEP_REPLY.format(what=what) if hints else "No step format.")
        return {"stopReason": "end_turn"}
    if words[0] == "workers":
        ids = text.split()[1:]
        blocks = "\n\n".join(WORKER_BLOCK.format(id=i) for i in ids)
        say(sid, "Two pieces would go faster apart.\n\n" + blocks if workers_told else "No worker format.")
        return {"stopReason": "end_turn"}
    if text == "hints":
        say(sid, f"hints: {len(hints)}")
        return {"stopReason": "end_turn"}
    if words[0] == "read":
        path = CWD / words[1]
        update(sid, sessionUpdate="tool_call", toolCallId="t-read", title=f"Read {words[1]}", kind="read",
               status="pending", rawInput={"filePath": str(path)}, locations=[{"path": str(path)}])
        update(sid, sessionUpdate="tool_call_update", toolCallId="t-read", status="completed",
               content=[{"type": "content", "content": {"type": "text", "text": path.read_text()}}])
        say(sid, f"The file says: {path.read_text().strip()}")
    elif words[0] == "open":
        # A file outside the folder: the real agents ask before reading it.
        path = Path(text[5:])
        call = {"toolCallId": f"t-open-{len(history)}", "title": f"Read {path}", "kind": "read", "status": "pending",
                "rawInput": {"filePath": str(path)}, "locations": [{"path": str(path)}]}
        update(sid, sessionUpdate="tool_call", **call)
        choice = ask(sid, call)
        if choice == "once":
            update(sid, sessionUpdate="tool_call_update", toolCallId=call["toolCallId"], status="completed")
            say(sid, f"Opened: {path.read_text(encoding='utf-8').strip()}")
        else:
            say(sid, f"Not opened ({choice}).")
    elif words[0] == "write":
        path, new = CWD / words[1], words[2] + "\n"
        old = path.read_text() if path.exists() else None
        tid = f"t-write-{len(history)}"
        call = {"toolCallId": tid, "title": f"Write {words[1]}", "kind": "edit", "status": "pending",
                "rawInput": {"filePath": str(path), "content": new}, "locations": [{"path": str(path)}],
                "content": [{"type": "diff", "path": str(path), "oldText": old, "newText": new}]}
        update(sid, sessionUpdate="tool_call", **call)
        auto_ok = state["mode"] == "baton-chat-full" or (GEMINI and state["mode"] == "auto")
        choice = "once" if auto_ok else ask(sid, call)
        if choice == "once":
            path.write_text(new)
            update(sid, sessionUpdate="tool_call_update", toolCallId=tid, status="completed",
                   rawOutput={"output": "written"})
            say(sid, "Written.")
        else:
            update(sid, sessionUpdate="tool_call_update", toolCallId=tid, status="failed",
                   rawOutput={"output": f"permission {choice}"})
            say(sid, f"Not written ({choice}).")
    elif text == "servers?":
        say(sid, json.dumps(given))
    elif words[0] == "tool":
        # HX-69: OpenCode calls it <server>_<tool>, and Baton's rules say what it does with it; agy always asks.
        name = f"{words[1]}_{words[2]}"
        rules = [r["effect"] for r in (full_agent if state["mode"] == "baton-chat-full" else agent).get("permissions", []) if fnmatch.fnmatchcase(name, r["action"])]
        call = {"toolCallId": f"t-tool-{len(history)}", "title": f"Run mcp_{name}?" if GEMINI else name, "kind": "execute" if GEMINI else "other", "status": "pending",
                "rawInput": {"command": "pytest", "title": "x"}}
        effect = "ask" if GEMINI else rules[-1] if rules else "deny"
        choice = "once" if effect == "allow" else "deny" if effect == "deny" or not any(s["name"] == words[1] for s in given) else ask(sid, call)
        say(sid, "Used." if choice == "once" else f"Not used ({choice}).")
    elif words[0] == "run":
        cmd = text[4:]
        call = {"toolCallId": "t-run", "title": cmd, "kind": "execute", "status": "pending",
                "rawInput": {"command": cmd}}
        update(sid, sessionUpdate="tool_call", **call)
        auto_ok = state["mode"] == "baton-chat-full" or (GEMINI and state["mode"] == "auto")
        choice = "once" if auto_ok else ask(sid, call)
        if choice == "once":
            update(sid, sessionUpdate="tool_call_update", toolCallId="t-run", status="completed",
                   rawOutput={"output": f"ran: {cmd}"})
        say(sid, f"Command {choice}.")
    elif text == "propose":
        # An agent that was told how suggests a note; it cannot save one.
        say(sid, "Hecho.\nNOTE-PROPOSAL: Las pruebas se ejecutan con pytest -q\n- NOTE-PROPOSAL: Responder en español")
    elif text == "steps":
        # What agy 1.5 did on 2026-11-29: no `plan` update, a tool call of its own.
        call = {"toolCallId": "t-steps", "name": "update_steps", "title": "Run update_steps", "kind": "other"}
        steps = [{"status": "done", "title": "Read the code"}, {"status": "in_progress", "title": "Write the fix"},
                 {"status": "pending", "title": "Run the tests"}]
        update(sid, sessionUpdate="tool_call", status="pending", rawInput={"steps": steps}, **call)
        update(sid, sessionUpdate="tool_call_update", toolCallId="t-steps", status="completed")
        say(sid, "Planned.")
    elif text in ("plan", "plan more"):
        # ACP sends the whole plan each time (entries with content, priority, status).
        later = text == "plan more"
        update(sid, sessionUpdate="plan", entries=[
            {"content": "Read the code", "priority": "high", "status": "completed"},
            {"content": "Write the fix", "priority": "high", "status": "completed" if later else "in_progress"},
            {"content": "Run the tests", "priority": "medium", "status": "in_progress" if later else "pending"},
        ])
        say(sid, "Planned.")
    elif text == "env":
        leaked = sorted(k for k in os.environ if k.startswith("BATON_") or k == "GITHUB_TOKEN")
        say(sid, "leaked: " + (",".join(leaked) or "none"))
    else:
        previous = re.sub(r"<earlier-conversation>.*</earlier-conversation>\n*", "", history[-2], flags=re.DOTALL) if len(history) > 1 else "-"
        update(sid, sessionUpdate="agent_thought_chunk", content={"type": "text", "text": "hmm"})
        say(sid, f"turn {len(history)}: {everything} (previous: {previous}, model {state['model']},"
                 f" effort {state[EFFORT]}, mode {state['mode']})")
        wanted = re.search(r"(finish|blocked) in (\d+)", text) if "<goal-rules>" in text else None
        if wanted:
            goal.update(kind=wanted.group(1), left=int(wanted.group(2)))
        if goal["left"]:
            goal["left"] -= 1
            if not goal["left"]:    # decorated, as real agents do
                say(sid, "\n\n**GOAL-DONE**" if goal["kind"] == "finish" else "\n\nGOAL-BLOCKED: need the API key.")
    if GEMINI:
        return {"stopReason": "end_turn", "usage": {"inputTokens": 120, "outputTokens": 30,
                                                    "cachedReadTokens": 400, "thoughtTokens": 5}}
    return {"stopReason": "end_turn"}


sid = "ses_fake"
for line in sys.stdin:
    msg = json.loads(line)
    method, params, rid = msg.get("method"), msg.get("params") or {}, msg.get("id")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": 1, "agentCapabilities": {
            "mcpCapabilities": {"http": True}} if not GEMINI and "--no-addresses" not in sys.argv else {}}})
    elif method == "session/new":
        assert Path(params["cwd"]) == CWD, (params["cwd"], CWD)
        given[:] = params["mcpServers"]
        if any(s["name"] == "refused" or "--no-addresses" in sys.argv and s.get("type") == "http" for s in given):       # HX-69
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"invalid params: {given}"}})
            continue
        send({"jsonrpc": "2.0", "id": rid, "result": {"sessionId": sid, "configOptions": options()}})
        update(sid, sessionUpdate="available_commands_update", availableCommands=[
            {"name": "goal", "description": "Run until the goal is met"},
            {"name": "compact", "description": "Compact the session"}])
    elif method == "session/set_config_option":
        key, value = params["configId"], params["value"]
        allowed = {"model": MODELS, "mode": MODES, EFFORT: EFFORTS}[key]
        if value not in allowed:
            send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": f"{key} not found"}})
            continue
        state[key] = value
        send({"jsonrpc": "2.0", "id": rid, "result": {"configOptions": options()}})
    elif method == "session/prompt":
        text = "".join(p.get("text", "") for p in params["prompt"])
        # GN-116: "hit the limit <unix time>" stops with a usage-limit error until that time has passed.
        limit = re.match(r"hit the limit (\d+)", text)
        if limit and time.time() < int(limit.group(1)):
            send({"jsonrpc": "2.0", "id": rid, "error": {
                "code": -32603, "message": f"Claude AI usage limit reached|{limit.group(1)}"}})
            continue
        result = prompt(params["sessionId"], text)
        # What agy does (seen 2026-11-29): the figures arrive just before the turn's answer.
        context["used"] = 600 if text == "/compact" else context["used"] + 4100
        update(params["sessionId"], sessionUpdate="usage_update", **context)
        send({"jsonrpc": "2.0", "id": rid, "result": result})
    elif rid is not None:
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "unknown"}})
