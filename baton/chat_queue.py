"""Messages written while an agent is working (CH-02).

A chat used to refuse a second message until the turn ended. Now the message
waits in a queue that belongs to the conversation on the server, so it survives
a page reload and looks the same from the phone.

Rules, in one place:

- A queued message is delivered when a turn ends normally, oldest first.
- If the turn was stopped by the owner or ended in an error, the queue is
  *held*: nothing is sent until the owner sends one item on purpose. Messages
  written for a turn that went wrong should not fire by themselves. So is a
  compaction the agent never confirmed (GN-166, "Compact first, then send").
- "Send now" on an item: an agent that can take input during a turn gets it
  there (`steer`); otherwise the running turn is interrupted and the item is
  delivered as the next turn.
- A queued message is only ever text for the agent. It never answers a pending
  approval; delivering it waits for the turn, and with it the approval, to end.
- A message of the owner's ends a goal (CH-05, `chat_goal.py`): what he writes
  goes first, and nothing automatic follows it.

The three chat classes (ACP, Claude Code, Codex) share this as a mixin. Each
calls `_queue_init()` when created, `_finish_turn()` where it used to clear
`busy`, and `_queue_clear()` when it closes.
"""

from __future__ import annotations

import secrets
import threading
import time

QUEUE_MAX = 10


