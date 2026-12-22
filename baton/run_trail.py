"""AO-10: what a task's run was allowed, and what its agent did. Advisory only.

Allowed: when an agent run starts, the runner stores on the task (`Task.allowed`) the
permission mode its command line asks for (and those flags), where it runs (this
computer, a work folder or the Docker sandbox), the hosts its network is limited to
(sandbox runs; `None` = not limited) and whether agent-guard's PreToolUse hook is
installed for that agent. A later run of the same task (a fix round, the approved
plan's run) replaces it: the page tells what the latest run had.

Did: `journals/<task id>.jsonl` in Baton's data folder, one JSON line per tool call
the agent made. On this computer Claude Code and Codex get `BATON_JOURNAL` and
`BATON_JOURNAL_ROOT` in their environment and agent-guard's hook writes the lines
itself (`agent_guard.journal_call`). Where no hook line arrived during a run (the
Docker sandbox, Gemini, a hook that is not installed) Claude Code's and Gemini's
stream-json output is read after the run and classified the same way. Codex,
OpenCode and local AI runs without the hook leave the journal empty: "not recorded".

Each line keeps the tool, its kinds (`agent_guard.JOURNAL_KINDS`) and one path or
host, never a whole command; the hook scrubs it and this module scrubs it again on
reading. Nothing here stops or changes a run: the agent can write to the journal
too, so it is a record to read, not evidence to trust blindly.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Iterable

from . import agent_guard, secret_scrub

_log = logging.getLogger(__name__)

JOURNALS = "journals"
STREAM_AGENTS = ("claude-code", "gemini")
READ_LIMIT = 8 * 2**20
_FULL_FLAGS = {"--dangerously-skip-permissions", "--dangerously-bypass-approvals-and-sandbox"}
_VALUE_FLAGS = {"--permission-mode", "-s", "--sandbox", "--agent"}
_SHOWN_FLAGS = _FULL_FLAGS | {"--search", "--auto", "--skip-git-repo-check"}
# Gemini (agy) tool names -> the Claude Code tool whose input shape they share.
_GEMINI_TOOLS = {
    "read_file": "Read", "read_many_files": "Read", "write_file": "Write", "replace": "Edit", "edit": "Edit",
    "edit_file": "Edit", "run_command": "Bash", "run_shell_command": "Bash", "shell": "Bash",
    "web_fetch": "WebFetch",
}
WHERE = ("host", "folder", "sandbox")


def journal_path(data_dir: Path, task_id: str) -> Path:
    return Path(data_dir) / JOURNALS / f"{task_id}.jsonl"


def hook_env(journal: Path, root: Path) -> dict[str, str]:
    """What the agent's process gets so agent-guard's hook journals its calls."""
    try:
        journal.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _log.warning("Could not create the journal folder (%s)", type(exc).__name__)
    return {agent_guard.JOURNAL_ENV: str(journal), agent_guard.JOURNAL_ROOT_ENV: str(root)}


# ------------------------------------------------------------------- allowed

def permission_flags(cmd: Iterable[str]) -> list[str]:
    """The permission flags of an agent's command line, with their values."""
    out: list[str] = []
    args = [str(a) for a in cmd]
    for i, a in enumerate(args):
        if a in _SHOWN_FLAGS:
            out.append(a)
        elif a in _VALUE_FLAGS and i + 1 < len(args):
            out.append(f"{a} {args[i + 1]}")
        elif a == "-c" and i + 1 < len(args) and args[i + 1].startswith("sandbox_mode="):
            out.append(f"-c {args[i + 1]}")
    return out


def permission_mode(agent: str, cmd: Iterable[str]) -> str:
    """full, auto, sandboxed, read-only or limited (OpenCode's deny-first agent)."""
    args = [str(a) for a in cmd]
    if _FULL_FLAGS & set(args):
        return "full"
    joined = " ".join(args)
    if ("--permission-mode plan" in joined or "-s read-only" in joined or "--sandbox read-only" in joined
            or 'sandbox_mode="read-only"' in joined):
        return "read-only"
    if "--permission-mode auto" in joined:
        return "auto"
    if "-s workspace-write" in joined or "--sandbox workspace-write" in joined:
        return "sandboxed"
    return "limited" if agent in ("opencode", "local") else "default"


