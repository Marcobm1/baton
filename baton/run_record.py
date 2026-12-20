"""AO-05: what each local task cost, written once when it ends (`task_runs`).

One row per task: agent, model, effort, the wait in the queue, the task's run time, the
time its agent processes ran, and what the agent's own log says (API time, turns, tool
calls by kind, the share of tool calls its subagents made, tokens, the API-equivalent
cost). A value Baton could not read is NULL, "unknown", never a guess: a Codex,
OpenCode or local-AI log gives unknown for every log field; the times Baton measures
itself (wait, run, agent) are always known.

What the logs give (checked against `tests/stream_lines/`):

* Claude Code `stream-json`: each `result` event carries `num_turns` and
  `duration_ms` for that answer only (they add up), while `total_cost_usd` and
  `duration_api_ms` count from the start of the session (the largest one is the total).
  A fix round is a new session, so totals are taken per `session_id` and then added.
  Tool calls are the distinct `tool_use` ids in `assistant` events; one with a
  `parent_tool_use_id` was made inside a subagent. Tokens come from each message's
  `usage` (the same message id repeats once per content block: its last one counts).
* agy (Gemini) `stream-json`: tool steps in `step_update` events and the token `usage`
  of its `result` event; it reports no turns, API time or cost.

Quota: the agent's 5-hour and weekly windows are read (`quotas.all_windows`) when the
task starts and when it ends, and the difference is stored in percentage points. It is
unknown when either reading is missing, when no newer reading arrived during the run,
or when the window reset meanwhile. The provider's window is shared with everything
else that uses that account, so the share is marked "shared" when another task of the
same provider ran at the same time (chats are not seen; see docs/agents-plan.md#ao-05).
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .db import connect

QUOTA_KINDS = ("5h", "week")
# Codex works out `resets_at` from "resets in N seconds", so two readings of one window
# can differ by a few seconds; a reset moves it by hours.
_SAME_WINDOW_S = 300

_COLUMNS = (
    "task_id", "agent", "model", "effort", "repo", "status", "created_at", "started_at",
    "finished_at", "wait_s", "run_s", "agent_s", "agent_runs", "api_s", "turns", "tool_calls",
    "tools", "subagents", "subagent_share", "tokens_in", "tokens_out", "tokens_cache",
    "cost_usd", "quota_provider", "quota_5h", "quota_week", "shared", "recorded_at",
)


@dataclass
class LogStats:
    """What one agent log says. None = the log does not tell."""
    api_s: float | None = None
    turns: int | None = None
    tools: dict[str, int] | None = None        # tool name -> calls (None: not readable)
    sub_tools: int | None = None               # of those, made inside a subagent
    subagents: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    tokens_cache: int | None = None
    cost_usd: float | None = None

    def add(self, other: "LogStats") -> None:
        """Another run of the same task (a fix round): known values add up."""
        for name in ("api_s", "turns", "sub_tools", "subagents", "tokens_in", "tokens_out",
                     "tokens_cache", "cost_usd"):
            setattr(self, name, _plus(getattr(self, name), getattr(other, name)))
        if other.tools is not None:
            merged = dict(self.tools or {})
            for name, n in other.tools.items():
                merged[name] = merged.get(name, 0) + n
            self.tools = merged


def _plus(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return a + b


def _num(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value >= 0 else None


def _events(log: str, key: str) -> Iterable[dict]:
    for raw in log.splitlines():
        line = raw.strip()
        if not line.startswith("{") or f'"{key}"' not in line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            yield ev


def claude_stats(log: str) -> LogStats:
    """Claude Code's `--output-format stream-json --verbose` lines (see the module notes)."""
    stats = LogStats()
    sessions: dict[str, dict[str, float]] = {}
    tools: dict[str, str] = {}              # tool_use id -> name
    sub: set[str] = set()                   # ids made inside a subagent
    usage: dict[str, dict] = {}             # message id -> its last usage
    seen = False
    for ev in _events(log, "type"):
        kind = ev.get("type")
        if kind == "system" and ev.get("subtype") == "init":
            seen = True
        elif kind == "assistant":
            seen = True
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("id"):
                    tid = str(block["id"])
                    tools[tid] = str(block.get("name") or "tool")[:60]
                    if ev.get("parent_tool_use_id"):
                        sub.add(tid)
            if isinstance(msg.get("usage"), dict) and msg.get("id"):
                usage[str(msg["id"])] = msg["usage"]
        elif kind == "result":
            seen = True
            s = sessions.setdefault(str(ev.get("session_id") or ""), {})
            for key, how in (("total_cost_usd", max), ("duration_api_ms", max), ("num_turns", _plus)):
                value = _num(ev.get(key))
                if value is not None:
                    s[key] = how(s.get(key, 0.0), value) if key in s else value
            spawned = _num((ev.get("subagent_stats") or {}).get("spawned")
                           if isinstance(ev.get("subagent_stats"), dict) else None)
            if spawned is not None:
                s["spawned"] = max(s.get("spawned", 0.0), spawned)
    if not seen:
        return stats

    def total(key: str) -> float | None:
        values = [s[key] for s in sessions.values() if key in s]
        return sum(values) if values else None

    cost, api, turns, spawned = (total(k) for k in ("total_cost_usd", "duration_api_ms", "num_turns", "spawned"))
    stats.cost_usd = None if cost is None else round(cost, 6)
    stats.api_s = None if api is None else round(api / 1000, 1)
    stats.turns = None if turns is None else int(turns)
    stats.subagents = None if spawned is None else int(spawned)
    counts: dict[str, int] = {}
    for name in tools.values():
        counts[name] = counts.get(name, 0) + 1
    stats.tools, stats.sub_tools = counts, len(sub)
    if usage:
        def tok(*keys: str) -> int:
            return sum(int(_num(u.get(k)) or 0) for u in usage.values() for k in keys)
        stats.tokens_in = tok("input_tokens", "cache_creation_input_tokens")
        stats.tokens_out = tok("output_tokens")
        stats.tokens_cache = tok("cache_read_input_tokens")
    return stats


