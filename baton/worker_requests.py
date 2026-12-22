"""AO-08: an agent in a chat asks for a worker; the owner approves.

A chat's agent (Claude Code, Codex, Gemini, OpenCode) may end an answer with a
fenced block, read with the same grammar as a step for the owner
(`chat_steps.py`):

    ```worker-request
    id: tests-login
    what: Write the tests for the login form
    role: tester
    instructions: Add tests under tests/ for ...
    it may take several lines.
    ```

`id` and `what` are required; `instructions` comes last and may take several
lines (it defaults to `what`). Nothing starts from the block. Huo saves it as a
request of that conversation and draws a card in the chat, in "Needs you" and
on Telegram: Approve, Change, Deny. The card shows the full instructions and
the permissions the worker would really have.

Why a block and not a tool: the same reason as the step for the owner (Marco's
choice, 2026-11-30). No tool of Huo's is offered to a CLI agent, so nothing new
can call into Huo; the block is text the owner reads, and only his press acts.

The block never chooses the agent, the model or the permissions. Huo suggests
an agent and model from the ranking and the quota (`suggest`), or the one the
owner named in his message ("@haiku:claude-code", HX-92, `mentions`); he may
pick another on the page. A chat in Confirm (in its container or on this
computer) only gets a worker that is not broader than itself: an agent whose
work Claude Code reviews (OpenCode, the local AI), never one with full
permissions. Approve creates the ordinary worker task of CH-07
(`routes/workers.py`).

Limits: at most `MAX_PER_TURN` requests are read from one answer, one per id
(a repeated id in a later answer is the same request, so it never makes a
second task), and at most `MAX_OPEN` wait at once in a conversation. A worker
is a task: its output never passes through this parser, and a worker's report
handed to the chat has its blocks defused (`defuse`).

Change sends his note to the chat's agent as a message of the owner's, with
fixed framing (`change_text`); the agent may then write a new block with a new
id. "Give it the result when it ends" (off by default) puts the worker's report
in the conversation as his message when the task ends, if the chat is open.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import chat_steps, db
from .chat_history import written_by
from .agents import FOLDER_PREFIX, REVIEWED_AGENTS
from .claude_live import grown

log = logging.getLogger(__name__)

FENCE = "worker-request"
KEYS = ("id", "what", "role", "instructions")
LIMITS = {"id": 40, "what": 200, "role": 60, "instructions": 8000}
MAX_PER_TURN = 3        # requests read from one answer
MAX_OPEN = 5            # requests waiting at once in one conversation
MAX_NOTE = 1000         # the owner's note with Change

# States of a request.
OPEN = "open"
APPROVING = "approving"     # claimed by one Approve while its task is created
APPROVED = "approved"
CHANGED = "changed"         # the owner sent a note back; the agent may ask again
DENIED = "denied"
STATES = (OPEN, APPROVING, APPROVED, CHANGED, DENIED)
APPROVE, CHANGE, DENY = "approve", "change", "deny"
ACTIONS = (APPROVE, CHANGE, DENY)

# Chat modes that ask before acting: Confirm in a container and "On this computer".
CONFIRM_MODES = ("confirm", "host")
# Agents whose tasks run with full permissions (agents.py, AGENTS.md).
FULL_AGENTS = ("claude-code", "codex", "gemini")

META = "worker-request"     # chat message meta "worker-request:<id>", where its card is drawn

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
_OPEN_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*worker-request[ \t]*$", re.IGNORECASE)
_KEY = re.compile(r"^[ \t]*(?:[-*][ \t]+)?\**(id|what|role|instructions)\**[ \t]*:[ \t]?(.*)$", re.IGNORECASE)
_ANY_FENCE = re.compile(r"^([ \t]*(?:`{3,}|~{3,})[ \t]*)worker-request([ \t]*)$", re.IGNORECASE | re.MULTILINE)

# Said to the chat's agent with the step hint (Claude Code's system prompt, Codex's
# developer instructions, the first message of Gemini and OpenCode).
HINT = """\
<huo-workers>
If a separate piece of work would be better done by another agent in its own worktree (a worker: an ordinary \
task of Huo's queue that ends in a pull request), you may ask the owner for one. Write this block, then end your turn:

```worker-request
id: <a short id of your own, letters, digits, dots or dashes>
what: <the work, in a few words>
role: <what the worker is, in one or two words: implementer, tester, researcher>
instructions: <everything the worker needs, since it starts with none of this conversation; it may take several lines>
```

Nothing starts until the owner approves; he chooses the agent, the model and the permissions, never you. At most \
three blocks in one answer, one per id. If he wants changes, his note comes as his next message: ask again with a \
new id.
</huo-workers>"""

# Both hints, as the chat agents get them.
CHAT_HINT = chat_steps.HINT + "\n\n" + HINT


@dataclass(frozen=True)
class Request:
    id: str
    what: str
    role: str = ""
    instructions: str = ""


def _clean(value: str, key: str) -> str:
    value = value.strip()
    if key != "instructions":
        value = " ".join(value.split())
    return value[:LIMITS[key]]


def _read(lines: list[str]) -> Request | None:
    fields: dict[str, list[str]] = {key: [] for key in KEYS}
    current = "what"
    for line in lines:
        match = None if current == "instructions" else _KEY.match(line)
        if match:
            current = match.group(1).lower()
            fields[current].append(match.group(2))
        else:
            fields[current].append(line)
    values = {key: _clean("\n".join(fields[key]), key) for key in KEYS}
    if not values["what"] or not _ID.match(values["id"]):
        return None
    if not values["instructions"]:
        values["instructions"] = values["what"]
    return Request(**values)


def parse(text: str) -> list[Request]:
    """The requests in an answer that has ended, in order: at most MAX_PER_TURN, one per id."""
    found: list[Request] = []
    seen: set[str] = set()
    lines = str(text or "").splitlines()
    i = 0
    while i < len(lines) and len(found) < MAX_PER_TURN:
        opened = _OPEN_FENCE.match(lines[i])
        if not opened:
            i += 1
            continue
        fence = opened.group(1)
        close = re.compile(rf"^[ \t]*{re.escape(fence[0])}{{{len(fence)},}}[ \t]*$")
        body: list[str] = []
        i += 1
        while i < len(lines) and not close.match(lines[i]):
            body.append(lines[i])
            i += 1
        i += 1
        req = _read(body)
        if req and req.id.casefold() not in seen:
            seen.add(req.id.casefold())
            found.append(req)
    return found


def defuse(text: str) -> str:
    """The text with its worker-request fences renamed, so a worker's report handed to
    the chat's agent can never be read as a request (theirs, or a copy of one)."""
    return _ANY_FENCE.sub(lambda m: f"{m.group(1)}text{m.group(2)}", str(text or ""))


def change_text(what: str, note: str) -> str:
    """What the chat's agent gets when the owner presses Change: fixed framing and his note."""
    return (f'The owner asks for changes to your worker request "{_clean(what, "what")}": '
            f"{clean_note(note)}\nIf a worker is still needed, write a new worker-request block with a new id.")


def clean_note(note: str) -> str:
    return str(note or "").replace("\r\n", "\n").strip()[:MAX_NOTE]


# ---------------------------------------------------------------- the database

def _row(row: Any) -> dict[str, Any]:
    out = dict(row)
    out["confined"] = bool(out.get("confined"))
    out["give_result"] = bool(out.get("give_result"))
    return out


def record(data_dir: Path, thread_id: str, requests: list[Request], *, confined: bool,
           now: float | None = None) -> list[dict[str, Any]]:
    """Save the new requests of one answer; the ones saved now, in order.

    An id the conversation already has is skipped (one request per id), and none is
    saved past MAX_OPEN waiting at once."""
    now = time.time() if now is None else now
    saved: list[dict[str, Any]] = []
    with db.connect(data_dir) as conn:
        if conn.execute("SELECT 1 FROM chat_threads WHERE id = ?", (thread_id,)).fetchone() is None:
            return []
        waiting = conn.execute("SELECT COUNT(*) FROM worker_requests WHERE thread_id = ? AND state IN (?, ?)",
                               (thread_id, OPEN, APPROVING)).fetchone()[0]
        for req in requests:
            if waiting >= MAX_OPEN:
                log.info("Worker request %s ignored: %s already wait in this chat", req.id, MAX_OPEN)
                break
            cur = conn.execute(
                "INSERT OR IGNORE INTO worker_requests (thread_id, rid, what, role, instructions, confined, state,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (thread_id, req.id, req.what, req.role, req.instructions, int(confined), OPEN, now))
            if cur.rowcount:
                waiting += 1
                saved.append(_row(conn.execute("SELECT * FROM worker_requests WHERE thread_id = ? AND rid = ?",
                                               (thread_id, req.id)).fetchone()))
    return saved


def for_thread(data_dir: Path, thread_id: str) -> list[dict[str, Any]]:
    with db.connect(data_dir) as conn:
        rows = conn.execute("SELECT * FROM worker_requests WHERE thread_id = ? ORDER BY created_at, rid",
                            (thread_id,)).fetchall()
    return [_row(r) for r in rows]


def get(data_dir: Path, thread_id: str, rid: str) -> dict[str, Any] | None:
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT * FROM worker_requests WHERE thread_id = ? AND rid = ?",
                           (thread_id, rid)).fetchone()
    return _row(row) if row else None


def waiting(data_dir: Path, limit: int = 50) -> list[dict[str, Any]]:
    """Every request that waits on the owner, oldest first, with its thread's agent and title."""
    with db.connect(data_dir) as conn:
        rows = conn.execute(
            "SELECT r.*, t.agent AS thread_agent, t.title AS thread_title FROM worker_requests r"
            " JOIN chat_threads t ON t.id = r.thread_id WHERE r.state = ? ORDER BY r.created_at LIMIT ?",
            (OPEN, int(limit))).fetchall()
    return [_row(r) for r in rows]


def by_task(data_dir: Path, task_id: str) -> dict[str, Any] | None:
    if not task_id:
        return None
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT * FROM worker_requests WHERE task_id = ? LIMIT 1", (task_id,)).fetchone()
    return _row(row) if row else None


def propose(data_dir: Path, thread_id: str, rid: str, *, agent: str, model: str, effort: str = "") -> bool:
    """Save Huo's suggestion on a waiting request: what Telegram's Approve then launches."""
    with db.connect(data_dir) as conn:
        cur = conn.execute("UPDATE worker_requests SET agent = ?, model = ?, effort = ? WHERE thread_id = ?"
                           " AND rid = ? AND state = ?", (agent, model, effort, thread_id, rid, OPEN))
        return cur.rowcount == 1


def claim(data_dir: Path, thread_id: str, rid: str, frm: str, to: str, **fields: Any) -> bool:
    """Move a request from state `frm` to `to` (and set `fields`) if it is still in `frm`.

    True for the one caller that moved it: two presses at once make one task."""
    allowed = {"via", "note", "agent", "model", "effort", "give_result", "task_id"}
    sets = {k: (int(v) if isinstance(v, bool) else v) for k, v in fields.items() if k in allowed}
    cols = "".join(f", {k} = ?" for k in sets)
    with db.connect(data_dir) as conn:
        cur = conn.execute(
            f"UPDATE worker_requests SET state = ?, decided_at = ?{cols} WHERE thread_id = ? AND rid = ? AND state = ?",
            (to, time.time(), *sets.values(), thread_id, rid, frm))
        return cur.rowcount == 1


# ---------------------------------------------------------------- choosing a worker

def confined(mode: str) -> bool:
    """Whether a chat in this permission mode asks before it acts (Confirm)."""
    return str(mode or "") in CONFIRM_MODES


def within(choices: list[dict[str, Any]], is_confined: bool) -> list[dict[str, Any]]:
    """The worker choices a request may use: a chat in Confirm gets no agent with full permissions."""
    if not is_confined:
        return list(choices)
    return [c for c in choices if c.get("agent") in REVIEWED_AGENTS]


# HX-92: a model he names in a message to have part of it done there. The agent goes last: some models have a ":".
_MENTION = re.compile(r"(?<!\S)@([\w./:+\[\]-]{1,120}):(claude-code|codex|gemini|opencode|local)(?![\w/-]|:\w)")
TOLD = ("(The owner wants the part he gives to {names} done by that model, as a worker. Ask for it with a worker-request "
        "block, one for each, that has {these} in its \"what\". Huo starts it with that model when he approves.)")


def mention(agent: str, model: str) -> str:
    return f"@{model or 'default'}:{agent}"


def mentions(text: str) -> list[dict[str, str]]:
    """The models that a text names, in order and once each."""
    found = dict.fromkeys((m[2], "" if m[1] == "default" else m[1]) for m in _MENTION.finditer(str(text or "")))
    return [{"agent": agent, "model": model} for agent, model in found]


def told(text: str) -> str:
    """What the agent gets behind a message that names some, or ""."""
    names = [mention(m["agent"], m["model"]) for m in mentions(text)]
    return TOLD.format(names=", ".join(names), these="that name" if len(names) == 1 else "its name") if names else ""


def wished(messages: list[dict[str, Any]], req: dict[str, Any], choices: list[dict[str, Any]]) -> dict[str, str] | None:
    """The model he named for this request: only in a message of his, never what its agent or another one wrote, and only
    one that a worker of this conversation may be. The request says which, when he named several."""
    allowed = {(c["agent"], m) for c in choices for m in ("", *(str(m.get("id") or "") for m in c.get("models") or []))}
    his = next((found for m in reversed(messages) if m.get("role") == "user" and not written_by(m)
                and (found := [w for w in mentions(str(m.get("content") or "")) if (w["agent"], w["model"]) in allowed])), [])
    asked = mentions(f"{req.get('what') or ''}\n{req.get('instructions') or ''}")
    one = next((w for w in asked if w in his), his[0] if len(his) == 1 else None)
    return {**one, "effort": ""} if one else None


def model_scores(models: list[dict[str, Any]]) -> dict[str, float]:
    """Each ranked model's score: the owner's ratings first, the reviewer's when he gave none."""
    out: dict[str, float] = {}
    for m in models:
        score = m.get("human") if m.get("human") is not None else m.get("agent")
        if score is not None and m.get("model"):
            out[str(m["model"])] = float(score)
    return out


def suggest(choices: list[dict[str, Any]], *, scores: dict[str, float], quota: list[dict[str, Any]],
            chat_agent: str = "", chat_model: str = "") -> dict[str, str] | None:
    """The agent and model Huo suggests for a request, or None when no choice is left.

    `choices` are the form's (`routes/workers._choices`), already cut by `within`;
    `quota` is `next_step.rank_agents` (most quota left first, used-up agents gone).
    An agent with no quota reading (the local AI) is kept. The best-rated model of
    an agent goes first; among agents, the best rating, then the most quota left,
    then the chat's own agent."""
    left = {q["agent"]: q.get("left") for q in quota}
    rated_agents = {q["agent"] for q in quota}
    best: tuple | None = None
    pick: dict[str, str] | None = None
    for order, c in enumerate(choices):
        agent = str(c.get("agent") or "")
        if agent in ("claude-code", "codex", "gemini", "opencode") and agent not in rated_agents:
            continue                     # its quota is used up (or it is not here)
        ids = [str(m.get("id") or "") for m in c.get("models") or []]
        ranked = sorted(((scores[i], i) for i in ids if i in scores), reverse=True)
        if ranked:
            score, model = ranked[0]
        else:
            score = None
            model = chat_model if agent == chat_agent and chat_model in ids else ""
            if agent == "opencode" and not model:
                model = ids[0] if ids else ""
        if agent == "opencode" and not model:
            continue
        q = left.get(agent)
        key = (score is not None, score or 0.0, q is not None, q or 0.0, agent == chat_agent, -order)
        if best is None or key > best:
            best, pick = key, {"agent": agent, "model": model, "effort": ""}
    return pick


def permissions(agent: str, folder_key: str, where: str, t: dict[str, str], *, auto_merge: bool) -> str:
    """In words, what a worker of `agent` would really be allowed, where it works."""
    if folder_key.startswith(FOLDER_PREFIX):
        return t["wreq_perm_folder"].format(where=where)
    if agent in FULL_AGENTS:
        return t["wreq_perm_full_merge" if auto_merge else "wreq_perm_full"].format(where=where)
    if agent == "opencode":
        return t["wreq_perm_opencode"].format(where=where)
    return t["wreq_perm_local"].format(where=where)


def task_details(req: dict[str, Any]) -> str:
    """The worker task's instructions: the agent's, with its role, as the owner approved them."""
    role = str(req.get("role") or "").strip()
    body = str(req.get("instructions") or req.get("what") or "").strip()
    return (f"Role: {role}\n\n{body}" if role else body)[:LIMITS["instructions"]]


def needs_key(req: dict[str, Any]) -> str:
    """What the "Needs you" badge counts for a waiting request."""
    return f"chat-{req['thread_id']}:worker-{req['rid']}"


def needs_items(data_dir: Path, label: str, limit: int = 50) -> list[dict[str, str]]:
    """The waiting requests as "Needs you" items ({key, href, title}), oldest first."""
    from .chat_approvals import thread_href

    try:
        rows = waiting(data_dir, limit)
    except Exception as exc:     # the badge must not break a page
        log.warning("Could not read the waiting worker requests (%s)", type(exc).__name__)
        return []
    return [{"key": needs_key(r), "href": thread_href(str(r.get("thread_agent") or ""), r["thread_id"]),
             "title": f"{label}: {r['what']}"} for r in rows]


def round_id(rid: str) -> str:
    """The Telegram message's key for a request (`TelegramApprovals.worker_buttons`)."""
    return f"worker-{rid}"


# ---------------------------------------------------------------- the chat's answers

def attach(chat: Any, on_answer: Callable[[Any, str], None], marker: str = FENCE) -> None:
    """Wrap a chat's `emit`: when a turn ends, `on_answer(chat, text)` gets what the agent
    said in it, if it names `marker` (lower case). Only the chat's own answers pass here: a
    worker is a task and its output never does. `on_answer` must not raise; it is guarded
    anyway. Shift left (`shift_left.py`) reads its lines through the same wrapper."""
    state = {"text": []}
    orig = chat.emit

    def emit(event_type: str, /, **data: Any) -> None:
        orig(event_type, **data)
        if event_type == "text":
            if data.get("undo"):        # HX-31: taken back by a request that started again
                state["text"] = [grown("".join(state["text"]), data)]
            else:
                state["text"].append(str(data.get("text") or ""))
        elif event_type in ("done", "error", "closed"):
            text, state["text"] = "".join(state["text"]), []
            if event_type != "done" or data.get("reason") == "cancelled" or marker not in text.lower():
                return
            try:
                on_answer(chat, text)
            except Exception as exc:
                log.warning("Could not read the %s lines of a chat answer (%s)", marker, type(exc).__name__)

    chat.emit = emit
