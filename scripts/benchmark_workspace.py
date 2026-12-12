"""Run with python -m scripts.benchmark_workspace from the checkout. No real data."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from baton import ranking_view, task_filter
from baton.task_store import Task, TaskStore


def milliseconds(fn):
    fn()
    samples = []
    for _ in range(7):
        start = perf_counter()
        fn()
        samples.append((perf_counter() - start) * 1000)
    return round(median(samples), 2)


def compare(store, size):
    store.save_many([
        Task(str(i), f"repo{i % 12}", f"Task {i}", "a" * 1000, "codex", "local", float(i),
             status="done" if i % 5 else "failed", summary="x" * 1500)
        for i in range(size)
    ])

    def previous(q):
        history = store.all()  # Synthetic fixture contains only finished tasks.
        task_filter.tally(history, lambda x: x.repo)
        task_filter.tally(history, task_filter.agent_key)
        tests = task_filter.predicates(query=q)
        task_filter.facets(history, tests)
        page = ranking_view.paginate(task_filter.apply(history, tests), 1, ranking_view.PER_PAGE_TASKS)
        any(task_filter.pr_open(t) for t in history)
        return page

    def current(q):
        return store.history_page(query=q, repo="", agent="", pr=False, status="all", page_number=1)[1]

    for query in ("", "task 42"):
        assert previous(query) == current(query)
        print(size, query or "history", milliseconds(lambda q=query: previous(q)), milliseconds(lambda q=query: current(q)))
    print(size, "overview reads", milliseconds(store.all), milliseconds(store.project_overview))


if __name__ == "__main__":
    print("rows case previous_ms current_ms")
    for size in (100, 1000, 5000):
        with TemporaryDirectory() as folder:
            compare(TaskStore(Path(folder)), size)