def _gemini_tool(step: dict) -> tuple[str, str] | None:
    tool = step.get("tool_call") or step.get("tool") or step.get("tool_name")
    if not tool:
        return None
    if isinstance(tool, str):
        name, payload = tool, step
    elif isinstance(tool, dict):
        name = str(tool.get("name") or tool.get("tool_name") or step.get("tool_name") or "tool")
        payload = tool
    else:
        return None
    ident = str(payload.get("id") or payload.get("call_id") or step.get("tool_call_id") or step.get("id") or "")
    if not ident and str(payload.get("status") or step.get("status") or "").lower() in (
            "running", "in_progress", "pending"):
        return None                         # without an id, count a step once, when it ends
    return name[:60], ident


def gemini_stats(log: str) -> LogStats:
    """agy's `--output-format stream-json` lines: tool steps and the result's token usage."""
    stats = LogStats()
    counts: dict[str, int] = {}
    ids: set[str] = set()
    seen = False
    usage: dict | None = None
    for ev in _events(log, "event"):
        kind = ev.get("event")
        if kind in ("init", "step_update", "result"):
            seen = True
        if kind == "step_update" and isinstance(ev.get("step_update"), dict):
            tool = _gemini_tool(ev["step_update"])
            if tool is None or (tool[1] and tool[1] in ids):
                continue
            if tool[1]:
                ids.add(tool[1])
            counts[tool[0]] = counts.get(tool[0], 0) + 1
        elif kind == "result" and isinstance(ev.get("result"), dict):
            if isinstance(ev["result"].get("usage"), dict):
                usage = ev["result"]["usage"]
    if not seen:
        return stats
    stats.tools, stats.sub_tools = counts, None
    if usage is not None:
        def tok(*keys: str) -> int | None:
            for key in keys:
                value = _num(usage.get(key))
                if value is not None:
                    return int(value)
            return None
        # As in usage.record_gemini: the input count leaves out the cached input.
        stats.tokens_in = tok("input_tokens", "inputTokens")
        out, think = tok("output_tokens", "outputTokens"), tok("thinking_tokens", "thoughtTokens")
        stats.tokens_out = _plus(out, think)
        stats.tokens_cache = tok("cache_read_tokens", "cachedReadTokens")
    return stats


def log_stats(agent: str, log: str) -> LogStats:
    """One agent run's output. Agents whose log Baton cannot read give all unknown."""
    if agent == "claude-code":
        return claude_stats(log)
    if agent == "gemini":
        return gemini_stats(log)
    return LogStats()


