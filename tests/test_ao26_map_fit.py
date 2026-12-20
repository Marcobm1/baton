"""AO-26: Huo makes the map fit before it opens the PR.

A task's agent can leave STATUS.md over the limits of `baton check`; Huo compacts
it in the worktree and commits it with the task. A map that cannot be made to fit
gets one plain line on the task's page and the PR opens anyway; a map that fits is
never touched. The same after Huo's own merge of main into the branch."""

import subprocess

from baton import map_fit
from baton.status import MAX_BYTES, size_warnings

from test_status_merge import _head, _run, _show

DESC = "  " + "Work described at some length so the map grows the way real ones do. " * 2 + "\n"


def task(n: int, done: bool, desc_lines: int = 3) -> str:
    box = "x" if done else " "
    date = "2026-12-01 " if done else ""
    return f"- [{box}] [AA-{n:02d}] {date}Task number {n}\n" + DESC * desc_lines


def status_map(*, finished: int = 0, open_: int = 2, desc_lines: int = 3, logs: int = 6,
               decision: str = "", tick: int = 0, done: str = "") -> str:
    """A map: `finished` ticked tasks with descriptions, `open_` open ones, `logs` log lines.
    `tick` ticks open task number `tick` and `done` adds Done recently lines (the task's side
    of the merge test); `decision` adds decisions (main's side)."""
    tasks = [task(n, False, desc_lines) for n in range(1, open_ + 1)]
    if tick:
        tasks[tick - 1] = task(tick, True, desc_lines)
    tasks += [task(n, True, desc_lines) for n in range(50, 50 + finished)]
    decisions = "- 2026-12-02 (Marco): keep the map short.\n" + decision
    log = "".join(f"- 2026-12-{d:02d} (claude-code): log line {d}.\n" for d in range(28, 28 - logs, -1))
    return ("---\nname: Demo\nstatus: active\npriority: high\nnext: Task number 1\n"
            "updated: 2026-12-20\nupdated_by: claude-code\n---\n\n"
            "## Done recently\n" + done + "- 2026-12-19: one.\n\n"
            "## Next\n### Group (AA)\n" + "".join(tasks) + "\n"
            "## Blockers\n- None\n\n"
            "## Decisions\n" + decisions + "\n"
            "## Log\n" + log)


OVER = status_map(finished=14, desc_lines=4, logs=9)   # ~10.5 KB, 14 finished tasks, 9 log lines
UNFIT = status_map(open_=16)                    # Next's open tasks alone pass 6 KB


def test_fixtures_are_what_the_tests_say():
    assert len(OVER.encode()) > MAX_BYTES
    assert size_warnings(status_map()) == []
    assert any(w.startswith("Next: open tasks take") for w in size_warnings(UNFIT))


# ------------------------------------------------------------------ the module
def test_a_map_over_the_limit_is_compacted_and_the_lines_move_to_the_archives(tmp_path):
    (tmp_path / "STATUS.md").write_text(OVER, encoding="utf-8")
    fitted = map_fit.fit_all(tmp_path, ["STATUS.md", "README.md"], today="2026-12-20")
    assert len(fitted) == 1 and fitted[0].fits
    status = (tmp_path / "STATUS.md").read_text(encoding="utf-8")
    assert size_warnings(status) == [] and "[AA-50]" not in status and "[AA-01]" in status
    done = (tmp_path / "docs" / "tasks-done.md").read_text(encoding="utf-8")
    assert "[AA-50]" in done and "[AA-63]" in done
    assert "log line 20." in (tmp_path / "docs" / "history.md").read_text(encoding="utf-8")
    assert set(fitted[0].written) == {"STATUS.md", "docs/tasks-done.md", "docs/history.md"}
    line = fitted[0].moved_line()
    assert line.startswith("Compacted STATUS.md (")
    assert "14 finished tasks to docs/tasks-done.md" in line and "3 log lines to docs/history.md" in line


def test_a_map_that_fits_is_not_touched(tmp_path):
    text = status_map()
    (tmp_path / "STATUS.md").write_text(text, encoding="utf-8")
    assert map_fit.fit_all(tmp_path, ["STATUS.md"]) == []
    assert (tmp_path / "STATUS.md").read_text(encoding="utf-8") == text
    assert not (tmp_path / "docs").exists()


