"""HX-61: the subagents an agent opens inside a conversation, each apart with what it does.

Claude Code and Codex split work between agents of their own. Their words and steps used to land
in the middle of the main answer (and in Codex the end of a subagent's turn ended the
conversation's). Now each one has its own list of steps here. The conversation gets one small
`helper` event when it starts, waits for him or ends; the page asks for the rest while it shows it.

What each one did is saved with the conversation when it ends, cut to a size.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from . import db
from .claude_live import grown

MAX_HELPERS = 60             # per conversation; the rest are only counted as steps
MAX_STEPS = 400              # kept of each one
MAX_TEXT = 200_000           # of its words and results
ENDED = ("completed", "failed", "stopped")
PUBLIC = ("id", "title", "kind", "status", "parent", "background", "started", "ended", "steps", "tokens", "last", "result", "asks", "can_stop")


class Helpers:
    """Mixin for a chat with `cond` and `emit`. The agent's class says what it hears; this keeps it."""

    helper_rows = False          # Claude opens one with a tool call, which is its row; Codex has none

    def _helpers_init(self) -> None:
        self.helpers: dict[str, dict[str, Any]] = {}
        self._helper_logs: dict[str, list[dict[str, Any]]] = {}
        self._helper_size: dict[str, int] = {}
        self.on_helper_end: Any = None         # (chat, helper id): the app saves it

    # ------------------------------------------------------------- what the agent's class says
    def helper_start(self, ident: str, *, title: str = "", kind: str = "", prompt: str = "", parent: str = "", background: bool = False, **own: Any) -> bool:
        """One opened (or known by more now). `own`: what this agent needs to stop it, never shown."""
        with self.cond:
            known = self.helpers.get(ident)
            if known is None and len(self.helpers) >= MAX_HELPERS:
                return False
            if known is None:
                known = self.helpers[ident] = {"id": ident, "title": "", "kind": "", "prompt": "", "status": "running", "parent": parent, "background": False,
                                               "started": time.time(), "ended": 0.0, "steps": 0, "tokens": 0, "last": "", "result": "", "asks": False}
                self._helper_logs[ident], self._helper_size[ident] = [], 0
            elif known["status"] in ENDED and own.pop("again", False):
                known.update(status="running", ended=0.0)                 # the same one, given more work
            own.pop("again", None)
            for key, value in {"title": title.strip()[:200], "kind": kind.strip()[:80], "prompt": prompt.strip()[:8000], **own}.items():
                if value:
                    known[key] = value
            known["background"] = known["background"] or background
        self._tell(ident)
        return True

    def helper_step(self, ident: str, event_type: str, /, **data: Any) -> bool:
        """Something it said or did (`text`, `thought` or `tool`, as in the conversation)."""
        with self.cond:
            one = self.helpers.get(ident)
            if one is None:
                return False
            log, size = self._helper_logs[ident], self._helper_size[ident]
            words = str(data.get("text") or data.get("output") or "")
            if event_type == "tool":
                before = next((e for e in reversed(log) if e["type"] == "tool" and e.get("id") == data.get("id")), None)
                if before is None:
                    one["steps"] += 1
                if data.get("status") in ("in_progress", "pending"):
                    one["last"] = str(data.get("title") or data.get("name") or "")[:200]
            elif words.strip():
                said = grown(one.get("_said", ""), data) if event_type == "text" else one.get("_said", "")
                one["_said"] = said[-4000:]
                if event_type == "text":
                    one["last"] = " ".join(one["_said"].split())[-200:]
            if len(log) < MAX_STEPS and size < MAX_TEXT:
                log.append({"seq": len(log), "type": event_type, **data})
                self._helper_size[ident] = size + len(words) + len(str(data.get("input") or ""))
            elif len(log) == MAX_STEPS or size >= MAX_TEXT and log[-1]["type"] != "cut":
                log.append({"seq": len(log), "type": "cut"})
        return True

    def helper_moves(self, ident: str, **what: Any) -> None:
        with self.cond:
            one = self.helpers.get(ident)
            if one is None:
                return
            for key, value in what.items():
                if value or key == "asks":
                    one[key] = value[:200] if key == "last" else value
        if "asks" in what:
            self._tell(ident)

    def helpers_answered(self) -> None:
        """He answered an approval: none of them waits for him any more, or it will ask again."""
        for ident in [i for i, one in list(getattr(self, "helpers", {}).items()) if one["asks"]]:
            self.helper_moves(ident, asks=False)

    def helper_end(self, ident: str, status: str = "completed", result: str = "") -> None:
        with self.cond:
            one = self.helpers.get(ident)
            if one is None or one["status"] in ENDED and not result:
                return
            again = one["status"] in ENDED
            one.update(status=status if status in ENDED else "completed", asks=False)
            if result:
                one["result"] = result.strip()[:20_000]
            if not again:
                one["ended"] = time.time()
        self._tell(ident)
        if self.on_helper_end is not None:
            self.on_helper_end(self, ident)

    def helpers_end(self, status: str = "stopped", *, background: bool = True) -> None:
        """The conversation ended, or its turn did (then the ones in the background go on)."""
        for ident in [i for i, one in list(self.helpers.items()) if one["status"] == "running" and (background or not one["background"])]:
            self.helper_end(ident, status)

    # ------------------------------------------------------------- what is read
    def helpers_running(self) -> int:
        return sum(1 for one in list(self.helpers.values()) if one["status"] == "running")

    def helper_view(self, ident: str) -> dict[str, Any] | None:
        with self.cond:
            one = self.helpers.get(ident)
            return None if one is None else {**{k: one.get(k) for k in PUBLIC}, "can_stop": self.can_stop_helper(one)}

    def helper_log(self, ident: str, after: int = 0) -> list[dict[str, Any]]:
        with self.cond:
            return [dict(e) for e in self._helper_logs.get(ident, [])[max(0, after):]]

    def can_stop_helper(self, one: dict[str, Any]) -> bool:
        return False

    def stop_helper(self, ident: str) -> bool:
        """End only this one. False when this agent cannot."""
        return False

    def _tell(self, ident: str) -> None:
        view = self.helper_view(ident)
        if view:
            whole, view["result"] = view["result"] or "", (view["result"] or "")[:300]        # the whole of it is in its own list
            self.emit("helper", **view)
            if self.helper_rows:
                status = {"running": "in_progress", "completed": "completed"}.get(view["status"], "failed")
                self.emit("tool", id=ident, name="Agent", title=view["title"], kind="other", status=status, input=self.helpers[ident]["prompt"][:5000],
                          output=whole[:5000], locations=[], diffs=[])


