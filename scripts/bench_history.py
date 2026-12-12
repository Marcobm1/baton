"""Reproduce the large-history benchmark without starting workers or calling any provider."""
import argparse
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from baton import quotas
from baton.config import Settings
from baton.task_store import Task
from baton.web import create_app


def seed(n):
    for i in range(n):
        active = i >= n-8
        yield Task(id=f"job{i}", repo=f"demo/repo{i%25}", title=f"Update module {i}",
                   where="local", agent="codex", created_at=1700000000+i,
                   status="queued" if active else "done", finished_at=None if active else 1700000001+i,
                   summary="" if active else "Change summary. " * 80 + ("needle" if i % 100 == 0 else ""),
                   steps=["checked file " + str(j) for j in range(12)],
                   details="Task description. " * 100, review="Review. " * 80)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", type=int, default=5000)
    parser.add_argument("--runs", type=int, default=15)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp, patch.object(quotas, "all_windows", return_value=[]):
        client = TestClient(create_app(Settings(data_dir=Path(tmp), self_update=False, lang="es")))
        ctx = client.app.state.ctx
        ctx.store.save_many(list(seed(args.tasks)))
        ctx.hub.load = AsyncMock(return_value=([], []))
        ctx.runner.agents_available = lambda: dict.fromkeys(["claude-code", "codex", "local", "gemini", "opencode"], "-")
        ctx.machines.list_machines = lambda **kwargs: []
        ctx.token_usage = lambda: {"apps": []}
        urls = ["/home", "/inbox", "/agents", "/tasks/new", "/tasks", "/tasks?view=board",
                "/tasks?q=needle", "/api/tasks", "/api/recent-tasks?repo=demo/repo1", "/commands", "/", "queue"]
        for url in urls:
            times = []
            for _ in range(args.runs+1):
                start = time.perf_counter()
                if url == "queue":
                    assert len(ctx.runner.queued()) == min(8, args.tasks)
                else:
                    response = client.get(url, headers={"accept-encoding": "identity"})
                    assert response.status_code == 200 and not response.history, url
                times.append(1000 * (time.perf_counter()-start))
            print(url, round(statistics.median(times[1:]), 3), flush=True)


if __name__ == "__main__":
    main()
