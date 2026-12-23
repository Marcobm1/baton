"""HX-95: how Huo's own update stands, the notice of it, and the feed that the desktop and Android apps read."""

from __future__ import annotations

import json
import threading
import time

import pytest

from baton import own_settings, update_view
from baton.app_feed import AppFeed
from baton.notify import Notifier
from baton.self_update import SelfUpdate
from baton.update_view import UpdateView
from test_hx25_composer_menu import huo  # noqa: F401
from test_runner import git
from test_self_update import checkout  # noqa: F401

OLD, NEW = "a" * 40, "b" * 40


def _merge(publisher, number, title):
    """A pull request merged in the origin, as GitHub leaves it."""
    git(publisher, "checkout", "-q", "-b", f"piece-{number}")
    (publisher / f"{number}.txt").write_text("x")
    git(publisher, "add", ".")
    git(publisher, "commit", "-qm", title)
    git(publisher, "checkout", "-q", "main")
    git(publisher, "merge", "-q", "--no-ff", f"piece-{number}", "-m", f"Merge pull request #{number} from x/piece-{number}", "-m", title)
    git(publisher, "push", "-q")


class Updater:
    """What the view reads of `SelfUpdate`."""

    def __init__(self, **how):
        self.__dict__ = {"enabled": True, "restarting": False, "reason": "current", "running": OLD, "pending": "", "failed_target": "", "error": "",
                         "before": "", "came": None, "since": 0.0, "took": 0.0, "repo": "me/huo", "calls": []} | how

    def git(self, *args):
        self.calls.append(args)
        return "\x1e".join(f"17664{n:05d}\tMerge pull request #{n} from x/y\tPiece {n}\n" for n in range(12, 0, -1))


# ------------------------------------------------------------------ how it stands

@pytest.mark.parametrize("how,state,to", [
    ({"enabled": False}, "off", ""), ({}, "current", ""), ({"pending": NEW, "reason": "busy"}, "available", "bbbbbbb"),
    ({"pending": NEW, "reason": "testing"}, "testing", "bbbbbbb"), ({"pending": NEW, "restarting": True}, "restarting", "bbbbbbb"), ({"pending": NEW, "reason": "moving"}, "restarting", "bbbbbbb"),
    ({"pending": NEW, "reason": "skipped", "failed_target": NEW}, "failed", "bbbbbbb"),
    ({"pending": NEW, "reason": "busy", "failed_target": OLD}, "available", "bbbbbbb")])
def test_each_moment_has_its_name(how, state, to):
    now = UpdateView(Updater(**how)).state()
    assert (now["state"], now["to"]) == (state, to)


def test_the_checks_say_how_long_they_have_been_and_how_long_they_take():
    now = UpdateView(Updater(pending=NEW, reason="testing", since=1000.0, took=1500.4), clock=lambda: 1300.0).state()
    assert (now["since"], now["ago"], now["about"]) == (1000, 300, 1500)


def test_what_it_brings_is_asked_of_git_once_and_never_to_draw_a_page():
    updater = Updater(before=OLD, running=NEW)
    view = UpdateView(updater)
    assert view.state(notes=False)["notes"] == [] and not updater.calls and view.state(notes=False)["fresh"]
    first = view.state()
    assert [one["number"] for one in first["notes"]] == list(range(12, 4, -1)) and first["notes"][0]["title"] == "Piece 12"
    view.state()
    assert len(updater.calls) == 1 and updater.calls[0][1] == f"{OLD}..{NEW}"


def test_the_updater_keeps_what_the_view_needs(checkout):  # noqa: F811
    update, publisher = checkout
    _merge(publisher, 7, "A round button")
    old = update.running
    update.install = update.validate = lambda: None
    update.check()
    kept = json.loads(update.history.read_text().splitlines()[-1])
    assert update.restarting and "took" not in kept or kept["took"] >= 0
    booted = SelfUpdate(update.root, update.runner, True, lambda **_: None)
    assert booted.came == (old, booted.running) and booted.before == old
    assert [(one["number"], one["title"]) for one in UpdateView(booted).state()["notes"]] == [(7, "A round button")]
    again = SelfUpdate(update.root, update.runner, True, lambda **_: None)              # restarted by hand, later
    assert again.came is None and again.before == old


def test_it_waits_for_him_when_he_chose_so(checkout):  # noqa: F811
    update, publisher = checkout
    news, old = [], update.running
    update.asks, update.on_news = lambda: True, news.append
    update.install = update.validate = lambda: None
    update.check()
    assert update.reason == "asked" and update.git("rev-parse", "HEAD") == old and news == ["available"]
    assert UpdateView(update).state()["why"] == "asked"
    update.request_manual()
    update.check()
    assert update.restarting and update.git("rev-parse", "HEAD") != old