# ------------------------------------------------------------------ kept with the conversation
def save(data_dir: Path, thread_id: str, chat: Any, ident: str) -> None:
    view = chat.helper_view(ident)
    if not thread_id or view is None:
        return
    view |= {"can_stop": False, "prompt": chat.helpers[ident].get("prompt", "")}
    with db.connect(data_dir) as conn:
        conn.execute("INSERT INTO chat_helpers (thread_id, id, view, log, at) VALUES (?, ?, ?, ?, ?)"
                     " ON CONFLICT(thread_id, id) DO UPDATE SET view = excluded.view, log = excluded.log",
                     (thread_id, ident, json.dumps(view, ensure_ascii=False), json.dumps(chat.helper_log(ident), ensure_ascii=False), view["started"]))


def saved(data_dir: Path, thread_id: str) -> list[dict[str, Any]]:
    with db.connect(data_dir) as conn:
        rows = conn.execute("SELECT view FROM chat_helpers WHERE thread_id = ? ORDER BY at, rowid", (thread_id,)).fetchall()
    return [json.loads(row["view"]) for row in rows]


def saved_one(data_dir: Path, thread_id: str, ident: str) -> dict[str, Any] | None:
    with db.connect(data_dir) as conn:
        row = conn.execute("SELECT view, log FROM chat_helpers WHERE thread_id = ? AND id = ?", (thread_id, ident)).fetchone()
    return None if row is None else {"helper": json.loads(row["view"]), "log": json.loads(row["log"])}
