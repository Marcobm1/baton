"""AO-05: what each task cost.

The real Claude Code stream (`stream_lines/claude_subagents.jsonl`) and an agy stream
(`stream_lines/gemini_tools.jsonl`, in the shape the other Gemini tests use) give exact
records; a Codex log gives unknown; an overlapping run marks the quota share as shared;
a real run writes the row, and the task page and Ranking show it."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from baton import run_record
from baton import runner as runner_mod
from baton.i18n import STRINGS
from baton.runner import LocalRepos, Runner, Task, TaskStore

from test_gn226_quota_hold import make_repo, wait
from test_gn228_subagents import _app

LINES = Path(__file__).parent / "stream_lines"
CLAUDE = (LINES / "claude_subagents.jsonl").read_text(encoding="utf-8")
GEMINI = (LINES / "gemini_tools.jsonl").read_text(encoding="utf-8")
CODEX = """OpenAI Codex v0.80.0 (research preview)
--------
workdir: C:/w
model: gpt-6.2-sol
--------
user
Add a file
codex
I will add the file.
exec
bash -lc 'echo hi > a.txt' in C:/w
 succeeded in 0.1s
tokens used
12,345
"""
EN = STRINGS["en"]


def _task(**kw) -> Task:
    base = dict(id="t1", repo="x/demo", title="T", details="", agent="claude-code", where="local",
                created_at=100.0, started_at=160.0, finished_at=880.0, status="done", model="claude-haiku-5-5")
    return Task(**{**base, **kw})


def _window(provider, kind, used, seen, resets=10_000.0):
    return {"provider": provider, "kind": kind, "used": used, "resets_at": resets, "seen_at": seen,
            "expired_reading": False}


# ------------------------------------------------------------------ the logs

def test_the_claude_fixture_gives_an_exact_record():
    s = run_record.claude_stats(CLAUDE)
    # total_cost_usd and duration_api_ms count from the session's start: the largest wins.
    assert s.cost_usd == 0.016514 and s.api_s == 8.4
    # num_turns is per answer (3, 0 and 1): they add up.
    assert s.turns == 4
    assert s.tools == {"Agent": 2} and s.sub_tools == 0 and s.subagents == 2
    assert s.tokens_in is None and s.tokens_out is None and s.tokens_cache is None   # not in this log

    tally = run_record.Tally()
    tally.ran(30.0)
    tally.read("claude-code", CLAUDE)
    row = run_record.build(_task(), tally, {})
    assert (row["wait_s"], row["run_s"], row["agent_s"], row["agent_runs"]) == (60.0, 720.0, 30.0, 1)
    assert (row["tool_calls"], row["subagent_share"], row["turns"]) == (2, 0.0, 4)
    assert row["quota_provider"] == "claude" and row["quota_5h"] is None and row["quota_week"] is None


def test_a_fix_round_is_a_second_session_and_adds_up():
    second = "\n".join([
        json.dumps({"type": "system", "subtype": "init", "session_id": "s2", "model": "m"}),
        json.dumps({"type": "assistant", "session_id": "s2", "parent_tool_use_id": None, "message": {
            "id": "m1", "content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {}}],
            "usage": {"input_tokens": 10, "output_tokens": 1, "cache_read_input_tokens": 100}}}),
        json.dumps({"type": "assistant", "session_id": "s2", "parent_tool_use_id": None, "message": {
            "id": "m1", "content": [{"type": "tool_use", "id": "b", "name": "Read", "input": {}}],
            "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100,
                      "cache_creation_input_tokens": 20}}}),
        json.dumps({"type": "assistant", "session_id": "s2", "parent_tool_use_id": "x", "message": {
            "id": "m2", "content": [{"type": "tool_use", "id": "c", "name": "Bash", "input": {}}]}}),
        json.dumps({"type": "result", "session_id": "s2", "num_turns": 2, "duration_api_ms": 1000,
                    "total_cost_usd": 0.01}),
    ])
    tally = run_record.Tally()
    tally.read("claude-code", CLAUDE)
    tally.read("claude-code", second)
    s = tally.log
    assert s.turns == 6 and s.api_s == 9.4 and round(s.cost_usd, 6) == 0.026514
    assert s.tools == {"Agent": 2, "Bash": 2, "Read": 1} and s.sub_tools == 1
    # One message's usage repeats per content block: only its last one counts.
    assert (s.tokens_in, s.tokens_out, s.tokens_cache) == (30, 5, 100)
    row = run_record.build(_task(), tally, {})
    assert row["tool_calls"] == 5 and row["subagent_share"] == 0.2


def test_the_gemini_fixture_gives_an_exact_record():
    s = run_record.gemini_stats(GEMINI)
    # A step with an id counts once; one without an id counts when it ends.
    assert s.tools == {"read_file": 2, "run_command": 1}
    assert (s.tokens_in, s.tokens_out, s.tokens_cache) == (1000, 250, 3000)
    assert s.turns is None and s.api_s is None and s.cost_usd is None and s.sub_tools is None
    tally = run_record.Tally()
    tally.ran(12.0)
    tally.read("gemini", GEMINI)
    row = run_record.build(_task(agent="gemini", model="gemini-4-neon"), tally, {})
    assert row["tool_calls"] == 3 and row["subagent_share"] is None and row["quota_provider"] == "gemini"


def test_a_codex_log_gives_unknown_never_a_guess():
    tally = run_record.Tally()
    tally.ran(50.0)
    tally.read("codex", CODEX)
    row = run_record.build(_task(agent="codex", model="gpt-6.2-sol"), tally, {})
    for key in ("api_s", "turns", "tool_calls", "tools", "subagents", "subagent_share", "tokens_in",
                "tokens_out", "tokens_cache", "cost_usd", "quota_5h", "quota_week"):
        assert row[key] is None, key
    assert (row["wait_s"], row["run_s"], row["agent_s"]) == (60.0, 720.0, 50.0)   # Baton's own clock
    # Claude or Gemini text that is not their JSON stream is unknown too.
    assert run_record.claude_stats(CODEX).tools is None and run_record.gemini_stats(CODEX).tools is None


def test_providers():
    assert run_record.quota_provider("claude-code") == "claude"
    assert run_record.quota_provider("opencode", "opencode-go/kimi-k3") == "opencode"
    assert run_record.quota_provider("opencode", "opencode/free-model") == ""
    assert run_record.quota_provider("local", "qwen") == ""


# ------------------------------------------------------------------ the quota

def test_the_quota_difference_only_from_a_newer_reading_of_the_same_window():
    windows = [_window("claude", "5h", 20.0, 100.0), _window("claude", "week", 40.0, 100.0),
               _window("codex", "5h", 90.0, 100.0)]
    start = run_record.quota_snapshot(windows, "claude")
    assert set(start) == {"5h", "week"} and start["5h"]["used"] == 20.0
    assert run_record.quota_delta(start["5h"], {"used": 24.3, "resets_at": 10_030.0, "seen_at": 200.0}) == 4.3
    assert run_record.quota_delta(start["5h"], {"used": 24.3, "resets_at": 10_000.0, "seen_at": 100.0}) is None
    assert run_record.quota_delta(start["5h"], {"used": 2.0, "resets_at": 28_000.0, "seen_at": 200.0}) is None
    assert run_record.quota_delta(start["5h"], None) is None
    assert run_record.quota_snapshot(windows, "") == {}

    tally = run_record.Tally(quota_start=start)
    row = run_record.build(_task(), tally, run_record.quota_snapshot(
        [_window("claude", "5h", 24.0, 300.0), _window("claude", "week", 41.0, 300.0)], "claude"))
    assert row["quota_5h"] == 4.0 and row["quota_week"] == 1.0


def test_an_overlapping_run_marks_the_share_as_shared(tmp_path):
    first = run_record.build(_task(id="a", started_at=100.0, finished_at=500.0), run_record.Tally(), {})
    first["quota_5h"] = 3.0
    assert run_record.write(tmp_path, first)
    assert run_record.write(tmp_path, first) is False                 # written once
    assert run_record.get(tmp_path, "a")["shared"] is False

    # Overlaps "a" (same provider): shared.
    second = run_record.build(_task(id="b", started_at=400.0, finished_at=900.0), run_record.Tally(), {})
    run_record.write(tmp_path, second)
    assert run_record.get(tmp_path, "b")["shared"] is True
    assert run_record.get(tmp_path, "a")["shared"] is True            # its share held b's work too
    # Another provider at the same time, or the same one later: not shared.
    other = run_record.build(_task(id="c", agent="codex", started_at=400.0, finished_at=900.0), run_record.Tally(), {})
    later = run_record.build(_task(id="d", started_at=1000.0, finished_at=1200.0), run_record.Tally(), {})
    run_record.write(tmp_path, other)
    run_record.write(tmp_path, later)
    assert run_record.get(tmp_path, "c")["shared"] is False and run_record.get(tmp_path, "d")["shared"] is False
    # Another task of the provider still running when this one ends: shared.
    now = run_record.build(_task(id="e", started_at=2000.0, finished_at=2100.0), run_record.Tally(), {})
    run_record.write(tmp_path, now, overlapping_now=True)
    assert run_record.get(tmp_path, "e")["shared"] is True


# ------------------------------------------------------------------ the line and the table

def test_the_task_page_line():
    record = {"run_s": 720.0, "tool_calls": 41, "quota_5h": 4.2, "shared": False}
    assert run_record.line(record, EN) == "12m · 41 tool calls · about 4 % of the 5-hour window"
    assert run_record.line({**record, "shared": True, "quota_5h": 0.4, "tool_calls": 1}, EN) == (
        "12m · 1 tool call · under 1 % of the 5-hour window (shared with another task)")
    assert run_record.line({"run_s": 50.0, "tool_calls": None, "quota_5h": None}, EN) == "50s"
    assert run_record.line(None, EN) == ""
    assert "llamadas a herramientas" in run_record.line(record, STRINGS["es"])


def test_ranking_medians_count_only_measured_runs(tmp_path):
    for i, (calls, q, start) in enumerate([(10, 2.0, 0), (20, None, 1000), (None, 8.0, 2000), (40, 6.0, 2050)]):
        row = run_record.build(_task(id=f"r{i}", started_at=float(start), finished_at=start + 100.0 + i * 60),
                               run_record.Tally(), {})
        row["tool_calls"], row["quota_5h"] = calls, q
        run_record.write(tmp_path, row)
    codex = run_record.build(_task(id="x", agent="codex", model="", started_at=5000.0, finished_at=5060.0),
                             run_record.Tally(), {})
    run_record.write(tmp_path, codex)
    rows = run_record.by_agent(tmp_path)
    claude = next(r for r in rows if r["agent"] == "claude-code")
    assert claude["runs"] == 4 and claude["run_n"] == 4 and claude["run_s"] == 190.0
    assert (claude["tool_calls"], claude["tool_calls_n"]) == (20, 3)
    # r2 and r3 overlap: both shared, so only r0's quota share counts.
    assert (claude["quota_5h"], claude["quota_5h_n"], claude["shared_n"]) == (2.0, 1, 2)
    cx = next(r for r in rows if r["agent"] == "codex")
    assert cx["tool_calls_n"] == 0 and cx["quota_5h_n"] == 0 and cx["run_n"] == 1


# ------------------------------------------------------------------ a real run

def test_a_real_claude_run_writes_its_record(tmp_path, monkeypatch):
    work = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "https://github.com/x/demo/pull/5")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: ""
    readings = iter([[_window("claude", "5h", 10.0, time.time() - 60, resets=time.time() + 3600)],
                     [_window("claude", "5h", 13.0, time.time() + 1, resets=time.time() + 3600)]])
    r.quota_windows = lambda: next(readings, [])
    fixture = tmp_path / "stream.jsonl"
    fixture.write_text(CLAUDE, encoding="utf-8")
    script = (f"import sys; sys.stdout.reconfigure(encoding='utf-8'); open('a.txt','w').write('x'); "
              f"sys.stdout.write(open({str(fixture)!r}, encoding='utf-8').read())")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", script]
    r.submit(Task("cc", "x/demo", "Cost", "", "claude-code", "local", time.time(), branch="baton/cc",
                  base="main", model="claude-haiku-5-5", effort="low"))
    done = wait(store, "cc")
    assert done.status == "done", done.message
    record = None
    for _ in range(1200):
        record = run_record.get(store.dir, "cc")
        if record:
            break
        time.sleep(0.05)
    assert record is not None
    assert (record["agent"], record["model"], record["effort"]) == ("claude-code", "claude-haiku-5-5", "low")
    assert record["turns"] == 4 and record["tool_calls"] == 2 and record["tools"] == {"Agent": 2}
    assert record["cost_usd"] == 0.016514 and record["api_s"] == 8.4 and record["subagents"] == 2
    assert record["agent_runs"] == 1 and record["agent_s"] is not None and record["run_s"] >= record["agent_s"]
    assert record["quota_5h"] == 3.0 and record["shared"] is False and record["quota_week"] is None


def test_the_task_page_and_ranking_show_it(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    store.save(Task("done1", "u/one", "Done", "", "claude-code", "local", 1.0, status="done",
                    started_at=10.0, finished_at=730.0, model="claude-opus-5"))
    row = run_record.build(store.get("done1"), run_record.Tally(), {})
    row["tool_calls"], row["quota_5h"] = 41, 4.2
    run_record.write(store.dir, row)
    page = client.get("/tasks/done1").text
    assert "12m · 41 tool calls · about 4 % of the 5-hour window" in page
    store.save(Task("plain", "u/one", "Plain", "", "codex", "local", 1.0, status="done", finished_at=2.0))
    assert "run-cost" not in client.get("/tasks/plain").text          # no record: no line
    ranking = client.get("/ranking").text
    assert 'id="costs"' in ranking and "What tasks cost" in ranking and "claude-opus-5" in ranking
