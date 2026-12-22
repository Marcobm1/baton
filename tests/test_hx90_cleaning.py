"""HX-90: what the server knows keeps a copy (chats, terminals, tasks, workflows, followed pull requests), the worktrees
of tasks, where new copies live and the old logs and files."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from baton import chat_copies, chat_stash, copy_place, copy_rules, db, flows, guard_watch, old_files, own_settings, worktree
from baton.config import Settings
from baton.copy_rules import Stay
from baton.pulls import PullError
from baton.recurring import CHAT, Template
from baton.routes import cleaning
from baton.task_store import Task
from baton.web import create_app
from test_hx21_git_actions import _git, his  # noqa: F401
from test_hx90_rules import NAME, link, repo  # noqa: F401
from test_worktree_cleanup import DAY_SECONDS, _add_task
from test_runner import make_repo

KINDS = {"open": "open", "draft": "open", "merged": "merged", "closed": "closed"}


class Hub:
    """The pull requests there are: number -> (branch, state). `down` is a GitHub that does not answer."""

    def __init__(self):
        self.all, self.down = {}, False

    async def one(self, repo_, number, fresh=False):
        if self.down or number not in self.all:
            raise PullError("unreached", 502)
        return {"state": self.all[number][1]}

    async def of_branch(self, repo_, branch):
        if self.down:
            raise PullError("unreached", 502)
        return [{"number": n, "state": s} for n, (b, s) in self.all.items() if b == branch]


@pytest.fixture
def ctx(tmp_path, repo):  # noqa: F811
    """The whole app, with its loop going, his clone of u/repo and a GitHub made of a list."""
    app = create_app(Settings(data_dir=tmp_path / "data", local_paths=f"{NAME}={repo}", self_update=False))
    ctx = app.state.ctx
    ctx.client, ctx.pulls = TestClient(app), Hub()
    ctx.loop = asyncio.new_event_loop()
    going = threading.Thread(target=ctx.loop.run_forever, daemon=True)
    going.start()
    yield ctx
    ctx.loop.call_soon_threadsafe(ctx.loop.stop)
    going.join(10)
    ctx.terminals.close_all()


@pytest.fixture
def copy(ctx, repo):  # noqa: F811
    return chat_copies.create(ctx.settings.data_dir, NAME, repo)


def why(ctx, copy):
    try:
        cleaning.used(ctx, copy)
    except Stay as stay:
        return stay.key
    return ""


def thread(ctx, copy, **more):
    return ctx.chat_history.create_thread(agent="codex", folder_key=copy["key"], **more)["id"]


# ------------------------------------------------------------------ in use

def test_an_open_chat_or_terminal_keeps_it(ctx, copy, monkeypatch):
    assert why(ctx, copy) == ""
    chat = SimpleNamespace(id="c1", alive=True, busy=False, pending=[], folder=str(copy["path"] / "."))
    monkeypatch.setattr(ctx.agent_chats, "open_chats", lambda: [chat])
    assert why(ctx, copy) == "chat"                             # also when it only waits for his next message
    chat.alive = False
    assert why(ctx, copy) == ""
    monkeypatch.setattr(ctx.terminals, "of", lambda key: [SimpleNamespace(ended=key != copy["key"])])
    assert why(ctx, copy) == "terminal"


def test_a_message_that_waits_and_a_task_of_its_branch_keep_it(ctx, copy):
    tid = thread(ctx, copy)
    db.save_chat_resend(ctx.settings.data_dir, tid, time.time() + 60, "go on", "", 1)
    assert why(ctx, copy) == "waiting"
    db.claim_chat_resend(ctx.settings.data_dir, tid)
    db.keep_chat_midway(ctx.settings.data_dir, tid, json.dumps({"queue": ["one more"]}))
    assert why(ctx, copy) == "waiting"
    db.keep_chat_midway(ctx.settings.data_dir, tid, "")
    task = Task("t1", NAME, "Follow it", "", "codex", "local", 1, status="queued", start_from=copy["branch"])
    ctx.store.save(task)
    assert why(ctx, copy) == "task"
    task.status, task.finished_at = "done", 2
    ctx.store.save(task)
    assert why(ctx, copy) == ""


def test_a_workflow_and_a_scheduled_message_keep_it(ctx, copy, monkeypatch):
    tid = thread(ctx, copy)
    monkeypatch.setattr(ctx.flows, "threads", lambda: {tid})
    assert why(ctx, copy) == "flow"
    monkeypatch.setattr(ctx.flows, "threads", set)
    monkeypatch.setattr(flows, "every", lambda data_dir: [{"steps": [{"folder": copy["key"]}]}])      # saved, not going now
    assert why(ctx, copy) == "flow"
    monkeypatch.setattr(flows, "every", lambda data_dir: [])
    monkeypatch.setattr(ctx.flows, "recent", lambda limit: [SimpleNamespace(body={"steps": [{"folder": copy["key"]}]})])
    assert why(ctx, copy) == "flow"
    monkeypatch.setattr(ctx.flows, "recent", lambda limit: [])
    for more in ({"thread_id": tid}, {"folder": copy["key"]}):
        one = Template("a" * 8, "Every day", "Go", "", "", "codex", kind=CHAT, enabled=False, **more)
        monkeypatch.setattr(ctx.recurring, "list", lambda one=one: [one])
        assert why(ctx, copy) == "scheduled"


def test_a_followed_pull_request_keeps_it_whoever_follows_it(ctx, copy, repo):  # noqa: F811
    data = ctx.settings.data_dir
    mine, other = thread(ctx, copy), ctx.chat_history.create_thread(agent="codex", folder_key=NAME)["id"]
    ctx.pulls.all = {4: (copy["branch"], "merged"), 5: ("later", "merged"), 6: ("else", "open")}

    def follow(tid, number):
        with db.connect(data) as conn:
            conn.execute("DELETE FROM pull_watches")
            conn.execute("INSERT INTO pull_watches (thread_id, repo, number, seen, looked_at, created_at) VALUES (?, ?, ?, '{}', 0, 0)", (tid, "U/Repo", number))
    follow(mine, 6)
    assert why(ctx, copy) == "pull"
    follow(other, 4)                                            # from another conversation, by the branch
    assert why(ctx, copy) == "pull"
    follow(other, 5)
    assert why(ctx, copy) == ""
    _git(copy["path"], "branch", "later")                       # a branch the agent made
    assert why(ctx, copy) == "pull"
    follow(other, 6)
    assert why(ctx, copy) == ""
    ctx.pulls.down = True                                       # it cannot be told whose it is
    assert why(ctx, copy) == "unasked"
    (copy["path"] / ".git/HEAD").rename(copy["path"] / ".git/HEAD.taken")       # nor which branches it has
    assert why(ctx, copy) == "unread"



def test_the_state_of_its_pull_requests(ctx, copy):
    assert cleaning.pull(ctx, copy) == ""
    for states, said in ((["merged"], "merged"), (["closed"], "closed"), (["closed", "merged"], "merged"), (["merged", "open"], "open"), (["merged", "draft"], "open")):
        ctx.pulls.all = {n: (copy["branch"], state) for n, state in enumerate(states, 1)}
        assert cleaning.pull(ctx, copy) == said, states
    ctx.pulls.down = True
    with pytest.raises(Stay) as stay:
        cleaning.pull(ctx, copy)
    assert stay.value.key == "unasked"


def test_from_the_page_it_shows_first_and_deletes_after(ctx, copy, repo, monkeypatch):  # noqa: F811
    data, client = ctx.settings.data_dir, ctx.client
    head = {"X-Baton-CSRF": ctx.csrf_token}
    busy = chat_copies.create(data, NAME, repo)
    (busy["path"] / "mine.txt").write_text("x", encoding="utf-8")
    old = time.time() - 3 * DAY_SECONDS
    monkeypatch.setattr(copy_rules, "about", lambda data_dir, one: {"threads": [], "used": old})
    with db.connect(data) as conn:
        conn.execute("UPDATE chat_copies SET created_at = ?", (old,))
    assert client.get("/api/settings/cleaning").json()["on"] is False
    for path in ("run", "old", "place"):
        assert client.post(f"/api/settings/cleaning/{path}", json={}).status_code == 403
    assert client.post("/machines/own", data={"csrf": ctx.csrf_token, "key": "clean_own", "value": "on"}).status_code == 200
    would = client.get("/api/settings/cleaning/look").json()
    assert [one["branch"] for one in would["gone"]] == [copy["branch"]] and copy["path"].is_dir()
    assert [one["why"] for one in would["kept"]] == ["files not committed: 1"]
    done = client.post("/api/settings/cleaning/run", json={}, headers=head).json()
    assert len(done["gone"]) == 1 and not copy["path"].exists() and busy["path"].is_dir()
    state = client.get("/api/settings/cleaning").json()
    assert state["copies"]["gone"][0]["why"] == "no commit was made in it" and state["copies"]["by"] == "hand" and state["n"] == 1


# ------------------------------------------------------------------ the worktrees of tasks

@pytest.fixture
def tasks(tmp_path):
    """His clone, the store and one finished task whose worktree could go."""
    clone, _ = make_repo(tmp_path)
    app = create_app(Settings(data_dir=tmp_path / "data", local_paths=f"x/demo={clone}", self_update=False))
    cleanup = app.state.ctx.worktree_cleanup
    at = _add_task(cleanup.store, clone, "one", time.time() - 8 * DAY_SECONDS)
    return SimpleNamespace(clone=clone, cleanup=cleanup, store=cleanup.store, at=at, app=app)


def kept(tasks):
    """The reason the page gives, or "" when it went."""
    tasks.cleanup.clean_now()
    report = copy_rules.last(tasks.store.dir, "tasks")
    assert bool(report["gone"]) != bool(report["kept"]) and tasks.at.exists() == bool(report["kept"])
    return report["kept"][0]["why"] if report["kept"] else ""


def test_a_stash_of_its_branch_keeps_a_worktree_and_so_does_one_nobody_knows(tasks):
    """The worktrees of a clone share their stashes: the message says which branch each is of."""
    (tasks.clone / "his.txt").write_text("x", encoding="utf-8")
    _git(tasks.clone, "stash", "push", "-u", "-m", "of his main branch")
    assert not worktree.stashed(tasks.clone, "baton/one", worktree.git_run) and worktree.stashed(tasks.clone, "main", worktree.git_run)
    (tasks.at / "its.txt").write_text("x", encoding="utf-8")
    _git(tasks.at, "stash", "push", "-u")
    assert kept(tasks) == "stash"
    _git(tasks.at, "stash", "drop")
    name = _git(tasks.clone, "ls-files").split()[0]
    for message in ("a name of its own", "On gone-branch: x", "WIP on (no branch): 123 x"):
        (tasks.clone / name).write_text(message, encoding="utf-8")
        sha = _git(tasks.clone, "stash", "create")
        _git(tasks.clone, "checkout", "--", name)
        _git(tasks.clone, "stash", "store", "-m", message, sha)
        assert kept(tasks) == "stash", message
        _git(tasks.clone, "stash", "drop")
    # Its list of messages was lost, and the stash is still there.
    log = tasks.clone / ".git/logs/refs/stash"
    said = log.read_bytes()
    log.unlink()
    assert kept(tasks) == "stash"
    log.write_bytes(said)
    assert kept(tasks) == ""                                    # only the one of his main branch is left


def test_a_worktree_with_something_only_there_stays(tasks):
    _git(tasks.clone, "config", "core.excludesFile", str((tasks.clone.parent / "ignored").as_posix()))
    (tasks.clone.parent / "ignored").write_text(".env\nnode_modules/\n", encoding="utf-8")
    (tasks.at / ".env").write_text("x", encoding="utf-8")
    assert kept(tasks) == "some_changes"
    (tasks.at / ".env").unlink()
    name = _git(tasks.at, "ls-files").split()[0]
    _git(tasks.at, "update-index", "--assume-unchanged", name)
    (tasks.at / name).write_text("changed", encoding="utf-8")
    assert kept(tasks) == "some_hidden"
    _git(tasks.at, "update-index", "--no-assume-unchanged", name)
    _git(tasks.at, "checkout", "--", name)
    (tasks.at / "node_modules/x").mkdir(parents=True)
    (tasks.at / "node_modules/x/a.js").write_text("x", encoding="utf-8")
    assert kept(tasks) == ""                                    # what a tool makes again is not his work


def test_a_worktree_goes_only_from_its_place_and_with_its_branch(tasks):
    go = lambda at, branch="baton/one", git=worktree.git_run: worktree.remove_clean_worktree(tasks.clone, at, branch, git=git)  # noqa: E731
    assert go(tasks.clone.resolve(), "main") == "the configured clone itself"
    link(tasks.at.with_name("alias"), tasks.at)
    assert go(tasks.at.with_name("alias")) == "not a linked Git worktree at the expected path"
    assert go(tasks.at, "baton/other") == "checked out on a different branch"
    # The branch changed between one question and the next.
    assert go(tasks.at, git=lambda at, *args: "refs/heads/else" if args[0] == "symbolic-ref" else worktree.git_run(at, *args)) == "the checkout does not match the registered branch"
    assert (tasks.at / ".git").is_file() and (tasks.clone / ".git").is_dir()


def test_a_worktree_in_use_or_with_its_pull_request_followed_stays(tasks, monkeypatch):
    task = tasks.store.get("one")
    task.pr_url = "https://github.com/x/demo/pull/7"
    tasks.store.save(task)
    tid = tasks.app.state.ctx.chat_history.create_thread(agent="codex", folder_key="x/demo")["id"]
    with db.connect(tasks.store.dir) as conn:
        conn.execute("INSERT INTO pull_watches (thread_id, repo, number, seen, looked_at, created_at) VALUES (?, 'x/demo', 7, '{}', 0, 0)", (tid,))
    assert kept(tasks) == "pull"
    with db.connect(tasks.store.dir) as conn:
        conn.execute("UPDATE pull_watches SET number = 8")
    monkeypatch.setattr(tasks.app.state.ctx.agent_chats, "open_chats", lambda: [SimpleNamespace(alive=True, folder=str(tasks.at))])
    assert kept(tasks) == "chat"
    monkeypatch.setattr(tasks.app.state.ctx.agent_chats, "open_chats", lambda: [])
    monkeypatch.setattr(worktree, "somebody_in", lambda path: True)
    assert kept(tasks) == "program"
    monkeypatch.setattr(worktree, "somebody_in", lambda path: False)
    assert kept(tasks) == ""


def test_every_reason_of_a_worktree_has_words(tasks):
    from baton.i18n import STRINGS
    source = Path(worktree.__file__).read_text(encoding="utf-8")
    body = source[source.index("def remove_clean_worktree"):source.index("def parse_numstat")]
    said = {text for text in worktree.REASONS if f'"{text}"' in body}
    assert said == set(worktree.REASONS) - {"a chat works in it"} and "a chat works in it" in Path(cleaning.__file__).read_text(encoding="utf-8")
    for lang in ("en", "es"):
        assert all(f"cr_{key}" in STRINGS[lang] for key in worktree.REASONS.values())


# ------------------------------------------------------------------ where new copies live

def test_new_copies_go_where_he_says_and_the_old_ones_are_still_known(ctx, repo, tmp_path):  # noqa: F811
    data, elsewhere = ctx.settings.data_dir, tmp_path / "other disk" / "copies"
    first = chat_copies.create(data, NAME, repo)
    head = {"X-Baton-CSRF": ctx.csrf_token}
    assert ctx.client.post("/api/settings/cleaning/place", json={"place": str(elsewhere)}, headers=head).json() == {"place": str(elsewhere.resolve())}
    second = chat_copies.create(data, NAME, repo)
    assert first["path"].parent == chat_copies.usual(data) and second["path"].parent == elsewhere.resolve() and not list(elsewhere.glob(".huo-*"))
    assert {c["key"] for c in chat_copies.every(data)} == {first["key"], second["key"]}
    copy_rules.placed(data, second)
    assert elsewhere.resolve() in guard_watch.default_roots(ctx.settings)
    assert ctx.client.post("/api/settings/cleaning/place", json={"place": ""}, headers=head).json() == {"place": ""}
    third = chat_copies.create(data, NAME, repo)
    assert third["path"].parent == chat_copies.usual(data) and chat_copies.get(data, second["key"])["path"] == second["path"]
    chat_copies.remove(data, second["key"])
    assert not second["path"].exists() and elsewhere.is_dir()


def test_a_place_that_is_not_for_copies_is_refused(tmp_path, monkeypatch):
    home, data, root, work = (tmp_path / n for n in ("home", "home/.data", "home/code", "home/work"))
    for folder in (home, data, root, work, home / "code/mine/.git", home / ".hidden", home / "code2/repo/.git"):
        folder.mkdir(parents=True, exist_ok=True)
    (home / "file").write_text("x", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    settings = SimpleNamespace(data_dir=tmp_path / "data", local_root=str(root), work_folders=[("Work", str(work))])
    (tmp_path / "data").mkdir()

    def key(where):
        try:
            copy_place.check(settings, str(where))
        except copy_place.PlaceError as exc:
            return exc.key
        return ""
    assert key(home / "copies") == "" and key(tmp_path / "data/copies") == "" and not (home / "copies").exists()
    told = {"": "absolute", "copies": "absolute", "./x": "absolute", home / "a/../../b": "absolute", "//server/share": "far", home.anchor: "system", home: "system",
            home / ".hidden/x": "system", os.environ.get("SystemRoot", "/usr") + "/x": "system", home / "file": "file", home / "file/x": "file",
            home / "code2/repo/deep/x": "repo", tmp_path: "data", tmp_path / "data/worktrees": "data", work: "work", work / "deep": "work", root: "root", root / "x": "root"}
    assert {str(where): key(where) for where in told} == {str(where): said for where, said in told.items()}
    for lang in ("en", "es"):
        from baton.i18n import STRINGS
        assert all(f"cl_place_{one}" in STRINGS[lang] for one in {*told.values(), "write"})
    link(home / "way", tmp_path / "data")                      # what counts is where it leads
    assert key(home / "way/worktrees") == "data"


# ------------------------------------------------------------------ old logs and files

def _aged(path, days):
    then = time.time() - days * DAY_SECONDS
    for one in (*(path.rglob("*") if path.is_dir() else ()), path):
        os.utime(one, (then, then))


def test_only_old_logs_of_what_ended_go(tmp_path):
    (tmp_path / "tasks").mkdir()
    (tmp_path / "models").mkdir()
    for name in ("baton.log", "baton.log.1", "tasks/old.log", "tasks/going.log", "tasks/new.log", "tasks/note.txt", "models/m.log", "models/state.json"):
        (tmp_path / name).write_text("x" * 100, encoding="utf-8")
        _aged(tmp_path / name, 1 if "new" in name else 40)
    look = old_files.look(tmp_path, {"going"}, set())
    assert look["days"] == 30 and look["logs"] == {"n": 3, "bytes": 300} and look["files"] == {"n": 0, "bytes": 0}
    own_settings.put(tmp_path, "logs_keep", "90")
    assert old_files.look(tmp_path, {"going"}, set())["logs"]["n"] == 0
    own_settings.put(tmp_path, "logs_keep", "always")
    old_files.tick(tmp_path, {"going"})                        # nothing goes by itself until he says so
    assert (tmp_path / "tasks/old.log").exists()
    assert old_files.clear(tmp_path, ["logs"], {"going"}, set()) == {"bytes": 300, "left": 0}
    left = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file() and "sqlite" not in p.name)
    assert left == ["baton.log", "models/state.json", "tasks/going.log", "tasks/new.log", "tasks/note.txt"]
    own_settings.put(tmp_path, "logs_keep", "30")
    _aged(tmp_path / "tasks/new.log", 31)
    old_files.tick(tmp_path, {"going"})
    assert not (tmp_path / "tasks/new.log").exists() and (tmp_path / "tasks/going.log").exists()


def test_only_files_that_nothing_shows_go(ctx, tmp_path):
    data = ctx.settings.data_dir
    root = data / "chat-uploads"
    tid = ctx.chat_history.create_thread(agent="codex", folder_key=NAME)["id"]
    for name in ("shown", "gone", "open", "queued", "fresh", "held/" + "a" * 16, "held/" + "b" * 16):
        (root / name).mkdir(parents=True)
        (root / name / "img_00.png").write_bytes(b"x" * 10)
        _aged(root / name, 0 if name == "fresh" else 3)
    ctx.chat_history.append_message(tid, "user", "look", files=[{"at": "shown/img_00.png", "name": "a.png", "size": 10}])
    db.keep_chat_midway(data, tid, json.dumps({"queue": [{"text": "x", "files": [{"at": "queued/img_00.png"}]}]}))
    with db.connect(data) as conn:
        conn.execute("INSERT INTO chat_stash (id, text, tokens, at) VALUES ('s', '', ?, 0)", ("b" * 16,))
    assert "b" * 16 in chat_stash.tokens(data)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "his.txt").write_text("x", encoding="utf-8")
    _aged(outside, 9)
    link(root / "way", outside)
    assert old_files.look(data, set(), {"open"})["files"] == {"n": 2, "bytes": 20}
    assert old_files.clear(data, ["files"], set(), {"open"}) == {"bytes": 20, "left": 0}
    assert sorted(p.name for p in root.iterdir()) == ["fresh", "held", "open", "queued", "shown", "way"]
    assert [p.name for p in (root / "held").iterdir()] == ["b" * 16] and (outside / "his.txt").exists()


def test_a_file_that_is_open_stays_and_is_counted(tmp_path, monkeypatch):
    (tmp_path / "baton.log.1").write_text("x", encoding="utf-8")
    _aged(tmp_path / "baton.log.1", 40)

    def busy(self, *_a, **_k):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(Path, "unlink", busy)
    assert old_files.clear(tmp_path, ["logs"], set(), set()) == {"bytes": 0, "left": 1}
