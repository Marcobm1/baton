"""GN-173: a failed CI run is re-run once per commit; a pass records the flake.

GitHub is faked: `checks` returns a scripted sequence and `rerun_failed_jobs`
counts its calls. The waiting loop runs for real with tiny poll times.
"""

import httpx
import pytest

from baton import github as github_mod
from baton.flaky import FlakyLog, failed_tests
from baton.notify import Notifier
from baton.review_merge import wait_for_tests
from baton.task_store import LeftOpen, Task

FAIL = {"pending": [], "passed": ["lint"], "failed": ["test (windows)"], "failed_ids": ["11"]}
STALE = FAIL                                     # the old attempt, before the re-run shows up
RUNNING = {"pending": ["test (windows)"], "passed": ["lint"], "failed": [], "failed_ids": []}
PASS = {"pending": [], "passed": ["lint", "test (windows)"], "failed": [], "failed_ids": []}
FAIL_AGAIN = {"pending": [], "passed": ["lint"], "failed": ["test (windows)"], "failed_ids": ["22"]}
FAIL_WHILE_RUNNING = {"pending": ["lint"], "passed": [], "failed": ["test (windows)"], "failed_ids": ["11"]}


class FakeGitHub:
    def __init__(self, sequence, *, tests=("tests/test_x.py::test_race",), refuse=False):
        self.sequence = list(sequence)
        self.reruns = []
        self.tests = list(tests)
        self.refuse = refuse

    def checks(self, repo, sha):
        return self.sequence.pop(0) if len(self.sequence) > 1 else self.sequence[0]

    def rerun_failed_jobs(self, repo, sha):
        self.reruns.append(sha)
        if self.refuse:
            raise github_mod.GitHubError("GitHub did not re-run the failed jobs (403).", status=403)
        return {"runs": [7], "jobs": ["test (windows)"], "tests": self.tests}


class FakeRunner:
    def __init__(self, tmp_path, gh):
        self.github = gh
        self.flaky = FlakyLog(tmp_path)
        self.ci_poll, self.ci_grace, self.ci_timeout = 0.001, 0.05, 5
        self._cancel_events = {}
        self.logged, self.flakes = [], []
        self.on_flaky = self.flakes.append

    def _check_cancelled(self, task):
        pass

    def _log(self, task, text):
        self.logged.append(text)


def _task():
    return Task(id="t1", repo="x/demo", title="t", details="", agent="codex", where="local",
                created_at=0, branch="baton/t1", base="main", pr_url="https://github.com/x/demo/pull/9")


def _wait(runner, sha="abc1234"):
    steps = []
    try:
        return wait_for_tests(runner, _task(), sha, steps.append), steps
    finally:
        runner.steps = steps


def test_fail_then_pass_reruns_once_and_records_the_flake(tmp_path):
    gh = FakeGitHub([FAIL, STALE, RUNNING, PASS])
    runner = FakeRunner(tmp_path, gh)
    result, steps = _wait(runner)
    assert result == "passed" and gh.reruns == ["abc1234"]
    assert any("re-running the failed jobs once" in s for s in steps)
    assert any("flaky: tests/test_x.py::test_race" in s for s in steps)
    [entry] = FlakyLog(tmp_path).latest()
    assert entry["repo"] == "x/demo" and entry["sha"] == "abc1234"
    assert entry["names"] == ["tests/test_x.py::test_race"] and entry["task_id"] == "t1"
    assert runner.flakes == [entry]                    # the Telegram hook got it
    assert (tmp_path / "flaky.json").exists()


def test_without_failed_lines_the_job_name_is_recorded(tmp_path):
    gh = FakeGitHub([FAIL, PASS], tests=())
    runner = FakeRunner(tmp_path, gh)
    assert _wait(runner)[0] == "passed"
    assert FlakyLog(tmp_path).latest()[0]["names"] == ["test (windows)"]


def test_fail_twice_leaves_the_pr_open_and_records_nothing(tmp_path):
    gh = FakeGitHub([FAIL, RUNNING, FAIL_AGAIN])
    runner = FakeRunner(tmp_path, gh)
    with pytest.raises(LeftOpen, match="failed on GitHub again after a re-run"):
        _wait(runner)
    assert gh.reruns == ["abc1234"] and FlakyLog(tmp_path).latest() == [] and runner.flakes == []


def test_no_second_rerun_for_the_same_commit(tmp_path):
    runner = FakeRunner(tmp_path, FakeGitHub([FAIL, RUNNING, FAIL_AGAIN]))
    with pytest.raises(LeftOpen):
        _wait(runner)
    # Later (another wait for the same commit, or after a restart): no new re-run.
    gh = FakeGitHub([FAIL])
    again = FakeRunner(tmp_path, gh)
    with pytest.raises(LeftOpen, match="the tests failed on GitHub: test"):
        _wait(again)
    assert gh.reruns == []
    # Another commit gets its own one re-run.
    gh = FakeGitHub([FAIL, PASS])
    assert _wait(FakeRunner(tmp_path, gh), sha="def5678")[0] == "passed" and gh.reruns == ["def5678"]


