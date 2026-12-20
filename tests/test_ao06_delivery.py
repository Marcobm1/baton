"""AO-06: who delivers working code.

Fixture tasks (a fix round, a flake, a red first run, a report that says green) give
exact rates; fix rounds count with the task they fix; under five tasks a rate says
"not enough data" and the row gets no place; the step texts read here are the ones
the runner writes."""

from __future__ import annotations

import inspect

from baton import delivery, evidence, review_merge, run_record
from baton import runner as runner_mod
from baton.delivery import Delivery, claims_green, first_checks
from baton.flaky import FlakyLog
from baton.task_store import Task

from test_gn228_subagents import _app

PASSED = "10:00:00 Tests passed on GitHub"
RERUN = "10:00:00 Tests failed on GitHub (test_x); re-running the failed jobs once"


def _save(store, tid, start, end, *, agent="claude-code", model="claude-opus-5", repo="x/demo",
          quota=None, shared=False, **kw):
    task = Task(tid, repo, f"Task {tid}", "secret details", agent, "local", start - 10,
                status=kw.pop("status", "done"), started_at=start, finished_at=end, model=model, **kw)
    store.save(task)
    if quota is not None:
        row = run_record.build(store.get(tid), run_record.Tally(), {})
        row["quota_5h"] = quota
        run_record.write(store.dir, row, overlapping_now=shared)
    return task


def _fixture(store):
    # a: green first time, merged, approved; its report says green.
    _save(store, "a", 1000, 1600, steps=[PASSED, "10:05:00 Merged into main"], merged=True,
          review="Verdict: APPROVE", summary="Checks: pytest -q: 12 passed", quota=2.0)
    # b: red first run (after the one re-run), so a fix round, which merged. It said green.
    _save(store, "b", 2000, 2300, quota=1.0, summary="All tests pass.",
          steps=[RERUN, "10:09:00 Not merged: the tests failed on GitHub again after a re-run: test_x",
                 "10:09:01 Queued one automatic fix round from baton/b: b-fix"])
    _save(store, "b-fix", 2400, 2700, fix_of="b", merged=True, steps=[PASSED], quota=0.5)
    # c: a flake (failed, passed on the re-run), merged after the reviewer FIXED it; its share was shared.
    _save(store, "c", 3000, 4200, merged=True, review="**Verdict:** FIXED", summary="ruff check: OK",
          steps=[RERUN, "10:20:00 Tests passed on GitHub after one re-run; flaky: test_x"], quota=3.0,
          shared=True)
    # d: no CI in that repository, the reviewer blocked it; the report admits it ran nothing.
    _save(store, "d", 5000, 5060, review="Verdict: BLOCK", summary="I could not run the tests.",
          steps=["10:30:00 This repository runs no tests on GitHub"])
    # e: the agent failed; no PR.
    _save(store, "e", 6000, 6120, status="failed")
    # f: red first run, no round (a real failure it reported).
    _save(store, "f", 7000, 7240, summary="3 passed, 1 failed",
          steps=["10:40:00 Not merged: the tests failed on GitHub: test_z"])
    # Never counted: an inbox task, a work folder, a cancelled one, a cloud one.
    _save(store, "u", 8000, 8100, merged=True, untrusted=True)
    _save(store, "w", 8000, 8100, merged=True, repo="folder:private")
    _save(store, "k", 8000, 8100, status="cancelled")
    store.save(Task("cl", "x/demo", "Cloud", "", "claude-code", "cloud", 1, status="done",
                    started_at=2, finished_at=3, merged=True))
    # Codex in another repository: two tasks; g's flake is known only from flaky.json.
    _save(store, "g", 9000, 9300, agent="codex", model="", repo="x/other", merged=True)
    _save(store, "h", 9400, 9500, agent="codex", model="", repo="x/other", steps=[PASSED], merged=True)


