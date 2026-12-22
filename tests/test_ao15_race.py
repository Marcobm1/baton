"""AO-15: one task given to two or three agents, a judge that did not run, and his choice."""

from __future__ import annotations

import html
import json
import re
import time
from types import SimpleNamespace

import pytest

from baton import quota_hold, race, web
from baton import runner as runner_mod
from baton.db import connect
from baton.github import Hub
from baton.i18n import strings
from baton.notify import Notifier
from baton.routes import race as race_routes
from baton.runner import Task, TaskStore
from test_gn160_merge_now import SHA, FakeGitHub, _app, _csrf, pr
from test_queue import PASSED, _open, _runner, _task, _wait_done
from test_runner import make_repo


def _racers(store: TaskStore, *agents: str, **extra) -> tuple[str, list[Task]]:
    ref = race.create(store.dir)
    tasks = [Task(id=f"r{n}", repo="u/demo", title="Export the report", details="Add CSV export.", agent=agent, where="local",
                  created_at=float(n), started_at=float(n), base="main", branch=f"baton/r{n}", race_id=ref,
                  **{"status": "done", "finished_at": 100.0 + n, "pr_url": f"https://github.com/u/demo/pull/{n}", "summary": f"I am {agent}.",
                     "diff_stat": {"files": n, "insertions": 10 * n, "deletions": n}, **extra})
             for n, agent in enumerate(agents, 1)]
    store.save_many(tasks)
    return ref, tasks


class Chats:
    """The chat sessions, with what the judge will say. `answer(prompt)` -> text."""

    def __init__(self, answer, missing=()):
        self.answer, self.missing, self.made, self.asked, self.closed = answer, list(missing), [], [], []

    def resolve_mode(self, agent, mode, **_kw):
        return mode

    def confirm_setup(self, agent, model=""):
        return self.missing

    def create(self, path, label, model, effort, mode, agent, *, folder_key, aside):
        assert aside and not list(path.iterdir())               # read-only, and an empty folder
        self.made.append((agent, model, mode))

        def submit(text):
            self.asked.append(text)
            chat.events.append({"type": "text", "text": self.answer(text)})
            chat.busy = False
        chat = SimpleNamespace(id=f"c{len(self.made)}", events=[], busy=True, alive=True, submit=submit)
        return chat

    def close(self, ref):
        self.closed.append(ref)


def _judging(store, chats, **extra) -> race.Judging:
    given = {"available": lambda: {"claude-code": "", "codex": ""}, "quota_left": None, "model_for": lambda agent: ("", ""),
             "label": lambda agent, model: agent, **extra}
    return race.Judging(store, chats, **given)


def _marks(n: int, comment="Fine.") -> str:
    return json.dumps({"fulfillment": n, "correctness": n, "rework": n, "comment": comment})


def _prefers(files: int):
    """A judge that picks the result with this many files, wherever its letter fell."""
    def answer(text):
        size = dict(re.findall(r'letter="([ABC])">\nSize: (\d+) files', text))
        best = next(letter for letter, n in size.items() if n == str(files))
        return "\n".join([*(f"SCORE {letter} {_marks(9 if letter == best else 4)}" for letter in size), f"WINNER {best}"])
    return answer


# ------------------------------------------------------------------ the runs