def test_waits_for_the_other_jobs_before_rerunning(tmp_path):
    gh = FakeGitHub([FAIL_WHILE_RUNNING, FAIL_WHILE_RUNNING, FAIL, PASS])
    runner = FakeRunner(tmp_path, gh)
    assert _wait(runner)[0] == "passed" and gh.reruns == ["abc1234"]


def test_a_refused_rerun_keeps_the_old_failure(tmp_path):
    gh = FakeGitHub([FAIL], refuse=True)
    runner = FakeRunner(tmp_path, gh)
    with pytest.raises(LeftOpen, match="the tests failed on GitHub: test"):
        _wait(runner)
    assert any("Could not re-run" in line and "GitHubError" in line for line in runner.logged)


def test_legacy_status_failures_are_not_rerun(tmp_path):
    status_only = {"pending": [], "passed": [], "failed": ["ci/jenkins"], "failed_ids": []}
    gh = FakeGitHub([status_only])
    with pytest.raises(LeftOpen):
        _wait(FakeRunner(tmp_path, gh))
    assert gh.reruns == []


def test_failed_tests_reads_pytest_summary_lines():
    log = ("2026-12-07T10:00:00.1Z ============ short test summary info ============\n"
           "2026-12-07T10:00:00.2Z FAILED tests/test_a.py::test_one - AssertionError: x\n"
           "2026-12-07T10:00:00.3Z FAILED tests/test_b.py::test_two\n"
           "2026-12-07T10:00:00.4Z FAILED tests/test_a.py::test_one - again\n"
           "2026-12-07T10:00:00.5Z 2 failed, 300 passed\n")
    assert failed_tests(log) == ["tests/test_a.py::test_one", "tests/test_b.py::test_two"]


def test_flaky_log_survives_a_broken_file(tmp_path):
    (tmp_path / "flaky.json").write_text("{not json", encoding="utf-8")
    log = FlakyLog(tmp_path)
    assert log.latest() == [] and not log.retried("x/demo", "a")
    log.mark_retried("x/demo", "a")
    assert log.retried("x/demo", "a")


def test_github_rerun_failed_jobs_reads_logs_then_reruns(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        path = request.url.path
        if path.endswith("/actions/runs"):
            assert request.url.params["head_sha"] == "abc"
            return httpx.Response(200, json={"workflow_runs": [
                {"id": 7, "status": "completed", "conclusion": "failure"},
                {"id": 8, "status": "completed", "conclusion": "success"}]})
        if path.endswith("/runs/7/jobs"):
            return httpx.Response(200, json={"jobs": [
                {"id": 70, "name": "test (windows)", "conclusion": "failure"},
                {"id": 71, "name": "lint", "conclusion": "success"}]})
        if path.endswith("/jobs/70/logs"):
            return httpx.Response(200, text="Z FAILED tests/test_x.py::test_race - boom\n")
        if path.endswith("/runs/7/rerun-failed-jobs"):
            return httpx.Response(201)
        return httpx.Response(404)

    real_client = httpx.Client
    monkeypatch.setattr(github_mod.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    hub = github_mod.Hub.__new__(github_mod.Hub)
    hub.settings = type("S", (), {"github_token": "t"})()
    out = hub.rerun_failed_jobs("x/demo", "abc")
    assert out == {"runs": [7], "jobs": ["test (windows)"], "tests": ["tests/test_x.py::test_race"]}
    assert ("POST", "/repos/x/demo/actions/runs/7/rerun-failed-jobs") in calls
    assert not any("/runs/8/" in p for _, p in calls)


def test_flaky_notice_is_one_line_with_the_pr(tmp_path):
    n = Notifier.__new__(Notifier)
    n.lang, n.app_name = "en", "Baton"
    title, body = n.format_flaky({"repo": "x/demo", "names": ["a", "b", "c", "d"],
                                  "pr_url": "https://github.com/x/demo/pull/9"})
    assert "Flaky test" in title
    assert body.splitlines()[0].startswith("x/demo: a, b, c (+1) failed on GitHub and passed on the re-run")
    assert body.splitlines()[1] == "https://github.com/x/demo/pull/9"



def test_machines_lists_the_latest_flakes(tmp_path):
    from fastapi.testclient import TestClient

    from baton.config import Settings
    from baton.web import create_app

    app = create_app(Settings(data_dir=tmp_path / "data", self_update=False))
    runner = app.state.ctx.runner
    assert runner.on_flaky is not None                  # wired to the notifier
    runner.flaky.record("x/demo", "abc", ["tests/test_x.py::test_race"],
                        pr_url="https://github.com/x/demo/pull/9")
    page = TestClient(app).get("/machines")
    assert page.status_code == 200
    assert 'id="flaky-tests" open' in page.text
    assert "tests/test_x.py::test_race" in page.text and "https://github.com/x/demo/pull/9" in page.text
