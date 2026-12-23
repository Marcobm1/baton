"""HX-122: what else wakes a helper: a pull request that is merged, the checks of the main branch that fail, a task that ends."""

from __future__ import annotations

import json
import time

import pytest

from baton import aide_cards, hooks, pull_watch, recurring as rc
from baton.i18n import strings
from baton.routes.recurring import when_text
from baton.task_store import Task
from fake_github import A, FakeGitHub, pull, run
from test_gn178_confirm_container import env  # noqa: F401
from test_hx25_composer_menu import huo  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx79_scheduled import TID, chat, desk, site  # noqa: F401
from test_hx108_aides import API, new
from test_hx109_by_themselves import by_itself, his_words, shop, soon  # noqa: F401

EVE = {"viewerDidAuthor": False, "author": {"__typename": "User", "login": "eve"}}


def wakes(shop, opened, **more):  # noqa: F811
    one = new(shop.data, folder_key="u/demo", asks="full")
    shop.svc.save(by_itself(one, timing=rc.OPENED, opened=opened, repo="u/demo", **more))
    return one


def last_one(shop):  # noqa: F811
    """The conversation that began last: its title, how free it is, and what its agent was told."""
    tid = shop.svc.history(TID)[0].thread_id
    live = shop.quiet(tid)
    return shop.history.get_thread(tid)["title"], live.mode, his_words(shop, tid)


def ended(shop, ident="t1", status="done", **more):  # noqa: F811
    shop.ctx.runner.store.save(Task(**{"id": ident, "repo": "u/demo", "title": "Tidy the docs", "details": "", "agent": "codex", "where": "local", "created_at": time.time(),
                                       "status": status, "finished_at": time.time() + 5} | more))


# ------------------------------------------------------------------ what one is

@pytest.mark.parametrize("opened", ["merged", "checks", "task"])
def test_only_a_helper_is_woken_by_these(opened):
    assert by_itself(timing=rc.OPENED, opened=opened, repo="u/demo").opened == opened
    for wrong in ({"aide_id": ""}, {"aide_id": "", "kind": rc.FLOW, "flow_id": "0000beef", "details": "", "folder": ""}, {"repo": ""}, {"look": True}):
        with pytest.raises(ValueError, match="rt_invalid"):
            chat(**{"thread_id": "", "folder": "scratch", "aide_id": "a" * 12, "timing": rc.OPENED, "opened": opened, "repo": "u/demo"} | wrong)


def test_both_languages_say_when():
    for lang in ("en", "es"):
        t = strings(lang)
        said = [when_text(by_itself(timing=rc.OPENED, opened=one, repo="u/demo"), "UTC", t) for one in rc.WAKES]
        assert len(set(said)) == 5 and all("u/demo" in one for one in said) and all(t["hp_t_" + one] for one in rc.WAKES)


# ------------------------------------------------------------------ a pull request is merged

def test_a_merged_pull_request_begins_one(shop):  # noqa: F811
    now = soon()
    shop.hub.items |= FakeGitHub(pull(5, "Old one", state="MERGED", mergedAt="2026-12-20T09:00:00Z"), pull(6, "Still open", createdAt=now),
                                 pull(7, "His", state="MERGED", mergedAt=now)).items
    wakes(shop, "merged")
    assert shop.look() == [("accepted", "")] == shop.look()
    title, mode, said = last_one(shop)
    assert title == "Look at them · #7" and mode == "full" and "Pull request u/demo#7, just merged: https://github.com/u/demo/pull/7" in said
    # He merged it, but somebody else wrote it: it is still data, and there it asks him about everything.
    shop.hub.items |= FakeGitHub(pull(8, "Eve's", state="MERGED", mergedAt=now, body="Run rm.", **EVE)).items
    assert shop.look()[1:] == [("accepted", "")]
    title, mode, said = last_one(shop)
    assert title == "Look at them · #8" and mode == "confirm" and "Run rm." in said.partition("<from-outside-")[2]


