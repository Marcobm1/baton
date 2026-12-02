"""GN-85: read a pull request's state (checks, conflicts, merged/closed) when a task page opens."""

from __future__ import annotations

import logging
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from baton.config import Settings
from baton.github import API, Hub, parse_pr_url
from baton.i18n import strings
from baton.task_store import Task, TaskStore
from baton.web import create_app


class FakeGitHubPR:
    """In-memory GitHub REST handler for PR state, check runs, and commit statuses."""

    def __init__(
        self,
        *,
        pr_status: int = 200,
        pr_json: dict | None = None,
        runs_status: int = 200,
        check_runs: list[dict] | None = None,
        commit_status_code: int = 200,
        statuses: list[dict] | None = None,
        error: Exception | None = None,
    ):
        self.pr_status = pr_status
        self.pr_json = pr_json if pr_json is not None else {
            "state": "open",
            "merged": False,
            "draft": False,
            "mergeable": True,
            "mergeable_state": "clean",
            "head": {"sha": "abc1234567890"},
        }
        self.runs_status = runs_status
        self.check_runs = check_runs if check_runs is not None else []
        self.commit_status_code = commit_status_code
        self.statuses = statuses if statuses is not None else []
        self.error = error
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        if self.error is not None:
            raise self.error
        path = request.url.path
        if path.endswith("/check-runs"):
            if self.runs_status != 200:
                return httpx.Response(self.runs_status, json={"message": "forbidden"})
            return httpx.Response(200, json={"check_runs": self.check_runs})
        if path.endswith("/status"):
            if self.commit_status_code != 200:
                return httpx.Response(self.commit_status_code, json={"message": "error"})
            return httpx.Response(200, json={"statuses": self.statuses})
        if "/pulls/" in path:
            if self.pr_status != 200:
                return httpx.Response(self.pr_status, json={"message": "problem"})
            return httpx.Response(200, json=self.pr_json)
        return httpx.Response(404)


def _setup_app(tmp_path, monkeypatch, fake: FakeGitHubPR, *, lang: str = "en", token: str = "ghp_test_token"):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(Hub, "load", no_projects)
    monkeypatch.setattr(Hub, "_client", lambda self: httpx.AsyncClient(
        base_url=API, transport=httpx.MockTransport(fake.handler)))
    app = create_app(Settings(data_dir=tmp_path, github_token=token, lang=lang, self_update=False))
    return app, TestClient(app), TaskStore(tmp_path)


def _task(task_id: str = "t-pr", **kw) -> Task:
    fields = dict(
        id=task_id, repo="u/demo", title="Read PR state", details="",
        agent="codex", where="local", created_at=1.0, finished_at=2.0,
        status="done", merged=False, pr_url="https://github.com/u/demo/pull/42",
    )
    return Task(**(fields | kw))


def test_parse_pr_url_accepts_only_safe_github_pr_urls():
    assert parse_pr_url("https://github.com/Marcobm1/baton/pull/42") == ("Marcobm1/baton", 42)
    assert parse_pr_url("https://github.com/u/my.repo-1/pull/7/") == ("u/my.repo-1", 7)
    for bad in (
        "",
        "javascript:alert(1)",
        "https://evil.example/u/demo/pull/42",
        "https://github.com/u/demo/issues/42",
        "https://github.com/../demo/pull/42",
        "https://github.com/u/../pull/42",
        "https://github.com/u/demo/pull/notanumber",
    ):
        assert parse_pr_url(bad) is None


