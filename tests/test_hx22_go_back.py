"""HX-22: "Edit from here": the chat, and the files its agent changed, go back to before a message."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from baton import checkpoints
from baton.chat_history import ChatHistory
from baton.checkpoints import Checkpoints
from baton.workbench import WorkbenchError
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import _start, env  # noqa: F401
from test_hx20_workbench import _git, repo  # noqa: F401


class Turns:
    """A chat's turns without an agent: each `turn()` writes what the agent would."""

    def __init__(self, tmp_path, folder):
        self.history, self.kept, self.folder = ChatHistory(tmp_path), Checkpoints(tmp_path), folder
        self.id = self.history.create_thread(agent="codex", folder_key="k", title="T")["id"]

    def turn(self, said, **files):
        row = self.kept.begin(self.id, self.folder)
        message = self.history.append_message(self.id, "user", said)["id"]
        for name, text in files.items():
            write(self.folder, name, text)
        self.kept.end(row, self.folder)
        self.history.append_message(self.id, "assistant", "done")
        return message

    def plan(self, message):
        return self.kept.plan(self.history.get_thread(self.id), message, self.folder)

    def back(self, message):
        return self.kept.restore(self.history.get_thread(self.id), message, self.folder, self.plan(message)["stamp"])


def write(folder, name, text):
    path = folder / name.replace("__", "/").replace("_dot_", ".")
    if text is None:
        path.unlink()
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.fixture
def turns(tmp_path, repo):  # noqa: F811
    return Turns(tmp_path / "data", repo)


# ------------------------------------------------------------------ the pictures

def test_a_picture_leaves_no_trace(turns, repo):  # noqa: F811
    (repo / "src/app.py").write_text("staged\n", encoding="utf-8")
    _git(repo, "add", "src/app.py")
    (repo / "src/app.py").write_text("later\n", encoding="utf-8")
    (repo / "free.txt").write_text("x\n", encoding="utf-8")
    (repo / "a.log").write_text("ignored\n", encoding="utf-8")
    before = (_git(repo, "status", "--porcelain"), _git(repo, "diff", "--cached"), _git(repo, "rev-parse", "HEAD"))
    commit = checkpoints.capture(repo, checkpoints.ROOT + "x/1-before")
    assert (_git(repo, "status", "--porcelain"), _git(repo, "diff", "--cached"), _git(repo, "rev-parse", "HEAD")) == before
    assert _git(repo, "show", commit + ":src/app.py") == "later\n"
    names = _git(repo, "ls-tree", "-r", "--name-only", commit).split()
    assert "free.txt" in names and "a.log" not in names
    assert _git(repo, "branch", "-a").strip() == "* main" and "huo" not in _git(repo, "log", "--oneline", "--branches")


def test_no_picture_and_why(tmp_path, repo, monkeypatch):  # noqa: F811
    plain = tmp_path / "plain"
    plain.mkdir()
    ref = checkpoints.ROOT + "x/1-before"

    def why(folder):
        with pytest.raises(WorkbenchError) as info:
            checkpoints.capture(folder, ref)
        return info.value.key

    assert why(plain) == "no_git"
    mark = tmp_path / "ran"
    (repo / ".gitattributes").write_text("*.py filter=evil\n", encoding="utf-8")
    _git(repo, "config", "filter.evil.clean", f'"{sys.executable}" -c "open(r\'{mark}\', \'w\')"'.replace("\\", "/"))
    (repo / "src/app.py").write_text("new\n", encoding="utf-8")
    assert why(repo) == "planted" and not mark.exists()
    # Storing the picture's name would run a hook of the repository: none runs.
    hook = repo / ".git/hooks/reference-transaction"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\ntouch '{mark.as_posix()}'\n", encoding="utf-8")
    hook.chmod(0o755)
    _git(repo, "config", "--unset", "filter.evil.clean")
    monkeypatch.setattr(checkpoints, "MAX_BYTES", 3)
    assert why(repo) == "big"
    monkeypatch.undo()
    assert checkpoints.capture(repo, ref) and not mark.exists()


