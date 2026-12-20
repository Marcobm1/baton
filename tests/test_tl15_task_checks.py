"""TL-15: the owner's named checks from the task page.

A finished task with an open pull request and its worktree still on disk shows one
button per check listed for its repository in `named-checks.json`. A press sends only
the name; Huo runs that check from his file in the worktree (Docker sandbox when ready,
this computer otherwise) and keeps exit code and output tail with the task. A fake
runner stands in for the process: no test starts Docker or a check.
"""

from __future__ import annotations

import json
import re
import sys

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from baton import named_checks, web
from baton.config import Settings
from baton.github import Hub, Project
from baton.i18n import strings
from baton.named_checks import CheckRun
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse
from baton.task_checks import HOST, SANDBOX, CheckRefused, TaskChecks

PR_URL = "https://github.com/u/demo/pull/7"


def task(**kw) -> Task:
    fields = dict(id="t1", repo="u/demo", title="Export the report", details="Add CSV export.",
                  agent="claude-code", where="local", created_at=1.0, status="done", base="main",
                  branch="baton/t1", pr_url=PR_URL)
    return Task(**(fields | kw))


def write_checks(data_dir, checks: dict | None = None, repo: str = "U/Demo") -> None:
    checks = checks if checks is not None else {
        "unit-tests": {"command": ["python", "-m", "pytest", "-q"], "timeout_seconds": 120},
        "lint": {"command": ["ruff", "check", "."]},
    }
    (data_dir / named_checks.CHECKS_FILE).write_text(
        json.dumps({"version": 1, "workspaces": {repo: checks}}), encoding="utf-8")