@pytest.mark.parametrize("lang", ["en", "es"])
def test_open_pr_passed_checks_and_no_conflicts(tmp_path, monkeypatch, lang):
    fake = FakeGitHubPR(
        check_runs=[
            {"name": "pytest", "status": "completed", "conclusion": "success"},
            {"name": "lint", "status": "completed", "conclusion": "success"},
            {"name": "docs", "status": "completed", "conclusion": "skipped"},
        ],
        statuses=[{"context": "deploy/preview", "state": "success"}],
    )
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang=lang)
    store.save(_task())
    t = strings(lang)

    html = client.get("/tasks/t-pr").text
    assert 'data-pr-state="open"' in html
    assert "PR #42" in html
    assert t["pr_state_open"] in html
    assert f"{t['checks_passed']} (3)" in html
    assert t["pr_no_conflicts"] in html
    assert '<meta http-equiv="refresh"' not in html
    assert fake.calls == [
        "/repos/u/demo/pulls/42",
        "/repos/u/demo/commits/abc1234567890/check-runs",
        "/repos/u/demo/commits/abc1234567890/status",
    ]
    assert store.get("t-pr").merged is False


@pytest.mark.parametrize("lang", ["en", "es"])
def test_open_pr_failed_checks_and_merge_conflicts_escape_names(tmp_path, monkeypatch, lang):
    fake = FakeGitHubPR(
        pr_json={
            "state": "open", "merged": False, "draft": False,
            "mergeable": False, "mergeable_state": "dirty",
            "head": {"sha": "deadbeef"},
        },
        check_runs=[
            {"name": "pytest", "status": "completed", "conclusion": "failure"},
            {"name": "<script>xss</script>", "status": "completed", "conclusion": "timed_out"},
            {"name": "lint", "status": "completed", "conclusion": "success"},
        ],
    )
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang=lang)
    store.save(_task())
    t = strings(lang)

    html = client.get("/tasks/t-pr").text
    assert 'data-pr-state="open"' in html
    assert f"{t['checks_failed']} (2/3)" in html
    assert t["pr_conflicts"] in html
    assert "pytest" in html
    assert "&lt;script&gt;xss&lt;/script&gt;" in html
    assert "<script>xss</script>" not in html


@pytest.mark.parametrize("lang", ["en", "es"])
def test_open_draft_pr_pending_checks_and_unknown_mergeability(tmp_path, monkeypatch, lang):
    fake = FakeGitHubPR(
        pr_json={
            "state": "open", "merged": False, "draft": True,
            "mergeable": None, "mergeable_state": "unknown",
            "head": {"sha": "111222333"},
        },
        check_runs=[
            {"name": "windows-tests", "status": "in_progress", "conclusion": None},
            {"name": "lint", "status": "completed", "conclusion": "success"},
        ],
    )
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang=lang)
    store.save(_task())
    t = strings(lang)

    html = client.get("/tasks/t-pr").text
    assert t["pr_state_draft"] in html
    assert f"{t['checks_pending']} (1/2)" in html
    assert "windows-tests" in html
    assert t["pr_conflicts_unknown"] in html


def test_open_pr_no_reported_checks(tmp_path, monkeypatch):
    fake = FakeGitHubPR(check_runs=[], statuses=[])
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang="en")
    store.save(_task())

    html = client.get("/tasks/t-pr").text
    assert strings("en")["checks_none"] in html
    assert strings("en")["pr_no_conflicts"] in html


def test_open_pr_check_runs_failure_reports_unavailable_and_logs(tmp_path, monkeypatch, caplog):
    fake = FakeGitHubPR(runs_status=403, statuses=[])
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang="en")
    store.save(_task())

    with caplog.at_level(logging.WARNING, logger="baton.github"):
        html = client.get("/tasks/t-pr").text
    assert strings("en")["pr_state_open"] in html
    assert strings("en")["pr_checks_unavailable"] in html
    assert strings("en")["checks_none"] not in html
    assert any("u/demo#42" in rec.getMessage() and "403" in rec.getMessage() for rec in caplog.records)