# ------------------------------------------------------------------ going back

def test_what_the_agent_changed_goes_back_and_the_rest_stays(turns, repo):  # noqa: F811
    first = turns.turn("one", **{"src__app_dot_py": "agent 1\n", "made__by_dot_txt": "x\n"})
    turns.turn("two", **{"src__app_dot_py": "agent 2\n", "old_dot_txt": None, "ñ [1]_dot_md": "y\n"})
    (repo / "his.txt").write_text("mine\n", encoding="utf-8")              # the owner, after
    plan = turns.plan(first)
    assert plan["back"] == ["old.txt", "src/app.py"] and plan["removed"] == ["made/by.txt", "ñ [1].md"]
    assert plan["kept"] == []
    head = _git(repo, "rev-parse", "HEAD")
    done = turns.back(first)
    assert (repo / "src/app.py").read_text() == "one\ntwo\nthree\n" and (repo / "old.txt").read_text() == "bye\n"
    assert not (repo / "made").exists() and (repo / "his.txt").read_text() == "mine\n"
    assert _git(repo, "rev-parse", "HEAD") == head
    assert turns.kept.undo(done["undo"]) == 4
    assert (repo / "src/app.py").read_text() == "agent 2\n" and not (repo / "old.txt").exists()
    assert (repo / "made/by.txt").read_text() == "x\n"
    with pytest.raises(WorkbenchError):
        turns.kept.undo(done["undo"])                                       # once


@pytest.mark.parametrize("when", ["between", "after"])
def test_a_file_he_changed_too_is_named_and_stays(turns, repo, when):  # noqa: F811
    first = turns.turn("one", **{"src__app_dot_py": "agent\n", "b_dot_txt": "agent\n"})
    if when == "between":
        (repo / "src/app.py").write_text("agent + him\n", encoding="utf-8")
        turns.turn("two", **{"b_dot_txt": "agent 2\n"})
    else:
        (repo / "src/app.py").write_text("agent + him\n", encoding="utf-8")
    plan = turns.plan(first)
    assert plan["kept"] == ["src/app.py"] and plan["back"] == [] and plan["removed"] == ["b.txt"]
    turns.back(first)
    assert (repo / "src/app.py").read_text() == "agent + him\n" and not (repo / "b.txt").exists()


def test_the_agents_commits_stay_and_the_files_go_back(turns, repo):  # noqa: F811
    row = turns.kept.begin(turns.id, repo)
    message = turns.history.append_message(turns.id, "user", "commit it")["id"]
    write(repo, "src__app_dot_py", "agent\n")
    _git(repo, "commit", "-qam", "by the agent")
    turns.kept.end(row, repo)
    turns.back(message)
    assert (repo / "src/app.py").read_text() == "one\ntwo\nthree\n"
    assert _git(repo, "log", "--oneline").count("\n") == 2


def test_when_the_files_cannot_go_back_it_says_why(turns, repo):  # noqa: F811
    first = turns.turn("one", a_dot_txt="x\n")
    second = turns.turn("two", a_dot_txt="y\n")
    _git(repo, "switch", "-qc", "other")
    assert turns.plan(first) == {"why": "branch"}
    _git(repo, "switch", "-q", "main")
    # A message steered into a turn that was already running has no state of its own.
    row = turns.kept.begin(turns.id, repo)
    turns.history.append_message(turns.id, "user", "three")
    steered = turns.history.append_message(turns.id, "user", "and this")["id"]
    turns.kept.end(row, repo)
    assert turns.plan(steered) == {"why": "no_turn"}
    plan = turns.plan(second)
    (repo / "a.txt").write_text("he writes while he decides\n", encoding="utf-8")
    with pytest.raises(WorkbenchError) as info:
        turns.kept.restore(turns.history.get_thread(turns.id), second, repo, plan["stamp"])
    assert info.value.key == "moved" and (repo / "a.txt").read_text() == "he writes while he decides\n"
    assert turns.kept.prune([repo], now=time.time() + 40 * 86400) > 0
    assert turns.plan(second) == {"why": "old"}


