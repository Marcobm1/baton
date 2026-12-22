"""HX-90: what else a saved command says: its icon, key and address, the agent that waits for it, the worktrees of
tasks, and what it does when the conversation of a copy is put away. And the PC awake while a pull request is followed."""

from __future__ import annotations

import socket
import time
from types import SimpleNamespace

import pytest

import baton.runner as runner_mod
from baton import chat_copies, db, own_settings, project_commands, pull_watch
from baton.project_commands import CommandError, extras
from baton.routes.chat_list import _end
from baton.task_store import Task
from test_hx21_git_actions import his  # noqa: F401
from test_hx23_terminal import _until
from test_hx90_rules import NAME, repo  # noqa: F401
from test_hx90_setup import _py, site  # noqa: F401
from test_runner import _fake_agent_runner, _wait, make_repo


# ------------------------------------------------------------------ what is kept

def test_what_he_says_of_a_command_is_kept_and_checked(tmp_path):
    more = extras({"waits": True, "on_task": "yes", "main": True, "icon": "flask", "key": "Ctrl+Shift+Y", "url": "5173/x", "on_away": "stop", "other": 1})
    assert more == {"waits": True, "main": True, "icon": "flask", "key": "Ctrl+Shift+Y", "url": "http://localhost:5173/x", "on_away": "stop"}
    one = project_commands.save(tmp_path, NAME, "Dev", "npm run dev", more=more)
    assert project_commands.of(tmp_path, NAME) == [one] and one["icon"] == "flask" and "on_task" not in one
    # A page that knows nothing of them leaves them; one that says none takes them off.
    assert project_commands.save(tmp_path, NAME, "Dev", "npm start", one["id"])["key"] == "Ctrl+Shift+Y"
    assert project_commands.save(tmp_path, NAME, "Dev", "npm start", one["id"], more={}) == {"id": one["id"], "name": "Dev", "command": "npm start", "on_copy": False}


@pytest.mark.parametrize("asked, key", [({"icon": "skull"}, "cmd_more"), ({"key": "A"}, "cmd_more"), ({"on_away": "rm"}, "cmd_more"), ({"url": "javascript:alert(1)"}, "cmd_url"),
                                        ({"url": "file:///etc/passwd"}, "cmd_url"), ({"url": "http://me:secret@localhost:3000/"}, "cmd_url")])
def test_what_does_not_serve_is_refused(asked, key):
    with pytest.raises(CommandError) as no:
        extras(asked)
    assert no.value.key == key


def test_one_main_button_and_no_key_twice(tmp_path):
    first = project_commands.save(tmp_path, NAME, "One", "a", more={"main": True, "key": "Alt+Y"})
    with pytest.raises(CommandError) as no:
        project_commands.save(tmp_path, NAME, "Two", "b", more={"key": "Alt+Y"})
    assert no.value.key == "cmd_key" and len(project_commands.of(tmp_path, NAME)) == 1
    second = project_commands.save(tmp_path, NAME, "Two", "b", more={"main": True})
    assert [c["id"] for c in project_commands.of(tmp_path, NAME) if c.get("main")] == [second["id"]]
    assert project_commands.get(tmp_path, NAME, first["id"])["key"] == "Alt+Y"
    project_commands.save(tmp_path, "u/other", "Three", "c", more={"main": True, "key": "Alt+Y"})       # another project is another thing
    assert project_commands.get(tmp_path, NAME, second["id"])["main"]


def test_a_key_of_huo_is_not_taken(site):  # noqa: F811
    refused = site.save(name="Dev", command="x", key="Ctrl+K")
    assert refused.status_code == 409 and "Huo" in refused.json()["detail"]
    site.ctx.shortcuts.put("jump", ["Ctrl+Shift+Y"])                       # it was changed: now that one is free, and this one is not
    assert site.save(name="Dev", command="x", key="Ctrl+K").status_code == 200
    assert site.save(name="Other", command="x", key="Ctrl+Shift+Y").status_code == 409
    assert site.save(name="Third", command="x", key="Alt+3").status_code == 409


