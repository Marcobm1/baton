"""AO-02: a follow-up resumes its agent's own session instead of starting cold.

Claude Code and Codex keep each conversation under an id. Baton reads that id from
the run's own output (the log), keeps it in `tasks.agent_session`, and a later task
that continues this one with the same agent (a follow-up of its open PR, the CI fix
round, "Continue from the branch") runs `--resume <id>` with only the new
instruction. Checked on 2026-12-20 with Claude Code 2.1.330 and codex-cli 0.171.0
(docs/agents-plan.md#ao-02):

- Claude Code prints the id in every stream-json event (`system/init`, `result`).
  `claude -p --resume <id>` works from another folder: the session is found and
  the agent works in the new folder. An unknown id exits 1 with "No conversation
  found with session ID".
- `codex exec` prints `session id: <uuid>` in its header (`thread.started` with
  `--json`). `codex exec resume <id> -` works from another folder and runs in the
  process's folder (it has no `-C`). An unknown id exits 1 with "no rollout found".

Whenever resuming is not possible (another agent, no id, the earlier work is not in
this worktree, an untrusted or managed task) or the CLI refuses it, the runner uses
today's whole prompt. The id is only ever passed to the CLI: it never goes into a
step, a message, the task page or Telegram.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .task_store import INTERRUPTED_PREFIX, Task, is_task_branch

AGENTS = ("claude-code", "codex")

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_CODEX_HEADER = re.compile(r"(?m)^session id: (\S+)[ \t]*\r?$")
_CLAUDE_REFUSED = "No conversation found with session ID"
_CODEX_REFUSED = ("thread/resume failed", "no rollout found for thread id")
# The follow-up's own words come after this heading (next_step.followup_context in
# either language, fix_round.fix_details in English).
_REPLY_HEADING = re.compile(r"(?m)^(?:My reply|Mi respuesta):?[ \t]*\r?$")

HEAD_BYTES = 256 * 1024


def valid(session_id: str) -> bool:
    """A UUID and nothing else, so it can never read as an option on the command line."""
    return bool(session_id) and bool(_UUID.fullmatch(session_id))


def find(agent: str, output: str) -> str:
    """The last session id the agent printed in `output`, or ""."""
    found = ""
    if agent == "claude-code":
        for line in output.splitlines():
            text = line.strip()
            if not text.startswith("{") or '"session_id"' not in text:
                continue
            try:
                event = json.loads(text)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") in ("system", "result"):
                sid = event.get("session_id")
                if isinstance(sid, str) and valid(sid):
                    found = sid
    elif agent == "codex":
        for match in _CODEX_HEADER.finditer(output):
            if valid(match.group(1)):
                found = match.group(1)
        for line in output.splitlines():
            if '"thread.started"' in line:
                try:
                    event = json.loads(line.strip())
                except ValueError:
                    continue
                sid = event.get("thread_id") if isinstance(event, dict) else None
                if isinstance(sid, str) and valid(sid):
                    found = sid
    return found


def read_ends(path: Path, start: int = 0, size: int = HEAD_BYTES) -> str:
    """The first and last `size` bytes of a log from `start` (both, when it is longer)."""
    try:
        with open(path, "rb") as log:
            end = log.seek(0, 2)
            log.seek(start)
            head = log.read(min(size, max(0, end - start)))
            tail = b""
            if end - start > size:
                log.seek(max(start + size, end - size))
                tail = log.read()
    except OSError:
        return ""
    return (head + b"\n" + tail).decode("utf-8", errors="replace")


def refused(agent: str, output: str) -> bool:
    """True when the CLI would not resume the session (unknown or deleted id)."""
    if agent == "claude-code":
        # Not once the agent has answered: then it was its own run that failed.
        return _CLAUDE_REFUSED in output and '"type":"assistant"' not in output
    if agent == "codex":
        return any(s in output for s in _CODEX_REFUSED)
    return False


def parent_id(task: Task) -> str:
    """The task whose work this one's worktree starts from ("" = none): the run a
    restart or a usage limit interrupted, or the task whose open PR branch it follows."""
    start = task.start_from
    if start.startswith(INTERRUPTED_PREFIX):
        return start[len(INTERRUPTED_PREFIX):]
    if is_task_branch(start):
        return start[len("baton/"):]
    return ""


def can_resume(task: Task, parent: Task | None) -> bool:
    """May `task` resume `parent`'s session? Called once the worktree exists, so a
    `start_from` the runner had to clear (the branch or the old worktree is gone)
    already says the earlier work is not here."""
    if (task.agent not in AGENTS or task.where != "local" or task.untrusted or task.policy_key
            or task.repo.startswith("folder:") or parent is None or parent.id == task.id):
        return False
    if parent.agent != task.agent or not valid(parent.agent_session) or parent.untrusted or parent.policy_key:
        return False
    if parent.plan_first and (parent.plan or {}).get("state") != "approved":
        # AO-07: that session only ever planned, read-only; going on must not skip the approval.
        return False
    if parent.repo.casefold() != task.repo.casefold():
        return False
    if is_task_branch(task.start_from) and parent.branch != task.start_from:
        return False
    return True


def instruction(details: str) -> str:
    """Only the new instruction of a follow-up: what comes after its "My reply" heading
    (the original task and its summary are already in the session), else all of it."""
    text = details or ""
    matches = list(_REPLY_HEADING.finditer(text))
    if matches:
        rest = text[matches[-1].end():].strip()
        if rest:
            return rest
    return text.strip()