@pytest.mark.skipif(os.name == "nt", reason="needs a right to make links on Windows")
def test_going_back_never_writes_through_a_link(turns, repo, tmp_path):  # noqa: F811
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "f.txt").write_text("outside\n", encoding="utf-8")
    write(repo, "d__f_dot_txt", "his\n")
    message = turns.turn("one", **{"d__f_dot_txt": "agent\n", "d__n_dot_txt": "new\n"})
    (repo / "d/f.txt").unlink()
    (repo / "d/n.txt").unlink()
    (repo / "d").rmdir()
    (repo / "d").symlink_to(outside)
    try:
        turns.back(message)
    except WorkbenchError:
        pass
    assert (outside / "f.txt").read_text() == "outside\n"


def test_deleting_the_chat_removes_its_pictures(turns, repo):  # noqa: F811
    turns.turn("one", a_dot_txt="x\n")
    assert _git(repo, "for-each-ref", checkpoints.ROOT)
    turns.kept.forget(turns.id, repo)
    assert not _git(repo, "for-each-ref", checkpoints.ROOT) and turns.kept.turns(turns.id) == []


# ------------------------------------------------------------------ a real chat with the fake agent

def _repo_at(folder: Path):
    folder.mkdir(exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(folder)], check=True)
    (folder / "f.txt").write_text("start\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", "start")


def _say(env, cid, text, wrote=""):  # noqa: F811
    chat = env["chats"].get(cid)
    if wrote:                       # the fake agent writes nothing: do it while the turn runs
        inner = chat._turn
        def turn(message, inner=inner):
            real = chat.client.request
            def request(*a, **k):
                (chat.folder / "f.txt").write_text(wrote, encoding="utf-8")
                return real(*a, **k)
            chat.client.request = request
            try:
                inner(message)
            finally:
                chat.client.request = real
        chat._turn = turn
    assert env["client"].post(f"/api/agents/{cid}/prompt", json={"text": text}, headers=env["headers"]).status_code == 202
    until = time.time() + 15
    while time.time() < until and chat.busy:
        time.sleep(0.02)
    if wrote:
        chat._turn = inner
    time.sleep(0.2)


def test_a_turn_that_starts_late_is_still_of_its_message(env):  # noqa: F811
    client, history = env["client"], env["app"].state.ctx.chat_history
    _repo_at(env["scratch"])
    started = _start(env)
    chat = env["chats"].get(started["id"])
    _say(env, started["id"], "hello", wrote="one\n")
    now = chat._turn
    chat._turn = lambda text: (time.sleep(.5), now(text))          # a loaded computer: his message is saved before the turn begins
    _say(env, started["id"], "again", wrote="two\n")
    own = [m for m in history.get_thread(started["thread_id"])["messages"] if m["role"] == "user"]
    plan = client.get(f"/api/chat-threads/{started['thread_id']}/rewind", params={"message": own[1]["id"]}).json()
    assert plan.get("back") == ["f.txt"], plan


