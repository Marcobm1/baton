"""HX-04: what the chat's Work tab reads of a task, a debate or an objective. Reading changes nothing."""

from __future__ import annotations

import json
import subprocess
import time

import pytest

from baton import workbench
from baton.task_store import Task
from test_hx04_links import T, env, work  # noqa: F401


def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=folder, check=True,
                   capture_output=True)


@pytest.fixture
def copy(env):  # noqa: F811
    """A task of the chat whose own copy (a worktree) is still there, with work in it."""
    client, ctx, tid, _csrf = env
    task = Task("t-copy", "u/lector", "Un aviso por tarea", "Que salga uno.", "codex", "local", time.time() - 90,
                status="running", branch="baton/t-copy", base="main", started_at=time.time() - 60, chat_thread_id=tid,
                steps=["10:00:00 Worktree", "10:00:05 Codex is working"])
    ctx.store.save(task)
    folder = ctx.store.dir.resolve() / "worktrees" / "lector-t-copy"
    folder.mkdir(parents=True)
    git(folder, "init", "-q", "-b", "main")
    (folder / "avisos.py").write_text("def avisa():\n    manda()\n    manda()\n", encoding="utf-8")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "inicio")
    git(folder, "switch", "-qc", "baton/t-copy")
    (folder / "avisos.py").write_text("def avisa():\n    manda()\n", encoding="utf-8")
    git(folder, "commit", "-qam", "uno")
    (folder / "nuevo.py").write_text("x = 1\n", encoding="utf-8")
    (folder / ".env").write_text("CLAVE=no\n", encoding="utf-8")
    return client, ctx, tid, task, folder


def test_a_running_task_shows_its_own_copy_and_reading_it_changes_nothing(copy):
    client, ctx, tid, task, folder = copy
    before = (json.dumps(ctx.store.get(task.id).__dict__, default=str, sort_keys=True),
              subprocess.run(["git", "status", "--porcelain"], cwd=folder, capture_output=True, check=True).stdout)
    calls: list[str] = []
    ctx.runner.submit = lambda *a, **k: calls.append("submit")
    one = client.get("/api/work/task/t-copy").json()
    assert (one["kind"], one["title"], one["finished"], one["asked"]) == ("task", "Un aviso por tarea", False, "Que salga uno.")
    assert one["step"].endswith("Codex is working") and one["result"] == "" and one["plan"] is None
    got = client.get("/api/work/task/t-copy/changes").json()
    assert got["from"] == "copy" and [(f["path"], f["kind"], f["locked"]) for f in got["files"]] == [
        (".env", "added", True), ("avisos.py", "modified", False), ("nuevo.py", "added", False)]
    rows = client.get("/api/work/task/t-copy/patch", params={"path": "avisos.py"}).json()["rows"]
    assert [r[0] for r in rows].count("-") == 1 and "+" not in [r[0] for r in rows]
    assert client.get("/api/work/task/t-copy/patch", params={"path": ".env"}).status_code == 403
    assert client.get("/api/work/task/t-copy/patch", params={"path": "../../baton.sqlite3"}).status_code == 400
    assert client.get("/api/work/task/t-copy/checks").json() == {"pr": None, "own": [], "review": ""}
    after = (json.dumps(ctx.store.get(task.id).__dict__, default=str, sort_keys=True),
             subprocess.run(["git", "status", "--porcelain"], cwd=folder, capture_output=True, check=True).stdout)
    assert before == after and calls == []
    # None of these addresses takes anything but a read.
    for path in ("t-copy", "t-copy/changes", "t-copy/checks"):
        assert client.post(f"/api/work/task/{path}").status_code == 405