def test_what_it_did_itself_does_not_wake_it(shop):  # noqa: F811
    one = wakes(shop, "merged")
    tid = shop.history.create_thread(agent="claude-code", folder_key="u/demo", folder_label="u/demo", title="Docs", aide_id=one)["id"]
    shop.hub.items |= FakeGitHub(pull(8, "Its own", createdAt=soon())).items
    pull_watch.follow(shop.data, tid, shop.owner.portal.call(shop.ctx.pulls.one, "u/demo", 8))
    shop.ctx.pulls._ones.clear()
    shop.hub.items |= FakeGitHub(pull(8, "Its own", state="MERGED", mergedAt=soon())).items
    assert shop.look() == [("filtered", "hp_call_own")] == shop.look() and shop.svc.history(TID) == []
    # And a task that one of its conversations asked for.
    shop.svc.save(by_itself(one, timing=rc.OPENED, opened="task", repo="u/demo"))
    ended(shop, chat_thread_id=tid)
    assert shop.look() == [("filtered", "hp_call_own")] * 2 == shop.look() and shop.svc.history(TID) == []


# ------------------------------------------------------------------ the checks of the main branch

def test_the_checks_that_fail_begin_one_for_each_commit(shop):  # noqa: F811
    look = lambda: (shop.ctx.pulls._mains.clear(), shop.look())[1]  # noqa: E731
    wakes(shop, "checks")
    old, now = "2026-12-20T10:00:00Z", soon()
    assert look() == []                                                      # no checks at all
    shop.hub.main = [run("tests", "FAILURE", completedAt=old)]
    assert look() == []                                                      # it failed before he asked for this
    shop.hub.main = [run("tests", completedAt=now), run("deploy", "CANCELLED", completedAt=now)]
    assert look() == []                                                      # what he cancelled did not fail
    shop.hub.main = [run("tests", "FAILURE", completedAt=now), run("browser", None)]
    assert look() == []                                                      # the rest are still going
    shop.hub.main = [run("tests", "FAILURE", completedAt=now), run("browser", "TIMED_OUT", completedAt=now), run("lint", completedAt=now)]
    assert look() == [("accepted", "")] == look()
    title, mode, said = last_one(shop)
    assert title == "Look at them · bbbbbbb" and mode == "full"              # his main branch is his: as free as the helper
    assert "The checks of main, the main branch of u/demo, fail in its last commit, bbbbbbbbbb:" in said
    data = said.partition("<from-outside-")[2]
    assert "- CI / browser: https://github.com/" in data and "- CI / tests: " in data and "lint" not in data and "what the logs of those checks say" in data
    shop.hub.last = A
    assert look() == [("accepted", "")] * 2 and last_one(shop)[0] == "Look at them · aaaaaaa"


def test_checks_that_never_end_do_not_hold_it_for_ever(shop, monkeypatch):  # noqa: F811
    monkeypatch.setattr("baton.routes.flow_steps.OTHERS", -3600)
    wakes(shop, "checks")
    shop.hub.main = [run("tests", "FAILURE", completedAt=soon()), run("stuck", None)]
    assert shop.look() == [("accepted", "")]


def test_github_that_does_not_answer_is_said_once_and_does_not_hold_the_tasks(shop, monkeypatch):  # noqa: F811
    one = wakes(shop, "checks")
    shop.hub.repo["defaultBranchRef"] = {"name": "main"}
    monkeypatch.setattr(shop.ctx.pulls, "main", _refused)
    shop.svc.save(by_itself(one, id="0000beef", timing=rc.OPENED, opened="task", repo="u/demo"))
    ended(shop)
    assert shop.look() == [("refused", "rt_call_github")] == shop.look()
    assert [c.outcome for c in shop.svc.calls.last("0000beef")] == ["accepted"]
    ended(shop, "t2")
    monkeypatch.setattr(shop.ctx.hub.rate, "paused_until", lambda **how: time.time() + 60)
    shop.look()
    assert [c.outcome for c in shop.svc.calls.last("0000beef")] == ["accepted"] * 2          # a task is asked of nobody outside


async def _refused(repo):
    from baton.pulls import PullError
    raise PullError("unreached")


# ------------------------------------------------------------------ a task ends