def test_the_chat_goes_on_from_before_the_message(env):  # noqa: F811
    client, headers, history = env["client"], env["headers"], env["app"].state.ctx.chat_history
    _repo_at(env["scratch"])
    started = _start(env)
    tid, cid = started["thread_id"], started["id"]
    _say(env, cid, "hello", wrote="one\n")
    _say(env, cid, "again", wrote="two\n")
    client.get(f"/api/agents/{cid}")
    own = [m for m in history.get_thread(tid)["messages"] if m["role"] == "user"]
    url = f"/api/chat-threads/{tid}/rewind"
    plan = client.get(url, params={"message": own[1]["id"]}).json()
    assert plan["back"] == ["f.txt"] and "target" not in plan
    changed = client.get("/api/workbench/changes", params={"folder": "scratch", "scope": "turn", "thread": tid}).json()
    assert [f["path"] for f in changed["files"]] == ["f.txt"]
    assert client.post(url, json={"message": own[1]["id"]}).status_code == 403
    assert client.post(url, json={"message": own[1]["id"], "stamp": "x"}, headers=headers).status_code == 409
    done = client.post(url, json={"message": own[1]["id"], "stamp": plan["stamp"]}, headers=headers).json()
    assert done["text"] == "again" and done["files"] == 1 and (env["scratch"] / "f.txt").read_text() == "one\n"
    new = history.get_thread(done["thread"])
    assert [m["content"] for m in new["messages"] if m["role"] == "user"] == ["hello"]
    assert new["title"] == history.get_thread(tid)["title"] and env["chats"].for_thread(tid) is None
    listed = {t["id"]: t["archived"] for t in history.list_threads(archived=None)}
    assert listed == {tid: True, done["thread"]: False}
    # Undo, while nothing was written there.
    back = client.post(f"/api/chat-threads/{done['thread']}/rewind/undo", json={"undo": done["undo"]}, headers=headers)
    assert back.json()["href"].endswith(tid) and (env["scratch"] / "f.txt").read_text() == "two\n"
    assert history.get_thread(done["thread"]) is None and [t["id"] for t in history.list_threads()] == [tid]
    # From the first message on there is nothing before; the next message starts a new session.
    first = client.post(url, json={"message": own[0]["id"]}, headers=headers).json()
    again = _start(env, thread_id=first["thread"])
    assert again["thread_id"] == first["thread"] and not getattr(env["chats"].get(again["id"]), "_carry", "")


def test_a_running_chat_and_an_answer_are_refused(env, monkeypatch):  # noqa: F811
    client, headers, history = env["client"], env["headers"], env["app"].state.ctx.chat_history
    tid = _start(env)["thread_id"]
    mine = history.append_message(tid, "user", "x")["id"]
    answer = history.append_message(tid, "assistant", "y")["id"]
    url = f"/api/chat-threads/{tid}/rewind"
    assert client.get(url, params={"message": answer}).status_code == 404
    monkeypatch.setattr(env["app"].state.agent_chats.for_thread(tid), "busy", True)
    assert client.post(url, json={"message": mine}, headers=headers).status_code == 409


@browser_only
@pytest.mark.parametrize("width", [390, 1280])
def test_edit_from_here_on_the_page(chromium, env, width):  # noqa: F811
    browser, expect = chromium
    history = env["app"].state.ctx.chat_history
    _repo_at(env["scratch"])
    started = _start(env)
    _say(env, started["id"], "hello", wrote="one\n")
    env["client"].get(f"/api/agents/{started['id']}")
    with chat_site(env["app"]) as base:
        context = browser.new_context(viewport={"width": width, "height": 800}, has_touch=width < 600, is_mobile=width < 600)
        page = context.new_page()
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            assert page.goto(f"{base}/chat?agent=opencode&thread={started['thread_id']}").ok
            page.locator(".msg-user").hover()
            page.get_by_role("button", name="Edit from here").click()
            dialog = page.locator(".rw-dialog")
            expect(dialog.locator(".rw-files li")).to_have_text(["f.txt"])
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            dialog.get_by_role("button", name="Go back, files too").click()
            page.wait_for_url(lambda u: started["thread_id"] not in u)
            expect(page.locator("[data-text]")).to_have_value("hello")
            expect(page.locator(".msg-user")).to_have_count(0)
            assert (env["scratch"] / "f.txt").read_text() == "start\n"
            page.get_by_text("Undo", exact=True).click()
            page.wait_for_url(lambda u: started["thread_id"] in u)
            expect(page.locator(".msg-user")).to_have_count(1)
            assert (env["scratch"] / "f.txt").read_text() == "one\n" and len(history.list_threads()) == 1
            assert not errors
        finally:
            context.close()
