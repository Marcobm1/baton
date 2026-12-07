"""GN-101: Baton counts Codex turns on the host and stops it at the cap.

Hermetic: the "Codex" in these tests is a Python process that prints a fake
`codex exec --json` stream; Docker, the egress route and the quota are fakes.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time

from test_hu10_limits import FakeGateway
from test_workflow_bridge import (
    OWNER,
    _attempt_request,
    _build_env,
    _folder_task,
    _make_mandate,
    _wait_for_task,
)
from townhall.models import Participant, TurnRequest

from baton import workflow_bridge
from baton.codex_turns import CodexTurnCounter, LogFollower, run_counted
from baton.colleague_transport import ContainedColleagueAdapter


def _ev(kind: str, item_id: str, item_type: str, **fields) -> str:
    return json.dumps({"type": kind, "item": {"id": item_id, "type": item_type, **fields}})


def _command(n: int) -> list[str]:
    """One shell command as Codex reports it: started, then completed (one turn)."""
    return [_ev("item.started", f"cmd_{n}", "command_execution", command="ls", status="in_progress"),
            _ev("item.completed", f"cmd_{n}", "command_execution", command="ls", exit_code=0)]


def _message(item_id: str, text: str) -> str:
    return _ev("item.completed", item_id, "agent_message", text=text)


REPORT = "BATON_SUMMARY_BEGIN\nWrote Total: 12 into summary.md.\nBATON_SUMMARY_END"


def _stream_script(lines: list[str], *, write_summary: bool = True, hang: float = 0.0) -> str:
    """Python code that prints `lines` one by one, like `codex exec --json` while it works."""
    return (
        "import pathlib, sys, time\n"
        + ("pathlib.Path('summary.md').write_text('Total: 12')\n" if write_summary else "")
        + "print('codex banner on stderr', file=sys.stderr, flush=True)\n"
        + f"for line in {lines!r}:\n"
        + "    print(line, flush=True)\n"
        + "    time.sleep(0.05)\n"
        + f"time.sleep({hang})\n"
    )


# ------------------------------------------------------------------ the counter
def test_counter_counts_each_tool_and_message_once_and_skips_the_rest():
    c = CodexTurnCounter(3)
    lines = [
        '{"type":"thread.started","thread_id":"t"}', '{"type":"turn.started"}',
        "not json at all", "[1, 2]",
        _ev("item.completed", "r1", "reasoning", text="thinking"),       # part of a turn
        _ev("item.updated", "todo", "todo_list", items=[]),
        *_command(1),                                                    # one turn, two events
        _ev("item.started", "f1", "file_change", changes=[]),
        _message("m1", "first"),
    ]
    crossed = [c.feed(line) for line in lines]
    assert c.turns == 3 and not c.over_cap and not any(crossed)
    assert c.last_message == "first"
    assert c.feed(_ev("item.started", "w1", "web_search", query="x")) is True     # the 4th turn crosses
    assert c.over_cap and c.turns == 4
    assert c.feed(_ev("item.started", "mcp1", "mcp_tool_call")) is False         # reported only once
    assert c.feed(_message("m2", "late")) is False and c.last_message == "late"


def test_counter_reads_legacy_item_type_items_without_id_and_failures():
    c = CodexTurnCounter(2)
    c.feed(json.dumps({"type": "item.completed", "item": {"id": "a", "item_type": "command_execution"}}))
    c.feed(json.dumps({"type": "item.started", "item": {"type": "command_execution"}}))   # no id: wait
    assert c.turns == 1
    c.feed(json.dumps({"type": "item.completed", "item": {"type": "command_execution"}}))
    assert c.turns == 2
    c.feed(json.dumps({"type": "turn.failed", "error": {"message": "quota exceeded"}}))
    assert c.failure == "quota exceeded"


def test_log_follower_stops_once_while_the_log_grows_and_keeps_the_last_line(tmp_path):
    log = tmp_path / "task.log"
    log.write_text("== earlier task output\n", encoding="utf-8")
    start = log.stat().st_size
    counter = CodexTurnCounter(2)
    calls: list[int] = []
    follower = LogFollower(log, start, counter, lambda: calls.append(counter.turns), interval=0.01).start()
    with open(log, "a", encoding="utf-8") as f:
        for line in (*_command(1), *_command(2)):
            f.write(line + "\n")
            f.flush()
        time.sleep(0.2)
        assert calls == [] and counter.turns == 2
        f.write(_command(3)[0] + "\n" + _command(4)[0] + "\n")
        f.flush()
        deadline = time.monotonic() + 5
        while not calls and time.monotonic() < deadline:
            time.sleep(0.01)
        f.write(_message("m", "the answer"))          # last line, no newline yet
    follower.finish()
    assert calls == [3]                                # called once, at the first turn past the cap
    assert counter.last_message == "the answer"


# --------------------------------------------------------------------- workers
def _codex_env(tmp_path, script):
    clock, _, briefs, store, _, bridge, calls, stopped, _, _ = _build_env(tmp_path, script_code=script)
    bridge.egress_gateway = FakeGateway()
    bridge.register_mandate(_make_mandate(clock, _folder_task().capabilities), registered_by=OWNER)
    rec = bridge.submit_attempt(_attempt_request("write_summary", 1, worker_id="codex"), _folder_task())
    assert rec.outcome is None, rec.reason
    return briefs, store, rec, calls, stopped


def test_codex_worker_under_the_cap_reports_from_its_last_agent_message(tmp_path):
    lines = [*_command(1), _message("m0", "Looking at the folder."), *_command(2), _message("m1", REPORT)]
    briefs, store, rec, calls, stopped = _codex_env(tmp_path, _stream_script(lines))
    done = _wait_for_task(store, rec.queue_task_id)
    assert done.status == "done", done.message
    inner = calls[0]["inner_cmd"]
    assert inner[:3] == ["codex", "exec", "--json"]
    assert done.summary == "Wrote Total: 12 into summary.md."
    assert (briefs / "summary.md").read_text() == "Total: 12"
    assert "Turns counted by Baton: 4 of 4" in store.log_path(done.id).read_text(encoding="utf-8")
    assert not stopped


def test_codex_worker_past_the_cap_is_stopped_and_nothing_is_published(tmp_path):
    # Mandate cap: 4 turns. The fifth item starts, then "Codex" would keep working for 60 s.
    lines = [*_command(1), *_command(2), *_command(3), *_command(4), _command(5)[0], _message("m", REPORT)]
    briefs, store, rec, _, stopped = _codex_env(tmp_path, _stream_script(lines, hang=60))
    t0 = time.monotonic()
    done = _wait_for_task(store, rec.queue_task_id)
    assert time.monotonic() - t0 < 20                  # well before the 30 s runner timeout
    assert done.status == "failed"
    assert "past its turn cap (4 turns)" in done.message
    assert stopped and stopped[0].startswith("baton-sandbox-policy-")   # the container was stopped
    assert not (briefs / "summary.md").exists()        # the staged write never reached the folder
    log = store.log_path(done.id).read_text(encoding="utf-8")
    # 5 or 6: the fake may print its last message before the 0.1 s poll stops it.
    counted = re.search(r"Turns counted by Baton: (\d+) of 4", log)
    assert counted and int(counted.group(1)) > 4


def test_codex_now_has_an_enforced_cap_and_gemini_still_does_not(tmp_path):
    assert "codex" in workflow_bridge.TURN_CAP_ENFORCEMENT
    _, _, _, _, _, bridge, _, _, _, _ = _build_env(tmp_path)
    assert bridge.turn_cap_denial("codex") is None
    assert "no turn cap" in bridge.turn_cap_denial("gemini")


# ------------------------------------------------------------------ colleagues
def _request(**kw) -> TurnRequest:
    return TurnRequest("s", "review_result", 1, Participant("codex", "Codex", "codex", "gpt-6-luna"),
                       "You review.", "Is it done?", **kw)


def _colleague(tmp_path, script, stopped, *, max_turns=3):
    built: list[list[str]] = []

    def builder(provider, folder, cli, **kw):
        built.append(list(cli))
        return [sys.executable, "-c", script]

    adapter = ContainedColleagueAdapter("codex", admit=lambda p, m: (None, lambda: None), scratch_dir=tmp_path,
                                        command_builder=builder, stop_container_fn=stopped.append,
                                        egress=FakeGateway(), max_turns=max_turns)
    return adapter, built


def test_codex_colleague_answers_with_its_last_agent_message(tmp_path):
    stopped: list[str] = []
    script = _stream_script([*_command(1), _message("m", "Verdict: accept.")], write_summary=False)
    adapter, built = _colleague(tmp_path, script, stopped)
    result = adapter.run_turn(_request())
    assert result.error is None or result.error == "", result.error
    assert result.content == "Verdict: accept."
    assert built == [["codex"]] and not stopped


def test_codex_colleague_past_the_cap_is_stopped(tmp_path):
    stopped: list[str] = []
    lines = [*_command(1), *_command(2), *_command(3), _command(4)[0]]
    adapter, _ = _colleague(tmp_path, _stream_script(lines, write_summary=False, hang=60), stopped)
    t0 = time.monotonic()
    result = adapter.run_turn(_request(timeout_seconds=30))
    assert time.monotonic() - t0 < 20
    assert "past its turn cap (3 turns)" in result.error and result.content == ""
    assert len(stopped) == 1 and stopped[0].startswith("baton-sandbox-colleague-")


def test_codex_colleague_without_an_answer_or_with_a_failure_is_an_error(tmp_path):
    stopped: list[str] = []
    failed = json.dumps({"type": "turn.failed", "error": {"message": "usage limit reached"}})
    adapter, _ = _colleague(tmp_path, _stream_script([failed], write_summary=False) + "sys.exit(1)\n", stopped)
    result = adapter.run_turn(_request())
    assert "Codex exited 1: usage limit reached" in result.error
    adapter, _ = _colleague(tmp_path, _stream_script([*_command(1)], write_summary=False), stopped)
    assert "without an answer" in adapter.run_turn(_request()).error


def test_run_counted_stops_on_cancel_and_timeout(tmp_path):
    hang = [sys.executable, "-c", "import time; time.sleep(60)"]
    stops: list[str] = []
    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    run = run_counted(hang, stdin_text="", counter=CodexTurnCounter(1), timeout=30, env=None, cwd=str(tmp_path),
                      stop=lambda: stops.append("cancel"), cancel_event=cancel)
    assert run.error == "Cancelled"
    run = run_counted(hang, stdin_text="", counter=CodexTurnCounter(1), timeout=0.3, env=None, cwd=str(tmp_path),
                      stop=lambda: stops.append("timeout"))
    assert run.error.startswith("Timed out")
    assert stops == ["cancel", "timeout"]


def test_the_fake_stream_matches_the_real_cli_flags():
    """`codex exec --help` lists `--json` ("Print events to stdout as JSONL"); the
    worker command and the colleague command both pass it before the prompt."""
    cmd, stdin = workflow_bridge._build_container_agent_cmd(
        "codex", prompt="p", model="", effort="", max_turns=4, read_only=True)
    assert "--json" in cmd and cmd[-1] == "-" and stdin == "p"
    from baton.colleague_transport import _codex_args
    args = _codex_args(_request())
    assert args[:2] == ["exec", "--json"] and args[-1] == "-" and "read-only" in args