@dataclass
class Tally:
    """Everything one task's agent runs added up while it ran (kept by the runner)."""
    started: float = field(default_factory=time.time)
    quota_start: dict[str, dict] = field(default_factory=dict)
    agent_s: float = 0.0
    agent_runs: int = 0
    log: LogStats | None = None

    def ran(self, seconds: float) -> None:
        self.agent_s += max(0.0, seconds)
        self.agent_runs += 1

    def read(self, agent: str, output: str) -> None:
        stats = log_stats(agent, output)
        if self.log is None:
            self.log = stats
        else:
            self.log.add(stats)


# ----------------------------------------------------------------------- quota

def quota_provider(agent: str, model: str = "") -> str:
    """The Quotas page provider whose windows this agent uses ("" = none to read)."""
    if agent == "opencode":
        return "opencode" if (model or "").startswith("opencode-go/") else ""
    return {"claude-code": "claude", "codex": "codex", "gemini": "gemini"}.get(agent, "")


def quota_snapshot(windows: list[dict], provider: str) -> dict[str, dict]:
    """The provider's 5-hour and weekly readings: {kind: {"used", "resets_at", "seen_at"}}."""
    if not provider:
        return {}
    out = {}
    for v in windows or []:
        if v.get("provider") == provider and v.get("kind") in QUOTA_KINDS and not v.get("expired_reading"):
            out[v["kind"]] = {"used": v.get("used"), "resets_at": v.get("resets_at"), "seen_at": v.get("seen_at")}
    return out


def quota_delta(start: dict | None, end: dict | None) -> float | None:
    """Percentage points of one window used between two readings (None = cannot tell)."""
    if not start or not end:
        return None
    used0, used1 = _num(start.get("used")), _num(end.get("used"))
    seen0, seen1 = _num(start.get("seen_at")), _num(end.get("seen_at"))
    if used0 is None or used1 is None or seen0 is None or seen1 is None or seen1 <= seen0:
        return None                          # no newer reading arrived while it ran
    r0, r1 = start.get("resets_at"), end.get("resets_at")
    if r0 is None or r1 is None or abs(float(r1) - float(r0)) > _SAME_WINDOW_S:
        return None                          # the window reset meanwhile (or has no end)
    if used1 < used0:
        return None
    return round(used1 - used0, 1)


# ----------------------------------------------------------------------- store

def build(task: Any, tally: Tally | None, quota_end: dict[str, dict]) -> dict[str, Any]:
    """The row for a task that just ended (`task` is a `task_store.Task`)."""
    tally = tally or Tally(started=task.started_at or time.time())
    stats = tally.log or LogStats()
    started, finished = task.started_at, task.finished_at or time.time()
    tool_calls = None if stats.tools is None else sum(stats.tools.values())
    share = None
    if tool_calls and stats.sub_tools is not None:
        share = round(stats.sub_tools / tool_calls, 3)
    elif tool_calls == 0 and stats.sub_tools is not None:
        share = 0.0
    row = {
        "task_id": task.id, "agent": task.agent, "model": task.model or "", "effort": task.effort or "",
        "repo": task.repo, "status": task.status, "created_at": task.created_at,
        "started_at": started, "finished_at": finished,
        "wait_s": None if started is None else round(max(0.0, started - task.created_at), 1),
        "run_s": None if started is None else round(max(0.0, finished - started), 1),
        "agent_s": round(tally.agent_s, 1) if tally.agent_runs else None,
        "agent_runs": tally.agent_runs,
        "api_s": stats.api_s, "turns": stats.turns, "tool_calls": tool_calls,
        "tools": stats.tools, "subagents": stats.subagents, "subagent_share": share,
        "tokens_in": stats.tokens_in, "tokens_out": stats.tokens_out, "tokens_cache": stats.tokens_cache,
        "cost_usd": stats.cost_usd, "quota_provider": quota_provider(task.agent, task.model),
        "shared": False, "recorded_at": time.time(),
    }
    for kind in QUOTA_KINDS:
        row[f"quota_{kind}"] = quota_delta(tally.quota_start.get(kind), quota_end.get(kind))
    return row


