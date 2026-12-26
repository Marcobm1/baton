"""HX-21: commit, push, pull and pull request from the chat's side panel."""

from __future__ import annotations

import os
import subprocess

import pytest

from baton import commit_writer, git_actions, workbench
from baton.commit_writer import Writer
from baton.git_actions import Actions
from baton.plain_report import QueueEntry, RewriteError
from baton.workbench import WorkbenchError
from test_chat_layout_browser import chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import env  # noqa: F401

LFS = ('#!/bin/sh\ncommand -v git-lfs >/dev/null 2>&1 || { echo >&2 "\\nThis repository is configured for Git LFS '
       'but \'git-lfs\' was not found on your path.\\n"; exit 2; }\ngit lfs pre-push "$@"\n')


def _git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout.strip()


@pytest.fixture
def his(tmp_path, monkeypatch):
    """His own Git config, away from this computer's."""
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tname = t\n\temail = t@t\n[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return config


def _clone(tmp_path, folder):
    hub = tmp_path / "hub.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(hub))
    folder.mkdir(exist_ok=True)
    _git(folder, "init", "-q", "-b", "main")
    (folder / "app.py").write_text("one\n", encoding="utf-8")
    (folder / "old.txt").write_text("bye\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", "start")
    _git(folder, "remote", "add", "origin", str(hub))
    _git(folder, "push", "-q", "-u", "origin", "main")
    _git(folder, "remote", "set-head", "origin", "main")
    return hub


@pytest.fixture
def repo(tmp_path, his):
    folder = tmp_path / "repo"
    _clone(tmp_path, folder)
    return folder


def _edit(repo):
    (repo / "app.py").write_text("two\n", encoding="utf-8")
    (repo / "old.txt").unlink()
    (repo / "ñu [1].md").write_text("a\n", encoding="utf-8")


def _run(folder, action, paths=(), message="Say two", branch=False, key="scratch", **kw):
    calls = {"write_message": lambda f, p: "Written by Huo", "open_pull": lambda f: {"url": "u"}, **kw}
    return Actions().run(folder, key, action, paths=list(paths), message=message, branch=branch, **calls)


def _why(folder, action, *a, **kw):
    done = _run(folder, action, *a, **kw)
    return done["error"].key


# ------------------------------------------------------------------ what comes next

def test_the_button_says_what_comes_next(repo):
    offer = lambda pull=None, **kw: git_actions.offer({**git_actions.state(repo), **kw}, pull)  # noqa: E731
    assert offer() == {"main": "", "why": "clean", "can": []}
    _edit(repo)
    assert offer()["can"] == ["commit", "commit_push"] and offer()["main"] == "commit_push"
    on = {"is_main": False, "branch": "work", "repo": "o/r"}
    assert offer(**on)["main"] == "commit_push_pr"
    assert offer({"number": 3}, **on)["main"] == "commit_push"                   # it is open already
    assert offer(**on, origin=False)["can"] == ["commit"]
    assert offer(**on, behind=2)["main"] == "commit" and "commit_push" not in offer(**on, behind=2)["can"]
    clean = {**on, "changed": False}
    assert offer(**clean, sent=True, ahead=1, own=1)["main"] == "push_pr"
    assert offer({"number": 3}, **clean, sent=True, ahead=1, own=1)["main"] == "push"
    assert offer(**clean, sent=True, own=1)["main"] == "pr"
    assert offer(**clean, sent=False, own=1)["main"] == "push_pr"
    assert offer(**clean, sent=True, behind=1)["main"] == "pull"
    assert offer(**clean, sent=True, behind=1, ahead=1)["why"] == "diverged"
    assert offer(branch="")["why"] == "detached" and offer(stopped=True)["why"] == "stopped"


def test_the_state_counts_against_github(repo, tmp_path):
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(tmp_path / "hub.git"), str(other))
    (other / "x").write_text("x", encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "x")
    _git(other, "push", "-q")
    assert git_actions.state(repo)["behind"] == 0
    git_actions.fetch(repo)
    found = git_actions.state(repo)
    assert (found["behind"], found["ahead"], found["is_main"], found["sent"]) == (1, 0, True, True)
    # A branch made from origin/main "tracks" it, but was never sent.
    _git(repo, "switch", "-qc", "work", "origin/main")
    (repo / "y").write_text("y", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "y")
    found = git_actions.state(repo)
    assert (found["sent"], found["ahead"], found["own"], found["behind"]) == (False, 1, 1, 0)