def guard_installed(agent: str, user_home: Path | None = None) -> bool:
    """Whether agent-guard's PreToolUse hook is in this user's Claude Code or Codex settings."""
    home = Path(user_home) if user_home is not None else Path.home()
    files = {"claude-code": home / ".claude" / "settings.json", "codex": home / ".codex" / "hooks.json"}
    path = files.get(agent)
    if path is None:
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        groups = data.get("hooks", {}).get("PreToolUse", []) if isinstance(data, dict) else []
        return any(agent_guard._is_guard_group(g) for g in groups)
    except (OSError, ValueError, AttributeError):
        return False


def allowed(agent: str, cmd: Iterable[str], *, where: str, guard: bool,
            network: Iterable[str] | None = None) -> dict[str, Any]:
    cmd = list(cmd)
    return {
        "mode": permission_mode(agent, cmd), "flags": permission_flags(cmd),
        "where": where if where in WHERE else "host", "guard": bool(guard),
        "network": None if network is None else [str(h)[:100] for h in network][:20],
    }


# ---------------------------------------------------------------------- did

def count(path: Path) -> int:
    """Lines in a journal (0 when there is none)."""
    try:
        with open(path, "rb") as f:
            return sum(chunk.count(b"\n") for chunk in iter(lambda: f.read(65536), b""))
    except OSError:
        return 0


def _events(output: str) -> Iterable[dict]:
    for raw in output.splitlines():
        line = raw.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            yield ev


def stream_calls(agent: str, output: str) -> list[dict]:
    """The tool calls in a Claude Code or agy stream-json run, as hook payloads."""
    calls: list[dict] = []
    seen: set[str] = set()
    for ev in _events(output):
        if agent == "claude-code" and ev.get("type") == "assistant":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            for block in msg.get("content") or []:
                if not (isinstance(block, dict) and block.get("type") == "tool_use"):
                    continue
                ident = str(block.get("id") or "")
                if ident and ident in seen:
                    continue
                seen.add(ident)
                ti = block.get("input") if isinstance(block.get("input"), dict) else {}
                calls.append({"tool_name": str(block.get("name") or "tool"), "tool_input": ti})
        elif agent == "gemini" and ev.get("event") == "step_update" and isinstance(ev.get("step_update"), dict):
            tool = ev["step_update"].get("tool_call")
            if not isinstance(tool, dict):
                continue
            ident = str(tool.get("id") or "")
            if (ident and ident in seen) or (not ident and str(tool.get("status") or "").lower() in (
                    "running", "in_progress", "pending")):
                continue                    # as in run_record: a step without an id counts when it ends
            seen.add(ident)
            name = str(tool.get("name") or "tool")
            args = tool.get("arguments") if isinstance(tool.get("arguments"), dict) else {}
            ti = dict(args)
            if "command" in tool and "command" not in ti:
                ti["command"] = tool["command"]
            for key in ("absolute_path", "path"):
                if key in ti and "file_path" not in ti:
                    ti["file_path"] = ti[key]
            calls.append({"tool_name": _GEMINI_TOOLS.get(name, name), "tool_input": ti})
    return calls


def from_stream(path: Path, agent: str, output: str, root: str) -> int:
    """Journal a run's tool calls from its stream after the run. Returns how many lines it wrote.

    A file the run wrote exists by now, so a Write is read as a new file (only Edit
    counts as a test file edited): the stream cannot tell what was there before."""
    if agent not in STREAM_AGENTS:
        return 0
    lines = []
    for call in stream_calls(agent, output):
        call["cwd"] = root
        record = agent_guard.journal_record(agent, call, root, exists=lambda _p: False)
        if record is not None:
            record["src"] = "stream"
            lines.append(json.dumps(record, ensure_ascii=False) + "\n")
    if not lines:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.writelines(lines)
    return len(lines)


