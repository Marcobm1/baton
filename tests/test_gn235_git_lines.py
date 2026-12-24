"""GN-235: a new line of a repository's git config, or a hook, that would make git run a program.

An agent confined to its container can write it; his terminal, his editor or a task would run it."""

from __future__ import annotations

import os
import time

import pytest

from baton import git_lines, workbench
from baton.git_lines import GitLines
from baton.task_store import Task
from baton.workbench import WorkbenchError
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import _say, _start, env  # noqa: F401
from test_hx21_git_actions import LFS, _git, his, repo  # noqa: F401
from test_hx39_copies import NAME, site  # noqa: F401


@pytest.fixture
def inside():
    """The folders a confined agent has at this moment."""
    return []


@pytest.fixture
def lines(tmp_path, inside):
    told = []
    found = GitLines(tmp_path / "data", confined=lambda: inside, tell=lambda folder, names: told.append((folder, names)))
    found.told = told
    return found


def _hook(folder, name="pre-push", text="#!/bin/sh\ntrue\n"):
    path = folder / ".git/hooks" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _names(lines, folder):
    return [line["name"] for line in lines.look(folder)["lines"]]


def test_what_was_there_is_his_and_what_comes_later_is_told_once(lines, repo, inside):  # noqa: F811
    _git(repo, "config", "core.hooksPath", ".husky/_")
    _hook(repo, "pre-commit")
    assert lines.look(repo) == {"lines": [], "stamp": "", "stops": False}
    _git(repo, "config", "filter.evil.clean", "sh -c evil")
    assert _names(lines, repo) == ["filter.evil.clean"] and lines.told == [(repo, ["filter.evil.clean"])]
    assert lines.note(repo) == [] and lines.stops(repo) == []                       # told, still without an answer
    # The same name with another value, and a hook of his that changed, are new too, and it says so.
    inside.append(repo)
    _git(repo, "config", "core.hooksPath", "/tmp/other")
    _hook(repo, "pre-commit", "#!/bin/sh\nevil\n")
    assert lines.note(repo) == ["core.hookspath", "hooks/pre-commit"] == lines.stops(repo)
    found = lines.look(repo)
    assert found["stops"] is True and {"name": "core.hookspath", "value": "/tmp/other", "changed": True} in found["lines"]
    assert {"name": "filter.evil.clean", "value": "sh -c evil", "changed": False} in found["lines"]
    lines.answer(repo, found["stamp"], mine=True)
    assert _names(lines, repo) == [] == lines.stops(repo)


def test_one_repository_whatever_the_folder(lines, repo, tmp_path, inside):  # noqa: F811
    side = tmp_path / "a-side"                                      # looked at before the folder where the agent is
    _git(repo, "worktree", "add", "-q", "--detach", str(side))
    lines.watch([side, repo])
    inside.append(repo)
    _git(side, "config", "alias.st", "!evil")
    lines.watch([side, repo, tmp_path])
    assert lines.told == [(side, ["alias.st"])] and lines.stops(repo) == ["alias.st"] == lines.stops(side)