def test_its_address_is_open_when_something_listens(site):  # noqa: F811
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        one = site.save(name="Dev", command="x", url=f"localhost:{port}/app").json()
        up = lambda: site.get(f"/api/project-commands/{one['id']}/up", params={"folder": NAME}).json()  # noqa: E731
        assert up() == {"up": True}
    assert up() == {"up": False}
    assert project_commands.answers("http://somewhere.invalid:81/")        # nobody else is asked
    none = site.save(name="Plain", command="x").json()
    assert site.get(f"/api/project-commands/{none['id']}/up", params={"folder": NAME}).status_code == 404


# ------------------------------------------------------------------ when the conversation is put away

@pytest.fixture
def away(site, tmp_path):  # noqa: F811
    """A copy with a server that stops, one that does not, and a command for the end; two conversations in it."""
    stays = _py(tmp_path, "server", "import time\ntime.sleep(600)\n")
    ends = _py(tmp_path, "ends", "open('clean.log', 'a').write('done ')\n")
    copy = chat_copies.create(site.data, NAME, site.ctx.runner.repos.overrides[NAME])
    ids = {name: project_commands.save(site.data, NAME, name, line, more=more)["id"] for name, line, more in
           (("Server", stays, {"on_away": "stop"}), ("Watch", stays, {}), ("Clean", ends, {"on_away": "run"}))}
    for name in ("Server", "Watch"):
        site.ctx.terminals.open(copy["key"], copy["path"], name=name, command_id=ids[name]).write(stays + "\r")
    thread = lambda key=copy["key"]: site.ctx.chat_history.create_thread(agent="codex", folder_key=key, folder_label="x")["id"]  # noqa: E731
    alive = lambda: {t.name for t in site.ctx.terminals.of(copy["key"]) if not t.ended}  # noqa: E731
    return SimpleNamespace(site=site, copy=copy, threads=[thread(), thread()], thread=thread, alive=alive, done=copy["path"] / "clean.log", history=site.ctx.chat_history)


@pytest.mark.parametrize("how", ["archive", "done", "its pull request", "delete", "by itself"])
def test_its_commands_stop_or_run_with_the_last_conversation(away, how):
    first, second = away.threads
    away.history.set_place(first, archived=True)
    assert away.alive() == {"Server", "Watch"} and not away.done.exists()          # there is another one in the copy
    if how == "archive":
        away.history.set_place(second, archived=True)
    elif how == "done":
        away.history.set_place(second, done=True)
    elif how == "its pull request":
        assert _end(away.site.ctx, second, NAME, {"number": 5, "state": "merged", "ended": ""}, 0.0)
    elif how == "delete":
        away.history.delete_thread(second)
    else:
        with db.connect(away.site.data) as conn:
            conn.execute("UPDATE chat_threads SET updated_at = 1 WHERE id = ?", (second,))
        assert away.history.tidy(7) == 1
    _until(away.done.exists)
    _until(lambda: away.alive() == {"Watch"})
    away.history.set_place(second, archived=True)                                  # it was already: nothing runs again
    assert away.done.read_text() == "done "


def test_only_in_copies_and_only_with_terminals(away):
    own = away.thread(NAME)
    terminal = away.site.ctx.terminals.open(NAME, away.site.ctx.runner.repos.overrides[NAME], name="Server", command_id=project_commands.of(away.site.data, NAME)[0]["id"])
    away.history.set_place(own, archived=True)
    assert not terminal.ended and len(away.site.ctx.terminals.of(NAME)) == 1       # his folder: what runs there can be for something else
    away.site.ctx.auth_enabled = False
    for one in away.threads:
        away.history.set_place(one, archived=True)
    assert away.alive() == {"Server", "Watch"} and not away.done.exists()


def test_what_fails_there_does_not_stop_the_archiving(away, monkeypatch, caplog):
    monkeypatch.setattr(away.history, "on_away", lambda folder: 1 / 0)
    assert away.history.set_place(away.threads[0], archived=True) and "ZeroDivisionError" in caplog.text


