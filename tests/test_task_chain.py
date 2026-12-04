"""A managed repository task starts from its prerequisites' commits (HU-05 pilot, 2026-12-04)."""

import json
import sqlite3
import subprocess
import types

import pytest
from townhall.workflow import Output, Task, TaskCriterion

from baton.runner import Runner
from baton.task_store import PREREQUISITE_PREFIX, Task as QueueTask, prerequisite_start
from baton.workflow_bridge import PolicyExecutionBridge
from baton.worktree import git_run

OBJ = "obj-1"


def _spec(task_id, depends_on=()):
    return Task(OBJ, task_id, "Do it.", (Output("out"),), (TaskCriterion("c", "Check.", "out"),),
                depends_on=tuple(depends_on))


@pytest.fixture
def conn():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE host_attempts (objective_id TEXT, task_id TEXT, number INTEGER,
                  outcome TEXT, task_spec_json TEXT, evidence_json TEXT)""")
    return db


def _attempt(conn, task_id, number, outcome, commit="", depends_on=()):
    from dataclasses import asdict
    evidence = [{"kind": "commit", "sha": commit, "branch": "b"}] if commit else []
    conn.execute("INSERT INTO host_attempts VALUES (?, ?, ?, ?, ?, ?)",
                 (OBJ, task_id, number, outcome, json.dumps(asdict(_spec(task_id, depends_on))),
                  json.dumps(evidence)))


def test_a_task_starts_from_the_last_successful_attempt_of_its_prerequisite(conn):
    _attempt(conn, "implement", 1, "failed", "a" * 40)
    _attempt(conn, "implement", 2, "succeeded", "b" * 40)
    _attempt(conn, "other", 1, "succeeded", "c" * 40)

    commits = PolicyExecutionBridge._prerequisite_commits(conn, OBJ, _spec("verify", ["implement"]))
    assert commits == ["b" * 40]
    assert prerequisite_start(commits) == PREREQUISITE_PREFIX + "b" * 40


def test_a_prerequisite_without_a_commit_passes_on_its_own_prerequisites(conn):
    _attempt(conn, "implement", 1, "succeeded", "b" * 40)
    _attempt(conn, "check", 1, "succeeded", depends_on=["implement"])

    assert PolicyExecutionBridge._prerequisite_commits(conn, OBJ, _spec("report", ["check"])) == ["b" * 40]


def test_no_prerequisites_means_the_base_branch(conn):
    assert PolicyExecutionBridge._prerequisite_commits(conn, OBJ, _spec("first")) == []
    assert prerequisite_start([]) == ""


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _commit(repo, name):
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", name)
    return git_run(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.test")
    _git(repo, "config", "user.name", "Test")
    _commit(repo, "base.txt")
    return repo


def _ref(repo, start_from):
    logs = []
    fake = types.SimpleNamespace(
        _git=lambda cwd, *args, check=True: git_run(cwd, *args, check=check),
        _log=lambda task, message: logs.append(message),
    )
    task = QueueTask(id="t", repo="r", title="t", details="", agent="claude-code", where="local",
                     created_at=0.0, policy_key="k", start_from=start_from)
    return Runner._prerequisite_ref(fake, task, repo), logs


def test_the_runner_starts_from_the_commit_that_contains_the_others(repo):
    first = _commit(repo, "one.txt")
    second = _commit(repo, "two.txt")

    ref, logs = _ref(repo, prerequisite_start([first, second]))
    assert ref == second and "prerequisite commit" in logs[0]


def test_commits_on_separate_lines_of_work_are_refused(repo):
    _git(repo, "switch", "-q", "-c", "left")
    left = _commit(repo, "left.txt")
    _git(repo, "switch", "-q", "main")
    right = _commit(repo, "right.txt")

    with pytest.raises(RuntimeError, match="separate lines of work"):
        _ref(repo, prerequisite_start([left, right]))


@pytest.mark.parametrize(("start_from", "message"), [
    (PREREQUISITE_PREFIX + "d" * 40, "no longer in the clone"),
    (PREREQUISITE_PREFIX + "HEAD", "not valid"),
    (PREREQUISITE_PREFIX + "--upload-pack=x", "not valid"),
])
def test_a_missing_or_malformed_commit_is_refused(repo, start_from, message):
    with pytest.raises(RuntimeError, match=message):
        _ref(repo, start_from)