def read(path: Path) -> list[dict]:
    """A journal's lines (its last READ_LIMIT bytes), each `what` scrubbed again."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > READ_LIMIT:
                f.seek(size - READ_LIMIT)
                f.readline()                 # the first line may be cut
            text = f.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for ev in _events(text):
        kinds = ev.get("kinds")
        rec = {"tool": str(ev.get("tool") or "")[:40],
               "kinds": [k for k in kinds if k in agent_guard.JOURNAL_KINDS] if isinstance(kinds, list) else []}
        if ev.get("what"):
            rec["what"] = secret_scrub.scrub(str(ev["what"]))[:agent_guard.JOURNAL_WHAT]
        # HX-07: when it was, for the replay. A line read from the stream has the end of the run.
        if isinstance(ev.get("ts"), (int, float)) and not isinstance(ev["ts"], bool):
            rec["ts"] = ev["ts"]
        if ev.get("src") == "stream":
            rec["src"] = "stream"
        out.append(rec)
    return out


def summary(records: list[dict]) -> dict[str, Any]:
    """{"calls": n, "kinds": {kind: n}, "examples": {kind: first path or host}}."""
    kinds: dict[str, int] = {}
    examples: dict[str, str] = {}
    for rec in records:
        for kind in rec.get("kinds") or ():
            kinds[kind] = kinds.get(kind, 0) + 1
            if rec.get("what") and kind not in examples:
                examples[kind] = rec["what"]
    # The most frequent first; a tie keeps the order of agent_guard.JOURNAL_KINDS.
    rank = {k: i for i, k in enumerate(agent_guard.JOURNAL_KINDS)}
    ordered = {k: kinds[k] for k in sorted(kinds, key=lambda k: (-kinds[k], rank.get(k, 99)))}
    return {"calls": len(records), "kinds": ordered, "examples": {k: examples[k] for k in ordered if k in examples}}


def _kind_key(kind: str) -> str:
    return "trail_network_kind" if kind == "network" else f"trail_{kind}"


def view(allowed_: dict | None, records: list[dict] | None, t: dict) -> dict[str, str] | None:
    """The task page's line and its tooltip, or None when the task has no record (an older task)."""
    if not allowed_ and not records:
        return None
    parts = []
    if allowed_:
        bits = [t.get(f"trail_mode_{allowed_.get('mode')}", str(allowed_.get("mode") or "")),
                t.get(f"trail_where_{allowed_.get('where')}", str(allowed_.get("where") or ""))]
        hosts = allowed_.get("network")
        if hosts is not None:
            bits.append(t["trail_network"] % len(hosts))
        bits.append(t["trail_guard_on"] if allowed_.get("guard") else t["trail_guard_off"])
        parts.append(t["trail_allowed"] % ", ".join(b for b in bits if b))
    s = summary(records or [])
    if s["calls"]:
        did = [t["trail_call"] if s["calls"] == 1 else t["trail_calls"] % s["calls"]]
        did += [t[_kind_key(k)] % n for k, n in s["kinds"].items()]
        parts.append(t["trail_did"] % ", ".join(did))
    else:
        parts.append(t["trail_did"] % t["trail_not_recorded"])
    tip = []
    if allowed_:
        if allowed_.get("flags"):
            tip.append(" ".join(allowed_["flags"]))
        if allowed_.get("network"):
            tip.append(t["trail_hosts"] % ", ".join(allowed_["network"]))
    tip += [f"{t[_kind_key(k)] % n}: {s['examples'][k]}" for k, n in s["kinds"].items() if k in s["examples"]]
    tip.append(t["trail_help"])
    return {"text": " · ".join(parts), "title": "\n".join(tip)}