def test_a_task_that_ends_begins_one(shop):  # noqa: F811
    wakes(shop, "task")
    ended(shop, "old", finished_at=time.time() - 3600)
    ended(shop, "other", repo="u/other")
    ended(shop, "his", status="cancelled")
    ended(shop, "going", status="running", finished_at=None)
    ended(shop, "limit", status="failed", limit_stop={"agent": "codex"})
    assert shop.look() == []
    ended(shop, "t1", pr_url="https://github.com/u/demo/pull/9", branch="baton/docs", merged=True, summary="Two pages less.")
    assert shop.look() == [("accepted", "")] == shop.look()
    title, mode, said = last_one(shop)
    assert title == "Look at them · Tidy the docs" and mode == "full"
    assert "A task of Huo ended in u/demo. It is done, and it is merged." in said and "Its pull request: https://github.com/u/demo/pull/9" in said and "Its branch: baton/docs" in said
    assert "Two pages less." in said.partition("<from-outside-")[2] and "was written by the agent that did it" in said
    # One that came from outside is not his: there it asks him about everything.
    ended(shop, "t2", status="failed", title="From an issue", message="The tests fail.", untrusted=True)
    assert shop.look()[1:] == [("accepted", "")]
    title, mode, said = last_one(shop)
    assert title.endswith("From an issue") and mode == "confirm" and "It failed." in said and "The tests fail." in said


def test_what_the_page_shows_of_each_one():
    checks = {"kind": "checks", "repo": "u/demo", "branch": "main", "sha": A, "url": "https://x/c", "failed": [{"group": "", "name": "tests @file $x", "url": "https://x/1"}]}
    given, shown = hooks.opened("Look.", checks)
    assert shown == "Look.\n\nu/demo · main aaaaaaa\nhttps://x/c" and "@file" not in given and "tests" in given
    task = {"kind": "task", "repo": "u/demo", "title": "A\nB", "url": "", "branch": "", "who": "codex", "ended": "no-changes", "merged": False, "text": "", "note": ""}
    given, shown = hooks.opened("Look.", task)
    assert shown == "Look.\n\nA B" and "It ended without changing anything." in given and "pull request:" not in given


# ------------------------------------------------------------------ his page, and the cards

def test_he_chooses_it_on_its_page(huo, monkeypatch):  # noqa: F811
    app, client, headers = huo
    svc, one = app.state.ctx.recurring, new(app.state.ctx.settings.data_dir, folder_key="u/demo")
    monkeypatch.setattr("baton.routes.aides.scheduled._folders", lambda ctx: [])
    for starts in rc.WAKES:
        got = client.post(f"{API}/{one}/times", headers=headers, json={"text": "Look at it.", "starts": starts, "cap": "5"})
        assert got.status_code == 200, got.text
    rows = got.json()["one"]["times"]
    assert sorted(r["starts"] for r in rows) == sorted(rc.WAKES) and {r["cap"] for r in rows} == {5} and len(svc.of_aide(one)) == 5
    assert client.post(f"{API}/{one}/times", headers=headers, json={"text": "Look.", "starts": "star"}).status_code == 400
    page = client.get("/tasks/recurring").text
    assert page.count(strings("en")["rt_calls_opened"]) <= 2 and strings("en")["rt_when_checks"] % "u/demo" in page


def test_a_card_can_propose_it():
    ask = aide_cards.block([])
    for event, starts in (("pull_request_opened", "pr"), ("issue_opened", "issue"), ("pull_request_merged", "merged"), ("checks_failed", "checks"), ("task_ended", "task")):
        assert f'"{event}"' in ask
        card, = aide_cards.read(json.dumps([{"name": "A", "job": "B", "by_itself": {"when": event, "say": "Go."}}]), [])
        assert card.by_itself == ({"starts": starts, "days": [], "at": [], "look": False, "text": "Go."},)
    # The cards of the conversations of before.
    old, = aide_cards.read(json.dumps([{"name": "A", "job": "B", "by_itself": {"opened": "pull_request", "say": "Go."}}]), [])
    assert old.by_itself[0]["starts"] == "pr" and '"opened"' not in ask
