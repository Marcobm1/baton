"""GN-228: notice when a task's agent opens subagents.

Marco's decision (2026-12-14): a task may open as many subagents as it needs, but Huo
tells him on Telegram when it does, because they spend quota fast (task RV-04 opened 7
Opus subagents at once and, with one more task, used up the whole 5-hour Claude window
in about 70 minutes). It is a notice only: nothing here blocks, pauses or cancels a task,
or changes its agent or model.

This is the one place that reads subagents from an agent's output:

* Claude Code: task runs print `--output-format stream-json --verbose` (`CLAUDE_STREAM_FLAGS`).
  A subagent starts with a `tool_use` block named "Agent" (older CLIs: "Task"); Claude also
  prints `system/task_started` for it, and the subagent's own messages carry its
  `parent_tool_use_id`. It ends with its `tool_result` (a foreground subagent) or with
  `system/task_updated` / `system/task_notification` and a final status (a background one,
  whose `tool_result` only says "Async agent launched"). Real lines: `tests/stream_lines/claude_subagents.jsonl`.
* Codex: TODO. `codex exec` prints plain text; nothing in it marks a subagent. Read them
  here if Codex tasks move to `codex exec --json` and Codex prints its subagent items there.
* Gemini (agy stream-json): TODO. No subagent event in the real task logs on Marco's PC
  (their only background tool, `manage_task`, runs shell commands); add it here when agy
  shows one.
* OpenCode: none to read. Baton's `baton` agent denies its `subagent` tool (`agents.ALWAYS_DENIED`).
* Local AI: none (Codex with a local model).

`Watch` follows one run (fed by `codex_turns.LogFollower`), keeps `Task.subagents` up to date
and asks for at most two notices per task: when the first subagent opens, and once more when
the number running at once grows past the threshold (Settings > Notifications, default 3).
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Callable

from .notify_preferences import SUBAGENT_THRESHOLD

log = logging.getLogger(__name__)

CLAUDE_STREAM_FLAGS = ("--output-format", "stream-json", "--verbose")
DEFAULT_THRESHOLD = SUBAGENT_THRESHOLD     # Settings > Notifications can change it
MIN_THRESHOLD, MAX_THRESHOLD = 1, 50
# The first notice waits GROUP_S after the first subagent opens, so subagents opened together
# are counted together, and up to GRACE_S while a model is unknown (its first message names it).
GROUP_S = 5.0
GRACE_S = 15.0
_AGENT_TOOLS = frozenset({"Agent", "Task"})
_ENDED = frozenset({"completed", "failed", "killed", "cancelled", "canceled", "error", "stopped"})
_UNKNOWN_MODELS = frozenset({"", "<synthetic>"})
PROVIDER = {"claude-code": "claude", "codex": "codex", "gemini": "gemini", "opencode": "opencode"}


def detects(agent: str) -> bool:
    """Whether Baton can see this agent's subagents in its task output (see the module notes)."""
    return agent == "claude-code"


def claude_stream_cmd(cmd: list[str]) -> list[str]:
    """A Claude Code task command that prints stream-json, so its subagents can be read."""
    if "--output-format" in cmd:
        return list(cmd)
    return [*cmd, *CLAUDE_STREAM_FLAGS]


def _event(line: str) -> dict | None:
    text = line.strip()
    if not text.startswith("{") or '"type"' not in text:
        return None
    try:
        event = json.loads(text)
    except ValueError:
        return None
    return event if isinstance(event, dict) else None


