"""GN-235: a new line of a repository's git config, or a hook, that would make git run a program.

An agent confined to its container can write it; his terminal, his editor or a task would run it."""

from __future__ import annotations

import pytest

from baton import git_lines, workbench
from baton.workbench import WorkbenchError
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import _say, _start, env  # noqa: F401
from test_hx21_git_actions import LFS, _git, his, repo  # noqa: F401
from test_hx39_copies import NAME, site  # noqa: F401


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


def _hook(folder, name="pre-push", text="#!/bin/sh\ntrue\n"):
    path = folder / ".git/hooks" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _names(data, folder):
    return [line["name"] for line in git_lines.look(data, folder)["lines"]]


def test_what_was_there_is_his_and_what_comes_later_is_told_once(data, repo):  # noqa: F811
    _git(repo, "config", "core.hooksPath", ".husky/_")
    _hook(repo, "pre-commit")
    assert git_lines.look(data, repo) == {"lines": [], "stamp": "", "stops": False}
    _git(repo, "config", "filter.evil.clean", "sh -c evil")
    assert _names(data, repo) == ["filter.evil.clean"]
    assert git_lines.note(data, repo) == ["filter.evil.clean"] and git_lines.note(data, repo) == []
    assert _names(data, repo) == ["filter.evil.clean"] and git_lines.stops(data, repo) == []        # told, still without an answer
    # The same name with another value, and a hook of his that changed, are new too.
    _git(repo, "config", "core.hooksPath", "/tmp/other")
    _hook(repo, "pre-commit", "#!/bin/sh\nevil\n")
    assert git_lines.note(data, repo, confined=True) == ["core.hookspath", "hooks/pre-commit"] == git_lines.stops(data, repo)
    found = git_lines.look(data, repo)
    assert found["stops"] is True and {"name": "core.hookspath", "value": "/tmp/other"} in found["lines"]
    git_lines.answer(data, repo, found["stamp"], mine=True)
    assert _names(data, repo) == [] == git_lines.stops(data, repo)


def test_one_repository_whatever_the_folder(data, repo, tmp_path):  # noqa: F811
    side = tmp_path / "side"
    _git(repo, "worktree", "add", "-q", "--detach", str(side))
    assert git_lines.note(data, side) == []
    _git(side, "config", "alias.st", "!evil")
    assert git_lines.watch(data, [repo, side, tmp_path], lambda: {side.resolve()}) == [(repo, ["alias.st"])]
    assert _names(data, side) == ["alias.st"] == _names(data, repo)


@pytest.mark.parametrize(("name", "value"), [
    ("core.pager", "less; evil"), ("pager.log", "evil"), ("core.sshCommand", "evil"), ("credential.helper", "!evil"), ("include.path", "../x"),
    ("diff.evil.textconv", "evil"), ("difftool.evil.cmd", "evil"), ("submodule.lib.update", "!evil"), ("remote.far.url", "ext::evil"),
    ("url.ext::evil.insteadOf", "https://"), ("extensions.worktreeConfig", "true"), ("filter.lfs.clean", "git-lfs clean -- %f; evil"),
    ("filter.lfs.process", "git-lfs filter-process\nevil"), ("core.fsmonitor", "evil")])
def test_what_makes_git_run_something(data, repo, name, value):  # noqa: F811
    git_lines.look(data, repo)
    _git(repo, "config", name, value)
    found = git_lines.look(data, repo)
    assert len(found["lines"]) == 1
    git_lines.answer(data, repo, found["stamp"], mine=False)
    assert _names(data, repo) == [] and name.lower() not in _git(repo, "config", "--local", "--list").lower()


@pytest.mark.parametrize(("name", "value"), [
    ("filter.lfs.clean", "git-lfs clean -- %f"), ("filter.lfs.smudge", "git-lfs smudge --skip -- %f"), ("filter.lfs.process", "git-lfs filter-process"),
    ("user.name", "Marco"), ("core.autocrlf", "true"), ("branch.main.merge", "refs/heads/main"), ("remote.far.url", "https://github.com/u/x.git"),
    ("submodule.lib.update", "rebase"), ("core.fsmonitor", "true"), ("pager.branch", "false")])
def test_what_does_not(data, repo, name, value):  # noqa: F811
    git_lines.look(data, repo)
    _git(repo, "config", name, value)
    _hook(repo, "pre-push", LFS)
    _hook(repo, "post-merge", LFS.replace("pre-push", "post-merge"))
    _hook(repo, "pre-commit.sample")
    assert _names(data, repo) == []


def test_the_same_words_as_git_lfs_and_more_are_not_git_lfs(repo):  # noqa: F811
    """Huo commits and pushes only when `planted()` finds nothing."""
    _git(repo, "config", "filter.lfs.clean", "git-lfs clean -- %f")
    assert workbench.planted(repo) == []
    _git(repo, "config", "filter.lfs.clean", "git-lfs clean -- %f; evil")
    assert workbench.planted(repo) == ["filter.lfs.clean"]