# ------------------------------------------------------------------ the actions

def test_a_commit_takes_the_chosen_files_and_nothing_else(repo):
    _edit(repo)
    (repo / "later.txt").write_text("later\n", encoding="utf-8")
    _git(repo, "add", "later.txt")                                     # staged, but not chosen
    done = _run(repo, "commit", ["app.py", "old.txt", "ñu [1].md"], "Say two\n\n# kept")
    assert done["done"] == ["commit"] and done["subject"] == "Say two"
    assert _git(repo, "-c", "core.quotepath=off", "show", "--format=%B", "--name-status", "HEAD").splitlines() == [
        "Say two", "", "# kept", "", "", "M\tapp.py", "D\told.txt", "A\tñu [1].md"]
    assert _git(repo, "status", "--porcelain") == "A  later.txt"


def test_commit_push_and_pull_request_on_a_new_branch(repo, tmp_path):
    _edit(repo)
    done = _run(repo, "commit_push_pr", ["app.py"], "", branch=True)
    assert done == {"done": ["branch", "commit", "push", "pr"], "branch": "feature/written-by-huo",
                    "commit": _git(repo, "rev-parse", "--short", "HEAD"), "subject": "Written by Huo", "url": "u"}
    hub = tmp_path / "hub.git"
    assert _git(hub, "rev-parse", "feature/written-by-huo") == _git(repo, "rev-parse", "HEAD")
    assert _git(hub, "rev-parse", "main") == _git(repo, "rev-parse", "main")                # main did not move
    assert git_actions.new_branch(repo, "Written by Huo!") == "feature/written-by-huo-2"


def test_a_push_never_forces_and_a_pull_only_goes_forward(repo, tmp_path):
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(tmp_path / "hub.git"), str(other))
    (other / "x").write_text("x", encoding="utf-8")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "x")
    _git(other, "push", "-q")
    _edit(repo)
    done = _run(repo, "commit_push", ["app.py"])
    assert done["done"] == ["commit"] and done["error"].key == "moved_on"      # the commit is there, and it is said
    assert git_actions.state(repo)["behind"] == 1                              # and now it knows why
    assert _why(repo, "pull") == "ff_only"
    _git(repo, "reset", "-q", "--hard", "HEAD~1")
    assert _run(repo, "pull")["done"] == ["pull"] and (repo / "x").exists()


def test_a_number_in_the_clone_path_is_not_a_login_failure():
    for folder in ("project-4037", "403"):
        detail = f"Cloning into 'work/{folder}/atlas'...\nfatal: transport 'file' not allowed"
        message = git_actions.refused(WorkbenchError("git", 502, detail))
        assert message.key == "git" and "'file' not allowed" in message.detail
    for detail in ("The requested URL returned error: 403", "HTTP/2 403", "403 Forbidden", "Authentication failed"):
        assert git_actions.refused(WorkbenchError("git", 502, detail)).key == "login"


def test_what_stops_an_action(repo, tmp_path):
    _edit(repo)
    assert _why(repo, "commit") == "no_files"
    (repo / ".env").write_text("K=1\n", encoding="utf-8")
    assert _why(repo, "commit", [".env"]) == "secret_files" and ".env" not in git_actions.every_file(repo)
    assert _why(repo, "commit", ["../x"]) == "path"
    assert _why(repo, "push", key="o/r") == "other_origin"                     # Huo knows this clone as o/r
    (repo / ".git/MERGE_HEAD").write_text(_git(repo, "rev-parse", "HEAD"), encoding="utf-8")
    assert _why(repo, "commit", ["app.py"]) == "stopped"
    (repo / ".git/MERGE_HEAD").unlink()
    lock = repo / ".git/index.lock"
    lock.write_text("", encoding="utf-8")
    assert _why(repo, "commit", ["app.py"]) == "locked"
    lock.unlink()
    busy = Actions()
    busy._doing[str(repo)] = "push"
    with pytest.raises(WorkbenchError, match="working"):
        busy.run(repo, "scratch", "commit", paths=["app.py"], message="m", branch=False, write_message=None, open_pull=None)