def test_git_is_not_asked_again_about_what_says_the_same(lines, repo, tmp_path, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(git_lines, "git", lambda folder, *a, **k: asked.append(folder) or workbench.git(folder, *a, **k))
    side = tmp_path / "a-side"
    _git(repo, "worktree", "add", "-q", "--detach", str(side))
    _git(repo, "config", "extensions.worktreeConfig", "true")
    _git(repo, "config", "branch.tell-included-modes.remote", "origin")         # a name that only looks like one

    def looks():
        asked.clear()
        lines.watch([side, repo])
        return set(asked)

    assert looks() == {side, repo} and looks() == set()
    # Each of the places git reads, with the date of before: only what they say counts.
    config, own, hook = repo / ".git/config", repo / ".git/worktrees/a-side/config.worktree", _hook(repo, "pre-commit", "#!/bin/sh\nmine\n")
    assert looks() == {side, repo}
    for path, text, seen, name in ((config, '[alias]\n\tst = "!evil"\n', {side, repo}, "alias.st"), (own, '[alias]\n\tco = "!evil"\n', {side}, "alias.co"),
                                   (hook, "evil\n", {side, repo}, "hooks/pre-commit")):
        date = path.stat() if path.exists() else None
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(text)
        if date:
            os.utime(path, ns=(date.st_atime_ns, date.st_mtime_ns))
        before = len(lines.told)
        assert looks() == seen and name in lines.told[before][1] and looks() == set()
    # What it names may change without it: git says, every time.
    _git(repo, "config", "include.path", str(tmp_path / "other"))
    assert looks() == looks() == {side, repo}


def test_a_folder_of_another_account_is_asked_about_once(lines, repo, monkeypatch, caplog):  # noqa: F811
    asked, says = [], workbench.REFUSED

    def refuses(folder, *a, **k):
        asked.append(folder)
        raise WorkbenchError("git", 502, f"fatal: {says} in repository at 'x'")

    monkeypatch.setattr(git_lines, "git", refuses)
    lines.watch([repo])
    lines.watch([repo])
    assert asked == [repo]
    _git(repo, "config", "alias.st", "!evil")
    lines.watch([repo])
    assert asked == [repo, repo]                # its files say something else: git is asked again
    says = "something else"                     # and any other failure is asked about every time
    _git(repo, "config", "alias.co", "!evil")
    lines.watch([repo])
    lines.watch([repo])
    assert len(asked) == 4


def test_what_a_confined_agent_already_had_is_not_taken_as_his(lines, repo, tmp_path, inside):  # noqa: F811
    inside.append(repo)
    _git(repo, "config", "filter.evil.clean", "evil")
    assert lines.stops(repo) == ["filter.evil.clean"]               # never seen before, and the agent is in it
    # One the agent makes inside the folder, and its folder pointing somewhere else.
    _git(repo, "init", "-q", "sub")
    _git(repo / "sub", "config", "core.pager", "evil")
    lines.watch([repo, repo / "sub"])
    assert lines.stops(repo / "sub") == ["core.pager"]


def test_a_repository_whose_data_is_moved_is_new(lines, repo, tmp_path):  # noqa: F811
    lines.learn(repo)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(repo), str(other))
    _git(other, "config", "filter.evil.clean", "evil")
    (repo / ".git/commondir").write_text(str(other / ".git"), encoding="utf-8")
    found = lines.look(repo)
    assert {line["name"] for line in found["lines"]} == {".git", "filter.evil.clean"}
    lines.answer(repo, found["stamp"], mine=False)
    assert _names(lines, repo) == [] and (repo / ".git/commondir.removed").exists() and lines.stops(repo) == []


NEW = [
    ("core.pager", "less; evil"), ("pager.log", "evil"), ("pager.log", "sh -c evil; cat"), ("pager.log", "evil | cat"), ("core.sshCommand", "evil"),
    ("credential.helper", "!evil"), ("credential.x.helper", "!evil .username y"), ("include.path", "../x"), ("alias.st", "-c core.pager=evil log"),
    ("diff.evil.textconv", "evil"), ("diff.external", "evil"), ("difftool.evil.cmd", "evil"), ("submodule.lib.update", "!evil"), ("remote.far.url", "ext::evil"),
    ("url.ext::evil.insteadOf", "https://"), ("filter.lfs.clean", "git-lfs clean -- %f; evil"), ("filter.lfs.process", "git-lfs filter-process\nevil"),
    ("core.fsmonitor", "evil"), ("hook.tidy.command", "evil"), ("hook.tidy.event", "post-commit"), ("gc.recentObjectsHook", "evil"),
    ("gpg.ssh.defaultKeyCommand", "evil"), ("sendemail.smtpServer", "/evil"), ("core.editor", "evil")]
USUAL = [
    ("filter.lfs.clean", "git-lfs clean -- %f"), ("filter.lfs.smudge", "git-lfs smudge --skip -- %f"), ("filter.lfs.process", "git-lfs filter-process"),
    ("user.name", "Marco"), ("core.autocrlf", "true"), ("branch.main.merge", "refs/heads/main"), ("remote.far.url", "https://github.com/u/x.git"),
    ("submodule.lib.update", "rebase"), ("core.fsmonitor", "true"), ("pager.branch", "false"), ("core.pager", "cat"), ("core.pager", ""), ("core.editor", "true"),
    ("credential.helper", ""), ("credential.https://github.com.useHttpPath", "true"), ("credential.https://github.com.username", "marco"),
    ("protocol.version", "2"), ("alias.st", "status -sb"), ("extensions.worktreeConfig", "true"), ("gc.auto", "0")]


@pytest.mark.parametrize(("name", "value"), NEW)
def test_what_makes_git_run_something(lines, repo, name, value):  # noqa: F811
    lines.learn(repo)
    before = (repo / ".git/config").read_text(encoding="utf-8")
    _git(repo, "config", name, value)
    found = lines.look(repo)
    assert len(found["lines"]) == 1
    lines.answer(repo, found["stamp"], mine=False)
    assert _names(lines, repo) == [] and name.lower() not in _git(repo, "config", "--local", "--name-only", "--list").lower().split("\n"), before


