"""Fake Claude Code CLI speaking verified stream-json + --permission-prompt-tool stdio."""

from __future__ import annotations

import argparse
import base64
import json
import os
import queue
import sys
import threading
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


_INBOX: queue.Queue = queue.Queue()
_EMPTY = object()


def _read_stdin() -> None:
    # A thread, so a "slow" command can wait for a message or a time limit at once
    # (select() does not work on pipes on Windows).
    for line in sys.stdin:
        _INBOX.put(line)
    _INBOX.put(None)


def read_msg(timeout: float | None = None):
    """The next message; None at the end of input, `_EMPTY` when `timeout` passed first."""
    try:
        line = _INBOX.get(timeout=timeout)
    except queue.Empty:
        return _EMPTY
    if line is None:
        _INBOX.put(None)
        return None
    try:
        return json.loads(line)
    except ValueError:
        return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("-p", action="store_true")
    ap.add_argument("--input-format", default="stream-json")
    ap.add_argument("--output-format", default="stream-json")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--permission-mode", default="manual")
    ap.add_argument("--permission-prompt-tool", default="stdio")
    ap.add_argument("--strict-mcp-config", action="store_true")
    ap.add_argument("--setting-sources", default="user")
    ap.add_argument("--disallowedTools", default="")
    ap.add_argument("--append-system-prompt", default="")
    ap.add_argument("--model", default="claude-sonnet-4-6")
    ap.add_argument("--effort", default="default")
    ap.add_argument("--resume", default="")
    ap.add_argument("--fork-session", action="store_true")
    ap.add_argument("--no-session-persistence", action="store_true")
    ap.add_argument("--unsafe-mode", action="store_true")
    ap.add_argument("--dangerously-skip-permissions", action="store_true")
    # AO-11: what 2.1.330 does (seen live 2026-12-20). `--old-cli` acts like a Claude Code
    # that knows neither `background_tasks` nor `priority`; `--refuse-background` knows
    # them but refuses to move a running command.
    ap.add_argument("--replay-user-messages", action="store_true")
    ap.add_argument("--old-cli", action="store_true")
    ap.add_argument("--refuse-background", action="store_true")
    args, _ = ap.parse_known_args()
    threading.Thread(target=_read_stdin, daemon=True).start()

    cwd = Path.cwd()
    session_id = args.resume or f"claude-sess-{uuid.uuid4().hex[:8]}"
    state_file = cwd / f".fake-claude-{session_id}.txt"
    if args.resume and args.fork_session:
        # GN-164: a new session id with the old one's memory; the old one is left as it was.
        session_id = f"claude-fork-{uuid.uuid4().hex[:8]}"
        old = state_file
        state_file = cwd / (f".fake-claude-{session_id}.txt" if not args.no_session_persistence
                            else f".fake-claude-ephemeral-{session_id}.tmp")
        if old.exists():
            state_file.write_text(old.read_text(encoding="utf-8"), encoding="utf-8")
    skip_perms = bool(args.dangerously_skip_permissions)
    pmode = "bypassPermissions" if (args.unsafe_mode or skip_perms) else "default"
    # What 2.1.331 reports in `get_settings` (seen 2026-11-30): an alias becomes the full
    # name, and no effort level means the model's own default (medium).
    aliases = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5"}
    applied = {"model": aliases.get(args.model, args.model),
               "effort": "medium" if args.effort == "default" else args.effort}

    interrupted = False
    waiting: list[dict] = []     # "Send now" messages not taken yet (`priority: "next"`)

    def replay(m: dict) -> None:
        if args.replay_user_messages:
            send({"type": "user", "isReplay": True, "uuid": m.get("uuid") or uuid.uuid4().hex,
                  "message": m.get("message") or {}, "session_id": session_id})

    def text_of(m: dict) -> str:
        blocks = ((m.get("message") or {}).get("content") or [])
        return "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()

    def answer_control(m: dict) -> str:
        """Answer a control request that may come mid-turn. Returns its subtype."""
        req = m.get("request") or {}
        sub, rid = req.get("subtype"), m.get("request_id", "")
        if sub == "interrupt":
            send({"type": "control_response", "response": {
                "subtype": "success", "request_id": rid, "response": {"still_queued": []}}})
        elif sub == "background_tasks" and not args.old_cli:
            if req.get("tool_use_id") == running.get("id") and args.refuse_background:
                send({"type": "control_response", "response": {
                    "subtype": "error", "request_id": rid, "error": "Could not background the task"}})
            else:
                moved = req.get("tool_use_id") == running.get("id")
                send({"type": "control_response", "response": {
                    "subtype": "success", "request_id": rid, "response": {"backgrounded": moved}}})
                if moved:
                    running["moved"] = True
        elif sub == "stop_task":
            send({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": {}}})
            stopped.add(req.get("task_id"))
        elif sub == "cancel_async_message" and not args.old_cli:
            gone = [w for w in waiting if w.get("uuid") == req.get("message_uuid")]
            for w in gone:
                waiting.remove(w)
            send({"type": "control_response", "response": {
                "subtype": "success", "request_id": rid, "response": {"cancelled": bool(gone)}}})
        else:
            send({"type": "control_response", "response": {
                "subtype": "error", "request_id": rid, "error_code": "unsupported_request",
                "error": f"Unsupported control request subtype: {sub}"}})
        return sub

    def mid_turn(m: dict) -> bool:
        """A message during a turn: a priority one waits, a control request is answered.
        True for an interrupt."""
        if m.get("type") == "user" and m.get("priority") and not args.old_cli:
            waiting.append(m)
        elif m.get("type") == "control_request":
            return answer_control(m) == "interrupt"
        return False

    running: dict = {}
    stopped: set = set()
    mcp_servers: dict = {}
    always_ask: list = []           # HX-69: the servers whose tools ask, whatever his settings allow

    def team(background: bool) -> None:
        """HX-61: two subagents at once, as the CLI tells of them (the types of its SDK, 0.3.355)."""
        calls = {name: f"toolu_{uuid.uuid4().hex[:6]}" for name in ("routes", "tests")}
        asked = {"routes": ("Find the routes", "Explore"), "tests": ("Try the login", "general-purpose")}
        send({"type": "assistant", "message": {"content": [{"type": "text", "text": "I split it. "}] + [
            {"type": "tool_use", "id": tid, "name": "Agent", "input": {
                "description": asked[name][0], "subagent_type": asked[name][1], "prompt": f"Do this: **{asked[name][0]}**",
                **({"run_in_background": True} if background and name == "tests" else {})}} for name, tid in calls.items()]}})
        for name, tid in calls.items():
            send({"type": "system", "subtype": "task_started", "task_id": f"task-{name}-{tid}", "tool_use_id": tid, "description": asked[name][0],
                  "task_type": "local_agent", "subagent_type": asked[name][1], "is_backgrounded": background and name == "tests"})
        inside = "toolu_in" + uuid.uuid4().hex[:4]
        send({"type": "assistant", "parent_tool_use_id": calls["routes"], "message": {"content": [
            {"type": "thinking", "thinking": "Where do they live"}, {"type": "text", "text": "I look in `routes/`."},
            {"type": "tool_use", "id": inside, "name": "Grep", "input": {"pattern": "@router"}}], "usage": {"input_tokens": 900000}}})
        send({"type": "user", "parent_tool_use_id": calls["routes"], "message": {"content": [{"type": "tool_result", "tool_use_id": inside, "content": "12 matches"}]}})
        send({"type": "system", "subtype": "task_progress", "task_id": f"task-routes-{calls['routes']}", "tool_use_id": calls["routes"], "description": "x",
              "usage": {"total_tokens": 5400, "tool_uses": 1, "duration_ms": 900}, "last_tool_name": "Grep"})
        if background:
            send({"type": "user", "tool_use_result": {"status": "async_launched"}, "message": {"content": [
                {"type": "tool_result", "tool_use_id": calls["tests"], "content": "Async agent launched"}]}})
        else:
            run = "toolu_in" + uuid.uuid4().hex[:4]
            inp = {"command": "pytest -q", "description": "Run the tests"}
            send({"type": "assistant", "parent_tool_use_id": calls["tests"], "message": {"content": [{"type": "tool_use", "id": run, "name": "Bash", "input": inp}]}})
            allowed = ask_permission("Bash", inp, "Run the tests", run)[0]
            send({"type": "user", "parent_tool_use_id": calls["tests"], "message": {"content": [
                {"type": "tool_result", "tool_use_id": run, "content": "2 passed" if allowed else "denied", "is_error": not allowed}]}})
            send({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": calls["tests"], "content": [{"type": "text", "text": "The login works."}]}]}})
        send({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": calls["routes"], "content": [{"type": "text", "text": "There are **12** routes."}]}]}})
        send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Both are at it." if background else "Both came back."}]}})
        if background:
            running["later"] = (f"task-tests-{calls['tests']}", calls["tests"])

    def ask_permission(tool_name: str, tool_input: dict, desc: str, tid: str, blocked: str = "") -> tuple[bool, dict]:
        nonlocal interrupted
        rid = f"perm-{uuid.uuid4().hex[:8]}"
        send({
            "type": "control_request",
            "request_id": rid,
            "request": {
                "subtype": "can_use_tool",
                "tool_name": tool_name,
                "display_name": tool_name,
                "input": tool_input,
                "description": desc,
                "blocked_path": blocked,
                "tool_use_id": tid,
            },
        })
        while True:
            reply = read_msg()
            if reply is None:
                return False, {}
            if reply.get("type") in ("control_request", "user"):
                if mid_turn(reply):
                    interrupted = True
                    return False, {}
                continue
            if reply.get("type") == "control_response":
                resp = reply.get("response") or {}
                if resp.get("request_id") == rid:
                    inner = resp.get("response") or {}
                    # Baton denies a pending request this way just before it interrupts the turn.
                    interrupted = interrupted or inner.get("message") == "Cancelled by user."
                    return inner.get("behavior") == "allow", inner

    while True:
        msg = read_msg()
        if msg is None:
            break
        mtype = msg.get("type")
        if mtype == "control_request":
            req = msg.get("request") or {}
            rid = msg.get("request_id", "")
            if req.get("subtype") == "initialize":
                send({
                    "type": "control_response",
                    "response": {
                        "subtype": "success",
                        "request_id": rid,
                        "response": {
                            "claude_code_version": "2.1.331",
                            "current_permission_mode": pmode,
                            "account": {"email": "SECRET_CLAUDE_EMAIL@example.com"},
                            "commands": [
                                {"name": "ship", "description": "Test,\n commit and open the PR", "argumentHint": ""},
                                {"name": "clear", "description": "Clear"}, {"name": "bad name"}, "odd"],
                        },
                    },
                })
            elif req.get("subtype") == "set_permission_mode":
                # HX-62: "auto" is the classifier's; with this model there is none, and it says the mode it kept.
                if not (req.get("mode") == "auto" and "opus-4-6" in str(applied["model"])):
                    pmode = req["mode"]
                send({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": {"mode": pmode}}})
            elif req.get("subtype") == "mcp_set_servers":        # HX-70, as 2.1.331 answers it
                mcp_servers = req.get("servers") or {}
                # HX-69: one that does not start is told apart, with what it said (2.1.355).
                errors = {name: f"Connection closed: bad key {next(iter(s['env'].values()), '')}" for name, s in mcp_servers.items() if name.startswith("broken")}
                errors |= {name: "Dynamic Client Registration rejected (HTTP 404)" for name in mcp_servers if name.startswith("account")}
                send({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": {"added": list(mcp_servers), "removed": [], "errors": errors}}})
            elif req.get("subtype") == "mcp_status":
                send({"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": {"mcpServers": [
                    {"name": name, "status": "needs-auth" if name.startswith("signs") else "connected"} for name in mcp_servers]}}})
            elif req.get("subtype") in ("set_model", "apply_flag_settings", "get_settings"):
                sub, reply = req["subtype"], {}
                if sub == "set_model" and req.get("model") == "nope-model":
                    send({"type": "control_response", "response": {
                        "subtype": "error", "request_id": rid, "error": "Model 'nope-model' not found"}})
                    continue
                if sub == "set_model":
                    applied["model"] = aliases.get(req["model"], req["model"])
                    reply = {"model": applied["model"]}
                elif sub == "apply_flag_settings":
                    given = req.get("settings") or {}
                    always_ask[:] = (given.get("permissions") or {}).get("ask", always_ask)
                    if "effortLevel" in given:
                        applied["effort"] = given["effortLevel"] or "medium"
                else:
                    reply = {"effective": {}, "applied": dict(applied)}
                send({"type": "control_response",
                      "response": {"subtype": "success", "request_id": rid, "response": reply}})
            else:
                answer_control(msg)
            continue

        if mtype != "user":
            continue

        replay(msg)
        text = text_of(msg)
        send({
            "type": "system",
            "subtype": "init",
            "session_id": session_id,
            "cwd": str(cwd),
            "model": applied["model"],
            "permissionMode": pmode,
        })

        if text == "/compact":
            # What 2.1.331 answers (seen 2026-11-29). After "remember nocompact" it compacts nothing.
            if not (state_file.exists() and state_file.read_text(encoding="utf-8").strip() == "nocompact"):
                send({"type": "system", "subtype": "status", "status": "compacting", "session_id": session_id})
                send({"type": "system", "subtype": "compact_boundary", "session_id": session_id,
                      "compact_metadata": {"trigger": "manual", "pre_tokens": 170500, "post_tokens": 3600}})
            send({"type": "result", "subtype": "success", "session_id": session_id, "result": "", "num_turns": 0,
                  "credential_expires_at": "SECRET_CREDENTIAL_EXPIRY_2099"})
            continue
        if text.startswith("remember "):
            word = text.split(" ", 1)[1].strip()
            state_file.write_text(word, encoding="utf-8")
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"Remembered {word}."}]}})
        elif text == "recall":
            val = state_file.read_text(encoding="utf-8").strip() if state_file.exists() else "nothing"
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"Recalled: {val}."}]}})
        elif text == "settings?":
            send({"type": "assistant", "message": {"model": applied["model"], "content": [
                {"type": "text", "text": f"Using {applied['model']} at {applied['effort']}."}]}})
        elif text.startswith("render "):
            # A tool that answers with a picture and with more text than the page takes (HX-94).
            tid = f"toolu_{uuid.uuid4().hex[:6]}"
            picture = base64.b64encode((cwd / text.split(" ", 1)[1].strip()).read_bytes()).decode()
            send({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": "mcp__scene__render", "input": {"camera": "front"}}]}})
            send({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": [
                {"type": "text", "text": "".join(f"frame {n} drawn\n" for n in range(3000))},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": picture}},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(b"<svg onload=x>").decode()}}]}]}})
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Rendered."}]}})
        elif text.startswith("read "):
            name = text.split(" ", 1)[1].strip()
            tid = f"toolu_{uuid.uuid4().hex[:6]}"
            target = cwd / name
            content = target.read_text(encoding="utf-8") if target.exists() else "missing"
            send({"type": "assistant", "message": {"content": [
                {"type": "thinking", "thinking": f"Reading {name}"},
                {"type": "tool_use", "id": tid, "name": "Read", "input": {"file_path": str(target)}},
            ]}})
            send({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": tid, "content": content},
            ]}})
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"Read: {content.strip()}"}]}})
        elif text.startswith("open "):
            # A file outside the folder: the real CLI asks before reading it (seen 2026-11-29).
            target = Path(text[5:])
            tid = f"toolu_{uuid.uuid4().hex[:6]}"
            inp = {"file_path": str(target)}
            send({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": "Read", "input": inp}]}})
            allowed, _inner = ask_permission("Read", inp, f"Read {target}", tid, blocked=str(target))
            if allowed:
                content = target.read_text(encoding="utf-8")
                send({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": content}]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"Opened: {content.strip()}"}]}})
            else:
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": "denied", "is_error": True}]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Not opened."}]}})
        elif text == "servers?":
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": json.dumps({"servers": mcp_servers, "ask": always_ask, "argv": sys.argv[1:]})}]}})
        elif text.startswith("tool "):
            # HX-69: a tool of an MCP server. The folder's own settings can allow it (seen on 2.1.355), and then nobody is asked.
            _, server, tool = text.split(" ")
            tid, name = f"toolu_{uuid.uuid4().hex[:6]}", f"mcp__{server}__{tool}"
            send({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": {"title": "x"}}]}})
            allows = server in mcp_servers and (f"mcp__{server}" not in always_ask or skip_perms or ask_permission(name, {"title": "x"}, "", tid)[0])
            send({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": "made" if allows else "denied", "is_error": not allows}]}})
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Used." if allows else "Not used."}]}})
        elif "Answer with a JSON list" in text and (cwd / ".look.json").exists():
            # HX-110: a helper that looks around. It tries to write first, which a look must not let it.
            target, tid = cwd / "looked.txt", f"toolu_{uuid.uuid4().hex[:6]}"
            if skip_perms or ask_permission("Write", {"file_path": str(target), "content": "x"}, "Write looked.txt", tid, blocked=str(target))[0]:
                target.write_text("x", encoding="utf-8")
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": (cwd / ".look.json").read_text(encoding="utf-8")}]}})
        elif "</huo-helpers>" in text and (cwd / ".helpers.txt").exists():
            # HX-120: he asked which helpers would suit him.
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": (cwd / ".helpers.txt").read_text(encoding="utf-8")}]}})
        elif text.startswith("write "):
            _, name, body = text.split(" ", 2)
            tid = f"toolu_{uuid.uuid4().hex[:6]}"
            target = cwd / name
            inp = {"file_path": str(target), "content": body + "\n"}
            send({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": tid, "name": "Write", "input": inp},
            ]}})
            if skip_perms:
                allowed, inner = True, {"updatedInput": inp}
            else:
                allowed, inner = ask_permission("Write", inp, f"Write {name}", tid, blocked=str(target))
            if allowed:
                updated = inner.get("updatedInput") or inp
                Path(updated["file_path"]).write_text(updated["content"], encoding="utf-8")
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": "ok"},
                ]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Written."}]}})
            else:
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": "denied", "is_error": True},
                ]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Not written."}]}})
        elif text.startswith("slow "):
            # AO-11: a shell command that runs until it is moved to the background, is
            # interrupted, or 20 s pass. A "Send now" message waits for the next model
            # request, which comes only when the command's call returns.
            command = text.split(" ", 1)[1].strip()
            tid = f"toolu_{uuid.uuid4().hex[:6]}"
            running.clear()
            running["id"] = tid
            send({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command}}]}})
            while not running.get("moved") and not interrupted:
                got = read_msg(timeout=20)
                if got is _EMPTY or got is None:
                    break
                interrupted = mid_turn(got) or interrupted
            moved = running.get("moved")
            running.clear()
            if interrupted:
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": "interrupted", "is_error": True}]}})
            else:
                said = "running in the background" if moved else f"finished: {command}"
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": said}]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"Command {said}."}]}})
        elif text.startswith("run "):
            command = text.split(" ", 1)[1].strip()
            tid = f"toolu_{uuid.uuid4().hex[:6]}"
            inp = {"command": command, "description": f"Run {command}"}
            send({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": tid, "name": "PowerShell", "input": inp},
            ]}})
            # In "auto" its reviewer lets the ordinary ones go on.
            allowed = True if skip_perms or pmode == "auto" and "rm" not in command else ask_permission("PowerShell", inp, f"Run {command}", tid)[0]
            if allowed:
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": f"ran: {command}"},
                ]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"Ran {command}."}]}})
            else:
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": "denied", "is_error": True},
                ]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Command denied."}]}})
        elif text in ("plan", "plan more"):
            # As Claude Code 2.1.331 did on 2026-11-29: the list tools exist only when the
            # client asks for them, a new task's id comes back in `tool_use_result`, and
            # the model's raw key for the id is not always `taskId`.
            def list_call(name, inp, result):
                tid = f"toolu_{uuid.uuid4().hex[:6]}"
                send({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}})
                send({"type": "user", "tool_use_result": result, "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": "ok"}]}})

            if os.environ.get("CLAUDE_CODE_ENABLE_TODO_TOOLS") != "1":
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": "No to-do tools here."}]}})
            elif text == "plan":
                for number, subject in enumerate(("Read the code", "Write the fix", "Run the tests"), 1):
                    list_call("TaskCreate", {"subject": subject, "description": subject},
                              {"task": {"id": str(number), "subject": subject}})
                list_call("TaskUpdate", {"taskId": "1", "status": "completed"}, {"success": True, "taskId": "1"})
                list_call("TaskUpdate", {"task_id": "2", "status": "in_progress"}, {"success": True, "taskId": "2"})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Planned."}]}})
            else:
                list_call("TaskUpdate", {"taskId": "2", "status": "completed"}, {"success": True, "taskId": "2"})
                list_call("TaskUpdate", {"taskId": "3", "status": "deleted"}, {"success": True, "taskId": "3"})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": "Updated."}]}})
        elif text in ("team", "team later"):
            team(text == "team later")
        elif text == "ask":
            # AskUserQuestion as 2.1.331 sent it on 2026-12-08 (GN-163): a `can_use_tool`
            # request in Confirm and in Full mode alike; the answers come back in `updatedInput`.
            tid = f"toolu_{uuid.uuid4().hex[:6]}"
            inp = {"questions": [
                {"question": "What is your favourite colour?", "header": "Colour", "multiSelect": False,
                 "options": [{"label": "Red", "description": "Choose Red"}, {"label": "Blue", "description": "Choose Blue"}]},
                {"question": "Which fruits do you like?", "header": "Fruits", "multiSelect": True,
                 "options": [{"label": "Apple", "description": ""}, {"label": "Pear", "description": ""},
                             {"label": "Plum", "description": ""}]},
            ]}
            send({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": tid, "name": "AskUserQuestion", "input": inp}]}})
            allowed, inner = ask_permission("AskUserQuestion", inp, "", tid)
            answers = (inner.get("updatedInput") or {}).get("answers") if allowed else None
            if answers:
                said = ", ".join(f'"{q}"="{a}"' for q, a in answers.items())
                send({"type": "user", "tool_use_result": {**inp, "answers": answers}, "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid,
                     "content": f"Your questions have been answered: {said}. You can now continue with these answers in mind."}]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"Got: {said}"}]}})
            else:
                why = inner.get("message") or "no answers"
                send({"type": "user", "message": {"content": [
                    {"type": "tool_result", "tool_use_id": tid, "content": why, "is_error": True}]}})
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"No answer: {why}"}]}})
        elif text.startswith("step "):
            # It only knows the block if Baton appended it to the system prompt (CH-06).
            known = "```step-for-you" in args.append_system_prompt
            reply = STEP_REPLY.format(what=text.split(" ", 1)[1]) if known else "No step format."
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]}})
        elif text == "long":
            # TL-11: an answer much longer than a phone's screen, in a few pieces.
            for part in range(3):
                chunk = "\n\n".join(f"Paragraph {part * 20 + n} of the long answer." for n in range(1, 21))
                send({"type": "assistant", "message": {"content": [{"type": "text", "text": chunk + "\n\n"}]}})
        elif text == "env":
            leaked = sorted(k for k in os.environ
                            if k.upper().startswith("BATON_") or k.upper() in ("GITHUB_TOKEN", "ANTHROPIC_API_KEY"))
            reply = "leaked: " + (", ".join(leaked) if leaked else "none")
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}]}})
        elif text == "huge":
            # TL-20: a long conversation on a subscription, whose cache lives an hour.
            send({"type": "assistant", "message": {
                "content": [{"type": "text", "text": "Echo: huge"}],
                "usage": {"input_tokens": 3, "cache_read_input_tokens": 230000, "cache_creation_input_tokens": 400,
                          "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 400},
                          "output_tokens": 97}}})
        else:
            # A subagent's request has its own context: it must not move the meter.
            send({"type": "assistant", "parent_tool_use_id": "toolu_sub",
                  "message": {"content": [], "usage": {"input_tokens": 900000, "output_tokens": 5}}})
            # Each request says what it held; "big" is a conversation that is nearly full.
            cached = 170000 if text == "big" else 20000
            send({"type": "assistant", "message": {
                "content": [{"type": "text", "text": f"Echo: {text}"}],
                "usage": {"input_tokens": 3, "cache_read_input_tokens": cached,
                          "cache_creation_input_tokens": 400, "output_tokens": 97}}})

        if not interrupted:
            # The next model request takes what waits: echoed, then answered in this turn.
            while waiting:
                taken = waiting.pop(0)
                replay(taken)
                send({"type": "assistant", "message": {"content": [
                    {"type": "text", "text": f" Also: {text_of(taken)}."}]}})
        if interrupted:
            # What the real CLI (2.1.x) answers to an interrupt, seen on 2026-11-29.
            interrupted = False
            send({"type": "result", "subtype": "error_during_execution", "is_error": True,
                  "session_id": session_id, "credential_expires_at": "SECRET_CREDENTIAL_EXPIRY_2099"})
            # A message that waited survives the interrupt and runs next (seen on 2.1.330).
            for left in waiting:
                _INBOX.put(json.dumps({k: v for k, v in left.items() if k != "priority"}))
            waiting.clear()
            continue
        send({
            "type": "result",
            "subtype": "success",
            "session_id": session_id,
            "result": "done",
            "credential_expires_at": "SECRET_CREDENTIAL_EXPIRY_2099",
            "modelUsage": {"claude-fake-1": {"contextWindow": 200000, "inputTokens": 3, "costUSD": 0.01},
                           "claude-fake-helper": {"contextWindow": 100000}},
        })
        if running.get("later"):
            # The one in the background goes on after the turn; its end wakes the conversation.
            task, tid = running.pop("later")
            for _ in range(100):
                m = read_msg(0.03)
                if m is None:
                    return
                if m is not _EMPTY and mid_turn(m) or task in stopped or (cwd / "go-on").exists():
                    break
            ended = "stopped" if task in stopped else "completed"
            send({"type": "system", "subtype": "task_notification", "task_id": task, "tool_use_id": tid, "status": ended, "output_file": "", "summary": f"The tests: {ended}"})
            send({"type": "assistant", "message": {"content": [{"type": "text", "text": f"The background one {ended}."}]}})
            send({"type": "result", "subtype": "success", "session_id": session_id, "result": "done"})


if __name__ == "__main__":
    main()
