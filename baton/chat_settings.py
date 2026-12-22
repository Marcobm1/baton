"""Change the model and reasoning effort of a running conversation (GN-46).

A conversation used to keep the model and effort it started with: the chips
locked after the first message. Each agent can change both between turns
without losing the conversation, through its own protocol (checked on Marco's
PC on 2026-11-30):

- Claude Code (2.1.331): control requests `set_model` and `apply_flag_settings`
  with `{"effortLevel": ...}` (null goes back to the model's own default).
  `get_settings` then reports what is in force (`applied.model`, `applied.effort`).
- Codex (0.171.0): `turn/start` takes `model` and `effort`, which hold "for this
  turn and subsequent turns". `thread/resume` reports them afterwards.
- OpenCode and Gemini (ACP): `session/set_config_option`, the same call Baton
  uses at the start, which answers with the value now in force.

A change is refused while a turn runs or messages wait: it happens between
turns. The conversation is marked busy while the change is made, so a message
written in that moment waits in the queue instead of reaching the agent with
half the change done.

Each chat class mixes this in and implements `_apply_settings`.
"""

from __future__ import annotations

from typing import Any

# The longest a change may take (a control request or two).
SETTINGS_TIMEOUT = 30.0


class SettingsError(RuntimeError):
    """A change that was refused or failed. `key` names the translated text."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(detail or key)
        self.key = key
        self.detail = detail


class SettingsChange:
    """Mixin: `change_settings(model, effort)` between turns."""

    def _apply_settings(self, model: str, effort: str) -> dict[str, Any]:
        """Make the agent use `model` and `effort`. Returns what is now in force:
        `{"model": ..., "effort": ...}`, plus `resolved` when the agent named the
        model differently (an alias such as `opus`)."""
        raise NotImplementedError

    def change_settings(self, model: str, effort: str) -> dict[str, Any]:
        before = {"model": self.model, "effort": self.effort}
        if before == {"model": model, "effort": effort}:
            return {**before, "changed": False}
        with self.cond:
            if not self.alive:
                raise SettingsError("ag_err_closed")
            if self.busy or self.queue:
                raise SettingsError("ag_settings_busy")
            self.busy = True
        try:
            try:
                got = self._apply_settings(model, effort)
            except SettingsError:
                raise
            except Exception as exc:
                # The agent refused it or did not answer: nothing on the page changes.
                raise SettingsError("ag_settings_failed", str(exc)[:500]) from exc
            self.model = str(got.get("model") or model)
            self.effort = str(got.get("effort") or effort)
            event: dict[str, Any] = {"model": self.model, "effort": self.effort,
                                     "before_model": before["model"], "before_effort": before["effort"]}
            if got.get("resolved") and got["resolved"] != self.model:
                event["resolved"] = str(got["resolved"])
            # A line in the conversation (and in its saved history): from here on, this.
            self.emit("settings", **event)
            return {**event, "changed": True}
        finally:
            self._settings_done()

    fast = False            # HX-74: answers sooner and costs more; never on by itself

    def _apply_speed(self, fast: bool) -> None:
        """Make the agent answer at this speed from its next turn on."""
        raise NotImplementedError

    def change_speed(self, fast: bool) -> None:
        """HX-74: Claude's fast mode, or Codex's faster service, between turns."""
        if fast == self.fast:
            return
        with self.cond:
            if not self.alive:
                raise SettingsError("ag_err_closed")
            if self.busy or self.queue:
                raise SettingsError("ag_settings_busy")
            self.busy = True
        try:
            try:
                self._apply_speed(fast)
            except SettingsError:
                raise
            except Exception as exc:
                raise SettingsError("ag_settings_failed", str(exc)[:500]) from exc
            self.fast = fast
            self.emit("notice", key="agm_fast_now" if fast else "agm_normal_now")
        finally:
            self._settings_done()

    def _settings_done(self) -> None:
        """Idle again, or start a message written while the change was made."""
        item = None
        with self.cond:
            if self.alive and self.queue and not self.queue_held:
                item = self.queue.pop(0)
            else:
                self.busy = False
            self.cond.notify_all()
        if item is not None:
            self._queue_changed()
            self._deliver(item)
