"""Claude Code inbox tasks run in the Docker sandbox (GN-207).

An untrusted task (GitHub task inbox) by Claude Code runs in a container on a
copy of its worktree, behind an egress route, still in `auto` mode; its changes
come back to the worktree after a clean exit and its PR is never merged. Docker
not ready means the task fails: it never runs on this computer. Docker itself
is never touched: the conftest fakes the docker CLI the egress gateway uses,
and each test injects the sandbox's readiness and a fake `docker run` (a Python
process that plays the container in the copy folder).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from baton import inbox_sandbox
from baton import runner as runner_mod
from baton.runner import Task

from test_auto_merge import PASSED, FakeGitHub as MergeGitHub, _runner, _start
from test_runner import make_repo

WRITE_DONE = (
    "import json, os, pathlib, sys\n"
    "prompt = sys.stdin.read()\n"
    "pathlib.Path(sys.argv[1]).write_text(json.dumps({'cwd': os.getcwd(), 'prompt': prompt,\n"
    "    'git': os.path.exists('.git'), 'readme': pathlib.Path('README.md').read_text()}))\n"
    "pathlib.Path('DONE.md').write_text('x')\n"
)


def fake_sandbox(r, tmp_path, script=WRITE_DONE, *, ready=True):
    """Make `r.inbox_sandbox` ready and replace `docker run` with `script`.
    Returns what the fake saw: the builder's calls and the stopped containers."""
    seen = {"builds": [], "stopped": [], "file": tmp_path / "seen.json"}

    def builder(agent, folder, cmd, **kw):
        seen["builds"].append({"agent": agent, "folder": Path(folder), "cmd": list(cmd), **kw})
        return [sys.executable, "-c", script, str(seen["file"])]

    r.inbox_sandbox.setup = lambda agent, image: [] if ready else [{"step": "start", "command": ""}]
    r.inbox_sandbox.command_builder = builder
    r.inbox_sandbox.stop_container_fn = seen["stopped"].append
    return seen


def untrusted_runner(tmp_path, monkeypatch):
    work, origin = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = MergeGitHub(PASSED)
    store, r, calls = _runner(tmp_path, work, gh)
    original = r.submit
    r.submit = lambda task: original(Task(**{**task.__dict__, "untrusted": True, "model": "opus",
                                             "effort": "high"}))
    return store, r, calls, gh, origin


def _branch_files(origin: Path, branch: str) -> list[str]:
    out = subprocess.run(["git", "-C", str(origin), "ls-tree", "-r", "--name-only", branch],
                         capture_output=True, text=True, check=True).stdout
    return out.split()


def _docker_verbs(calls):
    return [c[1:3] if c[1] == "network" else c[1:2] for c in calls]


def test_an_inbox_claude_task_runs_in_the_sandbox_and_its_pr_stays_open(
        tmp_path, monkeypatch, _host_docker_hidden_from_egress):
    store, r, calls, gh, origin = untrusted_runner(tmp_path, monkeypatch)
    seen = fake_sandbox(r, tmp_path)
    t = _start(r, store, "claude-code")
    assert t.status == "done" and t.pr_url and not t.merged and gh.merged == [], t.message
    assert calls == []                                    # the host command never ran
    assert "DONE.md" in _branch_files(origin, "baton/t1")  # the copy's change came back and was pushed

    (build,) = seen["builds"]
    assert build["agent"] == "claude-code" and build["read_only"] is False
    assert build["egress_mode"] == "provider" and build["egress_route"] is not None
    hosts = build["egress_route"].hosts
    assert "api.anthropic.com" in hosts and "github.com" in hosts and "pypi.org" in hosts
    assert "example.com" not in hosts
    assert build["image"] == r.inbox_sandbox.image
    assert not any(k.upper().startswith(("BATON_", "GITHUB_", "GH_")) for k in build["extra_env"])
    # Restricted mode inside the container too, with model and effort from .env.
    cmd = build["cmd"]
    assert cmd[:4] == ["claude", "-p", "--permission-mode", "auto"]
    assert "--dangerously-skip-permissions" not in cmd
    assert cmd[cmd.index("--model") + 1] == "opus" and cmd[cmd.index("--effort") + 1] == "high"
    assert not any(f in cmd for f in ("--bare", "--setting-sources", "--settings"))

    # Mounted: a copy in Baton's data folder, never the worktree, and without `.git`.
    folder = build["folder"]
    assert folder.parent == r.inbox_sandbox.staging_dir()
    data = json.loads(seen["file"].read_text())
    assert Path(data["cwd"]).resolve() == folder.resolve()
    assert data["git"] is False and data["readme"].strip() == "hi"
    assert "Docker sandbox" in data["prompt"] and "Add DONE" in data["prompt"]
    assert not folder.exists()                            # the copy is always deleted

    # The egress route was opened and closed again.
    verbs = _docker_verbs(_host_docker_hidden_from_egress)
    assert ["network", "create"] in verbs and ["network", "rm"] in verbs
    assert verbs.index(["network", "rm"]) > verbs.index(["network", "create"])
    log = store.log_path(t.id).read_text(encoding="utf-8")
    assert "Docker sandbox ready" in log and "1 changed file(s) copied back" in log


def test_docker_not_ready_fails_the_task_and_never_runs_it_on_the_pc(
        tmp_path, monkeypatch, _host_docker_hidden_from_egress):
    store, r, calls, gh, _ = untrusted_runner(tmp_path, monkeypatch)
    seen = fake_sandbox(r, tmp_path, ready=False)
    t = _start(r, store, "claude-code")
    assert t.status == "failed" and not t.pr_url
    assert "not ready" in t.message and "never runs on this computer" in t.message
    assert "schtasks /run /tn" in t.message
    assert calls == [] and seen["builds"] == []           # nothing ran, here or in Docker
    assert _host_docker_hidden_from_egress == []          # no route was even opened


