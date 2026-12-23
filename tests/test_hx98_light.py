"""HX-98: what a page costs the server, counted and not timed: how often it opens the database and looks for a program."""

from __future__ import annotations

import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from baton import db, diagnostics, own_settings, programs, tongue
from test_hx25_composer_menu import huo  # noqa: F401


@pytest.fixture
def opened(monkeypatch):
    """The times the database is opened."""
    count, real = [], sqlite3.connect
    monkeypatch.setattr(db.sqlite3, "connect", lambda *a, **k: count.append(1) or real(*a, **k))
    return count


def test_a_program_is_looked_for_once_and_looked_at_each_time(tmp_path, monkeypatch):
    asked, there = [], tmp_path / "tool.exe"
    there.write_text("")
    monkeypatch.setattr(shutil, "which", lambda name: asked.append(name) or (str(there) if there.exists() else None))
    assert [programs.which("tool") for _ in range(5)] == [str(there)] * 5 and asked == ["tool"]
    monkeypatch.setenv("PATH", str(tmp_path / "other"))                 # another PATH is another question
    assert programs.which("tool") and asked == ["tool"] * 2
    there.unlink()                                                      # gone: not given, though it is remembered
    assert programs.which("tool") is None and asked == ["tool"] * 3
    there.write_text("")
    assert programs.which("tool") is None                               # one just installed shows up a little later
    clock = programs.time.monotonic()
    monkeypatch.setattr(programs, "time", SimpleNamespace(monotonic=lambda: clock + programs.KEEP + 1))
    assert programs.which("tool") == str(there)


def test_all_his_settings_are_one_question(tmp_path, opened):
    own_settings.put(tmp_path, "chat_enter", "line")
    db.set_meta_value(tmp_path, "own_chat_busy", "nonsense")            # kept by another version: the usual one
    opened.clear()
    said = own_settings.everything(tmp_path)
    assert len(opened) == 1
    assert said == {key: own_settings.get(tmp_path, key) for key in own_settings.SETTINGS} and said["chat_enter"] == "line"
    assert db.meta_values(tmp_path, []) == {}


def test_the_words_ask_for_the_language_once_and_follow_the_device(monkeypatch):
    words, asked = tongue.Words("en", "Huo"), []
    real = tongue.now
    monkeypatch.setattr(tongue, "now", lambda own: asked.append(1) or real(own))
    assert {k: v for k, v in words.items() if k.startswith("save")}["save"] == "Save" and len(asked) == 1
    token = tongue._asked.set("es")
    try:
        assert dict(words)["save"] == words.get("save") == "Guardar" and "save" in words and "Guardar" in words.values() and "save" in words.keys()
        assert words.get("not there") is None and words.get("not there", "x") == "x"
    finally:
        tongue._asked.reset(token)


def test_what_is_held_open_stops_nothing(tmp_path):
    db.set_meta_value(tmp_path, "one", "1")
    with db.held_open(tmp_path):
        db.set_meta_value(tmp_path, "one", "2")
        assert db.meta_value(tmp_path, "one") == "2"
        diagnostics.compact(tmp_path)                                   # it needs the file for itself
        assert db.meta_value(tmp_path, "one") == "2"
    db.db_path(tmp_path).unlink()                                       # and it is let go: Windows would refuse


def test_what_an_update_brought_is_asked_to_git_once(tmp_path):
    asked = []

    def git(*args):
        asked.append(args)
        return "1766000000\tMerge pull request #7 from a/b\tA thing\n\x1e"
    updater = SimpleNamespace(root=tmp_path, running="abc", git=git)
    first = diagnostics.brought(updater)
    first.append("mine")                                                # whoever takes it may change it
    assert [one["title"] for one in diagnostics.brought(updater)] == ["A thing"] and len(asked) == 1
    updater.running = "abd"
    assert diagnostics.brought(updater) and len(asked) == 2


@pytest.mark.parametrize("path,most", [("/chat?agent=claude-code", 40), ("/settings", 40), ("/tasks", 30)])
def test_a_page_opens_the_database_a_few_times(huo, opened, monkeypatch, path, most):  # noqa: F811
    client = huo[1]
    client.get(path)
    looked, real = [], shutil.which
    monkeypatch.setattr(shutil, "which", lambda *a, **k: looked.append(a[0]) or real(*a, **k))
    client.get(path)                                                    # this one looks for each program again
    seen = []
    for _ in range(4):                                                  # what Huo does by itself each minute may fall in one of them
        looked.clear()
        opened.clear()
        assert client.get(path).status_code == 200
        seen.append((len(opened), list(looked)))
    assert any(many <= most and not programs for many, programs in seen), seen
