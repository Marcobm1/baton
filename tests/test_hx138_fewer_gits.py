"""HX-138: how a repository stands is asked with four to six programs, not fifteen, and the answer is the same."""

from __future__ import annotations

import subprocess

import pytest

from baton import git_actions, workbench
from baton.workbench import WorkbenchError


def _git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=a", "-c", "user.email=a@a", *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(folder, name):
    (folder / name).write_text(name, encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", name)


@pytest.fixture
def repo(tmp_path):
    hub, folder = tmp_path / "hub.git", tmp_path / "here"
    for one in (hub, folder):
        one.mkdir()
    _git(hub, "init", "-q", "--bare", "-b", "main")
    _git(folder, "init", "-q", "-b", "main")
    _commit(folder, "first")
    _git(folder, "remote", "add", "origin", hub.as_uri())
    _git(folder, "push", "-q", "-u", "origin", "main")
    _git(folder, "remote", "set-head", "origin", "main")
    return folder


@pytest.fixture
def programs(monkeypatch):
    count, real = [], subprocess.run
    monkeypatch.setattr(workbench.subprocess, "run", lambda *a, **k: count.append(a[0]) or real(*a, **k))
    return count


def _stands(folder, *names):
    said = git_actions.state(folder)
    return tuple(said[name] for name in names)


WHERE = ("branch", "is_main", "sent", "ahead", "behind", "own")


def test_the_same_answer_with_few_programs(repo, programs):
    assert _stands(repo, *WHERE) == ("main", True, True, 0, 0, 0) and len(programs) <= 4       # nothing to count
    _commit(repo, "second")
    _commit(repo, "third")
    _git(repo, "push", "-q")
    _git(repo, "reset", "-q", "--hard", "HEAD~2")
    _commit(repo, "mine")
    programs.clear()
    assert _stands(repo, *WHERE) == ("main", True, True, 1, 2, 0) and len(programs) <= 5
    _git(repo, "switch", "-qc", "x/ñandú")
    assert _stands(repo, *WHERE, "main") == ("x/ñandú", False, False, 1, 0, 1, "main")
    _git(repo, "push", "-q", "-u", "origin", "HEAD")
    (repo / "new").write_text("x", encoding="utf-8")
    programs.clear()
    assert _stands(repo, *WHERE, "changed") == ("x/ñandú", False, True, 0, 0, 1, True) and len(programs) <= 5
    _git(repo, "switch", "-q", "--detach")
    assert _stands(repo, *WHERE) == ("", False, False, 0, 0, 0)


def test_before_the_first_commit_and_where_there_is_none(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    assert workbench.look(tmp_path).head == "" and _stands(tmp_path, *WHERE, "changed") == ("main", False, False, 0, 0, 0, False)
    (tmp_path / "x").write_text("x", encoding="utf-8")
    assert _stands(tmp_path, "changed") == (True,)
    with pytest.raises(WorkbenchError) as refused:
        workbench.look(tmp_path / "x")
    assert refused.value.key == "git"


def test_the_main_branch_is_one_that_is_there(repo):
    assert workbench.main_branch(repo) == "origin/main"
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/gone")
    assert workbench.main_branch(repo) == "origin/main"
    _git(repo, "push", "-q", "origin", "HEAD:trunk")
    _git(repo, "remote", "set-head", "origin", "trunk")
    assert workbench.main_branch(repo) == "origin/trunk"
    _git(repo, "remote", "remove", "origin")
    assert workbench.main_branch(repo) == "main"
    _git(repo, "branch", "-m", "other")
    assert workbench.main_branch(repo) == ""


def test_of_two_lines_of_one_name_the_last_counts_and_an_included_one_is_found(repo):
    _git(repo, "config", "--add", "remote.origin.url", "https://github.com/o/second.git")
    assert _stands(repo, "repo") == ("o/second",)
    _git(repo, "config", "--unset-all", "remote.origin.url")
    (repo / ".git/more").write_text('[remote "origin"]\n\turl = https://github.com/o/r.git\n', encoding="utf-8")
    _git(repo, "config", "include.path", "more")
    assert _stands(repo, "repo") == ("o/r",)