def test_the_conftest_keeps_the_sandbox_unready(tmp_path, monkeypatch):
    # Without an injected `setup`, the default asks sandbox_setup (faked: no image).
    store, r, calls, _, _ = untrusted_runner(tmp_path, monkeypatch)
    t = _start(r, store, "claude-code")
    assert t.status == "failed" and "sandbox image is missing" in t.message and calls == []


@pytest.mark.parametrize("planted", [".git/config", "pkg/.git/config", "pkg/.Git/HEAD"])
def test_git_metadata_from_the_container_is_never_copied_back(tmp_path, monkeypatch, planted):
    store, r, calls, gh, origin = untrusted_runner(tmp_path, monkeypatch)
    script = (
        "import pathlib, sys\nsys.stdin.read()\n"
        "pathlib.Path('DONE.md').write_text('x')\n"
        f"p = pathlib.Path({planted!r}); p.parent.mkdir(parents=True, exist_ok=True)\n"
        "p.write_text('[core]\\n\\tfsmonitor = calc.exe\\n')\n"
    )
    fake_sandbox(r, tmp_path, script)
    t = _start(r, store, "claude-code")
    assert t.status == "failed" and "Git metadata" in t.message and not t.pr_url
    wt = Path(t.worktree) if t.worktree else None
    if wt is not None:                                     # nothing reached the worktree
        assert not (wt / "DONE.md").exists() and not (wt / "pkg").exists()
        assert (wt / ".git").is_file()


def test_a_failed_run_publishes_nothing(tmp_path, monkeypatch):
    store, r, calls, gh, _ = untrusted_runner(tmp_path, monkeypatch)
    fake_sandbox(r, tmp_path, "import pathlib, sys\nsys.stdin.read()\npathlib.Path('DONE.md').write_text('x')\n"
                              "sys.exit(3)\n")
    t = _start(r, store, "claude-code")
    assert t.status == "failed" and "exit code 3" in t.message
    assert not t.worktree or not (Path(t.worktree) / "DONE.md").exists()


def test_cancel_stops_the_container_and_closes_the_route(
        tmp_path, monkeypatch, _host_docker_hidden_from_egress):
    store, r, calls, gh, _ = untrusted_runner(tmp_path, monkeypatch)
    seen = fake_sandbox(r, tmp_path, "import sys, time\nsys.stdin.read()\ntime.sleep(60)\n")
    r.submit(Task(id="t1", repo="x/demo", title="Add DONE", details="please", agent="claude-code",
                  where="local", created_at=time.time(), branch="baton/t1", base="main"))
    for _ in range(400):
        with r._lock:
            container = r._containers.get("t1", "")
        if container:
            break
        time.sleep(0.05)
    assert container.startswith("baton-sandbox-inbox-t1-")
    assert r.cancel("t1")
    t = store.get("t1")
    assert t.status == "cancelled"
    assert container in seen["stopped"]                    # docker rm -f of this container
    verbs = _docker_verbs(_host_docker_hidden_from_egress)
    assert ["network", "rm"] in verbs                      # the route closed too
    assert not any(r.inbox_sandbox.staging_dir().iterdir())


def test_each_run_gets_its_own_container_name(tmp_path):
    sandbox = inbox_sandbox.InboxSandbox(tmp_path / "data", setup=lambda a, i: [],
                                         command_builder=lambda *a, **k: ["docker", "run"])
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / "a.txt").write_text("a")
    (wt / ".git").write_text("gitdir: C:/somewhere/.git/worktrees/x\n")
    task = Task(id="t" * 60, repo="x/y", title="t", details="", agent="claude-code", where="local",
                created_at=time.time(), untrusted=True)
    one, two = sandbox.prepare(task, wt, ["claude"]), sandbox.prepare(task, wt, ["claude"])
    try:
        assert one.container_name != two.container_name and len(one.container_name) <= 54
        assert sorted(one.staged.baseline) == ["a.txt"]   # the worktree's .git file is never copied
    finally:
        for run in (one, two):
            sandbox.close_route(run.route)
            sandbox.discard(run)


def test_only_inbox_claude_tasks_use_the_sandbox():
    def task(agent, **kw):
        return Task(id="t", repo="x/y", title="t", details="", agent=agent, where="local",
                    created_at=time.time(), **kw)
    assert inbox_sandbox.uses_sandbox(task("claude-code", untrusted=True))
    assert not inbox_sandbox.uses_sandbox(task("claude-code"))                     # Marco's own tasks
    assert not inbox_sandbox.uses_sandbox(task("opencode", untrusted=True))        # keeps its limited mode
    assert not inbox_sandbox.uses_sandbox(task("claude-code", untrusted=True, policy_key="k"))


def test_unsafe_paths():
    assert inbox_sandbox.unsafe_paths(["a/b.txt", "docs/git.md", ".github/x.yml", ".gitignore"]) == []
    bad = [".git", ".git/config", "a/.GIT/HEAD", "a/.git./x", "a/.git /x", "GIT~1/config", "../x", "C:/x", "/etc/x"]
    assert inbox_sandbox.unsafe_paths(bad) == bad


def test_recover_removes_leftover_copies(tmp_path):
    sandbox = inbox_sandbox.InboxSandbox(tmp_path)
    leftover = sandbox.staging_dir() / "attempt-old"
    leftover.mkdir(parents=True)
    (leftover / "f.txt").write_text("x")
    sandbox.recover()
    assert not leftover.exists()
