"""GN-96: the owner settles an attempt a restart left `unresolved`.

Hermetic, on the same fakes as `test_orchestration.py`: the bridge is Huo's real
one, the queue never starts an agent, and an "interrupted run" is a queue task
left `running` with a sandbox container name, which the runner's restart
recovery then marks failed — exactly what a real restart does.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from townhall.workflow import WorkflowState

from baton.db import connect

from test_orchestration import REPO, approve, confirm, create, finish, make_app, plan_json


def _folder_app(tmp_path, monkeypatch, lang="en"):
    app, lead = make_app(tmp_path, monkeypatch, work_folder=True, allow_writes=True, lang=lang,
                         answer=plan_json(kind="work_folder", key="folder:briefs", write=True, scope="drafts/"))
    ctx = app.state.ctx
    stopped: list[str] = []
    ctx.orchestration.bridge.stop_container_fn = stopped.append    # never a real `docker stop`
    return app, lead, ctx, stopped


def _start(client, ctx, workspace="folder:briefs", **extra):
    oid = create(client, ctx, goal="Draft a summary", workspace=workspace)
    confirm(client, ctx, oid)
    approve(client, ctx, oid, **extra)
    return oid


def interrupt(ctx, oid, task_id="review", number=1, open_pr=False):
    """A launched run cut by a restart: running task + container, then the restart's recovery."""
    task = ctx.store.get(next(t.id for t in ctx.store.all() if t.policy_key == f"{oid}:{task_id}:{number}"))
    task.status, task.open_pr = "running", open_pr
    ctx.store.save(task)
    with connect(ctx.store.dir) as conn:
        conn.execute("UPDATE host_attempts SET status='running', container_name='baton-attempt-x' "
                     "WHERE policy_key=?", (task.policy_key,))
    ctx.runner.recover()
    ctx.orchestration.bridge.recover()
    ctx.orchestration.advance(oid)
    return task


def settle(client, ctx, oid, outcome, attempt="review#1", note="", checked="1"):
    return client.post(f"/townhall/orchestrations/{oid}/settle", data={
        "csrf": ctx.csrf_token, "attempt": attempt, "outcome": outcome, "note": note, "checked": checked,
    })


def test_an_interrupted_folder_writer_waits_for_the_owner_and_succeeded_accepts_it(tmp_path, monkeypatch):
    app, lead, ctx, stopped = _folder_app(tmp_path, monkeypatch)
    svc = ctx.orchestration
    client = TestClient(app, follow_redirects=False)
    oid = _start(client, ctx)
    task = interrupt(ctx, oid)
    assert stopped == ["baton-attempt-x"]

    # Huo neither settles nor retries it: the task stays in flight, nothing new is queued.
    view = svc.load(oid)
    assert view.task_states["review"].value == "in_flight"
    assert [t.id for t in ctx.store.all() if t.policy_key.startswith(oid + ":")] == [task.id]
    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert snap["actions"]["settle"] == ["review#1"]
    item, = snap["unresolved"]
    assert item["job_id"] == task.id and item["check"]["kind"] == "work_folder"
    assert item["check"]["write_scopes"] == ["write_artifact drafts/"]
    assert "owner verification" in item["reason"]

    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Check an interrupted attempt:" in html and 'id="settle-review-1"' in html
    assert "<code>write_artifact drafts/</code>" in html and "<code>Briefs (" in html
    assert f'href="/tasks/{task.id}"' in html
    assert 'action="/townhall/orchestrations/' + oid + '/settle"' in html
    for value in ("succeeded", "failed", "cancelled"):
        assert f'name="outcome" value="{value}" required' in html
    live = client.get(f"/townhall/orchestrations/{oid}/live").text
    assert "needs your check" in live and 'href="#settle-review-1"' in live
    assert "|review#1|" in live           # data-phase: the page reloads when this changes

    # The tick box is required, and only a real outcome is accepted.
    assert settle(client, ctx, oid, "succeeded", checked="").status_code == 303
    assert "Tick the box" in client.get(f"/townhall/orchestrations/{oid}").text
    settle(client, ctx, oid, "refused")
    assert "Choose succeeded, failed or cancelled." in client.get(f"/townhall/orchestrations/{oid}").text
    assert svc.bridge.interruption(next(iter(svc.load(oid).attempts))) is not None   # still waiting

    res = settle(client, ctx, oid, "succeeded", note="drafts/intro.md looks right <b>ok</b>")
    assert res.status_code == 303
    view = svc.load(oid)
    assert view.task_states["review"].value == "accepted"
    assert not lead.reviews                 # accepted on the owner's word, no colleague asked
    host = svc.bridge.get_attempt(next(iter(view.attempts)))
    assert host.owner_settlement["outcome"] == "succeeded" and host.usage is None

    snap = client.get(f"/api/townhall/orchestrations/{oid}").json()
    assert snap["unresolved"] == [] and snap["actions"]["settle"] == []
    at = snap["plan"]["tasks"][0]["attempts"][0]
    assert at["outcome"] == "succeeded" and at["owner_settled"] and at["usage_unknown"]
    assert at["review"]["accepted"] and at["review"]["reviewer"] == "owner"
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Check an interrupted attempt" not in html
    assert "&lt;b&gt;ok&lt;/b&gt;" in html and "<b>ok</b>" not in html
    # A second answer for the same attempt is refused.
    settle(client, ctx, oid, "failed")
    assert "no longer waiting for your check" in client.get(f"/townhall/orchestrations/{oid}").text

    # The next task runs normally and the objective completes.
    finish(ctx, oid)
    assert svc.load(oid).state == WorkflowState.COMPLETED