def test_fixture_tasks_give_exact_rates(tmp_path, monkeypatch):
    _, _, store = _app(tmp_path, monkeypatch)
    _fixture(store)
    items = store.delivery_history({"g"})
    assert {d.task_id for d in items} == {"a", "b", "c", "d", "e", "f", "g", "h"}   # b-fix folds into b
    b = next(d for d in items if d.task_id == "b")
    assert b.fixed and not b.merged and b.checks == "red" and b.claimed
    assert b.seconds == 600 and b.quota == 1.5                                    # with its fix round
    assert next(d for d in items if d.task_id == "c").quota is None              # shared: unknown
    assert next(d for d in items if d.task_id == "g").checks == "flake"          # from flaky.json

    claude, codex = delivery.table(items)
    assert (claude["agent"], claude["model"], claude["n"], claude["rank"]) == ("claude-code", "claude-opus-5", 6, 1)
    assert claude["merged"] == {"wins": 2, "n": 6, "pct": 33, "lo": 10, "hi": 70, "enough": True}
    assert (claude["merged"]["lo"], claude["merged"]["hi"]) == evidence.interval(2, 6)
    # a green, c a flake (green), b and f red; d and e unknown.
    assert claude["green"] == {"wins": 2, "n": 4, "pct": 50, "lo": 15, "hi": 85, "enough": False}
    assert claude["flakes"] == 1
    assert (claude["reworked"]["wins"], claude["reworked"]["n"]) == (2, 3)       # FIXED and BLOCK of 3
    # a, b and c said green (d could not run, f reported a failure); b was red.
    assert (claude["said_green"]["wins"], claude["said_green"]["n"]) == (1, 3)
    assert claude["seconds"] == 420                       # 60 120 240 600 600 1200
    assert (claude["quota"], claude["quota_n"]) == (1.75, 2)
    # Codex: two tasks: not enough data, no place, listed after.
    assert codex["agent"] == "codex" and codex["n"] == 2 and codex["rank"] is None and not codex["enough"]
    assert (codex["green"]["wins"], codex["green"]["n"], codex["flakes"]) == (2, 2, 1)

    only = delivery.table(items, "x/other")
    assert [r["agent"] for r in only] == ["codex"]


def test_order_only_with_five_tasks_by_the_lower_end():
    def runs(agent, merged, n):
        return [Delivery(f"{agent}{i}", agent, "", "x/demo", i < merged, False, "green", "", False, 60.0, None)
                for i in range(n)]
    rows = delivery.table(runs("codex", 9, 10) + runs("gemini", 5, 5) + runs("aider", 4, 4)
                          + runs("claude-code", 4, 5))
    assert [(r["agent"], r["rank"]) for r in rows] == [
        ("codex", 1), ("gemini", 2), ("claude-code", 3), ("aider", None)]
    # The lower end rewards evidence: 9 of 10 (60-98 %) goes before 5 of 5 (57-100 %).
    assert rows[0]["merged"]["lo"] > rows[1]["merged"]["lo"]
    assert rows[3]["merged"]["enough"] is False
    assert delivery.table([]) == []


def test_first_checks_reads_only_the_first_outcome():
    assert first_checks([PASSED, "Not merged: the tests failed on GitHub: x"]) == "green"
    assert first_checks([RERUN, "Tests passed on GitHub after one re-run; flaky: x"]) == "flake"
    assert first_checks(["Not merged: the tests failed on GitHub: x", PASSED]) == "red"
    assert first_checks(["Not merged: the tests were still running after 30 minutes"]) is None
    assert first_checks(["This repository runs no tests on GitHub", PASSED]) is None
    assert first_checks([]) is None and first_checks(["Agent finished"]) is None


def test_what_counts_as_a_report_saying_green():
    for text in ("pytest -q: 312 passed in 40s", "All tests pass.", "ruff check baton tests: OK",
                 "Checks: baton check STATUS.md passed", "Las pruebas pasan en local.", "Tests: en verde"):
        assert claims_green(text), text
    for text in ("", "3 passed, 1 failed", "I could not run the tests.", "Tests failed on Windows.",
                 "No pude ejecutar las pruebas; ruff OK", "Updated the docs."):
        assert not claims_green(text), text


def test_the_step_texts_are_the_ones_the_runner_writes():
    source = inspect.getsource(review_merge)
    assert 'step("Tests passed on GitHub")' in source
    assert '"Tests passed on GitHub after one re-run; flaky: "' in source
    assert 'raise ChecksFailed("the tests failed on GitHub: "' in source
    assert 'f"the tests failed on GitHub again after a re-run: {names}"' in source
    assert 'step("This repository runs no tests on GitHub")' in source
    assert 'step(f"Not merged: {exc}")' in inspect.getsource(runner_mod.Runner._merge_published)


def test_ranking_links_the_view_and_it_shows_no_task_text(tmp_path, monkeypatch):
    _, client, store = _app(tmp_path, monkeypatch)
    assert "No finished local task yet." in client.get("/ranking/delivery").text
    _fixture(store)
    FlakyLog(store.dir).record("x/other", "abc", ["test_y"], task_id="g")
    assert "/ranking/delivery" in client.get("/ranking").text
    page = client.get("/ranking/delivery").text
    assert "Who delivers working code" in page and 'id="delivery"' in page
    assert "33 % <small class=\"muted\">2/6 · 10–70 %</small>" in page
    assert "not enough data" in page and "1 flaky" in page
    assert "secret details" not in page and "Task a" not in page and "12 passed" not in page
    other = client.get("/ranking/delivery?repo=x/other").text
    assert "Codex" in other and "claude-opus-5" not in other
    assert "claude-opus-5" in client.get("/ranking/delivery?repo=nope").text   # unknown repo: all
    _, client_es, _ = _app(tmp_path, monkeypatch, lang="es")
    assert "Quién entrega código que funciona" in client_es.get("/ranking/delivery").text
