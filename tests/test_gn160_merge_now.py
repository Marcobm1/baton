"""GN-160: "Merge now" on the task page, guarded by the head commit the page showed."""

from __future__ import annotations

import html as html_lib
import re

import pytest
from fastapi.testclient import TestClient

from baton import next_step, web
from baton.config import Settings
from baton.github import GitHubError, Hub, Project
from baton.i18n import strings
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status import parse

PR_URL = "https://github.com/u/demo/pull/7"
SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"
OTHER_SHA = "f" * 40


def pr(**kw) -> dict:
    base = {"number": 7, "state": "open", "draft": False, "conflicts": "none", "checks_state": "passed",
            "checks": {"passed": ["pytest"], "failed": [], "pending": []}, "error": "",
            "head_sha": SHA, "merge_state": "clean"}
    return base | kw


def task(**kw) -> Task:
    fields = dict(id="t1", repo="u/demo", title="Export the report", details="Add CSV export.",
                  agent="claude-code", where="local", created_at=1.0, status="done", base="main",
                  branch="baton/t1", pr_url=PR_URL)
    return Task(**(fields | kw))


# ------------------------------------------------------------------ the decision

@pytest.mark.parametrize("lang", ["en", "es"])
def test_ready_pr_offers_merge_now_with_its_head(lang):
    t = strings(lang)
    step = next_step.decide(task(), {}, pr(), t)
    assert step["kind"] == "merge_now" and step["label"] == t["next_merge_now"]
    assert step["href"] == "" and step["number"] == 7 and step["sha"] == SHA and step["short_sha"] == SHA[:7]
    assert step["reason"] == t["next_merge_reason"].format(n=1)
    assert next_step.decide(task(), {}, pr(merge_state="has_hooks"), t)["kind"] == "merge_now"


@pytest.mark.parametrize("why,the_task,live", [
    ("draft", task(), pr(draft=True)),
    ("a review or rule still required", task(), pr(merge_state="blocked")),
    ("behind the base", task(), pr(merge_state="behind")),
    ("GitHub has not decided", task(), pr(merge_state="unknown")),
    ("no head commit", task(), pr(head_sha="")),
    ("OpenCode needs Claude's review", task(agent="opencode"), pr()),
    ("local AI needs Claude's review", task(agent="local"), pr()),
    ("Baton still works on it", task(status="running"), pr()),
])
def test_merge_now_is_never_offered_where_it_should_not(why, the_task, live):
    t = strings("en")
    assert not next_step.can_merge_now(the_task, live), why
    assert next_step.decide(the_task, {}, live, t)["kind"] == "merge", why   # the PR link, as before


def test_other_states_are_unchanged():
    t = strings("en")
    assert next_step.decide(task(), {}, pr(checks_state="failed", checks={"passed": [], "failed": ["lint"],
                                                                          "pending": []}), t)["kind"] == "checks"
    assert next_step.decide(task(), {}, pr(conflicts="conflicting"), t)["kind"] == "conflicts"
    assert next_step.decide(task(), {}, pr(checks_state="pending"), t) is None


# ------------------------------------------------------------------- page and route

class FakeGitHub:
    def __init__(self, live, refuse: GitHubError | None = None):
        self.live = live
        self.refuse = refuse
        self.merged: list[tuple] = []
        self.deleted: list[str] = []


def _app(tmp_path, monkeypatch, gh: FakeGitHub, lang="en"):
    project = Project("u/demo", "u/demo", "STATUS.md", "main", False, "", None, parse(""))

    async def load(self, force=False):
        return [project], []

    async def pull_state(self, repo, number):
        return gh.live

    def merge(self, repo, number, sha):
        if gh.refuse:
            raise gh.refuse
        gh.merged.append((repo, number, sha))
        gh.live = pr(state="merged")

    def delete_branch(self, repo, branch):
        gh.deleted.append(branch)
        return True

    monkeypatch.setattr(Hub, "load", load)
    monkeypatch.setattr(Hub, "pull_state", pull_state)
    monkeypatch.setattr(Hub, "merge", merge)
    monkeypatch.setattr(Hub, "delete_branch", delete_branch)
    monkeypatch.setattr(Runner, "agents_available", lambda self: {})
    monkeypatch.setattr(LocalRepos, "get", lambda self, repo: tmp_path)
    client = TestClient(web.create_app(Settings(data_dir=tmp_path, lang=lang, github_token="test")))
    store = TaskStore(tmp_path)
    store.save(task())
    return client, store