def write(data_dir: Path, row: dict[str, Any], *, overlapping_now: bool = False) -> bool:
    """Store a task's record once (a second write of the same task is ignored).

    `shared` is set when another task of the same provider is still running
    (`overlapping_now`) or a stored record of one overlaps this one in time; that
    record is then marked shared as well (only that flag of it changes)."""
    row = dict(row)
    shared = bool(overlapping_now)
    with connect(data_dir) as conn:
        if conn.execute("SELECT 1 FROM task_runs WHERE task_id = ?", (row["task_id"],)).fetchone():
            return False
        if row.get("quota_provider") and row.get("started_at") is not None:
            # The earlier record's share held this task's work too: both are shared.
            cur = conn.execute(
                "UPDATE task_runs SET shared = 1 WHERE quota_provider = ? AND task_id != ? "
                "AND started_at < ? AND finished_at > ?",
                (row["quota_provider"], row["task_id"], row["finished_at"], row["started_at"]))
            shared = shared or cur.rowcount > 0
        row["shared"] = 1 if shared else 0
        row["tools"] = "" if row.get("tools") is None else json.dumps(row["tools"], sort_keys=True)
        cols = ", ".join(_COLUMNS)
        marks = ", ".join("?" for _ in _COLUMNS)
        cur = conn.execute(f"INSERT OR IGNORE INTO task_runs({cols}) VALUES ({marks})",
                           tuple(row.get(c) for c in _COLUMNS))
        return cur.rowcount == 1


def _row(r) -> dict[str, Any]:
    out = dict(r)
    try:
        out["tools"] = json.loads(out["tools"]) if out.get("tools") else None
    except ValueError:
        out["tools"] = None
    out["shared"] = bool(out.get("shared"))
    return out


def get(data_dir: Path, task_id: str) -> dict[str, Any] | None:
    with connect(data_dir) as conn:
        r = conn.execute("SELECT * FROM task_runs WHERE task_id = ?", (task_id,)).fetchone()
    return _row(r) if r else None


def line(record: dict | None, t: dict) -> str:
    """The task page's one line: "12m · 41 tool calls · about 4 % of the 5-hour window"."""
    if not record:
        return ""
    from .task_card import short_duration

    parts = []
    if record.get("run_s") is not None:
        parts.append(short_duration(record["run_s"]))
    calls = record.get("tool_calls")
    if calls is not None:
        parts.append(t["rr_tool_call"] if calls == 1 else t["rr_tool_calls"] % calls)
    q = record.get("quota_5h")
    if q is not None:
        text = t["rr_quota_under"] if q < 1 else t["rr_quota_about"] % _pct(q)
        parts.append(text + (" " + t["rr_shared"] if record.get("shared") else ""))
    return " · ".join(parts)


def _pct(value: float) -> str:
    return str(int(round(value))) if value >= 1 else f"{value:.1f}"


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def _known(runs: list[dict], key: str, *, solo: bool = False) -> list[float]:
    """The measured values of one field (`solo`: leave out the shared ones)."""
    return [r[key] for r in runs if r.get(key) is not None and not (solo and r.get("shared"))]


def by_agent(data_dir: Path, limit: int = 2000) -> list[dict[str, Any]]:
    """Ranking's table: one row per agent and model, over the latest `limit` records.

    Each median uses only the measured values and says how many there were; a quota
    share marked shared is left out of the quota median (it may hold other work)."""
    with connect(data_dir) as conn:
        rows = [_row(r) for r in conn.execute(
            "SELECT * FROM task_runs ORDER BY finished_at DESC LIMIT ?", (limit,))]
    groups: dict[tuple[str, str], list[dict]] = {}
    for r in rows:
        groups.setdefault((r["agent"], r["model"]), []).append(r)
    out = []
    for (agent, model), runs in groups.items():
        run_s, calls, turns = _known(runs, "run_s"), _known(runs, "tool_calls"), _known(runs, "turns")
        q5 = _known(runs, "quota_5h", solo=True)
        out.append({
            "agent": agent, "model": model, "runs": len(runs),
            "run_s": _median(run_s), "run_n": len(run_s),
            "tool_calls": _median(calls), "tool_calls_n": len(calls),
            "turns": _median(turns), "turns_n": len(turns),
            "quota_5h": _median(q5), "quota_5h_n": len(q5),
            "shared_n": sum(1 for r in runs if r.get("shared")),
        })
    out.sort(key=lambda g: (-g["runs"], g["agent"], g["model"]))
    return out
