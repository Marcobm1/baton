"""HX-05: saved teams and what a mandate would take, before he approves it."""

from __future__ import annotations

import socket
import time
from threading import Thread

import pytest
import uvicorn
from fastapi.testclient import TestClient
from townhall.workflow import WorkflowState

from baton import db, teams
from baton.i18n import strings
from test_chat_browser import chromium  # noqa: F401  (module-scoped Chromium, skipped when missing)
from test_hx10_pin_archive import server  # noqa: F401
from test_orchestration import confirm, create, make_app

T = strings("en")
TEAM = {"worker": "codex", "worker_model": "gpt-6.2-astra", "leads": ["claude-code"], "max_attempts": 3, "max_concurrent": 2,
        "max_turns": 40, "max_minutes": 20, "hours": 4, "review_each_attempt": True, "allow_replanning": False}
PROVIDERS = ("claude-code", "codex", "gemini", "opencode")


def runs(data_dir, agent, model, n, seconds=600.0, share=4.0):
    with db.connect(data_dir) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(task_runs)")]
        for i in range(n):
            known = {"task_id": f"{agent}-{model}-{i}", "agent": agent, "model": model, "run_s": seconds, "quota_5h": share,
                     "finished_at": time.time() - i, "started_at": time.time() - seconds - i, "recorded_at": time.time(), "shared": 0}
            use = [c for c in cols if c in known]
            conn.execute(f"INSERT INTO task_runs ({', '.join(use)}) VALUES ({', '.join('?' * len(use))})", [known[c] for c in use])


def test_a_team_is_checked_piece_by_piece(tmp_path):
    kept = teams.save(tmp_path, "  Two  readers ", {**TEAM, "approve": True, "budget": 9}, PROVIDERS)
    assert kept == {"id": kept["id"], "name": "Two readers", **TEAM}        # no approval and no budget inside
    again = teams.save(tmp_path, "two READERS", {**TEAM, "max_minutes": 5}, PROVIDERS)
    assert again["id"] == kept["id"] and [t["max_minutes"] for t in teams.saved(tmp_path)] == [5]
    for bad in ({"worker": "root"}, {"worker_model": "x" * 200}, {"max_attempts": 9}, {"max_attempts": True}, {"hours": "4"},
                {"leads": "claude-code"}, {"max_minutes": 0}):
        with pytest.raises(teams.TeamError, match="mt_err_team"):
            teams.save(tmp_path, "Bad", {**TEAM, **bad}, PROVIDERS)
    for name in ("", "  ", None, "x" * 61):
        with pytest.raises(teams.TeamError, match="mt_err_name"):
            teams.save(tmp_path, name, TEAM, PROVIDERS)
    for i in range(teams.MAX_TEAMS - 1):
        teams.save(tmp_path, f"Team {i}", TEAM, PROVIDERS)
    with pytest.raises(teams.TeamError, match="mt_err_many"):
        teams.save(tmp_path, "One more", TEAM, PROVIDERS)
    assert teams.forget(tmp_path, kept["id"]) and not teams.forget(tmp_path, kept["id"])


def test_the_preview_counts_the_most_and_says_the_usual_apart():
    text = lambda lines: [one["text"] for one in lines]                       # noqa: E731
    assert [teams.rounds([0, 0, 0, 1], n) for n in (1, 2, 3)] == [4, 3, 2]
    past = [{"agent": "codex", "model": "gpt-6.2-astra", "run_s": 600, "run_n": 7, "quota_5h": 4.0, "quota_5h_n": 6}]
    lines = teams.preview([0, 0, 0, 1], TEAM, T, past=past, quota={"text": "62 % left", "state": "ok"})
    # 4 tasks, 3 attempts; 3 rounds of 20 minutes, three times over.
    assert text(lines) == [
        T["mt_most"].format(n=12, time="3h 00m", minutes=20), T["mt_usual"].format(time="30m", one="10m", n=7),
        T["mt_share"].format(one="4", all="16", n=6), T["mt_left"].format(agent="Codex", text="62 % left")]
    assert not any(one["kind"] for one in lines)
    # Another model has no past of its own: nothing is borrowed from this one, and no share is made up.
    lines = teams.preview([0, 1], {**TEAM, "worker_model": "", "hours": 1}, T, past=past, quota=None, missing="not signed in")
    assert text(lines) == [
        T["mt_missing"].format(agent="Codex", why="not signed in"), T["mt_most"].format(n=6, time="2h 00m", minutes=20),
        T["mt_expires"].format(hours=1), T["mt_no_past"].format(agent="Codex")]
    assert [one["kind"] for one in lines] == ["warn", "", "warn", ""]
    few = [{**past[0], "run_n": 4, "quota_5h_n": 4}]
    assert T["mt_no_past"].format(agent="Codex") in text(teams.preview([0], TEAM, T, past=few, quota=None))