def make_worktree(data_dir, t: Task = None):
    t = t or task()
    wt = data_dir / "worktrees" / f"demo-{t.id}"
    wt.mkdir(parents=True, exist_ok=True)
    (wt / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    return wt


class FakeRunner:
    """Stands in for `named_checks.execute`: records each call, returns a set result."""

    def __init__(self, code: int | None = 0, tail: bytes = b"3 passed\n"):
        self.code, self.tail = code, tail
        self.calls: list[dict] = []

    def __call__(self, check, cmd, *, cwd, env, stop, on_start=None):
        self.calls.append({"check": check, "cmd": cmd, "cwd": cwd, "env": env})
        outcome = "error" if self.code is None else ("pass" if self.code == 0 else "fail")
        return CheckRun(check.name, check.command, outcome, self.code, 1.25, len(self.tail) + 100, self.tail)


def checks(data_dir, *, ready=False, runner=None, **kw) -> TaskChecks:
    return TaskChecks(data_dir, sandbox_missing=lambda: [] if ready else [{"step": "start", "command": ""}],
                      execute=runner or FakeRunner(), background=False, clock=lambda: 1_700_000_000.0, **kw)


# --------------------------------------------------------------- the service

def test_buttons_need_a_worktree_and_a_listed_check(tmp_path):
    svc = checks(tmp_path)
    assert svc.view(task()) is None                     # no file, no worktree
    write_checks(tmp_path)
    assert svc.view(task()) is None                     # listed, but the worktree is gone
    make_worktree(tmp_path)
    view = svc.view(task())
    assert [c["name"] for c in view["checks"]] == ["unit-tests", "lint"]   # repo key compares without case
    assert view["checks"][0]["command"] == "python -m pytest -q" and view["where"] == HOST
    write_checks(tmp_path, repo="u/other")
    assert svc.view(task()) is None                     # nothing listed for this repository


@pytest.mark.parametrize("why,the_task", [
    ("still running", task(status="running")),
    ("failed", task(status="failed")),
    ("merged", task(merged=True)),
    ("closed without merging", task(pr_closed=True)),
    ("no pull request", task(pr_url="")),
    ("a cloud task", task(where="cloud")),
])
def test_no_buttons_without_an_open_pr_on_a_finished_task(tmp_path, why, the_task):
    write_checks(tmp_path)
    make_worktree(tmp_path)
    svc = checks(tmp_path)
    assert svc.view(the_task) is None, why
    with pytest.raises(CheckRefused) as exc:
        svc.start(the_task, "lint")
    assert exc.value.status == 409, why


def test_a_press_runs_the_listed_command_on_the_host_and_stores_the_result(tmp_path):
    write_checks(tmp_path)
    wt = make_worktree(tmp_path)
    runner = FakeRunner(code=1, tail=b"1 failed\n")
    svc = checks(tmp_path, runner=runner)
    assert svc.start(task(), "unit-tests") == HOST
    call = runner.calls[0]
    assert call["cmd"] == ["python", "-m", "pytest", "-q"] and call["cwd"] == wt
    assert call["check"].timeout == 120                 # the check's own time limit
    assert not any(k.upper().startswith("BATON_") for k in call["env"])
    result = svc.results("t1")["unit-tests"]
    assert result["outcome"] == "fail" and result["exit_code"] == 1 and result["tail"] == "1 failed\n"
    assert result["where"] == HOST and result["output_bytes"] == 109 and result["seconds"] == 1.2
    stored = json.loads((tmp_path / "task-checks" / "t1.json").read_text(encoding="utf-8"))
    assert stored["unit-tests"]["exit_code"] == 1      # kept with the task, across restarts
    assert svc.running("t1") is None


def test_with_the_sandbox_ready_it_runs_in_the_check_container(tmp_path):
    write_checks(tmp_path)
    wt = make_worktree(tmp_path)
    built = {}

    def builder(folder, cmd, *, container_name, image, extra_env):
        built.update(folder=folder, cmd=cmd, name=container_name, image=image, env=extra_env)
        return ["docker", "run", "--network=none", image, *cmd]

    runner = FakeRunner()
    svc = checks(tmp_path, ready=True, runner=runner, command_builder=builder, image="img:1")
    assert svc.view(task())["where"] == SANDBOX
    assert svc.start(task(), "lint") == SANDBOX
    assert built["folder"] == wt and built["cmd"] == ["ruff", "check", "."] and built["image"] == "img:1"
    assert built["name"].startswith("baton-check-") and built["env"]["PYTHONDONTWRITEBYTECODE"] == "1"
    assert runner.calls[0]["cmd"][:3] == ["docker", "run", "--network=none"]
    assert svc.results("t1")["lint"]["where"] == SANDBOX


def test_an_unknown_or_malformed_name_is_refused_and_nothing_runs(tmp_path):
    write_checks(tmp_path)
    make_worktree(tmp_path)
    runner = FakeRunner()
    svc = checks(tmp_path, runner=runner)
    with pytest.raises(CheckRefused) as exc:
        svc.start(task(), "deploy")
    assert exc.value.status == 404 and "deploy" in str(exc.value)
    for bad in ("", "../x", "rm -rf /", "-x"):
        with pytest.raises(CheckRefused) as exc:
            svc.start(task(), bad)
        assert exc.value.status == 400
    assert runner.calls == [] and svc.results("t1") == {}


def test_a_broken_checks_file_shows_why_and_runs_nothing(tmp_path):
    (tmp_path / named_checks.CHECKS_FILE).write_text("{not json", encoding="utf-8")
    make_worktree(tmp_path)
    svc = checks(tmp_path)
    view = svc.view(task())
    assert view["checks"] == [] and "not valid JSON" in view["error"]
    with pytest.raises(CheckRefused) as exc:
        svc.start(task(), "lint")
    assert exc.value.status == 409


def test_one_check_at_a_time_per_task(tmp_path):
    write_checks(tmp_path)
    make_worktree(tmp_path)
    svc = checks(tmp_path)
    svc._running["t1"] = {"name": "lint", "where": HOST, "started_at": 1.0}
    with pytest.raises(CheckRefused) as exc:
        svc.start(task(), "unit-tests")
    assert exc.value.status == 409
    assert svc.view(task())["running"]["name"] == "lint"


def test_results_stay_visible_after_the_worktree_is_gone(tmp_path):
    write_checks(tmp_path)
    wt = make_worktree(tmp_path)
    svc = checks(tmp_path)
    svc.start(task(), "lint")
    (wt / ".git").unlink()
    view = svc.view(task(merged=True))
    assert view["checks"] == [] and view["results"]["lint"]["outcome"] == "pass"


def test_the_real_execute_runs_on_the_host_without_a_shell(tmp_path):
    """The default runner, once, with a harmless Python command (no Docker)."""
    write_checks(tmp_path, {"hello": {"command": [sys.executable, "-c", "print('hi from check')"],
                                      "timeout_seconds": 60}})
    make_worktree(tmp_path)
    svc = TaskChecks(tmp_path, sandbox_missing=lambda: [{"step": "start", "command": ""}], background=False)
    svc.start(task(), "hello")
    result = svc.results("t1")["hello"]
    assert result["outcome"] == "pass" and result["exit_code"] == 0 and "hi from check" in result["tail"]


# ------------------------------------------------------------------ the page

def _app(tmp_path, monkeypatch, lang="en"):
    project = Project("u/demo", "u/demo", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    async def pull_state(self, repo, number):
        return {"number": 7, "state": "open", "draft": False, "conflicts": "none", "checks_state": "none",
                "checks": {"passed": [], "failed": [], "pending": []}, "error": "", "head_sha": "",
                "merge_state": "unknown"}

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(Runner, "agents_available", lambda self: {})
    monkeypatch.setattr(LocalRepos, "get", lambda self, repo: tmp_path)
    app = web.create_app(Settings(data_dir=tmp_path, lang=lang, github_token="test"))
    runner = FakeRunner(code=2, tail=b"E   assert 1 == 2\n")
    app.state.ctx.task_checks = checks(tmp_path, runner=runner)
    TaskStore(tmp_path).save(task())
    return TestClient(app), runner


def _csrf(page: str) -> str:
    return re.search(r'name="huo-csrf" content="([^"]+)"', page)[1]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_page_shows_a_button_per_check_and_a_press_shows_the_result(tmp_path, monkeypatch, lang):
    t = strings(lang)
    write_checks(tmp_path)
    make_worktree(tmp_path)
    client, runner = _app(tmp_path, monkeypatch, lang)
    page = client.get("/tasks/t1").text
    assert 'id="named-checks"' in page and str(escape(t["tc_where_host"])) in page
    assert 'data-check="unit-tests"' in page and 'data-check="lint"' in page
    assert t["tc_run"] % "unit-tests" in page

    r = client.post("/tasks/t1/checks", data={"csrf": _csrf(page), "name": "unit-tests"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/tasks/t1#named-checks"
    assert runner.calls[0]["cmd"] == ["python", "-m", "pytest", "-q"]
    page = client.get("/tasks/t1").text
    assert 'data-check-result="unit-tests" data-outcome="fail"' in page
    assert t["tc_exit"] % 2 in page and "E   assert 1 == 2" in page and t["tc_ran_host"] in page


def test_the_page_refuses_an_unknown_name_and_a_missing_token(tmp_path, monkeypatch):
    write_checks(tmp_path)
    make_worktree(tmp_path)
    client, runner = _app(tmp_path, monkeypatch)
    csrf = _csrf(client.get("/tasks/t1").text)
    assert client.post("/tasks/t1/checks", data={"csrf": csrf, "name": "deploy"}).status_code == 404
    assert client.post("/tasks/t1/checks", data={"csrf": "wrong", "name": "lint"}).status_code in (403, 400)
    assert client.post("/tasks/nope/checks", data={"csrf": csrf, "name": "lint"}).status_code == 404
    assert runner.calls == []


def test_the_page_has_no_section_without_a_worktree(tmp_path, monkeypatch):
    write_checks(tmp_path)
    client, _ = _app(tmp_path, monkeypatch)
    page = client.get("/tasks/t1").text
    assert 'id="named-checks"' not in page
    csrf = _csrf(page)
    assert client.post("/tasks/t1/checks", data={"csrf": csrf, "name": "lint"}).status_code == 409