def test_a_map_that_cannot_fit_says_so_with_the_numbers(tmp_path):
    (tmp_path / "STATUS.md").write_text(UNFIT, encoding="utf-8")
    [fitted] = map_fit.fit_all(tmp_path, ["STATUS.md"])
    assert not fitted.fits and fitted.written == []
    line = fitted.left_line()
    assert line.startswith("STATUS.md still does not fit after compacting: ")
    assert "limit 10 KB" in line and "Next: open tasks take" in line and "(cap 6 KB)" in line
    assert "you decide what leaves the map" in line and "\n" not in line
    assert fitted.lines() == [line]


def test_only_the_maps_baton_reads_and_the_task_changed_count(tmp_path):
    assert map_fit.maps_in(["STATUS.md", "docs/STATUS.md", "projects/web/STATUS.md",
                            "projects/a/b/STATUS.md", "README.md"]) == ["STATUS.md", "projects/web/STATUS.md"]
    web = tmp_path / "projects" / "web"
    web.mkdir(parents=True)
    (web / "STATUS.md").write_text(OVER, encoding="utf-8")
    (tmp_path / "STATUS.md").write_text(OVER, encoding="utf-8")       # not changed by the task
    [fitted] = map_fit.fit_all(tmp_path, ["projects/web/STATUS.md"])
    assert "projects/web/docs/tasks-done.md" in fitted.written
    assert "to projects/web/docs/tasks-done.md" in fitted.moved_line()
    assert (tmp_path / "STATUS.md").read_text(encoding="utf-8") == OVER


# ---------------------------------------------------------------- the whole flow
def _files(origin, ref="baton/t1"):
    return subprocess.run(["git", "-C", str(origin), "show", "--name-only", "--format=", ref],
                          capture_output=True, text=True, check=True).stdout.split()


def test_the_agents_over_limit_map_is_compacted_in_the_tasks_commit(tmp_path, monkeypatch):
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": OVER, "DONE.md": "x"})
    assert t.status == "done" and t.merged, t.message
    status = _show(origin, "baton/t1", "STATUS.md")
    assert size_warnings(status) == []
    assert "[AA-50]" in _show(origin, "baton/t1", "docs/tasks-done.md")
    # One commit: the agent's work and the compacted map together.
    assert {"DONE.md", "STATUS.md", "docs/tasks-done.md", "docs/history.md"} <= set(_files(origin))
    assert any("Compacted STATUS.md (" in s and "to docs/tasks-done.md" in s for s in t.steps)


def test_a_map_that_fits_leaves_the_commit_as_the_agent_made_it(tmp_path, monkeypatch):
    text = status_map()
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": text, "DONE.md": "x"})
    assert t.status == "done" and t.merged, t.message
    assert _show(origin, "baton/t1", "STATUS.md") == text
    assert sorted(_files(origin)) == ["DONE.md", "STATUS.md"]
    assert not any("Compacted" in s or "does not fit" in s for s in t.steps)


def test_a_map_that_cannot_fit_still_opens_the_pr_with_one_line_on_the_page(tmp_path, monkeypatch):
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": UNFIT, "DONE.md": "x"})
    assert t.pr_url and t.status == "done", t.message
    assert _show(origin, "baton/t1", "STATUS.md") == UNFIT
    said = [s for s in t.steps if "still does not fit after compacting" in s]
    assert said and "Next: open tasks take" in said[0]


def test_a_clean_merge_of_main_that_passes_the_limit_is_compacted(tmp_path, monkeypatch):
    # Each side fits on its own; together (main's decision + the task's ticked task) they do not.
    pad = "- 2026-12-03 (Marco): " + "a long decision line that main added meanwhile. " * 5 + "\n"
    base = status_map(open_=11, finished=8)
    line = "- 2026-12-20: " + "what this task did, said at some length. " * 5 + "\n"
    ours = status_map(open_=11, finished=8, tick=11, done=line * 2)
    theirs = status_map(open_=11, finished=8, decision=pad * 3)
    assert size_warnings(ours) == [] and size_warnings(theirs) == []
    monkeypatch.setattr("test_status_merge.BASE", base)
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": ours, "DONE.md": "x"},
                         main_files={"STATUS.md": theirs})
    assert t.status == "done" and t.merged, t.message
    merged = _show(origin, "baton/t1", "STATUS.md")
    assert size_warnings(merged) == [], len(merged.encode())
    assert "a long decision line" in merged and "[AA-11]" not in merged
    assert "[AA-11]" in _show(origin, "baton/t1", "docs/tasks-done.md")
    assert gh.merged == [(9, _head(origin, "baton/t1"))]
    assert any("Merged main into the branch: Compacted STATUS.md" in s for s in t.steps)
