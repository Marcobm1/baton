"""The plan an agent keeps while it works, in one shape for every agent (CH-03).

Each agent reports its plan differently:

- ACP agents: a `plan` session update with the whole list. Gemini (agy) instead
  calls a tool of its own, `update_steps`, with `steps: [{title, status}]` and
  `done` for a finished step.
- Codex: a `turn/plan/updated` notification with the whole list
  (`step`, and `inProgress` where the others say `in_progress`).
- Claude Code: no list at all, only tool calls. `TaskCreate` adds one item
  (its id arrives later, with the tool's result) and `TaskUpdate` changes or
  deletes one. Older versions send `TodoWrite` with the whole list.
- A local model: Baton's own `update_plan` tool, with the whole list.

Here they all become `[{"content": str, "status": str}]` with the status one
of `pending`, `in_progress` or `completed` (plus the item's `id` when the agent
has one). A plan is something to look at.
Nothing in it is ever run.
"""

from __future__ import annotations

from typing import Any

MAX_ENTRIES = 50
MAX_CONTENT = 300
STATUSES = ("pending", "in_progress", "completed")
_STATUS_ALIASES = {"inprogress": "in_progress", "in-progress": "in_progress", "active": "in_progress",
                   "done": "completed", "complete": "completed", "todo": "pending"}
# Claude Code's own list tools. They change nothing but its list, so the chat
# shows the panel instead of a row per call.
# Gemini's (agy) list tool, seen on 2026-11-29. Same treatment.
ACP_PLAN_TOOLS = frozenset({"update_steps"})
CLAUDE_PLAN_TOOLS = frozenset({"TaskCreate", "TaskUpdate", "TaskGet", "TaskList", "TodoWrite"})


def _status(raw: Any) -> str:
    text = str(raw or "").strip()
    key = text.lower().replace(" ", "_")
    key = _STATUS_ALIASES.get(key.replace("_", ""), key)
    return key if key in STATUSES else "pending"


def normalize(entries: Any) -> list[dict[str, str]]:
    """Any agent's list as Baton's. Text may come as `content`, `step`, `subject` or `title`."""
    out: list[dict[str, str]] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        text = entry.get("content") or entry.get("step") or entry.get("subject") or entry.get("title") or ""
        text = " ".join(str(text).split())[:MAX_CONTENT]
        if text:
            item = {"content": text, "status": _status(entry.get("status"))}
            if entry.get("id"):
                item["id"] = str(entry["id"])[:40]   # Claude Code's task id, to follow later updates
            out.append(item)
        if len(out) >= MAX_ENTRIES:
            break
    return out


class PlanState:
    """Mixin for a chat: remembers the latest plan and tells the page when it changes."""

    plan: list[dict[str, str]]

    def _plan_init(self) -> None:
        self.plan = []
        self._plan_tasks: dict[str, dict[str, str]] = {}     # Claude Code: task id -> item
        self._plan_creating: dict[str, str] = {}             # Claude Code: tool call id -> text

    def set_plan(self, entries: Any) -> None:
        plan = normalize(entries)
        if plan != self.plan:
            self.plan = plan
            self.emit("plan", entries=plan)   # type: ignore[attr-defined]

    def restore_plan(self, entries: Any) -> None:
        """The plan saved with the thread, shown again without announcing a change."""
        self.plan = normalize(entries)
        # Claude Code keeps its list across a resumed session: follow the same ids.
        self._plan_tasks = {item["id"]: item for item in (dict(e) for e in self.plan) if item.get("id")}

    # ------------------------------------------- Claude Code's list tools
    def claude_plan_call(self, call_id: str, name: str, args: dict[str, Any]) -> bool:
        """Take one of Claude Code's list calls. True when it was one (and needs no row)."""
        if name not in CLAUDE_PLAN_TOOLS:
            return False
        if name == "TodoWrite":
            self.set_plan(args.get("todos"))
        elif name == "TaskCreate":
            text = " ".join(str(args.get("subject") or "").split())[:MAX_CONTENT]
            if text:
                self._plan_creating[call_id] = text
        elif name == "TaskUpdate":
            # The model's raw key can be any of these; Claude Code repairs it later.
            task_id = str(args.get("taskId") or args.get("id") or args.get("task_id") or "")
            task = self._plan_tasks.get(task_id)
            if str(args.get("status") or "") == "deleted":
                self._plan_tasks.pop(task_id, None)
            elif task is not None:
                if args.get("status"):
                    task["status"] = _status(args["status"])
                if args.get("subject"):
                    task["content"] = " ".join(str(args["subject"]).split())[:MAX_CONTENT]
            self.set_plan(list(self._plan_tasks.values()))
        return True

    def claude_plan_result(self, call_id: str, result: Any, *, failed: bool = False) -> bool:
        """The result of a list call. A created task only counts once Claude Code gave it an id."""
        text = self._plan_creating.pop(call_id, None)
        if text is None:
            return False
        task = result.get("task") if isinstance(result, dict) else None
        task_id = str(task.get("id") or "") if isinstance(task, dict) else ""
        if task_id and not failed and len(self._plan_tasks) < MAX_ENTRIES:
            self._plan_tasks[task_id] = {"content": text, "status": "pending", "id": task_id}
            self.set_plan(list(self._plan_tasks.values()))
        return True