@pytest.mark.parametrize("key,value", [
    ("filter.x.clean", "evil"), ("core.hooksPath", "hooks"), ("extensions.worktreeConfig", "true"),
    ("http.proxy", "http://evil"), ("http.https://github.com/.sslVerify", "false"),
    ("remote.origin.pushurl", "https://evil/x.git"), ("credential.helper", "evil"), ("core.sshCommand", "evil")])
def test_a_repository_that_would_run_or_send_something_is_refused(repo, key, value):
    """An agent can write .git/config; the push carries the owner's GitHub login."""
    _edit(repo)
    _git(repo, "config", key, value)
    assert _why(repo, "commit_push", ["app.py"]) == "planted"
    assert _git(repo, "log", "-1", "--format=%s") == "start"                   # refused before the commit


@pytest.mark.skipif(os.name == "nt", reason="a POSIX hook")
def test_the_push_goes_through_his_own_hook_and_no_other(repo, tmp_path, his):
    mark, hooks = tmp_path / "ran", tmp_path / "hooks"
    hooks.mkdir()
    guard = hooks / "pre-push"
    guard.write_text("#!/bin/sh\necho 'agent-guard: push BLOCKED' >&2\nexit 1\n", encoding="utf-8")
    guard.chmod(0o755)
    _git(repo, "config", "--global", "core.hooksPath", str(hooks))
    _edit(repo)
    local = repo / ".git/hooks/pre-commit"
    local.parent.mkdir(exist_ok=True)
    local.write_text(f"#!/bin/sh\ntouch '{mark}'\n", encoding="utf-8")
    local.chmod(0o755)
    done = _run(repo, "commit_push", ["app.py"])
    assert done["done"] == ["commit"] and done["error"].key == "guard" and not mark.exists()
    # agent-guard hands over to the repository's pre-push: only Git LFS's may be there.
    push = local.with_name("pre-push")
    push.write_text(LFS, encoding="utf-8")
    assert git_actions._local_push_hook(repo) == "lfs"
    push.write_text(LFS + f"touch '{mark}'\n", encoding="utf-8")
    assert _why(repo, "push") == "planted" and not mark.exists()


# ------------------------------------------------------------------ the words

def test_the_message_comes_from_a_small_model_that_sees_no_keys(repo):
    _edit(repo)
    (repo / ".env").write_text("K=secret-in-env\n", encoding="utf-8")
    (repo / "app.py").write_text('token = "ghp_' + "a1B2" * 9 + '"\n', encoding="utf-8")
    seen = []

    def runner(entry, material, *, instructions, **kw):
        seen.append((entry.model, material, instructions("<report>")))
        if entry.model == "one":
            raise RewriteError("no")
        return "```\nSay two.\n\n- from C:\\Users\\me\\x\n```"

    queue = [QueueEntry("codex", m) for m in ("low", "one", "two")]
    writer = Writer(lambda: queue, lambda e: "quota" if e.model == "low" else "", runner)
    assert writer.message(repo, ["app.py", ".env"]) == "Say two\n\n- from [local path]"
    assert [m for m, _, _ in seen] == ["one", "two"]
    assert "ghp_" not in seen[0][1] and "secret-in-env" not in seen[0][1] and "start" in seen[0][1]
    assert "ñu" not in seen[0][1] and "at most 72" in seen[0][2]               # only what he chose


def test_without_a_model_the_message_says_what_is_certain(repo):
    _edit(repo)
    writer = Writer(lambda: [], lambda e: "")
    assert writer.message(repo, ["old.txt"]) == "Delete old.txt"
    assert writer.message(repo, ["old.txt", "app.py"]).splitlines()[0] == "Update 2 files"
    _git(repo, "switch", "-qc", "work")
    _run(repo, "commit", ["app.py"], "One\n\nwhy")
    assert writer.pull(repo, "main") == ("One", "why")
    _run(repo, "commit", ["old.txt"], "Two")
    assert writer.pull(repo, "main") == ("Two", "- One\n- Two")
    assert commit_writer.TRIES * commit_writer.TIMEOUT <= 90


