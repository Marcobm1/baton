"""Parity with full-history reads and regression guards against decoding every task."""
from baton import task_defaults, task_filter, task_store
from baton.db import connect
from baton.ranking_view import paginate, PER_PAGE_TASKS
from baton.routes.api import tasks_overview, FINISHED_SHOWN
from baton.task_store import Task, TaskStore


def job(i, status="done", **fields):
    task = Task(id=f"task{i}", created_at=i, title=f"Test {i}", details="long prompt", agent="codex",
                repo="me/demo", where="local", status=status)
    for name, value in fields.items():
        setattr(task, name, value)
    return task


def test_history_page_reads_only_visible_details(tmp_path, monkeypatch):
    store = TaskStore(tmp_path)
    rows = [job(i, "failed" if i % 4 == 0 else "done", summary="Straße" if i % 2 else "Other")
            for i in range(100)]
    rows += [job(101, "running"), job(102, "queued"), job(103, "sent", where="cloud")]
    rows[1].status_project_id, rows[1].status_task_id = "p", "item"
    store.save_many(rows)
    history = [t for t in store.all() if t.status not in ("running", "queued")]
    decoded = []
    real = task_store._task_from_row

    def track(row):
        decoded.append(row["id"])
        return real(row)

    monkeypatch.setattr(task_store, "_task_from_row", track)
    for query in ("", "STRASSE"):
        decoded.clear()
        active, _, _, _, _, _, facets, page, links = store.listing(query, "", "", False, "all", 2, True)
        tests = task_filter.predicates(query=query)
        assert page == paginate(task_filter.apply(history, tests), 2, PER_PAGE_TASKS)
        assert facets == task_filter.facets(history, tests)
        assert {t.id for t in active} == {"task101", "task102"}
        assert links == [("p", "item")]
        assert len(decoded) == 2 + PER_PAGE_TASKS


def test_recent_and_older_decisions(tmp_path):
    store = TaskStore(tmp_path)
    archive = [job(i, finished_at=i+1) for i in range(100)]
    archive[1].pr_url = "https://github.com/me/demo/pull/42"
    archive[2].status = "failed"
    archive[3].finished_at = 1000
    store.save_many(archive + [job(110, "sent", where="cloud"), job(111, "sent", summary="sent", where="cloud"),
                               job(112, "running"), job(113, "queued", predecessor_runs=["task1"])])
    all_tasks = store.all()
    assert tasks_overview(store.overview(FINISHED_SHOWN), {}) == tasks_overview(all_tasks, {})
    assert {t.id for t in store.overview(0, decisions=True)} == {"task1", "task2", "task112", "task113"}
    assert {t.id for t in store.active(parents=True)} == {"task1", "task112", "task113"}
    assert [t.id for t in store.recovery_candidates()] == ["task112"]
    with connect(tmp_path) as db:
        db.execute("DELETE FROM task_jobs WHERE task_id='task1'")
    assert [t.id for t in store.recovery_candidates()] == ["task112", "task1"]


def test_form_choices_and_duplicate_titles(tmp_path):
    store = TaskStore(tmp_path)
    store.save_many([job(1, repo="me/Ä"), job(2, title="Same"), job(3, title="SAME"),
                     job(4, details="x"*5001), job(5, where="cloud", priority="high")])
    allowed = {"me/Ä"}
    current = store.form_history(allowed)
    assert task_defaults.last_repo(current, allowed) == "me/Ä"
    assert task_defaults.last_used(current) == task_defaults.last_used(store.all())
    assert task_defaults.last_priority(current, ("high", "normal")) == "high"
    assert store.recent_for_repo("me/demo") == task_defaults.recent_for_repo(store.all(), "me/demo")
    assert [x.id for x in store.for_repo("ME/ä")] == ["task1"]
