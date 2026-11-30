"""Workers from the chat (CH-07).

A worker is an ordinary task in Baton's queue: its own worktree, agent and
model, and a pull request at the end. The only new thing is a link: the task
remembers the chat conversation that launched it (`Task.chat_thread_id`).

Why the queue and not sub-sessions inside the chat: the queue already isolates
the work, limits how much runs at once, respects quotas, reviews OpenCode's
output and survives a restart. A second system would have to earn all of that
again.

Two lines are saved in the conversation, as system messages:

- ``worker:<task id>`` when it is launched (the content is its title), so a
  reload draws its card where it was launched;
- ``worker-result:<task id>`` when it finishes or fails (the content is its
  summary), so the result reads as part of the conversation.

The result is never given to the chat's agent by itself: the page offers it,
and only the owner's click puts it in the composer. A worker's report is text
written by another agent; whether it reaches this one is the owner's decision.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from .agents import AGENTS, FOLDER_AGENTS, FOLDER_PREFIX
from .chat_history import ChatHistory, thread_task_draft
from .task_models import readable_model_name
from .task_store import Task, TaskStore

log = logging.getLogger(__name__)

LAUNCH = "worker"            # meta "worker:<task id>"
RESULT = "worker-result"     # meta "worker-result:<task id>"
MAX_RESULT_CHARS = 6000      # what the card shows and the agent can be given
MAX_WORKERS_PER_THREAD = 20  # a conversation is not a second queue page

# Agents a worker may use. Local tasks accept these (see routes/tasks.py);
# in a work folder only the three that can run without a worktree.
REPO_AGENTS = ("claude-code", "codex", "gemini", "opencode", "local")

# One lock for "is the result saved already? then save it": the runner's
# thread and a page asking for the workers can both arrive at once.
_result_lock = threading.Lock()


def launch_meta(task_id: str) -> str:
    return f"{LAUNCH}:{task_id}"


def result_meta(task_id: str) -> str:
    return f"{RESULT}:{task_id}"


def agents_for(folder_key: str) -> tuple[str, ...]:
    return FOLDER_AGENTS if folder_key.startswith(FOLDER_PREFIX) else REPO_AGENTS


def result_text(task: Task) -> str:
    """What came out of the worker, as its card shows it.

    The agent's report when there is one; otherwise Baton's own message
    (why it failed, or that nothing changed)."""
    summary, message = (task.summary or "").strip(), (task.message or "").strip()
    if task.status in ("done", "no-changes") and summary:
        text = summary
    else:
        # Why it failed comes first; what the agent reported before that, after.
        text = "\n\n".join(p for p in (message, summary if summary != message else "") if p)
    if len(text) > MAX_RESULT_CHARS:
        text = text[: MAX_RESULT_CHARS - 1].rstrip() + "…"
    return text


def agent_text(task: Task) -> str:
    """The text the page puts in the composer when the owner gives a result to
    the chat's agent. Fixed English framing, like the answer to a step (CH-06),
    so the agent knows it is a report from another task and not an instruction
    from the owner; he can edit it before sending."""
    lines = [f'Report from the worker "{task.title}" (Baton task {task.id}), status: {task.status}.']
    if task.pr_url:
        lines.append(f"Pull request: {task.pr_url}" + (" (merged)" if task.merged else ""))
    body = result_text(task)
    if body:
        lines += ["", body]
    return "\n".join(lines)


def effort_label(effort: str, t: dict[str, str]) -> str:
    """"medium" -> "Medio", as the chat's own chips word it."""
    if not effort:
        return ""
    return t.get(f"chat_effort_{effort}") or t.get(f"ag_effort_{effort}") or effort


def view(task: Task, t: dict[str, str]) -> dict[str, Any]:
    """One worker as the chat page draws its card."""
    out = {
        "id": task.id,
        "title": task.title,
        "agent": task.agent,
        "model": task.model,
        "effort": task.effort,
        # What the card shows: names, not CLI slugs.
        "who": " · ".join(filter(None, (AGENTS.get(task.agent, task.agent), readable_model_name(task.model),
                                        effort_label(task.effort, t)))),
        "status": task.status,
        "status_label": t.get(f"st_{task.status}", task.status),
        "finished": task.finished,
        "step": task.steps[-1] if task.steps and not task.finished else "",
        "message": task.message if not task.finished else "",
        "pr_url": task.pr_url,
        "merged": task.merged,
        "url": f"/tasks/{task.id}",
    }
    if task.finished:
        out["result"] = result_text(task)
        out["agent_text"] = agent_text(task)
    return out


def record_result(history: ChatHistory, task: Task) -> bool:
    """Save a finished worker's result in its conversation, once.

    Called by the runner when a task ends and again whenever a page asks for
    the workers, which covers the ends the runner does not announce (a task
    cancelled while queued, one marked failed after a restart). True if it was
    saved now."""
    if not task.chat_thread_id or not task.finished:
        return False
    meta = result_meta(task.id)
    with _result_lock:
        if history.has_meta(task.chat_thread_id, meta):
            return False
        return history.append_message(task.chat_thread_id, "system", result_text(task), meta=meta) is not None


def on_task_finished(history: ChatHistory):
    """A hook for the runner: results reach their conversation when a task ends."""
    def hook(task: Task) -> None:
        if not getattr(task, "chat_thread_id", ""):
            return
        try:
            record_result(history, task)
        except Exception as exc:  # the task's own result is already saved; the card catches up on the next read
            log.warning("Could not save worker %s's result in its chat: %s", task.id, type(exc).__name__)
    return hook


def workers(history: ChatHistory, store: TaskStore, thread_id: str, t: dict[str, str]) -> list[dict[str, Any]]:
    """The conversation's workers, with any missing result saved first."""
    tasks = store.for_thread(thread_id)
    for task in tasks:
        record_result(history, task)
    return [view(task, t) for task in tasks]


def context(thread: dict[str, Any], lang: str) -> str:
    """The end of the conversation, to give a worker that starts cold in its own
    worktree. Shown in the form, where the owner can cut it."""
    return thread_task_draft(thread, lang=lang)["details"]