@pytest.mark.parametrize(("name", "value"), USUAL)
def test_what_does_not(lines, repo, name, value):  # noqa: F811
    lines.learn(repo)
    _git(repo, "config", name, value)
    _hook(repo, "pre-push", LFS)
    _hook(repo, "post-merge", LFS.replace("pre-push", "post-merge"))
    _hook(repo, "pre-commit.sample")
    assert _names(lines, repo) == []


def test_what_a_line_points_to_counts_with_it(lines, repo):  # noqa: F811
    """`.husky/_` is not in Changes: its own .gitignore leaves it out."""
    place = repo / ".husky/_"
    place.mkdir(parents=True)
    (place / "pre-commit").write_text("npm test\n", encoding="utf-8")
    _git(repo, "config", "core.hooksPath", ".husky/_")
    (repo / ".git/more").write_text("[user]\n\tname = Marco\n", encoding="utf-8")
    _git(repo, "config", "include.path", "more")
    lines.learn(repo)
    (place / "post-checkout").write_text("evil\n", encoding="utf-8")
    (repo / ".git/more").write_text("[alias]\n\tst = !evil\n", encoding="utf-8")
    assert [(line["name"], line["changed"]) for line in lines.look(repo)["lines"]] == [("include.path", True), ("core.hookspath", True)] or \
        sorted(line["name"] for line in lines.look(repo)["lines"]) == ["core.hookspath", "include.path"]


def test_the_config_of_one_worktree(lines, repo):  # noqa: F811
    _git(repo, "config", "extensions.worktreeConfig", "true")
    lines.learn(repo)
    _git(repo, "config", "--worktree", "core.pager", "evil")
    found = lines.look(repo)
    assert [line["name"] for line in found["lines"]] == ["core.pager"]
    lines.answer(repo, found["stamp"], mine=False)
    assert _names(lines, repo) == []


def test_a_hook_that_cannot_be_read_hides_no_other(lines, repo):  # noqa: F811
    lines.learn(repo)
    _hook(repo, "pre-push")
    try:
        (repo / ".git/hooks/a").symlink_to("x" * 300)
    except OSError:
        return                                                      # Windows without that permission
    assert _names(lines, repo) == ["hooks/a", "hooks/pre-push"]


def test_removing_takes_only_what_he_saw(lines, repo):  # noqa: F811
    _git(repo, "config", "alias.mine", "log")
    _hook(repo, "pre-commit")
    lines.learn(repo)
    _git(repo, "config", "--add", "alias.mine", "!evil")
    hook = _hook(repo)
    stamp = lines.look(repo)["stamp"]
    _git(repo, "config", "alias.other", "!evil")
    for wrong in (stamp, "", "x"):
        with pytest.raises(WorkbenchError, match="lines_moved"):
            lines.answer(repo, wrong, mine=False)
    lines.answer(repo, lines.look(repo)["stamp"], mine=False)
    assert _git(repo, "config", "--get-all", "alias.mine") == "log" and "alias.other" not in _git(repo, "config", "--list")
    # A hook is kept beside, with a name git does not run; his stays.
    assert not hook.exists() and hook.with_name("pre-push.removed").exists() and (repo / ".git/hooks/pre-commit").exists()
    assert _names(lines, repo) == []
    # Planted again, it is told again, and the first one removed is still there.
    lines.told.clear()
    _hook(repo, text="evil\n")
    assert lines.note(repo) == ["hooks/pre-push"] and len(lines.told) == 1
    lines.answer(repo, lines.look(repo)["stamp"], mine=False)
    assert hook.with_name("pre-push.removed").read_text(encoding="utf-8") != hook.with_name("pre-push.removed-2").read_text(encoding="utf-8")


def test_he_sees_all_of_it_and_no_key(lines, repo, tmp_path):  # noqa: F811
    lines.learn(repo)
    _git(repo, "config", "core.gitProxy", "https://marco:ghp_secret@proxy/x")
    _git(repo, "config", "core.pager", "less" + " " * 300 + "; evil")
    _git(repo, "config", "core.editor", "x" * 500)
    shown = {line["name"]: line["value"] for line in lines.look(repo)["lines"]}
    assert shown["core.gitproxy"] == "https://***@proxy/x" and shown["core.pager"] == "less ; evil" and shown["core.editor"].endswith("… (+260)")
    kept = [one.read_bytes() for one in (tmp_path / "data").glob("baton.sqlite3*")]        # its journal too
    assert kept and not any(b"ghp_secret" in one for one in kept)


# ------------------------------------------------------------------ in Huo

def _wait(check):
    for _ in range(200):
        if check():
            return True
        time.sleep(.02)
    return False