class QueueError(RuntimeError):
    """The queue cannot take or find a message. `key` names the translated text."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key
        self.detail = ""


class PromptQueue:
    """Mixin for a chat with `cond`, `busy`, `alive`, `events`, `emit`, `prompt`, `cancel` and `_turn`."""

    def _queue_init(self) -> None:
        self.queue: list[dict] = []
        self.queue_held = False
        self.queue_left: list[dict] = []        # what waited when it closed, for who keeps it (chat_kept)
        self._send_next = ""     # id of the item to deliver once the interrupted turn ends
        self._queue_rev = 0      # HX-118: how many times it was told, so a page knows which telling is the later

    # ---------------------------------------------------------------- views
    def queue_state(self) -> dict:
        with self.cond:
            self._queue_rev += 1
            return {
                "rev": self._queue_rev,
                "items": [{"id": q["id"], "text": q["note"], "attachments": q["attachments"],
                           "step": q.get("flags", {}).get("step", ""),
                           **{k: q["flags"][k] for k in ("by", "sched") if q.get("flags", {}).get(k)}} for q in self.queue],
                "held": self.queue_held and bool(self.queue),
            }

    def _queue_changed(self) -> None:
        self.emit("queue", **self.queue_state())

    # --------------------------------------------------------------- intake
    def submit(self, text: str, *, note: str = "", attachments: int = 0, flags: dict | None = None, item_id: str = "") -> str:
        """Start a turn with `text`, or queue it if one is running.

        Returns "started" or "queued". `note` is what the owner typed (shown and
        saved); `text` may also carry the paths of attached files for the agent.
        """
        item = {"id": item_id or secrets.token_hex(6), "text": text, "note": note or text,
                "attachments": int(attachments), "at": time.time()}
        if flags:
            item["flags"] = dict(flags)   # what the page marks on the message (a step's answer)
        self._owner_spoke("message")
        for _attempt in range(2):
            with self.cond:
                if not self.alive:
                    raise QueueError("ag_err_closed")
                running = self.busy
                if running:
                    if len(self.queue) >= QUEUE_MAX:
                        raise QueueError("ag_err_queue_full")
                    self.queue.append(item)
            if running:
                self._queue_changed()
                return "queued"
            try:
                self.prompt(text, note=item["note"], **item.get("flags", {}))
                return "started"
            except RuntimeError as exc:
                # Two messages at the same instant: the other one started the turn.
                if getattr(exc, "key", "") != "ag_err_busy":
                    raise
        raise QueueError("ag_err_busy")

    def queue_remove(self, item_id: str) -> dict:
        """Take an item out and return it (its text goes back to the composer to edit)."""
        with self.cond:
            item = next((q for q in self.queue if q["id"] == item_id), None)
            if item is None:
                raise QueueError("ag_err_queue_gone")
            self.queue.remove(item)
            if not self.queue:
                self.queue_held = False
            if self._send_next == item_id:
                self._send_next = ""
        self._queue_changed()
        return item

    def queue_send_now(self, item_id: str) -> str:
        """Deliver one item without waiting. Returns "steered", "interrupting" or "started"."""
        self._owner_spoke("message")
        with self.cond:
            item = next((q for q in self.queue if q["id"] == item_id), None)
            if item is None:
                raise QueueError("ag_err_queue_gone")
            if not self.alive:
                raise QueueError("ag_err_closed")
            started = self._start_with(item)
        if started:
            self._queue_changed()
            self._deliver(item)
            return "started"
        if not getattr(self, "_goal_checking", False) and self.steer(item["text"]):
            with self.cond:
                if item in self.queue:
                    self.queue.remove(item)
            self._say_steered(item)
            self._queue_changed()
            return "steered"
        with self.cond:
            if item not in self.queue:
                raise QueueError("ag_err_queue_gone")
            # The turn may have ended since (he pressed Stop and then this): nobody would read `_send_next`.
            started = self._start_with(item)
            if not started:
                self._send_next = item_id
        if started:
            self._queue_changed()
            self._deliver(item)
            return "started"
        self.emit("cutting")                  # HX-88: the page says that it was this message that ended the turn
        self._interrupt()
        return "interrupting"

    def _say_steered(self, item: dict) -> None:
        """HX-88: `unread` until the agent says that it took it ("taken"), when it is one that says so."""
        self.emit("user", text=item["text"], note=item["note"], queued=True, steered=True, **({"unread": True} if self.has_unread() else {}), **item.get("flags", {}))

    def has_unread(self) -> bool:
        """Whether a message given to the running turn is still to be read."""
        return False

    def _new_turn(self) -> None:
        """Another turn begins (call with `cond` held, where `busy` is set for it): a stop of the one before is not of this
        one. Here and not when its thread starts: his Stop can come before it, while the picture of the files is taken."""

    def _start_with(self, item: dict) -> bool:
        """With no turn running, take this one out for a new turn (call with `cond` held)."""
        if self.busy:
            return False
        self.queue.remove(item)
        self.queue_held = False
        self.busy = True
        self._new_turn()
        return True

    def queue_steer(self, item_id: str) -> bool:
        """HX-60: give a waiting message to the running turn, if its agent takes one without being
        cut. False: it goes on waiting, and nothing is interrupted."""
        with self.cond:
            item = next((q for q in self.queue if q["id"] == item_id), None)
            if item is None or not self.busy or getattr(self, "_goal_checking", False):
                return False
        if not self.steer(item["text"]):
            return False
        # HX-62: writing into a turn that waits for his permission is his answer: not that, this.
        with self.cond:
            asks = [pid for pid in getattr(self, "pending", {}) if pid not in getattr(self, "_questions", {})]
        for pid in asks:
            self.answer(pid, False)
        with self.cond:
            if item in self.queue:
                self.queue.remove(item)
        self._say_steered(item)
        self._queue_changed()
        return True

    def _interrupt(self) -> None:
        """Cancel the running turn. Between two turns, while a goal's check runs (AO-13),
        there is none: the check ends by itself and the turn's end follows."""
        if not getattr(self, "_goal_checking", False):
            self.cancel()

    def steer(self, text: str) -> bool:
        """Give `text` to the turn that is running. False when this agent cannot."""
        return False

    def _owner_spoke(self, reason: str) -> None:
        """The owner wrote or pressed Stop: a goal that was running ends here."""
        stop = getattr(self, "stop_goal", None)
        if stop is not None:
            stop(reason)

    def user_stop(self) -> None:
        """The owner pressed Stop: end the turn and hold whatever is queued."""
        self._owner_spoke("stopped")
        with self.cond:
            if self.busy and self.queue:
                self.queue_held = True
            self._send_next = ""
        self._interrupt()
        if self.queue_held:
            self._queue_changed()

    # ------------------------------------------------------------- delivery
    def _turn_ended_well(self) -> bool:
        """Whether the turn that just finished ended normally (call with `cond` held)."""
        ended = compacted = False
        for event in reversed(self.events):
            kind = event.get("type")
            if kind == "compact":
                # A compaction is a turn without a message. One the agent never confirmed
                # holds what waits for it: "Compact first, then send" (GN-166) must not
                # send into a context that is still full.
                return ended and compacted
            if kind == "user" and not event.get("steered"):
                break   # where this turn began
            if kind in ("error", "closed") or (kind == "done" and event.get("reason") == "cancelled"):
                return False
            if kind == "done":
                ended = True
            if kind == "compacted":
                compacted = True
        return ended

    def _finish_turn(self) -> None:
        """End of a turn: deliver the next queued message or mark the chat idle.

        `busy` stays set while a queued message takes over, so the event stream
        of the page does not close between the two turns.
        """
        item = None
        with self.cond:
            self.last_active = time.time()
            if not self.alive:
                self._queue_leave()
            if self.alive and self.queue:
                wanted = next((q for q in self.queue if q["id"] == self._send_next), None)
                if wanted is not None:
                    item = wanted
                    self.queue_held = False
                elif self.queue_held or not self._turn_ended_well():
                    self.queue_held = True
                else:
                    item = self.queue[0]
                if item is not None:
                    self.queue.remove(item)
            self._send_next = ""
            # A goal may send one automatic message, but never ahead of the owner's own.
            goal = getattr(self, "_goal_after_turn", None)
            from_goal = goal(bool(self.queue) or item is not None) if goal is not None else None
            # AO-13: the goal's check runs first; `busy` stays set and this runs again after it.
            checking = bool(from_goal and from_goal.get("check_now"))
            if checking:
                from_goal = None
            if item is None:
                item = from_goal
            due = getattr(self, "_compact_due", None)
            compacts = item is None and not checking and not self.queue and due is not None and due()
            if compacts:
                self._compact_begin()       # HX-76: `busy` stays set, so the page follows it
            elif item is None and not checking:
                self.busy = False
            if compacts or item is not None:
                self._new_turn()
            self.cond.notify_all()
        if self.queue or (item is not None and item is not from_goal):
            self._queue_changed()
        if checking:
            threading.Thread(target=self._goal_check_then_finish, name="goal-check", daemon=True).start()
        elif item is not None:
            self._deliver(item)
        elif compacts:
            self._compact_go()

    def _deliver(self, item: dict) -> None:
        """Start a turn with a queued item. `busy` is already set."""
        self.emit("user", text=item["text"], note=item["note"], queued=True, **item.get("flags", {}))
        threading.Thread(target=self._turn, args=(item["text"],), daemon=True).start()

    def _queue_leave(self) -> None:
        """With `cond` held, in one that closed."""
        self.queue_left += self.queue
        self.queue.clear()
        self.queue_held = False

    def _queue_clear(self) -> None:
        with self.cond:
            had = bool(self.queue)
            self._queue_leave()
            self._send_next = ""
        if had:
            self._queue_changed()