def test_three_runs_of_one_task_and_none_is_merged_by_itself(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    merged = []
    github = SimpleNamespace(checks=lambda repo, sha: PASSED, comment=lambda *a: None, invalidate=lambda: None,
                             merge=lambda *a: merged.append(a))
    store, runner = _runner(tmp_path, {"x/demo": work}, tmp_path / "gates", github=github)
    first = _task("one")
    first.title, first.details, first.start_from = "Add DONE", "please", ""
    batch = race_routes.siblings(SimpleNamespace(store=store), first, [("claude-code", "opus", ""), ("gemini", "", "")])
    assert [t.id for t in batch] == ["one", "one-2", "one-3"] and len({t.race_id for t in batch}) == 1
    assert {(t.title, t.details, t.base) for t in batch} == {("Add DONE", "please", "main")}
    assert [t.branch for t in batch] == ["baton/one", "baton/one-2", "baton/one-3"]
    assert batch[0].steps is not batch[1].steps
    # Claude Code is held by its limit: its run waits, and the other two go on.
    stopped = _task("old", repo="x/other")
    stopped.agent, stopped.status, stopped.finished_at = "claude-code", "failed", time.time()
    stopped.limit_stop = {"agent": "claude-code", "at": time.time(), "until": time.time() + 3600}
    store.save(stopped)
    assert quota_hold.active(stopped)
    runner.agents_available = lambda: dict.fromkeys(runner_mod.AGENTS, "")
    _open(tmp_path / "gates")
    runner.submit_batch(batch)
    done = [_wait_done(store, ref) for ref in ("one", "one-3")]
    assert [t.status for t in done] == ["done", "done"] and store.get("one-2").status == "queued"
    assert not race.ended(store.for_race(first.race_id))
    assert merged == [] and not any(t.merged for t in done) and all("race" in t.message or t.pr_url for t in done)
    # Each is on its own: the second did not start from the first one's work.
    assert done[1].diff_stat["files"] == 1
    assert runner.resume("claude-code")
    assert _wait_done(store, "one-2").status == "done" and merged == []
    assert race.ended(race.runners(store.for_race(first.race_id)))


def test_a_retry_takes_the_place_of_its_run(tmp_path):
    store = TaskStore(tmp_path)
    ref, (first, _second) = _racers(store, "codex", "claude-code")
    store.save(Task(id="r1b", repo="u/demo", title="x", details="", agent="codex", where="local", created_at=9.0, race_id=ref, status="queued"))
    assert [t.id for t in race.runners(store.for_race(ref))] == ["r1b", "r2"]
    assert store.for_race("") == [] and store.get(first.id).race_id == ref


# ------------------------------------------------------------------ the judge

def test_the_judge_did_not_run_and_does_not_know_who_did(tmp_path):
    store = TaskStore(tmp_path)
    ref, tasks = _racers(store, "codex", "gemini", model="gpt-astra")
    chats = Chats(_prefers(2))
    told = []
    judging = _judging(store, chats, on_verdict=lambda one, all_: told.append((one.verdict["winner"], len(all_))), checks=lambda t: ("3 passed", False))
    judging.tick()
    assert chats.made == [("claude-code", "", "confirm")]
    asked = chats.asked[0]
    assert "Add CSV export." in asked and asked.count("3 passed") == 2 and "I am the agent." in asked
    assert not re.search(r"codex|gemini|gpt-astra|baton/|pull/", asked, re.I)
    judging.tick()
    one = race.get(tmp_path, ref)
    assert one.verdict["winner"] == "r2" and one.verdict["scores"]["r2"]["correctness"] == 9 and told == [("r2", 2)]
    assert sorted(one.letters.values()) == ["r1", "r2"] and chats.closed == ["c1"] and not judging.now
    judging.tick()
    assert len(chats.made) == 1                                 # one judge, once
    with connect(tmp_path) as conn:
        rows = conn.execute("SELECT reviewer, role, fulfillment, comment FROM reviews ORDER BY fulfillment").fetchall()
    assert [tuple(r) for r in rows] == [("claude-code", "agent", 4, "[race] Fine."), ("claude-code", "agent", 9, "[race] Fine.")]
    assert [t.id for t in tasks] == ["r1", "r2"]


def test_who_can_judge():
    ran = [SimpleNamespace(agent=a) for a in ("codex", "gemini")]
    both = {"claude-code": "", "codex": ""}
    assert race.judge_for(ran, both) == "claude-code" and race.judge_for([SimpleNamespace(agent="claude-code")], both) == "codex"
    assert race.judge_for(ran, {"claude-code": "missing", "codex": ""}) == ""       # never one that ran
    assert race.judge_for(ran, both, lambda agent: 0.0) == "" and race.judge_for(ran, both, lambda agent: None) == "claude-code"


def test_when_it_waits_and_when_there_is_no_judge(tmp_path):
    store = TaskStore(tmp_path)
    chats = Chats(_prefers(1))
    ref, tasks = _racers(store, "codex", "claude-code")
    _judging(store, chats).tick()
    assert race.get(tmp_path, ref).verdict == {"error": "nobody"} and not chats.made
    ref, tasks = _racers(store, "codex", "gemini")
    tasks[1].status = "running"
    store.save(tasks[1])
    _judging(store, chats).tick()
    assert race.get(tmp_path, ref).verdict == {}
    tasks[1].status = "failed"
    store.save(tasks[1])
    _judging(store, chats, available=lambda: {}).tick()
    assert race.get(tmp_path, ref).verdict == {"error": "few"} and not chats.made
    # With checks still running it waits; with its judge away too.
    ref, tasks = _racers(store, "codex", "gemini", finished_at=time.time())
    _judging(store, chats, checks=lambda t: ("still running: 1", True)).tick()
    _judging(store, chats, available=lambda: {"claude-code": "missing"}).tick()
    assert race.get(tmp_path, ref).verdict == {} and not chats.made
    # Its container is not ready: it says so and never moves to this computer by itself.
    chats.missing = [{"step": "image"}]
    _judging(store, chats).tick()
    assert race.get(tmp_path, ref).verdict == {"error": "place"} and not chats.made
    judging = _judging(store, chats)
    assert judging.again(ref, here=True) and chats.made == [("claude-code", "", "host")]
    assert not judging.again(ref, here=True)                    # it is at work
    judging.tick()
    assert race.get(tmp_path, ref).verdict["winner"] == tasks[0].id


def test_an_answer_that_is_not_all_there_is_asked_once_more(tmp_path):
    store = TaskStore(tmp_path)
    ref, _ = _racers(store, "codex", "gemini")
    chats = Chats(lambda text: "The first one, I think.")
    judging = _judging(store, chats)
    for _ in range(6):
        judging.tick()
    assert len(chats.made) == race.MAX_TRIES and race.get(tmp_path, ref).verdict == {"error": "failed"}
    letters = {"A": "x", "B": "y"}
    good = f"SCORE A {_marks(5)}\n**SCORE B** {_marks(6)}\nWINNER NONE"
    assert race.parse(good, letters)["winner"] == "" and set(race.parse(good, letters)["scores"]) == {"x", "y"}
    assert race.parse(good.replace("NONE", "C"), letters) is None and race.parse(f"SCORE A {_marks(5)}\nWINNER A", letters) is None
    assert race.parse(good.replace("5", "50"), letters) is None


def test_the_diff_leaves_out_files_that_keep_secrets(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store, runner = _runner(tmp_path, {"x/demo": work}, tmp_path / "gates")
    runner._agent_cmd = lambda task, wt: [__import__("sys").executable, "-c",
                                          "import sys; sys.stdin.read(); open('a.txt','w').write('new line'); open('.env','w').write('TOKEN=abc')"]
    runner.submit(_task("t9"))
    task = _wait_done(store, "t9")
    assert not task.worktree                                    # its copy is gone: the clone has what it pushed
    said = race.diff(work, task)
    assert "+new line" in said and "TOKEN" not in said and "a.txt" in said, said
    hub = SimpleNamespace(checks=lambda repo, sha: {"passed": ["a", "b"], "failed": ["lint"], "pending": []} if len(sha) == 40 else {})
    assert race.checks(hub, work, task) == ("2 passed; failed: lint", False)
    assert race.diff(None, task) == "" and race.checks(hub, None, task) == ("", False)
    task.branch = "--output=x"
    assert race.head(work, task) == ""


# ------------------------------------------------------------------ the page and his choice

@pytest.fixture
def site(tmp_path, monkeypatch):
    gh = FakeGitHub(pr())
    monkeypatch.setattr(Hub, "close_pull", lambda self, repo, number: closed.append(number))
    monkeypatch.setattr(Hub, "comment", lambda self, repo, number, body: said.append((number, body)))
    closed, said = [], []
    client, store = _app(tmp_path, monkeypatch, gh)
    return SimpleNamespace(client=client, store=store, gh=gh, closed=closed, said=said)


def test_the_card_and_choosing_one_closes_the_others(site):
    t = strings("en")
    ref, tasks = _racers(site.store, "codex", "gemini")
    race.save(site.store.dir, race.Race(ref, time.time(), {"A": "r1", "B": "r2"}, {"agent": "claude-code", "label": "Claude Code"},
                                        {"winner": "r2", "scores": {"r1": json.loads(_marks(4, "Leaves <b>half</b> out.")), "r2": json.loads(_marks(9))}}, 1))
    page = site.client.get("/tasks/r1").text
    card = re.search(r'<section class="race-card".*?</section>', page, re.S)[0]
    text = html.unescape(card)
    assert t["race_best"] % ("Claude Code", race_routes.AGENTS["gemini"]) in text
    assert "&lt;b&gt;half" in card and t["race_marks"] % (9, 9, 9) in text
    assert card.count(f'action="/races/{ref}/choose"') == 2 and card.count(t["race_choose"]) >= 2
    assert 'data-next-step="merge_now"' not in page             # one place to decide
    assert "/static/task-live.js" in page                       # which makes it two presses
    csrf = _csrf(page)
    r = site.client.post(f"/races/{ref}/choose", data={"csrf": csrf, "task": "r2", "sha": SHA}, follow_redirects=False)
    assert r.headers["location"] == "/tasks/r2?merge=done" and site.gh.merged == [("u/demo", 2, SHA)]
    assert site.closed == [1] and "Lost the race" in site.said[0][1]
    assert site.store.get("r2").merged and site.store.get("r1").pr_closed and not site.store.get("r1").merged
    assert race.get(site.store.dir, ref).chosen == "r2"
    site.gh.live = pr(state="closed")
    after = html.unescape(site.client.get("/tasks/r1").text)
    assert t["race_lost"] in after and f"/races/{ref}/choose" not in after
    # The other cannot be merged afterwards from the card.
    r = site.client.post(f"/races/{ref}/choose", data={"csrf": csrf, "task": "r1", "sha": SHA}, follow_redirects=False)
    assert r.headers["location"].endswith("merge=changed") and len(site.gh.merged) == 1


def test_a_merge_that_is_refused_closes_nothing(site):
    ref, _ = _racers(site.store, "codex", "gemini")
    csrf = _csrf(site.client.get("/tasks/r1").text)
    site.gh.live = pr(checks_state="failed")
    r = site.client.post(f"/races/{ref}/choose", data={"csrf": csrf, "task": "r2", "sha": SHA}, follow_redirects=False)
    assert r.headers["location"].endswith("merge=changed") and site.closed == [] == site.gh.merged
    assert strings("en")["race_not_yet"] in html.unescape(site.client.get("/tasks/r1").text)
    assert site.client.post(f"/races/{ref}/choose", data={"csrf": "x", "task": "r2", "sha": SHA}).status_code == 403
    assert site.client.post("/races/nope/choose", data={"csrf": csrf, "task": "r2", "sha": SHA}).status_code == 404


def test_one_he_merged_on_github_leaves_a_button_for_the_rest(site):
    ref, tasks = _racers(site.store, "codex", "opencode")
    tasks[0].merged = True
    site.store.save(tasks[0])
    page = site.client.get("/tasks/r2").text
    assert strings("en")["race_close_rest"] % 1 in page
    site.client.post(f"/races/{ref}/choose", data={"csrf": _csrf(page), "task": "r1"}, follow_redirects=False)
    assert site.closed == [2] and site.gh.merged == [] and race.get(site.store.dir, ref).chosen == "r1"


def _form(site, monkeypatch, **data):
    monkeypatch.setattr(web, "catalog", lambda agent: {"": {"label": "Default", "efforts": []}, "opus": {"label": "Opus", "efforts": ["high"]}} if agent == "claude-code" else {})
    monkeypatch.setattr(runner_mod.Runner, "agents_available", lambda self: {a: "" for a in ("claude-code", "codex", "gemini")} | {"opencode": "missing"})
    monkeypatch.setattr(runner_mod.Runner, "dispatch", lambda self: None)
    page = site.client.get("/tasks/new").text
    body = {"csrf": _csrf(page), "repo": "u/demo", "where": "local:codex", "title": "Add a search", "details": "By name.", **data}
    return page, site.client.post("/tasks", data=body, follow_redirects=False)


def test_the_form_queues_the_runs(site, monkeypatch):
    page, r = _form(site, monkeypatch, racer=["claude-code:opus", ""])
    assert 'id="race-box"' in page and 'value="claude-code:opus"' in page and 'value="opencode:' not in page
    assert r.status_code == 303
    first = site.store.get(r.headers["location"].rsplit("/", 1)[1])
    runs = site.store.for_race(first.race_id)
    assert [(t.agent, t.model, t.status, t.details) for t in runs] == [("codex", "", "queued", "By name."), ("claude-code", "opus", "queued", "By name.")]
    card = html.unescape(site.client.get(f"/tasks/{runs[1].id}").text)
    assert strings("en")["race_running_alone"] % (0, 2) in card and "Claude Code · Opus" in card


@pytest.mark.parametrize("data, why", [
    ({"racer": ["codex:"]}, "race_err_same"), ({"racer": ["local:"]}, "race_err_who"),
    ({"racer": ["claude-code:", "gemini:", "claude-code:opus"]}, "race_err_who"),
    ({"racer": ["claude-code:"], "plan_first": "1"}, "race_err_where"),
])
def test_what_is_not_a_race_is_refused(site, monkeypatch, data, why):
    _page, r = _form(site, monkeypatch, **data)
    assert r.status_code == 303 and r.headers["location"].startswith("/tasks/new?")
    assert strings("en")[why] in html.unescape(site.client.get(r.headers["location"]).text)
    assert [t.id for t in site.store.all()] == ["t1"]           # nothing was queued


@pytest.mark.parametrize("lang, words", [("en", "recommends Gemini · pro's. You choose."), ("es", "recomienda la de Gemini · pro. Tú eliges.")])
def test_a_line_on_the_phone_when_the_judge_has_spoken(tmp_path, lang, words):
    notifier = Notifier(telegram_bot_token="1:x", telegram_chat_id="2", data_dir=tmp_path, lang=lang)
    sent = []
    notifier.send_async = lambda title, body, **kw: sent.append((title, body))
    ref, tasks = _racers(TaskStore(tmp_path), "codex", "gemini", model="pro")
    one = race.Race(ref, 1.0, judge={"label": "Claude Code"}, verdict={"winner": "r2", "scores": {}})
    notifier.notify_race(one, tasks)
    assert "Export the report" in sent[0][0] and words in sent[0][1] and sent[0][1].endswith("/tasks/r2#race")
    one.verdict["winner"] = ""
    notifier.notify_race(one, tasks)
    assert "Claude Code" in sent[1][1] and sent[1][1].endswith("/tasks/r1#race")


def test_a_task_alone_has_no_card(site):
    assert 'class="race-card"' not in site.client.get("/tasks/t1").text