def _csrf(page: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', page)[1]


@pytest.mark.parametrize("lang", ["en", "es"])
def test_page_shows_a_two_step_merge_form(tmp_path, monkeypatch, lang):
    t = strings(lang)
    client, _ = _app(tmp_path, monkeypatch, FakeGitHub(pr()), lang)
    page = client.get("/tasks/t1").text
    section = html_lib.unescape(re.search(r'<section class="next-step.*?</section>', page, re.S)[0])
    assert 'data-next-step="merge_now"' in section
    assert 'action="/tasks/t1/merge"' in section and f'name="sha" value="{SHA}"' in section
    assert 'name="csrf"' in section and "data-two-step" in section
    assert t["merge_now_confirm"].format(number=7, sha=SHA[:7]) in section   # names the PR and short SHA
    assert t["merge_now_hint"].format(number=7, sha=SHA[:7], base="main") in section
    assert section.count('class="btn next-step-primary"') == 1
    assert "/static/task-live.js" in page                                       # the two taps need it
    assert f'class="btn ghost" href="{PR_URL}"' in page                         # the PR stays one tap away


def test_merge_now_merges_at_the_shown_head(tmp_path, monkeypatch):
    t = strings("en")
    gh = FakeGitHub(pr())
    client, store = _app(tmp_path, monkeypatch, gh)
    csrf = _csrf(client.get("/tasks/t1").text)
    r = client.post("/tasks/t1/merge", data={"csrf": csrf, "sha": SHA}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/tasks/t1?merge=done"
    assert gh.merged == [("u/demo", 7, SHA)] and gh.deleted == ["baton/t1"]
    saved = store.get("t1")
    assert saved.merged and "Merge now" in saved.message
    assert "Merged PR #7 at a1b2c3d" in store.read_log("t1")
    page = client.get(r.headers["location"]).text
    assert t["merge_now_done"].format(base="main") in html_lib.unescape(page)
    assert 'data-next-step="merge_now"' not in page


def test_a_push_since_the_page_loaded_merges_nothing(tmp_path, monkeypatch):
    t = strings("en")
    gh = FakeGitHub(pr())
    client, store = _app(tmp_path, monkeypatch, gh)
    csrf = _csrf(client.get("/tasks/t1").text)
    gh.live = pr(head_sha=OTHER_SHA)   # someone pushed
    r = client.post("/tasks/t1/merge", data={"csrf": csrf, "sha": SHA}, follow_redirects=False)
    assert r.headers["location"] == "/tasks/t1?merge=changed"
    assert gh.merged == [] and not store.get("t1").merged
    page = html_lib.unescape(client.get(r.headers["location"]).text)
    assert t["merge_now_changed"] in page and t["merge_now_reload"] in page
    # The fresh page offers Merge now again, at the new head.
    assert f'name="sha" value="{OTHER_SHA}"' in page


def test_a_rule_now_blocking_merges_nothing(tmp_path, monkeypatch):
    gh = FakeGitHub(pr())
    client, store = _app(tmp_path, monkeypatch, gh)
    csrf = _csrf(client.get("/tasks/t1").text)
    gh.live = pr(merge_state="blocked")   # a review became required
    r = client.post("/tasks/t1/merge", data={"csrf": csrf, "sha": SHA}, follow_redirects=False)
    assert r.headers["location"] == "/tasks/t1?merge=changed" and gh.merged == []


def test_github_refusing_the_sha_says_reload(tmp_path, monkeypatch):
    t = strings("en")
    gh = FakeGitHub(pr(), refuse=GitHubError("GitHub did not merge the pull request (409: Head branch was "
                                             "modified).", status=409))
    client, store = _app(tmp_path, monkeypatch, gh)
    csrf = _csrf(client.get("/tasks/t1").text)
    r = client.post("/tasks/t1/merge", data={"csrf": csrf, "sha": SHA}, follow_redirects=False)
    assert r.headers["location"] == "/tasks/t1?merge=changed"
    assert not store.get("t1").merged and gh.deleted == []
    assert "Merge now at a1b2c3d refused" in store.read_log("t1")
    assert t["merge_now_changed"] in html_lib.unescape(client.get(r.headers["location"]).text)


def test_merge_needs_the_form_token_and_a_commit(tmp_path, monkeypatch):
    gh = FakeGitHub(pr())
    client, _ = _app(tmp_path, monkeypatch, gh)
    csrf = _csrf(client.get("/tasks/t1").text)
    assert client.post("/tasks/t1/merge", data={"csrf": "bad", "sha": SHA}).status_code == 403
    assert client.post("/tasks/t1/merge", data={"csrf": csrf, "sha": "not-a-sha"}).status_code == 400
    assert client.post("/tasks/nope/merge", data={"csrf": csrf, "sha": SHA}).status_code == 404
    assert gh.merged == []