def test_one_that_fails_says_so_and_the_checks_are_timed(checkout):  # noqa: F811
    update, _publisher = checkout
    news = []

    def fail():
        raise RuntimeError("pytest -q (exit 1)")

    update.on_news, update.validate = news.append, fail
    update.check()
    assert update.reason == "failed" and news == ["failed"] and UpdateView(update).state()["state"] == "failed"
    update.check()
    assert update.reason == "skipped" and UpdateView(update).state()["state"] == "failed"


# ------------------------------------------------------------------ the notice

def test_one_notice_for_each_version(tmp_path):
    sent, t = [], {"upd_more": "and {n} more", "upd_no_notes": "Small", "upd_note_updated": "Updated", "upd_note_failed": "Not updated",
                   "upd_note_failed_body": "The one before goes on.", "upd_note_available": "New"}
    updater = Updater(before=OLD, running=NEW)
    view, send = UpdateView(updater), lambda own, *, severity: sent.append((own, severity))
    assert update_view.tell(view, "updated", tmp_path, t, send) and not update_view.tell(view, "updated", tmp_path, t, send)
    own, severity = sent[0]
    assert own == {"title": "Updated", "body": "Piece 12\nPiece 11\nPiece 10\nPiece 9\nand 4 more", "link": "/settings#updates", "tag": "update"}
    assert severity == "info" and len(sent) == 1
    updater.__dict__ |= {"pending": "c" * 40, "failed_target": "c" * 40, "reason": "failed"}
    assert update_view.tell(view, "failed", tmp_path, t, send)
    assert sent[1][0]["body"] == "The one before goes on." and sent[1][1] == "warn"


# ------------------------------------------------------------------ the feed

def test_a_notice_is_kept_a_day_for_the_app_that_asks(tmp_path):
    now = [1e9]
    feed = AppFeed(tmp_path, clock=lambda: now[0])
    assert feed.since("") == ("0", []) and not feed.any()
    feed.asked()
    assert feed.any()
    feed.send("Before", "x")
    last, notices = feed.since("")                         # the first time: where it is, and nothing old
    assert notices == []
    feed.send("Fix the login", "Done.", link="/chat?thread=ab", tag="chat-ab", short=True, urgent=False, shown=True, only="")
    feed.send("Asks", "rm -rf build", link="//evil.example", tag="chat-ab", urgent=True, again=True, ttl=60)
    after, notices = feed.since(last)
    assert [(n["title"], n["link"], n["asks"], n["short"], n["again"]) for n in notices] == [
        ("Fix the login", "/chat?thread=ab", False, True, False), ("Asks", "/", True, False, True)]
    now[0] += 120                                          # what asked has run out: it is not told late
    assert [n["title"] for n in feed.since(last)[1]] == ["Fix the login"]
    assert feed.since(after) == (after, []) and feed.since("9999") == (after, []) and feed.since("x'") == (after, [])
    now[0] += 25 * 3600
    assert not feed.any() and AppFeed(tmp_path, clock=lambda: now[0]).any() is False
    assert feed.since(last)[1] == []


def test_the_notifier_sends_to_browsers_and_apps_and_one_that_fails_stops_nobody(tmp_path):
    class Way:
        def __init__(self, on=True, breaks=False):
            self.on, self.breaks, self.got = on, breaks, []

        def any(self):
            return self.on

        def send(self, title, body, **how):
            if self.breaks:
                raise OSError("no")
            self.got.append((title, body, how))
            return True, "ok"

    one = Notifier(data_dir=tmp_path)
    one.push, one.apps = Way(breaks=True), Way()
    assert one.configured and one.channels == [one.app_name]
    ok, said = one.send_sync("Huo · Hello", "Open it at http://127.0.0.1:8787/tasks/1", severity="bad")
    assert ok and one.apps.got == [("Hello", "", {"link": "/tasks/1", "urgent": True, "silent": False})] and "OSError" in said[0]
    one.apps.on = False
    one.push.on = False
    assert not one.configured


def _feed(client, **ask):
    return client.get("/api/app/feed", params=ask)


def test_the_feed_answers_at_once_the_first_time_and_then_waits_for_something(huo):  # noqa: F811
    app, client, _ = huo
    feed = app.state.ctx.notifier.apps
    first = _feed(client, wait=30).json()                  # it does not wait: it has no place in the list yet
    assert first["notices"] == [] and first["waiting"] == 0 and first["update"]["state"] == "off" and first["build"]
    assert _feed(client, after=first["last"], state=first["state"]).json()["notices"] == []
    assert _feed(client, after=first["last"], state="other", wait=30).json()["state"] == first["state"]
    threading.Timer(.3, lambda: feed.send("Done", "All of it", link="/tasks/1")).start()
    began = time.monotonic()
    got = _feed(client, after=first["last"], state=first["state"], wait=30).json()
    assert [n["title"] for n in got["notices"]] == ["Done"] and time.monotonic() - began < 20
    assert app.state.ctx.notifier.push_ready                # an app that asks is a device that gets them


