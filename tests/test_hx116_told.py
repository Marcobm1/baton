"""HX-116: a helper that looked around at one of its times tells him what it proposes; one he asked to look does not."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from baton import aide_looks as al, aides
from baton.notify_preferences import NotificationPreferences
from test_agents_phase2 import _wait
from test_gn158_chat_notify import make_notifier
from test_gn178_confirm_container import env  # noqa: F401
from test_hx57_chat_names import _no_real_models  # noqa: F401
from test_hx79_scheduled import site  # noqa: F401
from test_hx108_aides import new
from test_hx110_proposals import raw


@pytest.fixture
def looks(tmp_path):
    """The looks of a data folder, and `end(answer, alone)`: one that ends with that answer."""
    one, told = new(tmp_path, name="Vigía", folder_key="u/demo"), []
    made = al.Looks(tmp_path, lambda _chat: None)
    made.on_news = lambda aide, titles: told.append((aide.name, titles))

    def end(answer, alone=True):
        look = made.reserve(aides.get(tmp_path, one), alone)
        look.side = SimpleNamespace(chat=SimpleNamespace(id="c"), state="done", started=0, error="", read=lambda: answer)
        made.settle()
        return told

    return SimpleNamespace(end=end, one=one, data=tmp_path, looks=made)


def test_only_what_is_new_is_told_and_only_when_it_looked_by_itself(looks):
    assert looks.end(raw("Fix the login"), alone=False) == []                       # he is on its page
    assert looks.end(raw("Fix the login")) == []                                    # it was there already
    assert looks.end("No.") == [] == looks.end("[]")                                # it could not be read, and it found nothing
    assert looks.end(raw("Update the README", "Tidy the notes")) == [("Vigía", ["Update the README", "Tidy the notes"])]


def test_a_notice_that_fails_does_not_stop_the_others(looks, caplog):
    def broken(_aide, _titles):
        raise RuntimeError("no network, token abc")
    looks.looks.on_news = broken
    looks.end(raw("Fix the login"))
    assert al.counts(looks.data) == {looks.one: 1} and not looks.looks.now
    assert "RuntimeError" in caplog.text and "abc" not in caplog.text


def test_the_notice_has_its_name_what_it_proposes_and_the_way_there(tmp_path, monkeypatch):
    notifier, sent = make_notifier(tmp_path, monkeypatch)
    aide = aides.get(tmp_path, new(tmp_path, name="Vigía {x}", folder_key="u/demo"))
    notifier.notify_aide(aide, ["Fix the login"])
    title, body, more = sent.pop()
    assert title.endswith("Vigía {x} · 1 proposal") and "- Fix the login" in body and body.endswith(f"/helpers?id={aide.id}")
    assert more["severity"] == "info" and more["own"]["link"] == f"/helpers?id={aide.id}" and more["own"]["title"] == "Vigía {x} · 1 proposal"
    notifier.notify_aide(aide, ["a" * 300, "b", "c", "d"])
    title, body, more = sent.pop()
    assert "4 proposals" in title and more["own"]["body"] == "a" * 120 + "\nb\nc"
    # The same switches as the news of a chat.
    for quiet in (NotificationPreferences(chats=False), NotificationPreferences(task_mode="failures"), NotificationPreferences().with_mute("u/demo", 9e9)):
        notifier.set_preferences(quiet)
        notifier.notify_aide(aide, ["Fix the login"])
    assert sent == []


def test_one_of_its_times_ends_in_a_notice(site, monkeypatch):  # noqa: F811
    told, one = [], new(site.data, name="Vigía")
    assert site.ctx.looks.on_news == site.ctx.notifier.notify_aide
    monkeypatch.setattr(site.ctx.looks, "on_news", lambda aide, titles: told.append((aide.id, titles)))
    folder = next(f["path"] for f in site.ctx.chat_folders() if f["key"] == "scratch")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".look.json").write_text(raw("Tidy the notes"), encoding="utf-8")
    site.add(thread_id="", folder="scratch", aide_id=one, look=True, title="Look", details="")
    site.run()

    def ended():
        site.ctx.looks.settle()
        return not site.ctx.looks.now
    _wait(ended)
    assert told == [(one, ["Tidy the notes"])]
