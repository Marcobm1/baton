"""One Telegram line when a chat turn, a goal or the usage limit ends (GN-158).

`attach` wraps a chat's `emit` and watches its events. Nothing here sends: it
calls `on_event` with a small dict and `Notifier.notify_chat` decides (settings,
mutes, quiet hours). It never reads a conversation beyond the clipped first
lines of the last answer. A turn that he began from Telegram (HX-128) hands over its
whole answer, watched or not: it goes back there."""

import logging
import threading
import time
from typing import Any, Callable

from .agents import repo_key
from .claude_live import grown

LONG_TURN_SECONDS = 120.0
# Goal endings that need the owner; "message" (he wrote) and "closed" (he left) do not.
_GOAL_QUIET = frozenset({"message", "closed"})
_log = logging.getLogger(__name__)


def watched(chat: Any) -> bool:
    """True while a page holds the chat's event stream open (see `viewing`)."""
    return int(getattr(chat, "viewers", 0) or 0) > 0


class viewing:
    """Context manager the event stream of the page wraps itself in."""

    def __init__(self, chat: Any):
        self.chat = chat

    def __enter__(self) -> "viewing":
        lock = _lock(self.chat)
        with lock:
            self.chat.viewers = int(getattr(self.chat, "viewers", 0) or 0) + 1
        return self

    def __exit__(self, *exc: Any) -> None:
        with _lock(self.chat):
            self.chat.viewers = max(0, int(getattr(self.chat, "viewers", 0) or 0) - 1)


_LOCKS = threading.Lock()


def _lock(chat: Any) -> threading.Lock:
    with _LOCKS:
        lock = getattr(chat, "_viewers_lock", None)
        if lock is None:
            lock = chat._viewers_lock = threading.Lock()
        return lock


def attach(chat: Any, on_event: Callable[[dict[str, Any]], None],
           *, clock: Callable[[], float] = time.time, long_turn: float = LONG_TURN_SECONDS) -> None:
    state: dict[str, Any] = {"start": None, "limit": False, "text": "", "step": False, "tg": 0}
    orig = chat.emit

    def info(kind: str, text: str, seconds: float = 0.0) -> dict[str, Any]:
        folder_key = repo_key(str(getattr(chat, "folder_key", "") or ""))
        return {"kind": kind, "chat_id": chat.id, "agent": chat.agent, "folder": chat.folder_label,
                # TL-19: the notice links the exact chat.
                "thread_id": str(getattr(chat, "_thread_id", "") or ""),
                "repo": folder_key if "/" in folder_key else "", "text": text, "seconds": seconds}

    def fire(payload: dict[str, Any]) -> None:
        try:
            on_event(payload)
        except Exception as exc:
            _log.warning("Chat notification hook failed (%s)", type(exc).__name__)

    def back(*, failed: bool) -> dict[str, Any]:
        """That it was asked for from Telegram, once."""
        tg, state["tg"] = state["tg"], 0
        return {"tg": tg, "failed": failed, "watched": watched(chat)} if tg else {}

    def emit(event_type: str, /, **data: Any) -> None:
        orig(event_type, **data)
        if event_type == "user":
            if state["start"] is None:
                state.update(start=clock(), limit=False, text="", step=False, tg=0)
            state["tg"] = int(data.get("tg") or 0) or state["tg"]
        elif event_type == "text":
            # The last thing it said, which comes in pieces (HX-31): from the last step on.
            state["text"] = grown("" if state["step"] else state["text"], data)
            state["step"] = False
        elif event_type == "tool":
            state["step"] = True
        elif event_type == "error" and data.get("limit"):
            state["limit"] = True
            fire(info("limit", str(data.get("text") or "")) | back(failed=True))
        elif event_type in ("done", "error"):
            start, state["start"] = state["start"], None
            goal = getattr(chat, "goal", None)
            asked = back(failed=event_type == "error")
            if asked:
                fire(info("turn", str(data.get("text") or "") if event_type == "error" else state["text"]) | asked)
            elif event_type == "done" and start is not None and not (goal and goal.get("state") == "active"):
                seconds = clock() - start
                if not watched(chat) and data.get("reason") != "cancelled":
                    # HX-59: a short one only goes to the devices that asked for every answer.
                    fire(info("turn", state["text"], seconds) | ({} if seconds >= long_turn else {"short": True}))
        elif event_type == "goal" and data.get("state") == "ended":
            reason = str(data.get("reason") or "")
            if reason in _GOAL_QUIET or (reason == "error" and state["limit"]):
                return
            # AO-13: met by its check, or only claimed by the agent, with the check's name.
            kind = {"done": "goal_done", "met": "goal_done", "claimed": "goal_claimed"}.get(reason, "goal_blocked")
            text = str(data.get("detail") or data.get("objective") or "")
            if reason in ("met", "claimed"):
                text = f"{data.get('objective') or ''} ({data.get('detail') or ''})".strip()
            fire(info(kind, text, 0.0) | {"reason": reason})

    chat.emit = emit
