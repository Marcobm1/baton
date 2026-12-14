"""Host-side turn counting for `codex exec --json` (GN-101).

Claude Code (`--max-turns`) and OpenCode (agent `steps`) stop themselves at the
mandate's turn cap. `codex exec` has no such option, so HU-10 refused Codex for
orchestration. Baton now counts its turns itself:

- Codex runs with `--json`, which prints one JSON event per line on stdout:
  `{"type": "item.started", "item": {"id": "item_3", "type": "command_execution", ...}}`,
  `{"type": "item.completed", "item": {"id": "item_4", "type": "agent_message", "text": "..."}}`,
  `{"type": "turn.completed", "usage": {...}}`, and so on.
- Every tool item (a shell command, a file change, an MCP tool call, a web
  search) and every agent message counts as one turn, the first time its id
  appears. Claude counts one turn per model reply, and one reply can carry a
  message *and* a tool call, so this count is never lower than Claude's for
  the same work: the cap is at least as strict.
- A run may use `cap` turns. When an item would be turn `cap + 1`, the caller
  stops the container at once, as `claude --max-turns` refuses that turn.
  Tool items count when they *start*, so a command past the cap is stopped
  while it runs, not after.
- The report is the text of the last `agent_message`: in JSON mode the
  answer's line breaks are escaped inside one line, so the
  `BATON_SUMMARY_BEGIN`/`_END` markers are only found in the decoded text.

Standard library only; nothing here reads the conversation beyond the final
agent message, and nothing is stored.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# The item types that are one agentic turn each. `reasoning`, `todo_list` and
# `error` items are not: they are part of a turn, or no work at all.
TOOL_ITEM_TYPES = frozenset({"command_execution", "file_change", "mcp_tool_call", "web_search"})
COUNTED_ITEM_TYPES = TOOL_ITEM_TYPES | {"agent_message"}
_ITEM_EVENTS = frozenset({"item.started", "item.updated", "item.completed"})


class CodexTurnCounter:
    """Counts the turns in a `codex exec --json` stream, one line at a time."""

    def __init__(self, cap: int) -> None:
        if cap < 1:
            raise ValueError("cap must be at least 1")
        self.cap = cap
        self.turns = 0
        self.last_message = ""     # text of the last completed agent message
        self.failure = ""          # message of a `turn.failed` or `error` event
        self._seen: set[str] = set()
        self._anonymous = 0

    @property
    def over_cap(self) -> bool:
        return self.turns > self.cap

    def feed(self, line: str) -> bool:
        """Read one output line. True only for the line that takes the run past the cap.

        Lines that are not JSON events (stderr mixed into a log, a banner) are skipped.
        """
        line = line.strip()
        if not line.startswith("{"):
            return False
        try:
            event = json.loads(line)
        except ValueError:
            return False
        if not isinstance(event, dict):
            return False
        kind = event.get("type")
        if kind in ("turn.failed", "error"):
            err = event.get("error") if kind == "turn.failed" else event
            if isinstance(err, dict):
                self.failure = str(err.get("message") or "")[:400]
            return False
        if kind not in _ITEM_EVENTS:
            return False
        item = event.get("item")
        if not isinstance(item, dict):
            return False
        # Older Codex releases named the field `item_type`.
        item_type = item.get("type") or item.get("item_type")
        if item_type not in COUNTED_ITEM_TYPES:
            return False
        if item_type == "agent_message" and kind == "item.completed":
            self.last_message = str(item.get("text") or "")
        item_id = item.get("id")
        if isinstance(item_id, str) and item_id:
            if item_id in self._seen:
                return False
            self._seen.add(item_id)
        elif kind != "item.completed":
            return False           # an item without an id counts once, when it completes
        was_over = self.over_cap
        self.turns += 1
        return self.over_cap and not was_over

    def cap_message(self, who: str = "Codex") -> str:
        return (f"{who} went past its turn cap ({self.cap} turns); Baton counted its "
                f"`codex exec --json` items and stopped its container.")


class LogFollower:
    """Feeds a counter with the lines an agent appends to its log, while it runs.

    The worker's output goes straight to the task log (stdout and stderr
    together); this thread reads that file from `start` as it grows and calls
    `on_cap()` once, from this thread, when the counter crosses its cap.
    `on_read()`, when given, runs after every look at the file (GN-228's subagent
    watch decides its notices there); `counter` only needs a `feed(line) -> bool`.
    """

    def __init__(self, path: Path, start: int, counter: CodexTurnCounter,
                 on_cap: Callable[[], None], *, interval: float = 0.1,
                 on_read: Callable[[], None] | None = None, name: str = "codex-turns") -> None:
        self._path = Path(path)
        self._pos = start
        self._rest = b""
        self._counter = counter
        self._on_cap = on_cap
        self._on_read = on_read
        self._interval = interval
        self._done = threading.Event()
        self._fired = False
        self._thread = threading.Thread(target=self._loop, name=name, daemon=True)

    def start(self) -> LogFollower:
        self._thread.start()
        return self

    def finish(self) -> None:
        """Stop following and read what is left, so the last message is complete."""
        self._done.set()
        self._thread.join(timeout=10)
        self._read(final=True)

    def _loop(self) -> None:
        while not self._done.wait(self._interval):
            self._read(final=False)

    def _read(self, *, final: bool) -> None:
        try:
            with open(self._path, "rb") as f:
                f.seek(self._pos)
                data = f.read()
        except OSError as exc:
            log.warning("Could not follow the agent log: %s", type(exc).__name__)
            return
        self._pos += len(data)
        lines = (self._rest + data).split(b"\n")
        self._rest = b"" if final else lines.pop()
        for raw in lines:
            if self._counter.feed(raw.decode("utf-8", errors="replace")) and not self._fired:
                self._fired = True
                try:
                    self._on_cap()
                except Exception as exc:
                    log.warning("Stopping a Codex run at its turn cap failed: %s", type(exc).__name__)
        if self._on_read is not None:
            try:
                self._on_read()
            except Exception as exc:
                log.warning("Following the agent log failed: %s", type(exc).__name__)


@dataclass(frozen=True)
class CountedRun:
    returncode: int | None
    error: str            # "" when the process ended by itself under the cap
    stderr_tail: str
    duration: float


def run_counted(
    cmd: list[str],
    *,
    stdin_text: str,
    counter: CodexTurnCounter,
    timeout: float,
    env: dict[str, str],
    cwd: str,
    stop: Callable[[], None],
    cancel_event: threading.Event | None = None,
    kill: Callable[[subprocess.Popen], None] | None = None,
) -> CountedRun:
    """Run `cmd`, counting the turns on its stdout while it runs.

    `stop()` (stop the container) and `kill(proc)` run when the counter passes
    its cap, on timeout and on cancel; the result's `error` says which.
    """
    from .ping import _NO_WINDOW
    from .proc import kill_tree

    kill = kill or kill_tree
    group = {} if os.name == "nt" else {"start_new_session": True}
    t0 = time.monotonic()
    if cancel_event is not None and cancel_event.is_set():
        return CountedRun(None, "Cancelled", "", 0.0)
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                **group, **_NO_WINDOW)
    except OSError as exc:
        return CountedRun(None, f"The sandbox could not be started ({type(exc).__name__}).", "", 0.0)
    crossed = threading.Event()
    err_tail: list[str] = []

    def read_stdout() -> None:
        for line in proc.stdout:            # type: ignore[union-attr]
            if counter.feed(line):
                crossed.set()

    def read_stderr() -> None:
        for line in proc.stderr:            # type: ignore[union-attr]
            err_tail.append(line)
            del err_tail[:-20]

    def feed_stdin() -> None:
        try:
            proc.stdin.write(stdin_text)    # type: ignore[union-attr]
            proc.stdin.close()              # type: ignore[union-attr]
        except (OSError, ValueError):  # silent: the process ended before reading its prompt
            pass

    readers = [threading.Thread(target=f, daemon=True) for f in (read_stdout, read_stderr, feed_stdin)]
    for t in readers:
        t.start()
    deadline = t0 + max(0.1, float(timeout))
    error = ""
    while proc.poll() is None:
        if crossed.is_set():
            error = counter.cap_message()
        elif cancel_event is not None and cancel_event.is_set():
            error = "Cancelled"
        elif time.monotonic() >= deadline:
            error = f"Timed out after {int(timeout)}s"
        if error:
            stop()
            kill(proc)
            break
        time.sleep(0.05)
    for t in readers[:2]:
        t.join(timeout=5)
    if not error and counter.over_cap:
        # The process ended on its own, but its last lines still went past the cap.
        error = counter.cap_message()
    return CountedRun(proc.returncode, error, "".join(err_tail)[-400:], time.monotonic() - t0)
