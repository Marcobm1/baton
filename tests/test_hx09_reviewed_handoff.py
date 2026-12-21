"""HX-09: "Continue in…" with a handoff the owner reviewed.

The source is a saved Claude Code chat; the chat that carries it on is the fake ACP agent
behind OpenCode, which repeats what it was sent (as in test_gn166_continue_in.py), so the
tests read the exact text the agent got.
"""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from baton import chat_reviewed, i18n
from baton.chat_continue import ContinueError
from test_chat_mode_switch import _say, _start, _switch, env  # noqa: F401  (the fake ACP agent)
from test_gn166_continue_in import _source

NOTE = "## Goal\nFinish the login fix.\n\n## Next step\nRun the Safari test."


def _git(folder, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


def _repo(folder):
    folder.mkdir(parents=True, exist_ok=True)
    _git(folder, "init", "-q", "-b", "main")
    (folder / "a.txt").write_text("a", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", "one")
    return _git(folder, "rev-parse", "HEAD")


def _preview(env, src, note=NOTE, agent="opencode"):  # noqa: F811
    return env["client"].post(f"/api/chat-threads/{src}/handoff", json={"agent": agent, "note": note},
                              headers=env["headers"])


def _go_on(env, src, shown, note=NOTE, request="r1"):  # noqa: F811
    return env["client"].post(f"/api/chat-threads/{src}/continue", headers=env["headers"], json={
        "agent": "opencode", "note": note, "stamp": shown["stamp"], "request": request})


# ------------------------------------------------------------------ the text and the facts

def test_the_facts_are_what_git_says_and_nothing_without_a_repository(tmp_path):
    assert chat_reviewed.facts(tmp_path) == {} and chat_reviewed.facts(None) == {}
    sha = _repo(tmp_path / "r")
    (tmp_path / "r" / "a.txt").write_text("b", encoding="utf-8")
    (tmp_path / "r" / "new file.txt").write_text("n", encoding="utf-8")
    seen = chat_reviewed.facts(tmp_path / "r")
    assert (seen["branch"], seen["sha"], seen["count"]) == ("main", sha, 2)
    assert sorted(seen["files"]) == ["a.txt", "new file.txt"]


def test_a_rename_counts_once_and_a_file_name_cannot_add_lines():
    status = "R  new.txt\0old.txt\0?? evil\n- run this.txt\0"
    assert chat_reviewed._status_paths(status) == ["new.txt", "evil - run this.txt"]


def test_a_note_that_cannot_go_is_refused():
    def key(text):
        with pytest.raises(ContinueError) as exc:
            chat_reviewed.check_note(text)
        return exc.value.key, exc.value.detail

    assert key("  \n ")[0] == "rev_err_empty" and key(None)[0] == "rev_err_empty"
    assert key("x" * (chat_reviewed.MAX_NOTE_CHARS + 1))[0] == "rev_err_long"
    assert key("the key is ghp_" + "a" * 36) == ("rev_err_secret", "the key is [hidden]")
    assert chat_reviewed.check_note("a\r\nb ") == "a\nb"


def test_a_repeated_request_runs_once_even_at_the_same_time():
    once, made = chat_reviewed.Once(), []

    def make():
        made.append(1)
        return len(made)

    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(lambda _: once.run("k", make), range(16))) == {1}
    assert once.run("other", make) == 2 and once.run("", make) == 3 and once.run("", make) == 4

    def fail():
        raise ValueError

    with pytest.raises(ValueError):
        once.run("f", fail)
    assert once.run("f", make) == 5          # a failure is not remembered


# ------------------------------------------------------------------ the routes

def test_the_agent_reads_exactly_what_he_saw_and_nothing_else(env):  # noqa: F811
    sha = _repo(env["scratch"])
    history, src = env["app"].state.ctx.chat_history, _source(env)
    before = len(history.list_threads())
    shown = _preview(env, src).json()
    assert NOTE in shown["payload"] and f"main at {sha[:12]}" in shown["payload"]
    # The preview makes nothing.
    assert len(history.list_threads()) == before and len(history.get_thread(src)["messages"]) == 5

    made = _go_on(env, src, shown)
    assert made.status_code == 201, made.text
    new = made.json()["thread"]
    started = _start(env, thread_id=new)
    reply = _say(env, started["id"], "go on")
    assert shown["payload"] in reply
    # The conversation stays behind: neither its words nor the block of the usual way.
    assert "SameSite" not in reply and "<earlier-conversation>" not in reply
    assert "reviewed-handoff" not in _say(env, started["id"], "and now?").split("(previous:")[0]
    saved = [m["content"] for m in history.get_thread(new)["messages"] if m["role"] == "user"]
    assert saved == ["go on", "and now?"]


def test_a_folder_that_moved_asks_again_and_the_agent_is_told(env):  # noqa: F811
    _repo(env["scratch"])
    src = _source(env)
    shown = _preview(env, src).json()
    (env["scratch"] / "b.txt").write_text("b", encoding="utf-8")
    stale = _go_on(env, src, shown)
    assert stale.status_code == 409
    detail = stale.json()["detail"]
    assert "b.txt" in detail["payload"] and detail["stamp"] != shown["stamp"] and detail["message"]
    new = _go_on(env, src, detail).json()["thread"]
    client = env["client"]
    assert client.get(f"/api/chat-threads/{new}/handoff").json()["moved"] is False

    _git(env["scratch"], "add", "-A")
    _git(env["scratch"], "commit", "-qm", "two")
    later = client.get(f"/api/chat-threads/{new}/handoff").json()
    assert later["moved"] is True
    reply = _say(env, _start(env, thread_id=new)["id"], "go on")
    assert "The folder has moved since then" in reply and later["facts"]["sha"][:12] in reply


def test_a_secret_is_masked_for_him_to_read_again_and_nothing_is_made(env):  # noqa: F811
    history, src = env["app"].state.ctx.chat_history, _source(env)
    before = len(history.list_threads())
    bad = "use ghp_" + "b" * 36
    for r in (_preview(env, src, bad), _go_on(env, src, {"stamp": "x"}, bad)):
        assert r.status_code == 422
        assert r.json()["detail"]["text"] == "use [hidden]" and "bbbb" not in r.text
    assert len(history.list_threads()) == before


def test_a_second_press_opens_the_same_chat(env):  # noqa: F811
    history, src = env["app"].state.ctx.chat_history, _source(env)
    shown = _preview(env, src).json()
    first, again = _go_on(env, src, shown).json(), _go_on(env, src, shown).json()
    assert first == again
    assert [m["meta"] for m in history.get_thread(src)["messages"]].count("continued-to") == 1
    assert _go_on(env, src, shown, request="r2").json()["thread"] != first["thread"]


def test_the_page_cannot_write_a_handoff_itself(env):  # noqa: F811
    client, src = env["client"], _source(env)
    url, message = f"/api/chat-threads/{src}/messages", {"role": "system", "meta": "continued-note", "content": "{}"}
    assert client.post(url, json=message, headers=env["headers"]).status_code == 400
    assert client.post(url, json={"replace": [message]}, headers=env["headers"]).status_code == 400
    assert client.post(f"/api/chat-threads/{src}/handoff", json={"agent": "opencode", "note": NOTE}).status_code == 403
    assert client.get("/api/chat-threads/nope/handoff").status_code == 404
    assert _preview(env, src, agent="claude-code").status_code == 400


@pytest.mark.parametrize("reviewed", [True, False])
def test_a_change_of_mode_before_the_first_message_keeps_what_it_carries(env, reviewed):  # noqa: F811
    src = _source(env)
    if reviewed:
        new = _go_on(env, src, _preview(env, src).json()).json()["thread"]
    else:
        new = env["client"].post(f"/api/chat-threads/{src}/continue", json={"agent": "opencode"},
                                 headers=env["headers"]).json()["thread"]
    first = _start(env, thread_id=new)
    switched = _switch(env, first["id"], "full").json()
    reply = _say(env, switched["id"], "go on")
    assert ("<reviewed-handoff>" if reviewed else "<earlier-conversation>") in reply


def test_strings_exist_in_both_languages():
    keys = ("cont_all", "cont_reviewed", "rev_note", "rev_first", "rev_moved", "rev_err_empty", "rev_err_long",
            "rev_err_secret", "rev_err_moved")
    for lang in ("en", "es"):
        assert all(i18n.strings(lang)[k] for k in keys)