# ------------------------------------------------------------------ the worktrees of tasks

def _task(store, r, id_, **more):
    r.submit(Task(id=id_, repo="x/demo", title="Do it", details="", agent="codex", where="local", created_at=time.time(), branch=f"baton/{id_}", base="main", **more))
    done = _wait(store, id_)
    return done, store.log_path(id_).read_text(encoding="utf-8")


def test_his_commands_prepare_the_worktree_of_a_task(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    script = "import pathlib; print('BATON_SUMMARY_BEGIN\\nFound ' + pathlib.Path('.venv/ready').read_text() + '\\nBATON_SUMMARY_END')"
    store, r = _fake_agent_runner(tmp_path, work, script, [])
    install = _py(tmp_path, "install", "import pathlib\npathlib.Path('.venv').mkdir()\npathlib.Path('.venv/.gitignore').write_text('*')\npathlib.Path('.venv/ready').write_text('it')\n")
    fails = _py(tmp_path, "fails", "import sys\nprint('no such package')\nsys.exit(4)\n")
    asked = []
    r.worktree_commands = lambda name: asked.append(name) or [{"name": "Install", "command": install}, {"name": "Broken", "command": fails}]
    done, log = _task(store, r, "a1")
    assert done.status == "no-changes" and done.summary == "Found it" and asked == ["x/demo"]        # and it was ready before the agent
    assert "Preparing the worktree: Install" in log and "Broken did not end well (exit code 4)" in log and "no such package" in log
    assert not (work / ".venv").exists() and not done.worktree                      # what a tool makes again does not keep it


@pytest.mark.parametrize("more", [{"untrusted": True}, {"start_from": "baton/a0"}])
def test_not_in_a_task_that_brings_what_he_did_not_merge(tmp_path, monkeypatch, more):
    work, _ = make_repo(tmp_path)
    from test_runner import git
    git(work, "push", "-q", "origin", "main:baton/a0")
    store, r = _fake_agent_runner(tmp_path, work, "print('x')", [])
    r.worktree_commands = lambda name: pytest.fail("asked")
    step = []
    task = Task(id="a2", repo="x/demo", title="t", details="", agent="codex", where="local", created_at=1, branch="baton/a2", base="main", **more)
    r._prepare_worktree(task, work, "origin/main" if more.get("untrusted") else "origin/baton/a0", step.append)
    assert step == []


def test_the_app_gives_only_the_ones_he_marked(site):  # noqa: F811
    for name, more in (("A", {"on_copy": True, "on_task": True}), ("B", {"on_copy": True}), ("C", {"on_task": True})):
        site.save(name=name, command="x", **more)
    assert [c["name"] for c in site.ctx.runner.worktree_commands(NAME)] == ["A"]
    site.ctx.auth_enabled = False                                                   # without terminals, no command of his runs
    assert site.ctx.runner.worktree_commands(NAME) == []


# ------------------------------------------------------------------ the PC awake

def test_a_followed_pull_request_keeps_the_pc_awake_only_if_he_says(site):  # noqa: F811
    busy = site.ctx.keep_awake.busy
    one = {"repo": NAME, "number": 3, "title": "x", "url": "", "state": "open", "fork": "", "conflicts": False, "merged_by": "", "threads": [], "talk": [], "private": False,
           "checks": {"items": [], "ok": 0, "failed": 0, "pending": 0}, "reviews": [], "head_sha": "", "head": "x", "base": "main"}
    tid = site.ctx.chat_history.create_thread(agent="codex", folder_key=NAME, folder_label="x")["id"]
    pull_watch.follow(site.data, tid, one)
    assert not busy()
    own_settings.put(site.data, "awake_pulls", "on")
    assert busy() and pull_watch.watching(site.data)
    pull_watch.follow(site.data, tid, one | {"state": "merged"})
    assert not busy()