# ------------------------------------------------------------------ routes and page

@pytest.fixture
def scratch(env, tmp_path, his):  # noqa: F811
    _clone(tmp_path, env["scratch"])
    _edit(env["scratch"])
    (env["scratch"] / ".env").write_text("K=1\n", encoding="utf-8")
    return env["scratch"]


def test_the_routes_need_his_click_and_open_the_pull_request(env, scratch, monkeypatch):  # noqa: F811
    client, hub, opened = env["client"], env["app"].state.ctx.hub, []
    body = {"folder": "scratch", "action": "commit_push_pr", "paths": ["app.py"], "message": "", "branch": True}
    assert client.post("/api/workbench/git", json=body).status_code == 403
    monkeypatch.setattr(git_actions, "_remote_repo", lambda url: "o/r")
    monkeypatch.setattr(hub, "default_branch", lambda repo: "main")
    monkeypatch.setattr(hub, "open_pull", lambda *a, **kw: opened.append((a, kw)) or {"url": "https://github.com/o/r/pull/7", "draft": kw["draft"]})

    async def pulls(repo):
        return [{"number": 7, "head": "feature/update-app-py", "fork": False}] if opened else []

    monkeypatch.setattr(hub, "open_pulls", pulls)
    assert client.get("/api/workbench/git", params={"folder": "scratch"}).json()["next"] == "commit_push"
    done = client.post("/api/workbench/git", json=body, headers=env["headers"]).json()
    assert done["done"] == ["branch", "commit", "push", "pr"] and done["url"].endswith("/7")
    assert opened == [(("o/r", "feature/update-app-py", "main", "Update app.py", ""), {"draft": False})]
    assert done["state"]["pull"]["number"] == 7 and done["state"]["next"] == "commit_push"
    # What was done before a failure is said with it.
    bad = client.post("/api/workbench/git", json={**body, "action": "commit", "branch": False, "paths": [".env"]},
                      headers=env["headers"])
    assert bad.status_code == 403 and bad.json()["done"] == [] and "keys" in bad.json()["detail"]
    assert client.post("/api/workbench/git", json={"folder": "scratch", "action": "gc"}, headers=env["headers"]).status_code == 400


@browser_only
@pytest.mark.parametrize("width", [390, 1440])
def test_the_button_commits_what_he_ticks(chromium, env, scratch, tmp_path, width):  # noqa: F811
    from test_chat_layout_browser import chat_site
    browser, expect = chromium
    with chat_site(env["app"]) as base:
        page = browser.new_page(viewport={"width": width, "height": 820})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            assert page.goto(base + "/chat?agent=opencode").ok
            page.locator("[data-oc-folder]").evaluate("e => { e.value = 'scratch'; e.dispatchEvent(new Event('change')); }")
            page.locator("[data-panel-toggle]").click()
            page.get_by_role("button", name="Commit & push", exact=True).click()
            dialog = page.get_by_role("dialog", name="Commit changes")
            expect(dialog.get_by_text("main is the main branch.")).to_be_visible()
            expect(dialog.get_by_label(".env")).to_be_disabled()
            expect(dialog.get_by_text("3 files", exact=True)).to_be_visible()
            dialog.get_by_label("old.txt").uncheck()
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            dialog.get_by_label("Commit message").fill("Say two")
            dialog.get_by_role("button", name="Commit & push").click()
            expect(page.locator("[data-notify]")).to_contain_text("Pushed. Say two")
            expect(page.locator(".wb-file")).to_have_count(2)
            assert _git(tmp_path / "hub.git", "log", "-1", "--format=%s", "main") == "Say two"
            assert workbench.changes(scratch)["count"] == 2
            # The rest of the actions are in the menu.
            page.get_by_label("More Git actions").click()
            page.get_by_role("button", name="Commit", exact=True).click()
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            assert not errors
        finally:
            page.close()