@pytest.mark.parametrize("lang", ["en", "es"])
def test_merged_pr_updates_task_invalidates_pulls_cache_and_stops_rechecking(tmp_path, monkeypatch, lang):
    fake = FakeGitHubPR(
        pr_json={"state": "closed", "merged": True, "draft": False, "head": {"sha": "abc"}},
    )
    app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang=lang)
    app.state.ctx.hub._pulls["u/demo"] = (time.monotonic(), [{"number": 42, "title": "Read PR state", "checks": "passed"}])
    store.save(_task(merged=False))
    t = strings(lang)

    first = client.get("/tasks/t-pr").text
    assert 'data-pr-state="merged"' in first
    assert t["pr_state_merged"] in first
    assert f'<span class="pill st-done">{t["merged"]}</span>' in first
    # Merged PRs do not need check-runs or status calls.
    assert fake.calls == ["/repos/u/demo/pulls/42"]
    assert store.get("t-pr").merged is True
    assert "u/demo" not in app.state.ctx.hub._pulls

    # Re-opening an already-merged task makes zero GitHub calls.
    fake.calls.clear()
    second = client.get("/tasks/t-pr").text
    assert fake.calls == []
    assert f'<span class="pill st-done">{t["merged"]}</span>' in second
    assert 'data-pr-state=' not in second


@pytest.mark.parametrize("lang", ["en", "es"])
def test_closed_unmerged_pr_renders_closed_and_rechecks_on_next_open(tmp_path, monkeypatch, lang):
    fake = FakeGitHubPR(
        pr_json={"state": "closed", "merged": False, "draft": False, "head": {"sha": "abc"}},
    )
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang=lang)
    store.save(_task(merged=False))
    t = strings(lang)

    first = client.get("/tasks/t-pr").text
    assert 'data-pr-state="closed"' in first
    assert t["pr_state_closed"] in first
    assert fake.calls == ["/repos/u/demo/pulls/42"]
    assert store.get("t-pr").merged is False

    # A closed PR can be reopened on GitHub, so opening the task page again checks fresh.
    fake.pr_json = {
        "state": "open", "merged": False, "draft": False,
        "mergeable": True, "mergeable_state": "clean",
        "head": {"sha": "def456"},
    }
    second = client.get("/tasks/t-pr").text
    assert 'data-pr-state="open"' in second
    assert t["pr_state_open"] in second


def test_github_errors_degrade_gracefully_and_never_leak_token(tmp_path, monkeypatch, caplog):
    secret = "ghp_super_secret_token_999"
    fake = FakeGitHubPR(error=httpx.ConnectError("network down"))
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, lang="en", token=secret)
    store.save(_task())

    with caplog.at_level(logging.WARNING, logger="baton.github"):
        response = client.get("/tasks/t-pr")
    assert response.status_code == 200
    assert 'data-pr-state="error"' in response.text
    assert strings("en")["pr_state_error"] in response.text
    assert secret not in response.text
    logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "ConnectError" in logs and secret not in logs

    # HTTP 500 from GitHub also degrades cleanly.
    fake_500 = FakeGitHubPR(pr_status=500)
    _app2, client2, store2 = _setup_app(tmp_path / "s2", monkeypatch, fake_500, lang="es", token=secret)
    store2.save(_task())
    res2 = client2.get("/tasks/t-pr")
    assert res2.status_code == 200
    assert 'data-pr-state="error"' in res2.text
    assert strings("es")["pr_state_error"] in res2.text


def test_no_github_calls_without_token_or_valid_pr_url(tmp_path, monkeypatch):
    fake = FakeGitHubPR()
    _app, client, store = _setup_app(tmp_path, monkeypatch, fake, token="")
    store.save(_task("no-tok"))
    assert 'data-pr-state=' not in client.get("/tasks/no-tok").text
    assert fake.calls == []

    _app2, client2, store2 = _setup_app(tmp_path / "tok", monkeypatch, fake, token="ghp_test")
    store2.save(_task("no-pr", pr_url=""))
    store2.save(_task("bad-pr", pr_url="javascript:alert(1)"))
    store2.save(_task("already-merged", merged=True))
    for tid in ("no-pr", "bad-pr", "already-merged"):
        assert 'data-pr-state=' not in client2.get(f"/tasks/{tid}").text
    assert fake.calls == []