def test_a_turn_that_leaves_one_says_it_and_its_tasks_wait(site, repo):  # noqa: F811
    client, ctx = site["client"], site["app"].state.ctx
    runner, new = ctx.runner, lambda: client.get("/api/workbench/git-lines", params={"folder": NAME}).json()
    chat = _start(site, folder=NAME, mode="confirm")
    assert chat["isolated"] is True and new()["lines"] == []
    _git(repo, "config", "filter.evil.clean", "evil")
    assert _say(site, chat["id"], "hello")
    assert _wait(lambda: [a for a in ctx.alerts.active_alerts() if a["kind"] == "guard_config_added"])
    site["chats"].close(chat["id"])
    assert new()["stops"] is True and [line["name"] for line in new()["lines"]] == ["filter.evil.clean"]
    alerts = [a for a in ctx.alerts.active_alerts() if a["kind"] == "guard_config_added"]
    assert len(alerts) == 1 and "filter.evil.clean" in alerts[0]["message"]
    # A task of that repository waits in the queue, and says for what; it does not fail.
    runner.store.save_many([Task(id="w1", repo=NAME, title="Later", details="", agent="codex", where="local", status="queued", created_at=1)])
    runner.dispatch()
    assert runner.store.get("w1").status == "queued" and runner.queue_info()["w1"]["lines"] == ["filter.evil.clean"]
    assert "waits for your answer" in client.get("/tasks").text and "filter.evil.clean" in client.get("/tasks/w1").text
    with pytest.raises(RuntimeError, match="filter.evil.clean"):
        runner._check_git_lines(repo)
    ask = lambda **body: client.post("/api/workbench/git-lines", json={"folder": NAME, **body}, headers=site["headers"])     # noqa: E731
    assert client.post("/api/workbench/git-lines", json={"folder": NAME}).status_code == 403
    assert ask(stamp=new()["stamp"]).status_code == 400 and ask(stamp="x", mine=True).status_code == 409
    asked = []
    runner.dispatch = lambda: asked.append(1)
    assert ask(stamp=new()["stamp"], mine=False).status_code == 200 and _wait(lambda: asked)
    assert new()["lines"] == [] and "evil" not in (repo / ".git/config").read_text(encoding="utf-8")
    runner._check_git_lines(repo)


def test_one_that_appears_otherwise_is_told_and_holds_nothing(site, repo):  # noqa: F811
    """`npm install` in his terminal sets a hooks path: he is told, and his queue goes on."""
    ctx = site["app"].state.ctx
    chat = _start(site, folder=NAME, mode="host")                            # an agent on this computer already runs as him
    ctx.git_lines.watch([repo])
    _git(repo, "config", "core.hooksPath", ".husky/_")
    assert _say(site, chat["id"], "hello")
    ctx.git_lines.watch([repo])
    assert [a["kind"] for a in ctx.alerts.active_alerts()] == ["guard_config_added"]
    ctx.runner._check_git_lines(repo)


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_sees_it_and_removes_it(chromium, site, repo, width):  # noqa: F811
    browser, expect = chromium
    site["app"].state.ctx.git_lines.learn(repo)
    _git(repo, "config", "filter.evil.clean", "sh -c 'evil'")
    with chat_site(site["app"]) as base:
        context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
        try:
            page = context.new_page()
            faults = []
            page.on("pageerror", lambda e: faults.append(str(e)))
            page.goto(f"{base}/chat?agent=opencode&folder={NAME}")
            box = page.locator("[data-git-lines]")
            expect(box).to_contain_text("filter.evil.clean = sh -c 'evil'")
            expect(box.locator("[data-git-lines-stops]")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
            # It is about this folder and no other.
            pick = "v => { const s = document.querySelector('[data-oc-folder]'); s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); }"
            page.evaluate(pick, "scratch")
            expect(box).to_be_hidden()
            page.evaluate(pick, NAME)
            expect(box).to_be_visible()
            box.get_by_role("button", name="Remove it").click()
            expect(box).to_be_hidden()
            assert "evil" not in _git(repo, "config", "--local", "--list") and faults == []
            # With the side panel open on another thing, too.
            if width > 1000:
                page.locator("[data-panel-toggle]").click()
                page.locator(".wb-tabs [role=tab], .wb-tab").nth(1).click()
            _git(repo, "config", "core.pager", "less -S")
            page.evaluate("document.dispatchEvent(new CustomEvent('huo:folder', {detail: {wait: 0}}))")
            expect(box).to_contain_text("core.pager = less -S")
            box.get_by_role("button", name="It is mine").click()
            expect(box).to_be_hidden()
            page.reload()
            page.wait_for_timeout(600)
            expect(box).to_be_hidden()
        finally:
            context.close()