def test_reading_a_preview_or_choosing_a_team_approves_nothing(tmp_path, monkeypatch):
    app, _lead = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    url = f"/api/townhall/orchestrations/{oid}/preview?worker=codex&max_attempts=2&max_concurrent=1&max_minutes=30&hours=8"
    assert client.get(url).json() == {"lines": []}                            # no plan yet
    confirm(client, ctx, oid)
    runs(ctx.store.dir, "codex", "", 6)
    lines = [one["text"] for one in client.get(url).json()["lines"]]
    assert T["mt_most"].format(n=4, time="2h 00m", minutes=30) in lines and T["mt_usual"].format(time="20m", one="10m", n=6) in lines
    assert client.get(url.replace("codex", "root")).status_code == 400
    assert client.get(url.replace(oid, "nope")).status_code == 404
    page = client.get(f"/townhall/orchestrations/{oid}").text
    csrf = page.split('name="csrf" value="')[1].split('"')[0]
    assert client.post("/api/teams", json={"name": "Readers", "team": TEAM}).status_code == 403
    head = {"X-Baton-CSRF": csrf}
    made = client.post("/api/teams", json={"name": "Readers", "team": TEAM}, headers=head)
    assert made.status_code == 201 and client.get("/api/teams").json()["teams"][0]["name"] == "Readers"
    assert client.post("/api/teams", json={"name": "Readers", "team": {}}, headers=head).status_code == 400
    assert client.post("/api/teams", content="x", headers=head).status_code == 400
    view = ctx.orchestration.load(oid)
    assert view.state == WorkflowState.PLANNING and view.mandate is None
    assert not [t for t in ctx.store.all() if t.policy_key]
    assert client.delete(f"/api/teams/{made.json()['id']}").status_code == 403
    assert client.delete(f"/api/teams/{made.json()['id']}", headers=head).status_code == 200
    assert client.delete(f"/api/teams/{made.json()['id']}", headers=head).status_code == 404


@pytest.mark.parametrize("width", [1280, 390])
def test_a_saved_team_fills_the_form_and_unticks_the_box(chromium, tmp_path, monkeypatch, width):  # noqa: F811
    browser, expect = chromium
    app, _lead = make_app(tmp_path, monkeypatch)
    ctx = app.state.ctx
    client = TestClient(app, follow_redirects=False)
    oid = create(client, ctx)
    confirm(client, ctx, oid)
    teams.save(ctx.store.dir, "Readers", TEAM, PROVIDERS)
    teams.save(ctx.store.dir, "Elsewhere", {**TEAM, "worker": "gemini", "max_minutes": 7}, PROVIDERS)
    web_server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
    with socket.create_server(("127.0.0.1", 0)) as listener:
        worker = Thread(target=web_server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        context = browser.new_context(viewport={"width": width, "height": 900}, has_touch=width < 500, is_mobile=width < 500)
        try:
            page = context.new_page()
            faults, asked = [], []
            page.on("pageerror", lambda e: faults.append(str(e)))
            page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}/townhall/orchestrations/{oid}")
            before = page.locator("[data-mandate-preview] li")
            expect(before.first).to_have_text(T["mt_most"].format(n=4, time="2h 00m", minutes=30))
            page.locator('[name="approve"]').check()
            page.locator("[data-team]").select_option(label="Readers")
            expect(page.locator("#or-worker")).to_have_value("codex")
            expect(page.locator("#or-worker-model")).to_have_value("gpt-6.2-astra")
            expect(page.locator("#or-min")).to_have_value("20")
            expect(page.locator('[name="approve"]')).not_to_be_checked()
            expect(before.first).to_have_text(T["mt_most"].format(n=6, time="2h 00m", minutes=20))
            # A worker this plan does not offer is not put in quietly.
            page.locator("[data-team]").select_option(label="Elsewhere")
            expect(page.locator("[data-team-note]")).to_have_text(T["mt_partly"])
            expect(page.locator("#or-worker")).to_have_value("codex")
            page.on("dialog", lambda d: (asked.append(d.type), d.accept("Mine") if d.type == "prompt" else d.accept()))
            page.locator("[data-team-save]").click()
            expect(page.locator("[data-team-note]")).to_have_text(T["mt_done"])
            assert {t["name"]: t["worker"] for t in teams.saved(ctx.store.dir)}["Mine"] == "codex"
            page.locator("[data-team-forget]").click()
            expect(page.locator("[data-team-note]")).to_have_text(T["mt_forgotten"])
            assert asked == ["prompt", "confirm"] and not faults
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            assert ctx.orchestration.load(oid).mandate is None
        finally:
            context.close()
            web_server.should_exit = True
            worker.join(timeout=10)


def test_a_used_up_quota_offers_a_handoff_he_reviews(chromium, server):  # noqa: F811
    """The card a spent quota leaves in the chat also opens the reviewed handoff (HX-09), for the agent with
    the most quota left. Nothing is made or sent by opening it."""
    browser, expect = chromium
    base, history = server
    tid = history.create_thread(agent="codex", model="gpt-6.2-astra", effort="high", folder_key="scratch",
                                folder_label="scratch", title="Alerts")["id"]
    history.append_message(tid, "user", "Two alerts come out.")
    history.append_message(tid, "assistant", "The second one comes after a restart.")
    page = browser.new_page()
    try:
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.method != "GET" else None)
        page.goto(f"{base}/chat?agent=codex&thread={tid}")
        page.evaluate("""() => {
          window.asked = [];
          document.addEventListener("huo:handoff", e => window.asked.push(e.detail.agent));
          const T = JSON.parse(document.getElementById("chat-strings").textContent);
          const card = window.BatonChat.createLimitCard({T: T, agent: "codex", text: "limit",
            fetchInfo: () => Promise.resolve({others: [{agent: "claude-code", label: "Claude Code", left: 80}, {agent: "gemini", label: "Gemini", left: 20}]}),
            continueIn: () => Promise.resolve(), review: a => document.dispatchEvent(new CustomEvent("huo:handoff", {detail: {agent: a}}))});
          document.querySelector("[data-log]").append(card.el);
          card.load();
        }""")
        button = page.locator(".limit-review")
        expect(button).to_have_count(1)
        button.click()
        assert page.evaluate("window.asked") == ["claude-code"]
        expect(button).to_be_enabled()
        assert [u for u in posts if "continue" in u or "handoff" in u] == []
    finally:
        page.close()