def test_a_finished_task_is_read_from_its_pull_request(env):  # noqa: F811
    client, ctx, tid, _csrf = env
    ctx.store.save(Task("t-pr", "u/lector", "Un aviso", "", "codex", "local", 1.0, status="done", branch="baton/t-pr",
                        summary="Uno solo.", finished_at=9.0, chat_thread_id=tid, pr_url="https://github.com/u/lector/pull/7",
                        review="Bien, sin riesgos."))
    assert client.get("/api/work/task/t-pr/changes").json()["from"] == ""        # no token to read it with
    sha = "a" * 40
    file = {"path": "avisos.py", "status": "modified", "additions": 1, "deletions": 1, "missing": "",
            "patch": "@@ -1,2 +1,2 @@ def avisa\n a\n-b\n+c"}
    secret = {**file, "path": "certs/server.key", "status": "added"}
    asked: list[str] = []

    async def files(repo, number, sha_=""):
        asked.append(sha_)
        return {"sha": sha, "head_sha": sha, "files": [file, secret], "capped": False, "error": ""}

    async def state(repo, number):
        return {"number": 7, "state": "open", "conflicts": "none", "error": "",
                "checks": {"passed": ["lint"], "failed": ["tests"], "pending": []}}
    object.__setattr__(ctx.settings, "github_token", "x")
    ctx.hub.pull_files, ctx.hub.pull_state = files, state
    ctx.hub.cached_pull_file = lambda repo, number, at, path: next((f for f in (file, secret) if asked and f["path"] == path), None)
    got = client.get("/api/work/task/t-pr/changes").json()
    assert (got["from"], got["sha"], got["ins"], got["del"]) == ("pr", sha, 2, 2)
    assert [(f["path"], f["kind"], f["locked"]) for f in got["files"]] == [
        ("avisos.py", "modified", False), ("certs/server.key", "added", True)]
    patch = client.get("/api/work/task/t-pr/patch", params={"path": "avisos.py", "sha": sha}).json()
    assert patch["rows"] == [["@", None, None, "def avisa"], [" ", 1, 1, "a"], ["-", 2, None, "b"], ["+", None, 2, "c"]]
    assert client.get("/api/work/task/t-pr/patch", params={"path": "certs/server.key", "sha": sha}).status_code == 403
    assert client.get("/api/work/task/t-pr/patch", params={"path": "avisos.py", "sha": "main"}).status_code == 404
    checks = client.get("/api/work/task/t-pr/checks").json()
    assert checks["pr"]["checks"]["failed"] == ["tests"] and checks["review"] == "Bien, sin riesgos."


def test_each_run_keeps_its_own_evidence(env):  # noqa: F811
    client, ctx, tid, _csrf = env
    ctx.store.save(Task("t-1", "u/lector", "Un aviso", "", "codex", "local", 1.0, status="failed", branch="baton/t-1",
                        message="Se quedó sin tiempo.", finished_at=2.0, chat_thread_id=tid))
    ctx.store.save(Task("t-2", "u/lector", "Un aviso, otra vez", "", "codex", "local", 3.0, status="done", summary="Ya está.",
                        branch="baton/t-2", start_from="baton/t-1", finished_at=4.0, chat_thread_id=tid))
    first, second = (client.get(f"/api/work/task/{i}").json() for i in ("t-1", "t-2"))
    assert first["result"] == "Se quedó sin tiempo." and [a["id"] for a in first["after"]] == ["t-2"] and first["before"] is None
    assert second["result"] == "Ya está." and second["before"]["id"] == "t-1" and second["before"]["status"] == "failed"
    assert {w["id"]: w["continues"] for w in work(client, tid)} == {"t-1": "", "t-2": "t-1"}


def test_debates_objectives_and_what_is_gone(env):  # noqa: F811
    client, ctx, tid, csrf = env
    debate = client.post("/townhall", data={"csrf": csrf, "topic": "¿SQLite?", "demo_mode": "1", "from_thread": tid})
    ref = debate.headers["location"].rsplit("/", 1)[-1]
    deadline = time.time() + 20
    while not (one := client.get(f"/api/work/debate/{ref}").json())["finished"] and time.time() < deadline:
        time.sleep(.05)
    assert one["title"] == "¿SQLite?" and one["result"] and one["people"] and one["status_label"] == T["th_st_completed"]
    assert client.get("/api/work/debate/nope").status_code == 404
    snap = {"goal": "Un aviso", "state": "active", "criteria": [{"id": "c1", "text": "Pasan"}], "constraints": [], "created_at": 1.0,
            "lead": {"id": "codex"}, "error": "", "plan": {"rationale": "Primero medir.", "tasks": [
                {"id": "a", "instruction": "Medir", "state": "accepted", "layer": 0, "depends_on": [], "attempts": [{"job_id": "t-a"}]},
                {"id": "b", "instruction": "Arreglar", "state": "in_flight", "layer": 1, "depends_on": ["a"], "attempts": [{"job_id": "t-gone"}]}]}}
    ctx.store.save(Task("t-a", "u/lector", "Medir", "", "codex", "local", 1.0, status="done", finished_at=2.0))
    ctx.orchestration.snapshot = lambda ref: snap
    team = client.get("/api/work/objective/o-1").json()
    assert [(n["title"], n["needs"], n["job"], n["state_label"]) for n in team["nodes"]] == [
        ("Medir", [], "t-a", T["or_ts_accepted"]), ("Arreglar", ["a"], "", T["or_ts_in_flight"])]
    assert team["lead"] and team["reason"] == "Primero medir."
    for path in ("task/nope", "task/nope/changes", "task/nope/checks", "worker/x"):
        assert client.get(f"/api/work/{path}").status_code == 404


def test_the_rows_of_a_patch_are_the_same_from_git_and_from_github():
    assert workbench.patch_rows("@@ -1 +1 @@\n-a\n+b")["rows"] == [["@", None, None, ""], ["-", 1, None, "a"], ["+", None, 1, "b"]]