def test_a_change_of_the_update_wakes_the_feed_but_its_seconds_do_not(huo):  # noqa: F811
    app, client, _ = huo
    view = app.state.ctx.update_view
    view.updater = Updater(pending=NEW, reason="testing", since=time.time() - 60)
    one = _feed(client).json()
    view.updater.since -= 0
    two = _feed(client, after=one["last"], state=one["state"]).json()
    assert two["state"] == one["state"] and two["update"]["state"] == "testing"
    view.updater.restarting = True
    assert _feed(client, after=one["last"], state=one["state"], wait=30).json()["update"]["state"] == "restarting"


# ------------------------------------------------------------------ the page

def test_update_now_needs_the_token_and_an_updater(huo):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    assert client.get("/api/update").json()["state"] == "off"
    assert client.post("/api/update", json={"do": "now"}).status_code == 403
    assert client.post("/api/update", json={"do": "now"}, headers=headers).status_code == 409
    asked = []
    ctx.updater.enabled, ctx.updater.request_manual = True, lambda: asked.append(1)
    assert client.post("/api/update", json={"do": "other"}, headers=headers).status_code == 400 and not asked
    assert client.post("/api/update", json={"do": "now"}, headers=headers).json() == {"ok": True}
    assert asked and ctx.update_requested.is_set()


def test_the_page_does_not_ask_for_a_restart_while_the_new_version_goes_in(huo):  # noqa: F811
    app, client, _ = huo
    updater = app.state.ctx.updater
    updater.stale = lambda: True
    assert 'class="stale-code"' in client.get("/tasks").text
    updater.reason = "moving"                    # HX-99: the tests are in a copy apart, so only the last seconds are like that
    page = client.get("/tasks").text
    assert 'class="stale-code"' not in page and 'id="huo-update"' in page and page.count("data-update-spot") == 2


def test_his_two_choices_are_in_settings(huo):  # noqa: F811
    app, client, headers = huo
    ctx = app.state.ctx
    csrf = headers["X-Baton-CSRF"]
    assert 'id="own-updates_when"' not in client.get("/settings").text          # with nothing to choose
    ctx.updater.enabled = True
    page = client.get("/settings").text
    assert 'id="own-updates_when"' in page and 'id="own-updates_tell"' in page
    client.post("/machines/own", data={"csrf": csrf, "key": "updates_when", "value": "ask"})
    assert own_settings.get(ctx.settings.data_dir, "updates_when") == "ask" and not ctx.update_requested.is_set()
    assert ctx.updater.asks()
    client.post("/machines/own", data={"csrf": csrf, "key": "updates_when", "value": "auto"})
    assert ctx.update_requested.is_set() and not ctx.updater.asks()


# ------------------------------------------------------------------ the rows of the list

def test_a_row_knows_since_when_it_works_and_its_pull_request(huo):  # noqa: F811
    from types import SimpleNamespace

    from baton import chat_list
    from baton.routes.chat import turn_since
    event = lambda kind, ts, **more: {"type": kind, "ts": ts} | more  # noqa: E731
    says = lambda *events: turn_since(SimpleNamespace(events=list(events)))  # noqa: E731
    assert says(event("user", 1), event("done", 5), event("notice", 6, key="x"), event("user", 7), event("text", 8), event("user", 9)) == 7      # 9: he wrote while it worked
    assert says(event("user", 1), event("done", 5), event("notice", 6, key="ag_helper_woke"), event("text", 7)) == 6
    assert says(event("user", 1), event("done", 5)) == 0

    app, client, _ = huo
    ctx, data = app.state.ctx, app.state.ctx.settings.data_dir
    thread = ctx.chat_history.create_thread(agent="codex", model="m", effort="low", folder_key="u/r", folder_label="u/r", title="One")["id"]
    one = lambda: next(t for t in client.get("/api/chat-threads").json()["threads"] if t["id"] == thread)  # noqa: E731
    assert one()["pull"] is None
    assert chat_list.saw(data, thread, "u/r", 12, "open") and not chat_list.saw(data, thread, "u/r", 12, "open")
    assert one()["pull"] == {"repo": "u/r", "number": 12, "state": "open"}
    chat_list.saw(data, thread, "u/r", 12, "<b>")
    assert one()["pull"] is None


def test_the_row_shows_the_open_one_or_the_last_that_ended():
    from baton.chat_list import which_shown
    pulls = [{"number": 1, "state": "merged", "ended": "2026-12-01T00:00:00Z"}, {"number": 2, "state": "open", "ended": ""}, {"number": 3, "state": "open", "ended": ""}]
    assert which_shown(pulls)["number"] == 3 and which_shown(pulls[:1])["number"] == 1 and which_shown([]) is None


@pytest.mark.parametrize("agent", ["claude-code", "codex"])
def test_all_that_a_chat_says_has_its_time(huo, agent):  # noqa: F811
    from test_hx25_composer_menu import _say, _start
    cid = _start(huo, agent)
    _say(huo, cid, "hello")
    events = huo[0].state.agent_chats.get(cid).events
    assert events and all(event["ts"] > 1e9 for event in events)