def test_failed_lets_huo_retry_and_cancelled_ends_the_task(tmp_path, monkeypatch):
    app, _, ctx, _ = _folder_app(tmp_path, monkeypatch)
    svc = ctx.orchestration
    client = TestClient(app, follow_redirects=False)

    oid = _start(client, ctx)
    interrupt(ctx, oid)
    settle(client, ctx, oid, "failed", note="Nothing was written.")
    view = svc.load(oid)
    retry = [t for t in ctx.store.all() if t.policy_key == f"{oid}:review:2"]
    assert len(retry) == 1 and retry[0].status == "queued"     # write scope freed, mandate allows 2
    assert any(ev.payload.get("owner_settlement", {}).get("outcome") == "failed"
               for ev in svc.journal.events(oid))
    assert view.state == WorkflowState.ACTIVE

    other = _start(client, ctx)
    interrupt(ctx, other)
    settle(client, ctx, other, "cancelled")
    view = svc.load(other)
    assert view.task_states["review"].value == "failed"
    assert not [t for t in ctx.store.all() if t.policy_key == f"{other}:review:2"]
    assert view.state == WorkflowState.FAILED


def test_an_interrupted_stop_finishes_once_the_owner_settles(tmp_path, monkeypatch):
    app, _, ctx, _ = _folder_app(tmp_path, monkeypatch)
    svc = ctx.orchestration
    client = TestClient(app, follow_redirects=False)
    oid = _start(client, ctx)
    interrupt(ctx, oid)
    client.post(f"/townhall/orchestrations/{oid}/stop", data={"csrf": ctx.csrf_token})
    assert svc.load(oid).state == WorkflowState.STOPPING      # waits for the unresolved attempt
    assert client.get(f"/api/townhall/orchestrations/{oid}").json()["actions"]["settle"] == ["review#1"]
    settle(client, ctx, oid, "cancelled")
    assert svc.load(oid).state == WorkflowState.CANCELLED


def test_a_legacy_pr_job_points_to_github(tmp_path, monkeypatch):
    app, _ = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    ctx.orchestration.bridge.stop_container_fn = lambda name: None
    client = TestClient(app, follow_redirects=False)
    oid = _start(client, ctx, workspace=REPO)
    task = interrupt(ctx, oid, open_pr=True)
    check = client.get(f"/api/townhall/orchestrations/{oid}").json()["unresolved"][0]["check"]
    assert check["kind"] == "repository" and check["may_have_pushed"] and check["branch"] == task.branch
    url = f"https://github.com/{REPO}/pulls?q=is:pr%20head:baton/{task.id}"
    assert check["github_url"] == url
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert f'href="{url}"' in html and f"<code>{task.branch}</code>" in html


def test_settling_needs_the_key_and_csrf_and_works_in_spanish(tmp_path, monkeypatch):
    app, _, ctx, _ = _folder_app(tmp_path, monkeypatch, lang="es")
    client = TestClient(app, follow_redirects=False)
    oid = _start(client, ctx)
    interrupt(ctx, oid)
    html = client.get(f"/townhall/orchestrations/{oid}").text
    assert "Revisa un intento interrumpido:" in html and "Anotar resultado" in html
    bad = client.post(f"/townhall/orchestrations/{oid}/settle", data={
        "csrf": "wrong", "attempt": "review#1", "outcome": "failed", "checked": "1"})
    assert bad.status_code in (400, 403)
    assert ctx.orchestration.load(oid).task_states["review"].value == "in_flight"
    settle(client, ctx, oid, "failed", checked="")
    assert "Marca la casilla" in client.get(f"/townhall/orchestrations/{oid}").text
