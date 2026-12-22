"""HX-07: a run read again from its record, what stands out with its events, and an observer."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from baton import agent_guard, replay, run_trail
from baton.task_store import Task
from test_agents_phase2 import _make_app, _wait
from test_gn164_fork_and_aside import _page

T0 = time.mktime((2026, 12, 21, 23, 50, 0, 0, 0, -1))
SECRET = "ghp_" + "a1B2" * 9
REPORT = "Summary: Done.\nChanges: a.py\nChecks: 12 passed"


def _task(**extra) -> Task:
    base = {"status": "done", "started_at": T0, "finished_at": T0 + 1500, "summary": REPORT, "diff_stat": {"files": 1, "added": 3, "removed": 1},
            "steps": ["23:50:00 Preparing the folder", "23:50:20 Running codex", "00:12:00 Opening the pull request"], "allowed": {"guard": True}}
    return Task("t-1", "u/lector", "One notice per task", extra.pop("details", "Only one."), "codex", "local", T0 - 60, **{**base, **extra})


def _call(tool, what="", kinds=(), after=60.0, **extra):
    return {"tool": tool, "what": what, "kinds": list(kinds), "ts": T0 + after, **extra}


def test_the_run_in_order_past_midnight_and_with_calls_of_unknown_time():
    line = replay.events(_task(), [_call("Edit", "a.py", after=300), _call("Read", "a.py", after=100)])
    assert [(e["n"], e["kind"], e["text"]) for e in line] == [
        (1, "step", "Preparing the folder"), (2, "step", "Running codex"), (3, "call", "a.py"), (4, "call", "a.py"),
        (5, "step", "Opening the pull request")]
    assert line[4]["at"] - T0 == 22 * 60                 # 00:12 is the next day, not 23 hours before
    # Read from the output at the end, they have an order and no hour: in the longest stretch, the agent's.
    loose = replay.events(_task(), [_call("Edit", "a.py", src="stream"), _call("Bash", "", src="stream")])
    assert [(e["tool"], e["at"]) for e in loose][2:4] == [("Edit", None), ("Bash", None)]
    assert replay.coverage(_task(), [_call("Edit", src="stream")]) == {"calls": 1, "source": "stream", "guard": True}
    assert replay.coverage(_task(allowed=None), []) == {"calls": 0, "source": "none", "guard": False}
    assert replay.events(_task(steps=[]), []) == []


def test_each_finding_names_its_events_and_says_how_sure_it_is():
    calls = [_call("Bash", "rm -r build", ["destructive"], 60), *[_call("Read", "a.py", after=70 + n) for n in range(4)],
             _call("Bash", "git push origin", ["network"], 90), _call("Edit", "b.py", after=100)]
    seen = replay.view(_task(), calls, {"summary": "x", "checks": "12 passed"})
    by_rule = {f["rule"]: f for f in seen["findings"]}
    what = {e["n"]: e for e in seen["events"]}
    assert by_rule["destructive"]["sure"] == "seen" and [what[n]["text"] for n in by_rule["destructive"]["events"]] == ["rm -r build"]
    assert by_rule["repeat"]["sure"] == "may" and by_rule["repeat"]["words"] == {"n": 4, "what": "a.py"} and len(by_rule["repeat"]["events"]) == 4
    assert by_rule["network"]["sure"] == "may"           # a push is what a task does
    gap = [what[n]["at"] for n in by_rule["silence"]["events"]]
    assert gap[1] - gap[0] >= replay.SILENCE
    assert [f["sure"] for f in seen["findings"]] == sorted((f["sure"] for f in seen["findings"]), key={"seen": 0, "may": 1}.get)
    assert {"no_checks", "mismatch"}.isdisjoint(by_rule)
    odd = {f["rule"] for f in replay.view(_task(), [], {"summary": "x", "changes": "none", "checks": ""})["findings"]}
    assert {"no_checks", "mismatch"} <= odd
    assert "no_checks" not in {f["rule"] for f in replay.view(_task(summary="All fine."), [], None)["findings"]}


def test_a_long_run_keeps_the_events_a_finding_rests_on():
    calls = [_call("Read", f"{n}.py", after=30 + n / 10) for n in range(1500)]
    calls[700] = _call("Read", ".env", ["secret_read"], 100)
    seen = replay.view(_task(), calls)
    assert len(seen["events"]) == replay.MAX_EVENTS and seen["total"] == 1503
    needed = next(f for f in seen["findings"] if f["rule"] == "secret_read")["events"]
    assert set(needed) <= {e["n"] for e in seen["events"]}


def test_the_journal_keeps_the_time_and_no_secret_leaves_it(tmp_path):
    path = run_trail.journal_path(tmp_path, "t-1")
    path.parent.mkdir(parents=True)
    path.write_text("\n".join(json.dumps(r) for r in (
        {"ts": 5, "tool": "Bash", "kinds": ["network"], "what": f"curl {SECRET}"}, {"ts": True, "tool": "Read", "kinds": []},
        {"ts": 9, "tool": "Edit", "kinds": [], "src": "stream"})), encoding="utf-8")
    first, second, third = run_trail.read(path)
    assert first["ts"] == 5 and "ts" not in second and third["src"] == "stream"
    seen = replay.view(_task(steps=[f"23:50:00 token {SECRET}"]), [first])
    assert SECRET not in json.dumps(seen) and SECRET not in replay.observer_prompt(_task(details=SECRET), seen["events"], {"summary": SECRET})
    assert set(replay.KINDS) == set(agent_guard.JOURNAL_KINDS)


def test_an_opinion_counts_only_with_events_of_the_record():
    line = replay.events(_task(), [_call("Bash", "rm -r build", ["destructive"])])
    said = ("Here it goes:\nFINDING [2, 3] It deleted build/ before testing.\n- FINDING [99] Invented.\nFINDING [] Nothing to show.\n"
            "**FINDING** [#1] The start.\nFINDING [1, 42] Half invented.")
    assert [(f["events"], f["words"]["what"]) for f in replay.opinions(said, line)] == [
        ([2, 3], "It deleted build/ before testing."), ([1], "The start.")]
    assert replay.claims(said) == 5 and replay.opinions("NOTHING", line) == [] and replay.claims("NOTHING") == 0
    assert all(f["sure"] == "opinion" for f in replay.opinions(said, line))
    asked = replay.observer_prompt(_task(), line, {"summary": "Done.", "checks": "12 passed"})
    assert "3. (+1.0 min) Bash rm -r build [destructive]" in asked and "codex" not in asked.lower()
    assert "2. (+0.3 min) Running the agent" in asked


@pytest.fixture
def served(tmp_path, monkeypatch):
    app, _ = _make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    ctx.store.save(_task())
    path = run_trail.journal_path(ctx.store.dir, "t-1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"ts": T0 + 40, "tool": "Bash", "kinds": ["destructive"], "what": "rm -r build"}), encoding="utf-8")
    with TestClient(app) as client:
        yield app, ctx, client, _page(client, "codex")


def test_reading_a_run_starts_nothing(served):
    app, ctx, client, _headers = served
    before = ctx.store.get("t-1")
    for _ in range(2):
        seen = client.get("/api/work/task/t-1/replay").json()
    assert seen["coverage"] == {"calls": 1, "source": "hook", "guard": True} and seen["opinion"] is None and seen["asking"] is None
    assert [c["agent"] for c in seen["choices"]] == ["claude-code", "codex"]
    assert app.state.agent_chats.open_chats() == [] and ctx.store.get("t-1") == before
    assert client.get("/api/work/task/nope/replay").status_code == 404


def test_an_observer_reads_only_the_record_and_changes_nothing(served, monkeypatch):
    app, ctx, client, headers = served
    history = ctx.chat_history
    tid = history.create_thread(agent="codex", model="", effort="", folder_key="scratch", folder_label="scratch", mode="host", title="x")["id"]
    task = _task(chat_thread_id=tid)
    ctx.store.save(task)
    ctx.notes.save("global", "SECRET NOTE")
    before = ctx.store.get("t-1")
    body = {"agent": "claude-code", "model": "claude-opus-4-6"}
    assert client.post("/api/work/task/t-1/observe", json=body).status_code == 403          # the page's token
    assert client.post("/api/work/task/t-1/observe", json={"agent": "gemini"}, headers=headers).status_code == 400
    r = client.post("/api/work/task/t-1/observe", json=body, headers=headers)
    assert r.status_code == 200, r.text
    side = ctx.observers["t-1"]
    assert side.chat.read_only and side.chat.folder.name == "observer" and list(side.chat.folder.glob("*.py")) == []
    sent = next(e["text"] for e in side.chat.events if e["type"] == "user")
    assert "rm -r build" in sent and "SECRET NOTE" not in sent and "12 passed" in sent
    assert client.post("/api/work/task/t-1/observe", json=body, headers=headers).status_code == 409
    monkeypatch.setattr(type(side), "read", lambda self: "FINDING [3] It deleted build/.\nFINDING [77] Invented.")
    got = {}

    def ended():
        got.update(client.get("/api/work/task/t-1/replay").json())
        return got["asking"] is None
    _wait(ended)
    assert got["opinion"]["label"] == "Claude Code · Claude Opus 4.6" and got["opinion"]["dropped"] == 1
    assert [(f["events"], f["sure"]) for f in got["opinion"]["findings"]] == [([3], "opinion")]
    assert "opinion" not in {f["rule"] for f in got["findings"]}          # apart from what the record shows
    assert app.state.agent_chats.open_chats() == [] and ctx.store.get("t-1") == before


def test_a_run_that_goes_on_or_left_no_record_has_no_observer(served):
    _app, ctx, client, headers = served
    body = {"agent": "codex", "model": "gpt-6.2-sol"}
    running, bare = _task(status="running", finished_at=None), _task(steps=[])
    running.id, bare.id = "t-run", "t-bare"
    for one in (running, bare):
        ctx.store.save(one)
        assert client.post(f"/api/work/task/{one.id}/observe", json=body, headers=headers).status_code == 409
    assert client.get("/api/work/task/t-run/replay").json()["choices"] == [] and ctx.observers == {}