class Tracker:
    """Counts the subagents one run opens, from its output lines (Claude Code's stream-json)."""

    def __init__(self) -> None:
        self.opened: dict[str, str] = {}      # tool_use id -> model ("" unknown), every one seen
        self.running: dict[str, str] = {}     # those still running
        self.peak = 0
        self._background: set[str] = set()
        self._ended: set[str] = set()
        self._task_ids: dict[str, str] = {}   # Claude's task_id -> tool_use id

    def feed(self, line: str) -> bool:
        """Read one output line. Returns False (the `LogFollower` counter protocol: never a cap)."""
        event = _event(line)
        if event is not None:
            try:
                self._claude(event)
            except (AttributeError, TypeError, ValueError) as exc:
                log.warning("Could not read a subagent line (%s)", type(exc).__name__)
        return False

    def _open(self, tid: str, model: str = "", *, exact: bool = False) -> None:
        """`exact`: the model a subagent's own message names ("claude-opus-5"), which wins
        over the alias its Agent call asked for ("opus")."""
        if not tid or tid in self._ended:
            return
        model = "" if model in _UNKNOWN_MODELS else model
        if tid not in self.opened or (model and (exact or not self.opened[tid])):
            self.opened[tid] = model or self.opened.get(tid, "")
        self.running[tid] = self.opened[tid]
        self.peak = max(self.peak, len(self.running))

    def _close(self, tid: str | None) -> None:
        if tid:
            self.running.pop(tid, None)
            self._ended.add(tid)

    def _claude(self, ev: dict) -> None:
        kind = ev.get("type")
        parent = ev.get("parent_tool_use_id")
        if kind == "assistant":
            message = ev.get("message") or {}
            if parent:
                self._open(str(parent), str(message.get("model") or ""), exact=True)   # a subagent's own message
            for block in message.get("content") or []:
                if (isinstance(block, dict) and block.get("type") == "tool_use"
                        and block.get("name") in _AGENT_TOOLS):
                    self._open(str(block.get("id") or ""), str((block.get("input") or {}).get("model") or ""))
        elif kind == "user":
            if parent:
                self._open(str(parent))
            content = (ev.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    continue
                tid = str(block.get("tool_use_id") or "")
                if tid not in self.running or tid in self._background:
                    continue
                if "Async agent launched" in json.dumps(block.get("content"))[:400]:
                    self._background.add(tid)          # it goes on in the background
                else:
                    self._close(tid)                   # a foreground subagent answered
        elif kind == "system":
            sub = ev.get("subtype")
            if sub == "task_started" and (ev.get("task_type") == "local_agent" or ev.get("subagent_type")):
                tid = str(ev.get("tool_use_id") or "")
                self._task_ids[str(ev.get("task_id") or "")] = tid
                if ev.get("is_backgrounded"):
                    self._background.add(tid)
                self._open(tid)
            elif sub == "task_updated":
                if str((ev.get("patch") or {}).get("status") or "") in _ENDED:
                    self._close(self._task_ids.get(str(ev.get("task_id") or "")))
            elif sub == "task_notification" and str(ev.get("status") or "") in _ENDED:
                self._close(str(ev.get("tool_use_id") or "") or self._task_ids.get(str(ev.get("task_id") or "")))

    def finish(self) -> None:
        """The agent exited: none of its subagents runs any more."""
        for tid in list(self.running):
            self._close(tid)


def _models(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for model in values:
        out[model] = out.get(model, 0) + 1
    return out


def due(record: dict, threshold: int) -> str:
    """Which notice the task's record calls for now: "first", "threshold" or ""."""
    sent = record.get("notified") or []
    if record.get("opened") and "first" not in sent:
        return "first"
    if "first" in sent and "threshold" not in sent and int(record.get("running") or 0) > threshold:
        return "threshold"
    return ""


def mark_sent(record: dict, kind: str, threshold: int) -> dict:
    """The record after a notice of `kind`. A first notice that already counted more than
    `threshold` running also stands for the threshold notice: one message is enough."""
    sent = list(record.get("notified") or [])
    sent.append(kind)
    if kind == "first" and int(record.get("running") or 0) > threshold:
        sent.append("threshold")
    return {**record, "notified": sent}


def quota_reading(agent: str, windows: list[dict]) -> dict[str, dict]:
    """The agent's 5-hour and weekly windows as the Quotas page reads them ({} when unread)."""
    provider = PROVIDER.get(agent)
    return {v["kind"]: v for v in windows or []
            if v.get("provider") == provider and v.get("kind") in ("5h", "week")}


class Watch:
    """Follows one agent run of a task: keeps `task.subagents` and asks for its notices.

    `save(task)` stores it, `notify(task, kind, record)` sends a notice and
    `threshold()` reads the owner's setting; any of them failing is logged and the
    run goes on. Several runs of one task (a fix round) add up: the record and the
    notices sent are per task."""

    def __init__(self, task: Any, *, save: Callable[[Any], None],
                 notify: Callable[[Any, str, dict], None], threshold: Callable[[], int],
                 clock: Callable[[], float] = time.monotonic, grace: float = GRACE_S) -> None:
        self.task = task
        self.tracker = Tracker()
        self._base = dict(getattr(task, "subagents", None) or {})
        self._save, self._notify, self._threshold = save, notify, threshold
        self._clock, self._grace = clock, grace
        self._first_seen: float | None = None
        self._thr: tuple[int, float] | None = None

    def feed(self, line: str) -> bool:
        return self.tracker.feed(line)

    def record(self) -> dict:
        t, base = self.tracker, self._base
        models = dict(base.get("models") or {})
        for model, n in _models(t.opened.values()).items():
            models[model] = models.get(model, 0) + n
        return {"opened": int(base.get("opened") or 0) + len(t.opened), "running": len(t.running),
                "peak": max(int(base.get("peak") or 0), t.peak), "models": models,
                "running_models": sorted(t.running.values()), "notified": list(base.get("notified") or [])}

    def _threshold_now(self) -> int:
        """The owner's threshold, read at most once a minute (it lives in the database)."""
        now = self._clock()
        if self._thr is not None and now - self._thr[1] < 60:
            return self._thr[0]
        try:
            value = max(MIN_THRESHOLD, int(self._threshold()))
        except Exception as exc:
            log.warning("Could not read the subagent threshold (%s); using %d", type(exc).__name__,
                        DEFAULT_THRESHOLD)
            value = DEFAULT_THRESHOLD
        self._thr = (value, now)
        return value

    def update(self, *, final: bool = False) -> None:
        """After each read of the log (and once more at the end of the run)."""
        if not self.tracker.opened:
            return
        now = self._clock()
        if self._first_seen is None:
            self._first_seen = now
        record = self.record()
        old = getattr(self.task, "subagents", None) or {}
        record["notified"] = list(old.get("notified") or record["notified"])
        sent = record["notified"]
        kind = ""
        if "first" not in sent or ("threshold" not in sent and record["running"] > MIN_THRESHOLD):
            kind = due(record, self._threshold_now())
        if kind == "first" and not final:
            age = now - self._first_seen
            unknown = any(not m for m in self.tracker.running.values())
            if age < GROUP_S or (unknown and age < self._grace):
                kind = ""                      # wait for the rest of the batch and their models
        if kind:
            threshold = self._threshold_now()
            record = mark_sent(record, kind, threshold)
            try:
                self._notify(self.task, kind, {**record, "threshold": threshold})
            except Exception as exc:
                log.warning("Could not send the subagent notice (%s)", type(exc).__name__)
        if final:
            record["running"], record["running_models"] = 0, []
        if record != old:
            self.task.subagents = record
            try:
                self._save(self.task)
            except Exception as exc:
                log.warning("Could not save the task's subagent count (%s)", type(exc).__name__)

    def finish(self) -> None:
        """The run ended: send a first notice still waiting, then count none running."""
        self.update(final=True)
        self.tracker.finish()
