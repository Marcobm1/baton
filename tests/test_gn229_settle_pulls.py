"""GN-229: "Needs you" counts only pull requests still open.

A background step in `LeftOpenWatch.tick` reads, a few a round, what GitHub says of
finished tasks' pull requests: merged sets `merged`, closed sets `pr_closed`, and
neither waits on the owner any more. GitHub is faked; no network.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from baton import github as github_mod
from baton import plain_report, task_card, task_filter
from baton.config import Settings
from baton.github import GitHubError, Hub
from baton.left_open import FAIL_PAUSE, FAIL_PAUSE_MAX, LEFT_OPEN, OPEN_EVERY, PR_BATCH, WAITING_PR, LeftOpenWatch
from baton.task_store import Task, TaskStore

from test_gn205_api_tokens import _app, _bearer
from test_pr_state import FakeGitHubPR, _setup_app
from test_pr_state import _task as _page_task


class FakeGitHub:
    """`pr_settle_state` answers from `states` (number -> "open" | "merged" | "closed" | an exception)."""

    def __init__(self, states: dict[int, object]):
        self.states = states
        self.calls: list[int] = []
        self.invalidated: list[str] = []

    def pr_settle_state(self, repo: str, number: int) -> str:
        self.calls.append(number)
        answer = self.states[number]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def invalidate_pulls(self, repo: str) -> None:
        self.invalidated.append(repo)


def _pr_task(number: int, finished: float = 100.0, **kw) -> Task:
    fields = dict(id=f"t{number}", repo="u/demo", title=f"Task {number}", details="", agent="claude-code",
                  where="local", created_at=finished - 10, finished_at=finished, status="done",
                  branch=f"baton/t{number}", pr_url=f"https://github.com/u/demo/pull/{number}",
                  message="Pull request left open for you: checks failed")
    return Task(**(fields | kw))


def _watch(store: TaskStore, gh: FakeGitHub, now: list[float]) -> LeftOpenWatch:
    logged: list[str] = []
    runner = SimpleNamespace(store=store, github=gh, _log=lambda task, text: logged.append(f"{task.id} {text}"))
    watch = LeftOpenWatch(runner, clock=lambda: now[0])
    watch.logged = logged
    return watch


def test_merged_and_closed_settle_open_stays_and_an_error_changes_nothing(tmp_path):
    store = TaskStore(tmp_path)
    store.save_many([_pr_task(1, 100), _pr_task(2, 200), _pr_task(3, 300), _pr_task(4, 400)])
    gh = FakeGitHub({1: "merged", 2: "closed", 3: "open", 4: GitHubError("Could not read", 502)})
    now = [10_000.0]
    watch = _watch(store, gh, now)

    assert watch.settle_pulls(now[0]) == [("t1", "merged"), ("t2", "closed"), ("t3", "open"), ("t4", "error")]
    assert store.get("t1").merged and not store.get("t1").pr_closed
    assert store.get("t2").pr_closed and not store.get("t2").merged
    assert not store.get("t3").merged and not store.get("t3").pr_closed
    assert not store.get("t4").merged and not store.get("t4").pr_closed
    assert gh.invalidated == ["u/demo", "u/demo"]
    assert any("t2" in line and "closed without merging" in line for line in watch.logged)
    # Needs you: only the open one and the one GitHub did not answer for.
    keys = task_card.needs_owner_keys(store.maybe_waiting_on_owner())
    assert sorted(keys) == ["t3:pr", "t4:pr"]


def test_a_settled_task_is_never_read_again_and_an_open_one_waits(tmp_path):
    store = TaskStore(tmp_path)
    store.save_many([_pr_task(1, 100), _pr_task(2, 200), _pr_task(3, 300)])
    gh = FakeGitHub({1: "merged", 2: "closed", 3: "open"})
    now = [10_000.0]
    watch = _watch(store, gh, now)
    watch.settle_pulls(now[0])
    gh.calls.clear()

    now[0] += OPEN_EVERY - 1
    assert watch.settle_pulls(now[0]) == [] and gh.calls == []
    now[0] += 1
    assert watch.settle_pulls(now[0]) == [("t3", "open")]
    for _ in range(5):
        now[0] += OPEN_EVERY
        watch.settle_pulls(now[0])
    assert 1 not in gh.calls and 2 not in gh.calls


def test_oldest_first_and_at_most_a_batch_a_round(tmp_path):
    store = TaskStore(tmp_path)
    count = PR_BATCH + 2
    # Saved newest first, so the order comes from finished_at, not from the insert.
    store.save_many([_pr_task(n, 1000 - n * 10) for n in range(1, count + 1)])
    gh = FakeGitHub({n: "open" for n in range(1, count + 1)})
    now = [10_000.0]
    watch = _watch(store, gh, now)
    watch.settle_pulls(now[0])
    assert gh.calls == list(range(count, count - PR_BATCH, -1))   # the oldest finished
    now[0] += 60
    watch.settle_pulls(now[0])
    assert gh.calls[PR_BATCH:] == [2, 1]                            # the rest, never read before


def test_a_rate_limit_stops_the_round_and_waits_for_githubs_time(tmp_path):
    store = TaskStore(tmp_path)
    store.save_many([_pr_task(1, 100), _pr_task(2, 200)])
    now = [10_000.0]
    gh = FakeGitHub({1: GitHubError("paused", 403, now[0] + 600), 2: "merged"})
    watch = _watch(store, gh, now)
    assert watch.settle_pulls(now[0]) == [("t1", "paused")]
    assert gh.calls == [1]                     # the round stopped: t2 was not asked
    now[0] += 599
    assert watch.settle_pulls(now[0]) == [] and gh.calls == [1]
    now[0] += 1
    gh.states[1] = "closed"
    assert watch.settle_pulls(now[0]) == [("t1", "closed"), ("t2", "merged")]


def test_a_failed_read_pauses_that_task_doubling_to_fifteen_minutes(tmp_path, caplog):
    store = TaskStore(tmp_path)
    store.save(_pr_task(1))
    gh = FakeGitHub({1: httpx.ConnectError("down")})
    now = [10_000.0]
    watch = _watch(store, gh, now)
    pauses = []
    with caplog.at_level("WARNING", logger="baton.left_open"):
        for _ in range(7):
            watch.settle_pulls(now[0])
            fails, retry_at = watch._pr_fail["t1"]
            pauses.append(retry_at - now[0])
            assert watch.settle_pulls(retry_at - 1) == []
            now[0] = retry_at
    assert pauses == [FAIL_PAUSE, 2 * FAIL_PAUSE, 4 * FAIL_PAUSE, 8 * FAIL_PAUSE, FAIL_PAUSE_MAX,
                      FAIL_PAUSE_MAX, FAIL_PAUSE_MAX]
    assert "ConnectError" in caplog.text
    gh.states[1] = "merged"
    assert watch.settle_pulls(now[0]) == [("t1", "merged")] and "t1" not in watch._pr_fail


def test_nothing_is_read_without_a_token_or_a_pull_request_url(tmp_path):
    store = TaskStore(tmp_path)
    store.save_many([_pr_task(1), _pr_task(2, pr_url="https://github.com/u/demo/issues/2")])
    gh = FakeGitHub({1: "merged"})
    gh.settings = SimpleNamespace(github_token="")
    now = [10_000.0]
    watch = _watch(store, gh, now)
    assert watch.settle_pulls(now[0]) == [] and gh.calls == []
    gh.settings.github_token = "t"
    assert watch.settle_pulls(now[0]) == [("t1", "merged")]


def test_tick_settles_every_minute(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_pr_task(1))
    gh = FakeGitHub({1: "closed"})
    now = [10_000.0]
    watch = _watch(store, gh, now)
    watch._next_sync = float("inf")            # the 30-minute branch sync is not under test here
    watch.tick()
    assert store.get("t1").pr_closed and gh.calls == [1]


def test_closed_is_not_left_open_and_does_not_hold_a_wait_alert(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_pr_task(1, pr_closed=True))
    store.save(Task(id="next", repo="u/demo", title="Next", details="", agent="codex", where="local",
                    created_at=time.time(), status="queued", status_project_id="u/demo",
                    status_task_id="DM-02", predecessor_runs=["t1"], message=WAITING_PR))
    watch = _watch(store, FakeGitHub({}), [10_000.0])
    assert store.get("t1").message.startswith(LEFT_OPEN)
    assert watch.left_open() == []
    assert watch.check_waits(0.0) == [] and watch.check_waits(10 ** 9) == []


def test_sync_one_records_what_it_learns(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_pr_task(1, base="main"))
    gh = FakeGitHub({1: "closed"})
    runner = SimpleNamespace(store=store, github=gh, repos={"u/demo": tmp_path}, _log=lambda *a: None)
    assert LeftOpenWatch(runner).sync_one(store.get("t1")) == "closed"
    assert store.get("t1").pr_closed


# --- what counts -----------------------------------------------------------------

def test_api_needs_and_the_pr_open_filter_count_only_open_pull_requests(tmp_path, monkeypatch):
    app = _app(tmp_path, monkeypatch)
    store = app.state.ctx.store
    store.save_many([_pr_task(1, 100), _pr_task(2, 200), _pr_task(3, 300)])
    watch = _watch(store, FakeGitHub({1: "merged", 2: "closed", 3: "open"}), [10_000.0])
    _, raw = app.state.ctx.api_tokens.create("Telegram assistant")
    before = TestClient(app).get("/api/needs", headers=_bearer(raw)).json()["keys"]
    assert sorted(before) == ["t1:pr", "t2:pr", "t3:pr"]
    watch.settle_pulls(10_000.0)
    assert TestClient(app).get("/api/needs", headers=_bearer(raw)).json()["keys"] == ["t3:pr"]
    _, page, facets, *_ = store.history_page(query="", repo="", agent="", pr=True, status="all", page_number=1)
    assert facets["pr"] == 1 and [x.id for x in page["items"]] == ["t3"]
    assert [task_filter.pr_open(store.get(f"t{n}")) for n in (1, 2, 3)] == [False, False, True]
    assert "closed without merging" in plain_report.report_input(store.get("t2"))


def test_old_databases_get_the_column(tmp_path):
    store = TaskStore(tmp_path)
    store.save(_pr_task(1))
    import sqlite3
    with sqlite3.connect(store.db_path) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    assert "pr_closed" in cols and store.get("t1").pr_closed is False


# --- the task page -----------------------------------------------------------------

@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_task_page_records_a_close_and_a_reopen(tmp_path, monkeypatch, lang):
    from baton.i18n import strings
    fake = FakeGitHubPR(pr_json={"state": "closed", "merged": False, "draft": False, "head": {"sha": "abc"}})
    _app_, client, store = _setup_app(tmp_path, monkeypatch, fake, lang=lang)
    store.save(_page_task())
    page = client.get("/tasks/t-pr").text
    assert store.get("t-pr").pr_closed
    assert strings(lang)["pr_closed_unmerged"] in page
    assert task_card.needs_owner_keys(store.maybe_waiting_on_owner()) == []
    fake.pr_json = {"state": "open", "merged": False, "draft": False, "mergeable": True,
                    "mergeable_state": "clean", "head": {"sha": "def456"}}
    client.get("/tasks/t-pr")
    assert not store.get("t-pr").pr_closed
    assert task_card.needs_owner_keys(store.maybe_waiting_on_owner()) == ["t-pr:pr"]


def test_without_a_token_the_page_shows_the_recorded_close(tmp_path, monkeypatch):
    fake = FakeGitHubPR()
    _app_, client, store = _setup_app(tmp_path, monkeypatch, fake, token="")
    store.save(_page_task(pr_closed=True))
    page = client.get("/tasks/t-pr").text
    assert 'data-pr-state="closed"' in page and fake.calls == []


# --- the GitHub read -----------------------------------------------------------------

@pytest.mark.parametrize("body, state", [
    ({"state": "open", "merged": False}, "open"),
    ({"state": "closed", "merged": True, "merged_at": "2026-12-01T00:00:00Z"}, "merged"),
    ({"state": "closed", "merged": False, "merged_at": None}, "closed"),
])
def test_hub_reads_one_state(monkeypatch, body, state):
    hub = Hub(Settings(github_token="t", lang="en"))
    calls = []
    monkeypatch.setattr(github_mod.httpx, "get", lambda url, **kw: calls.append(url) or httpx.Response(200, json=body))
    assert hub.pr_settle_state("u/demo", 7) == state
    assert calls == [f"{github_mod.API}/repos/u/demo/pulls/7"]


def test_hub_rate_limit_carries_its_end_and_then_waits_without_asking(monkeypatch):
    reset = time.time() + 600
    hub = Hub(Settings(github_token="t", lang="en"))
    headers = {"x-ratelimit-limit": "5000", "x-ratelimit-remaining": "0",
               "x-ratelimit-reset": str(int(reset)), "x-ratelimit-resource": "core"}
    monkeypatch.setattr(github_mod.httpx, "get", lambda *a, **kw: httpx.Response(
        403, headers=headers, json={"message": "API rate limit exceeded"}))
    with pytest.raises(GitHubError) as err:
        hub.pr_settle_state("u/demo", 7)
    assert err.value.retry_at == int(reset)
    monkeypatch.setattr(github_mod.httpx, "get", lambda *a, **kw: pytest.fail("GitHub was asked"))
    with pytest.raises(GitHubError) as err:
        hub.pr_settle_state("u/demo", 7)
    assert err.value.retry_at == int(reset)