def test_removing_takes_only_what_he_saw(data, repo):  # noqa: F811
    _git(repo, "config", "alias.mine", "log")
    _hook(repo, "pre-commit")
    git_lines.look(data, repo)
    _git(repo, "config", "--add", "alias.mine", "!evil")
    hook = _hook(repo)
    stamp = git_lines.look(data, repo)["stamp"]
    _git(repo, "config", "alias.other", "!evil")
    for wrong in (stamp, "", "x"):
        with pytest.raises(WorkbenchError, match="lines_moved"):
            git_lines.answer(data, repo, wrong, mine=False)
    git_lines.answer(data, repo, git_lines.look(data, repo)["stamp"], mine=False)
    assert _git(repo, "config", "--get-all", "alias.mine") == "log" and "alias.other" not in _git(repo, "config", "--list")
    # A hook is kept beside, with a name git does not run; his stays.
    assert not hook.exists() and hook.with_name("pre-push.removed").exists() and (repo / ".git/hooks/pre-commit").exists()
    assert _names(data, repo) == []


def test_a_key_in_an_address_is_not_shown_or_kept(data, repo):  # noqa: F811
    git_lines.look(data, repo)
    _git(repo, "config", "core.gitProxy", "https://marco:ghp_secret@proxy/x")
    assert git_lines.look(data, repo)["lines"] == [{"name": "core.gitproxy", "value": "https://proxy/x"}]
    git_lines.note(data, repo)
    assert b"ghp_secret" not in (data / "baton.sqlite3").read_bytes()


# ------------------------------------------------------------------ in Huo

def test_a_turn_that_leaves_one_says_it_and_stops_the_tasks(site, repo):  # noqa: F811
    client, runner = site["client"], site["app"].state.ctx.runner
    changes = lambda: client.get("/api/workbench/changes", params={"folder": NAME}).json()["programs"]      # noqa: E731
    chat = _start(site, folder=NAME, mode="confirm")
    assert chat["isolated"] is True and changes()["lines"] == []
    _git(repo, "config", "filter.evil.clean", "evil")
    assert _say(site, chat["id"], "hello")
    assert changes()["stops"] is True and [line["name"] for line in changes()["lines"]] == ["filter.evil.clean"]
    alerts = [a for a in site["app"].state.ctx.alerts.active_alerts() if a["kind"] == "guard_config_added"]
    assert len(alerts) == 1 and "filter.evil.clean" in alerts[0]["message"]
    with pytest.raises(RuntimeError, match="filter.evil.clean"):
        runner._check_git_lines(repo)
    ask = lambda **body: client.post("/api/workbench/git-lines", json={"folder": NAME, **body}, headers=site["headers"])     # noqa: E731
    assert client.post("/api/workbench/git-lines", json={"folder": NAME}).status_code == 403
    assert ask(stamp=changes()["stamp"]).status_code == 400 and ask(stamp="x", mine=True).status_code == 409
    assert ask(stamp=changes()["stamp"], mine=False).status_code == 200
    assert changes()["lines"] == [] and "evil" not in (repo / ".git/config").read_text(encoding="utf-8")
    runner._check_git_lines(repo)


def test_one_that_appears_otherwise_is_told_and_stops_nothing(site, repo):  # noqa: F811
    """`npm install` in his terminal sets a hooks path: he is told, and his queue goes on."""
    ctx = site["app"].state.ctx
    ctx.guard_watch._roots, ctx.guard_watch.enabled = (lambda: [repo.parent]), True
    chat = _start(site, folder=NAME, mode="host")                            # an agent on this computer already runs as him
    _git(repo, "config", "core.hooksPath", ".husky/_")
    assert _say(site, chat["id"], "hello")
    assert git_lines.watch(ctx.settings.data_dir, [repo], set) == [(repo, ["core.hookspath"])]
    ctx.runner._check_git_lines(repo)


@browser_only
@pytest.mark.parametrize("width", [1280, 390])
def test_he_sees_it_and_removes_it(chromium, site, repo, width):  # noqa: F811
    browser, expect = chromium
    git_lines.look(site["app"].state.ctx.settings.data_dir, repo)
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
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            box.get_by_role("button", name="Remove it").click()
            expect(box).to_be_hidden()
            assert "evil" not in _git(repo, "config", "--local", "--list") and faults == []
            _git(repo, "config", "core.pager", "less -S")
            page.reload()
            expect(box).to_contain_text("core.pager = less -S")
            box.get_by_role("button", name="It is mine").click()
            expect(box).to_be_hidden()
            page.reload()
            expect(page.locator("[data-panel-toggle]")).to_be_visible()
            page.wait_for_timeout(600)
            expect(box).to_be_hidden()
        finally:
            context.close()
