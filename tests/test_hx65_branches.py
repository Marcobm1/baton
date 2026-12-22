"""HX-65: the branches of a folder, its commits, any earlier turn, another base, and a copy from a branch."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from baton import branches, chat_copies, git_actions, workbench
from baton.checkpoints import Checkpoints
from baton.git_actions import Actions
from baton.workbench import WorkbenchError
from test_agents_phase2 import _wait
from test_chat_layout_browser import chat_site, chromium, pytestmark as browser_only  # noqa: F401
from test_chat_mode_switch import _start, env  # noqa: F401
from test_hx21_git_actions import _git, his, repo  # noqa: F401
from test_hx22_go_back import Turns, write
from test_hx39_copies import NAME, site  # noqa: F401


def _commit(folder, name="new.txt", text="x\n", said="", who=""):
    write(folder, name, text)
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", said or name, *(["--author", f"{who} <a@b>"] if who else []))
    return _git(folder, "rev-parse", "HEAD")


def _branch(folder, name, *files, back="main"):
    _git(folder, "switch", "-qc", name)
    for file in files:
        _commit(folder, file)
    _git(folder, "switch", "-q", back)


def _act(folder, action, **kw):
    return branches.act(Actions(), folder, action, **kw)


def _why(folder, action, **kw):
    with pytest.raises(WorkbenchError) as error:
        _act(folder, action, **kw)
    return error.value.key


def _rows(folder, *a, **kw):
    return {row["name"]: row for row in branches.every(folder, *a, **kw)["items"]}


# ------------------------------------------------------------------ the list

def test_the_list_says_where_each_branch_is(repo, tmp_path):  # noqa: F811
    _branch(repo, "feature/one", "one.txt", "two.txt")
    _git(repo, "push", "-q", "origin", "feature/one~1:refs/heads/feature/one", "main:refs/heads/only-there")
    _git(repo, "branch", "old")
    _branch(repo, "held", "held.txt")
    _git(repo, "worktree", "add", "-q", str(tmp_path / "task"), "held")
    found = branches.every(repo)
    names = [row["name"] for row in found["items"]]
    assert names[0] == "main" and names[-1] == "origin/only-there" and set(names) == {"main", "feature/one", "held", "old", "origin/only-there"}
    assert (found["current"], found["default"], found["origin"], found["more"], found["here"]) == ("main", "main", True, 0, "")
    rows = _rows(repo)
    assert rows["main"]["current"] and rows["main"]["default"] and not rows["main"]["merged"] and rows["main"]["at"] > 1_600_000_000
    assert (rows["feature/one"]["ahead"], rows["feature/one"]["behind"], rows["feature/one"]["merged"]) == (1, 0, False)
    assert rows["old"]["merged"] and not rows["old"]["sent"] and rows["held"]["held"] and rows["origin/only-there"]["remote"]
    # GitHub's version of one of his is another place to start from or to compare with.
    assert "origin/feature/one" in _rows(repo, both=True) and "origin/main" not in _rows(repo, both=True)
    assert list(_rows(repo, "ONE feat")) == ["feature/one"] and branches.every(repo, limit=2)["more"] == 3
    sha = _git(repo, "rev-parse", "feature/one")
    assert branches.every(repo, sha[:9])["commit"]["ref"] == sha and branches.every(repo, "deadbeef")["commit"] is None
    with pytest.raises(WorkbenchError, match="no_git"):
        branches.every(tmp_path)


# ------------------------------------------------------------------ switch

def test_changes_come_along_and_nothing_is_written_over(repo):  # noqa: F811
    _git(repo, "switch", "-qc", "work")
    _commit(repo, "app.py", "theirs\n")
    _commit(repo, "extra.txt", "theirs\n")
    _commit(repo, ".env", "THEIRS=1\n")
    _git(repo, "switch", "-q", "main")
    write(repo, "mine.txt", "mine\n")
    assert _act(repo, "switch", ref="refs/heads/work") == {"branch": "work", "carried": 1}
    _act(repo, "switch", ref="refs/heads/main")
    write(repo, "app.py", "mine\n")
    with pytest.raises(WorkbenchError) as error:
        _act(repo, "switch", ref="refs/heads/work")
    assert (error.value.key, error.value.detail) == ("in_the_way", "app.py")
    _git(repo, "checkout", "-q", "--", "app.py")
    write(repo, "extra.txt", "mine\n")                         # new here, and the other branch has one
    assert _why(repo, "switch", ref="refs/heads/work") == "in_the_way"
    (repo / "extra.txt").unlink()
    # git alone writes over a file it ignores without a word: the keys of a `.env`.
    (repo / ".git/info/exclude").write_text(".env\n", encoding="utf-8")
    write(repo, ".env", "MINE=1\n")
    assert _why(repo, "switch", ref="refs/heads/work") == "in_the_way"
    assert (repo / ".env").read_text(encoding="utf-8") == "MINE=1\n" and workbench.branch(repo) == "main"


def test_a_branch_of_github_gets_one_here_that_follows_it(repo):  # noqa: F811
    _branch(repo, "theirs", "t.txt")
    _git(repo, "push", "-q", "origin", "theirs")
    _git(repo, "branch", "-qD", "theirs")
    _git(repo, "tag", "theirs")                                # a tag of the same name is not it
    assert _act(repo, "switch", ref="refs/remotes/origin/theirs")["branch"] == "theirs"
    assert (repo / "t.txt").exists() and _git(repo, "symbolic-ref", "HEAD") == "refs/heads/theirs"
    assert _git(repo, "config", "branch.theirs.merge") == "refs/heads/theirs"
    _act(repo, "switch", ref="refs/heads/main")
    assert _act(repo, "switch", ref="refs/remotes/origin/theirs")["branch"] == "theirs"       # his own, already there


def test_it_stays_when_leaving_would_lose_something(repo, tmp_path):  # noqa: F811
    _branch(repo, "work", "w.txt")
    _git(repo, "switch", "-q", "--detach")
    loose = _commit(repo, "loose.txt")
    assert _why(repo, "switch", ref="refs/heads/work") == "loose" == _why(repo, "create", name="x", ref="refs/heads/work")
    assert branches.every(repo)["here"] == loose[:8]
    assert _act(repo, "create", name="found")["branch"] == "found" and _git(repo, "rev-parse", "found") == loose      # the way out
    _git(repo, "worktree", "add", "-q", str(tmp_path / "task"), "work")
    assert _why(repo, "switch", ref="refs/heads/work") == "held"
    (repo / ".git/MERGE_HEAD").write_text(loose + "\n", encoding="utf-8")
    assert _why(repo, "switch", ref="refs/heads/main") == "stopped"


def test_nothing_of_the_repository_runs(repo, tmp_path):  # noqa: F811
    _branch(repo, "work", "w.txt")
    ran = tmp_path / "ran"
    for name in ("post-checkout", "reference-transaction"):
        hook = repo / ".git/hooks" / name
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\necho {name} >> '{ran}'\n", encoding="utf-8")
        hook.chmod(0o755)
    _act(repo, "switch", ref="refs/heads/work")
    _act(repo, "create", name="more", ref="refs/heads/main")
    _act(repo, "delete", name="more") if workbench.branch(repo) != "more" else _act(repo, "switch", ref="refs/heads/main")
    _act(repo, "delete", name="more")
    assert not ran.exists()
    write(repo, ".gitattributes", "*.txt filter=x\n")
    _git(repo, "config", "filter.x.smudge", f"tee -a '{ran}'")
    for action, asked in (("switch", {"ref": "refs/heads/work"}), ("create", {"name": "b"}), ("delete", {"name": "work"})):
        assert _why(repo, action, **asked) == "planted"
    assert not ran.exists() and workbench.branch(repo) == "main"


# ------------------------------------------------------------------ make and delete

def test_a_new_branch_from_any_other(repo):  # noqa: F811
    _branch(repo, "work", "w.txt")
    assert _act(repo, "create", name="feature/ñandú", ref="refs/heads/work")["branch"] == "feature/ñandú" and (repo / "w.txt").exists()
    first = _git(repo, "rev-parse", "main")
    assert _act(repo, "create", name="aside", ref=first[:10], go=False)["branch"] == "feature/ñandú"
    assert _git(repo, "rev-parse", "aside") == first and "aside" not in _git(repo, "config", "--local", "--list")
    for bad in ("", " ", "-x", "--force", "a b", "a..b", "x.lock", "HEAD", "@{-1}", "a\0b", 'a"b', "a|b", "x" * 201, "refs/heads/a~1", "/a", "a/"):
        assert _why(repo, "create", name=bad) == "branch_name", bad
    for bad in ("work", "main~0", "refs/heads/", "refs/heads/no", "refs/heads/main~1", "refs/tags/x", "refs/huo/x", "-x", "HEAD", "--all", "refs/heads/a b", "0" * 40):
        assert _why(repo, "switch", ref=bad) == "no_branch", bad
    assert _why(repo, "create", name="Work") == "branch_taken"               # one file on Windows
    _git(repo, "push", "-q", "origin", "work:refs/heads/theirs")
    assert _why(repo, "create", name="other", ref="0123456") == "no_branch" and _why(repo, "nothing") == "path"
    _commit(repo, "mine.txt")
    assert _why(repo, "create", name="theirs") == "branch_taken"             # its push would go to that one


def test_only_what_the_main_branch_has_is_deleted(repo, tmp_path):  # noqa: F811
    _branch(repo, "work", "w.txt")
    _branch(repo, "done")
    _git(repo, "worktree", "add", "-q", "-b", "held", str(tmp_path / "task"))
    assert _why(repo, "delete", name="work") == "not_merged" and _why(repo, "delete", name="main") == "branch_in_use"
    assert _why(repo, "delete", name="held") == "held" and _why(repo, "delete", name="nope") == "no_branch"
    _git(repo, "merge", "-q", "--no-ff", "-m", "join", "work")                # in his main, not sent yet
    _git(repo, "config", "branch.work.remote", "origin")
    sha = _git(repo, "rev-parse", "work")
    assert _act(repo, "delete", name="work") == {"name": "work", "sha": sha}
    assert "work" not in _rows(repo) and "branch.work" not in _git(repo, "config", "--local", "--list")
    assert _act(repo, "create", name="work", ref=sha, go=False) and _git(repo, "rev-parse", "work") == sha       # Undo


# ------------------------------------------------------------------ commits, another base

def test_commits_a_hundred_at_a_time_and_a_search(repo):  # noqa: F811
    for n in range(4):
        _commit(repo, "n.txt", f"{n}\n", said=f"Número {n}\n\nEl porqué está aquí {n}", who="Ana" if n == 2 else "")
    _git(repo, "tag", "v1", "HEAD~1")
    got = branches.commits(repo, limit=2)
    assert [c["subject"] for c in got["items"]] == ["Número 3", "Número 2"] and got["more"] and got["branch"] == "main"
    assert got["items"][0]["names"] == ["main"] and got["items"][1]["names"] == ["v1"] and got["items"][1]["author"] == "Ana"
    rest = branches.commits(repo, skip=2, limit=100)
    assert [c["subject"] for c in rest["items"]] == ["Número 1", "Número 0", "start"] and not rest["more"] and rest["items"][2]["names"] == ["origin/main"]
    find = lambda q, **kw: [c["subject"] for c in branches.commits(repo, query=q, **kw)["items"]]  # noqa: E731
    assert find("numero 1") == ["Número 1"] and find("ANA") == ["Número 2"] and find("porque esta aqui 0") == ["Número 0"]
    assert find(got["items"][0]["sha"][:7]) == ["Número 3"] and find("numero", skip=3) == ["Número 0"] and find("(") == []
    one = branches.commit(repo, got["items"][0]["sha"][:12])
    assert (one["subject"], one["body"], one["merge"], one["url"]) == ("Número 3", "El porqué está aquí 3", False, "")
    first = branches.commit(repo, _git(repo, "rev-list", "--max-parents=0", "HEAD"))
    assert first["base"] == workbench.EMPTY_TREE and workbench.changes(repo, "commit", first["base"], first["sha"])["count"] == 2
    for bad in ("HEAD", "main", "", "--all", "abc"):
        with pytest.raises(WorkbenchError):
            branches.commit(repo, bad)


def test_the_folder_against_another_branch_or_commit(repo):  # noqa: F811
    _branch(repo, "other", "theirs.txt")
    _git(repo, "switch", "-qc", "work")
    _commit(repo, "mine.txt")
    write(repo, "app.py", "pending\n")
    def paths(*a, **kw):
        base, to, name = branches.against(repo, *a, **kw)
        return [f["path"] for f in workbench.changes(repo, "branch", base, to)["files"]], name
    assert paths() == (["app.py", "mine.txt"], "origin/main") and paths(committed=True)[0] == ["mine.txt"]
    assert paths("refs/heads/other") == (["app.py", "mine.txt"], "other")                # since they parted
    assert paths("refs/heads/other", exact=True)[0] == ["app.py", "mine.txt", "theirs.txt"]
    here = _git(repo, "rev-parse", "HEAD")
    assert paths(here) == (["app.py"], here[:8])


# ------------------------------------------------------------------ a copy from a branch, the turns

def test_a_copy_starts_from_the_branch_he_picks(repo, tmp_path):  # noqa: F811
    data = tmp_path / "data"
    _branch(repo, "work", "w.txt")
    _git(repo, "push", "-q", "origin", "work:refs/heads/theirs")
    copy = chat_copies.create(data, NAME, repo, "hi", start="refs/heads/work", name="feature/mine")
    assert copy["branch"] == "feature/mine" == workbench.branch(copy["path"]) and (copy["path"] / "w.txt").exists()
    assert not any(chat_copies.only_here(copy).values()) and workbench.branch(repo) == "main"
    # The branch itself, to go on with it apart; and one only GitHub has, with Huo's own name.
    assert chat_copies.create(data, NAME, repo, start="refs/heads/work", name="work")["branch"] == "work"
    assert chat_copies.create(data, NAME, repo, start="refs/remotes/origin/theirs")["branch"].startswith("huo/")
    for key, asked in (("branch_taken", {"name": "theirs", "start": _commit(repo, "z.txt")}), ("branch_name", {"name": "--bad"}), ("no_branch", {"start": "refs/heads/no"})):
        with pytest.raises(chat_copies.CopyError, match=key):
            chat_copies.create(data, NAME, repo, **asked)
    assert len(chat_copies.every(data)) == 3


def test_every_turn_with_its_message(repo, tmp_path):  # noqa: F811
    turns = Turns(tmp_path / "data", repo)
    ids = [turns.turn("Make the\nfirst", a_dot_txt="1\n"), turns.turn("second", a_dot_txt="2\n", b_dot_txt="b\n")]
    row = turns.kept.begin(turns.id, repo)                                     # one at work, with a message that joined it
    ids += [turns.history.append_message(turns.id, "user", said)["id"] for said in ("third", "and this")]
    kept: Checkpoints = turns.kept
    listed = kept.listed(turns.history.get_thread(turns.id))
    assert [(t["n"], t["text"], t["message"], t["saved"]) for t in listed] == [(3, "third", ids[2], True), (2, "second", ids[1], True), (1, "Make the", ids[0], True)]
    assert listed[0]["messages"] == ids[2:]
    changed = lambda turn: [f["path"] for f in workbench.changes(repo, "turn", *kept.pair(turns.id, turn))["files"]]  # noqa: E731
    assert changed(listed[2]["id"]) == ["a.txt"] and changed(listed[1]["id"]) == ["a.txt", "b.txt"]
    write(repo, "c.txt", "now\n")
    assert changed(0) == ["c.txt"] and kept.pair(turns.id, row)[1] == "" and kept.pair(turns.id, 999) is None and kept.pair("other", 0) is None
    # One whose end was not kept is read up to the start of the next.
    from baton import db
    with db.connect(turns.kept.data_dir) as conn:
        conn.execute("UPDATE chat_turns SET after = '' WHERE id = ?", (listed[2]["id"],))
    assert changed(listed[2]["id"]) == ["a.txt"]


# ------------------------------------------------------------------ the routes

def _post(site, **body):  # noqa: F811
    return site["client"].post("/api/workbench/branches", json={"folder": NAME, **body}, headers=site["headers"])


def _get(site, what, **asked):  # noqa: F811
    return site["client"].get(f"/api/workbench/{what}", params={"folder": NAME, **asked})


def test_the_page_asks_and_is_refused(site, repo):  # noqa: F811
    client = site["client"]
    _branch(repo, "work", "w.txt")
    assert client.post("/api/workbench/branches", json={"folder": NAME, "action": "switch", "ref": "refs/heads/work"}).status_code == 403
    for bad in ({"action": "reset"}, {"action": 3}, {"action": "switch", "ref": ["x"]}, {"action": "switch", "folder": ["x"]}):
        assert _post(site, **bad).status_code == 400, bad
    assert _post(site, action="switch", ref="refs/heads/work", folder=str(repo)).status_code == 404
    assert _get(site, "branches", folder="no").status_code == 404 == _get(site, "commits", ref="refs/heads/no").status_code
    # An agent at work there: it stays, and a copy is the way on.
    chat = _start(site, folder=NAME)
    live = site["chats"].get(chat["id"])
    live.busy = True
    refused = _post(site, action="switch", ref="refs/heads/work")
    assert refused.status_code == 409 and refused.json()["ways"] == ["copy"] and "An agent is working" in refused.json()["detail"]
    assert _post(site, action="create", name="aside", go=False).status_code == 200                 # moves nothing
    live.busy = False
    write(repo, "w.txt", "mine\n")
    refused = _post(site, action="switch", ref="refs/heads/work").json()
    assert (refused["why"], refused["ways"]) == ("in_the_way", ["commit", "copy"]) and refused["detail"].endswith("w.txt")
    (repo / "w.txt").unlink()
    assert _post(site, action="switch", ref="refs/heads/work").json() == {"branch": "work", "carried": 0}
    assert "w.txt" in client.get("/api/workbench/search", params={"folder": NAME, "q": "w.txt"}).json()["files"]
    # Not under Huo itself, whose pages and updates come from its folder.
    site["app"].state.ctx.updater.root = repo
    refused = _post(site, action="switch", ref="refs/heads/main").json()
    assert (refused["why"], refused["ways"]) == ("own_home", ["copy"]) and workbench.branch(repo) == "work"
    site["app"].state.ctx.updater.root = Path(__file__)
    # In a copy there is no other copy to offer.
    made = site["post"]("", folder=NAME, start="refs/heads/main", name="apart").json()
    assert made["branch"] == "apart" and site["post"]("", folder=NAME, start=3).status_code == 400
    assert "Git does not take" in site["post"]("", folder=NAME, name="--x").json()["detail"]["text"]
    write(Path(next(c["path"] for c in chat_copies.every(site["app"].state.ctx.settings.data_dir))), "w.txt", "mine\n")
    _git(repo, "push", "-q", "origin", "work")
    _git(next(c["path"] for c in chat_copies.every(site["app"].state.ctx.settings.data_dir)), "fetch", "-q", "origin")
    assert _post(site, folder=made["key"], action="switch", ref="refs/remotes/origin/work").json()["ways"] == ["commit"]


def test_changes_of_a_commit_of_a_turn_and_since_another_branch(site, repo):  # noqa: F811
    first = _git(repo, "rev-parse", "HEAD")
    _branch(repo, "work", "w.txt")
    sha = _git(repo, "rev-parse", "work")
    got = _get(site, "changes", scope="commit", at=sha[:10]).json()
    assert got["commit"]["subject"] == "w.txt" and [f["path"] for f in got["files"]] == ["w.txt"]
    assert _get(site, "patch", scope="commit", at=sha, path="w.txt").json()["rows"][1] == ["+", None, 1, "x"]
    for bad in ({"scope": "commit"}, {"scope": "commit", "at": "HEAD"}, {"scope": "branch", "at": "main"}, {"scope": "turn", "thread": "x", "at": "x"}, {"scope": "turn", "thread": "x", "at": "7"}):
        assert _get(site, "changes", **bad).status_code == 404, bad
    write(repo, "app.py", "two\n")
    got = _get(site, "changes", scope="branch", at="refs/heads/work", exact=True).json()
    assert ([f["path"] for f in got["files"]], got["base"], got["main"]) == (["app.py", "w.txt"], "work", "origin/main")
    assert _get(site, "changes", scope="branch", at=first, committed=True).json()["count"] == 0
    assert _get(site, "changes", scope="branch").json()["base"] == "origin/main" and _get(site, "turns").json() == {"turns": []}


def test_fetching_brings_what_is_new_and_takes_out_what_went(site, repo, tmp_path):  # noqa: F811
    hub = tmp_path / "hub.git"
    _git(repo, "push", "-q", "origin", "main:refs/heads/gone")
    _git(hub, "branch", "fresh", "main")
    _git(hub, "branch", "-qD", "gone")
    names = lambda: [row["name"] for row in _get(site, "branches").json()["items"]]  # noqa: E731
    assert names() == ["main", "origin/gone"]
    git = lambda **body: site["client"].post("/api/workbench/git", json={"folder": NAME, "action": "fetch", **body}, headers=site["headers"]).json()  # noqa: E731
    key = git_actions.REPO_KEY
    try:
        git_actions.REPO_KEY = re.compile("$^")                 # the hub of a test is not on GitHub
        assert git()["done"] == ["fetch"] and names() == ["main", "origin/fresh", "origin/gone"]       # by itself it takes nothing out
        assert git(prune=True)["done"] == ["fetch"] and names() == ["main", "origin/fresh"]
    finally:
        git_actions.REPO_KEY = key
    assert _get(site, "branches").json()["fetched"] > 1_600_000_000


# ------------------------------------------------------------------ on the page

@pytest.fixture
def page(chromium, site, request):  # noqa: F811
    browser, expect = chromium
    width = request.param
    with chat_site(site["app"]) as base:
        context = browser.new_context(viewport={"width": width, "height": 860}, has_touch=width < 500, is_mobile=width < 500)
        page = context.new_page()
        page.set_default_timeout(9000)
        expect.set_options(timeout=9000)
        page.base, page.expect, page.width, page.faults = base, expect, width, []
        page.on("pageerror", lambda e: page.faults.append(str(e)))
        try:
            yield page
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and page.faults == []
        finally:
            context.close()


SIZES = pytest.mark.parametrize("page", [390, 1280], indirect=True)
PICK = "v => { const s = document.querySelector('[data-oc-folder]'); s.value = v; s.dispatchEvent(new Event('change', {bubbles: true})); }"


@browser_only
@SIZES
def test_he_switches_makes_and_deletes_a_branch(page, site, repo):  # noqa: F811
    expect = page.expect
    _branch(repo, "feature/one", "one.txt")
    _branch(repo, "done")
    page.goto(f"{page.base}/chat?agent=opencode")
    page.evaluate(PICK, NAME)
    button, pop = page.locator("[data-empty-branch]"), page.get_by_role("dialog", name="Branches")
    button.click()
    expect(pop.locator(".br-pick").first).to_have_attribute("aria-current", "true")
    assert {name.split("\n")[0] for name in pop.locator(".br-name").all_inner_texts()} == {"main", "feature/one", "done"}
    assert all(b["height"] >= 44 for b in [r.bounding_box() for r in pop.locator(".br-pick").all()]) or page.width > 500
    page.keyboard.press("Escape")
    expect(pop).to_be_hidden()
    expect(button).to_be_focused()
    button.click()
    pop.get_by_role("searchbox").fill("one")
    expect(pop.locator(".br-name")).to_have_text(["feature/one", "done", "Create one"])      # the closest first
    page.keyboard.press("Enter")
    expect(page.locator(".notify")).to_contain_text("Now on feature/one.")
    expect(button).to_contain_text("feature/one")
    assert workbench.branch(repo) == "feature/one"
    # What he writes and is no branch is made from here; its spaces are not for a name.
    button.click()
    pop.get_by_role("searchbox").fill("fix the login")
    pop.get_by_role("button", name="Create fix-the-login").click()
    expect(button).to_contain_text("fix-the-login")
    # From another one, with a name git does not take first.
    button.click()
    pop.get_by_role("button", name="More for main").click()
    pop.get_by_role("button", name="New branch from here").click()
    pop.get_by_role("textbox", name="Name of the branch").fill("bad..name")
    page.keyboard.press("Enter")
    expect(pop.get_by_role("alert")).to_contain_text("Git does not take that name")
    pop.get_by_role("textbox").fill("other")
    page.keyboard.press("Enter")
    expect(button).to_contain_text("other")
    assert not (repo / "one.txt").exists() and workbench.branch(repo) == "other"
    # Only one the main branch has can go, after a question, and it comes back.
    button.click()
    pop.get_by_role("button", name="More for feature/one").click()
    expect(pop.get_by_role("button", name="Not in main: it cannot be deleted")).to_be_disabled()
    pop.get_by_role("button", name="Back to the list").click()
    pop.get_by_role("button", name="More for done").click()
    pop.get_by_role("button", name="Delete").click()
    expect(pop).to_contain_text("Delete done?")
    assert "done" in _rows(repo)
    pop.get_by_role("button", name="Delete").click()
    expect(pop.get_by_role("status")).to_contain_text("Branch done deleted.")
    assert "done" not in _rows(repo)
    pop.get_by_role("button", name="Undo").click()
    _wait(lambda: "done" in _rows(repo))


@browser_only
@SIZES
def test_a_refusal_offers_the_safe_ways(page, site, repo):  # noqa: F811
    expect = page.expect
    _branch(repo, "work", "w.txt")
    write(repo, "w.txt", "mine\n")
    page.goto(f"{page.base}/chat?agent=opencode")
    page.evaluate(PICK, NAME)
    button, pop = page.locator("[data-empty-branch]"), page.get_by_role("dialog", name="Branches")
    button.click()
    pop.locator(".br-pick", has_text="work").click()
    expect(pop.get_by_role("alert")).to_contain_text("w.txt")
    pop.get_by_role("button", name="Commit them first").click()
    expect(page.locator(".wb-dialog .wb-pick-row")).to_contain_text("w.txt")
    page.locator(".wb-dialog").get_by_role("button", name="Cancel").click()
    if page.width < 500:
        page.get_by_role("button", name="Close the panel").click()
    button.click()
    pop.locator(".br-pick", has_text="work").click()
    pop.get_by_role("button", name="Use a copy apart").click()
    expect(page.locator("[data-copy-start]")).to_contain_text("From work")
    expect(page.locator("[data-copy-name]")).to_have_value("work")
    expect(button).to_be_hidden()                                          # one branch to choose at a time
    page.locator("[data-copy-name]").fill("mine apart")
    page.evaluate("() => { const r = document.querySelector('[data-mode][value=host]'); r.checked = true; r.dispatchEvent(new Event('change', {bubbles: true})); }")
    page.locator("[data-form] textarea").fill("hello there")
    page.locator("[data-send]").click()
    expect(page.locator(".msg-assistant").first).to_be_visible(timeout=20000)
    copy, = chat_copies.every(site["app"].state.ctx.settings.data_dir)
    assert copy["branch"] == "mine-apart" and (copy["path"] / "w.txt").read_text(encoding="utf-8") == "x\n"
    assert workbench.branch(repo) == "main" and (repo / "w.txt").read_text(encoding="utf-8") == "mine\n"


@browser_only
@SIZES
def test_the_panel_shows_any_turn_any_commit_and_another_base(page, site, repo):  # noqa: F811
    expect, ctx = page.expect, site["app"].state.ctx
    _branch(repo, "other", "theirs.txt")
    _commit(repo, "sent.txt", said="Send the file")
    turns = Turns.__new__(Turns)
    turns.history, turns.kept, turns.folder = ctx.chat_history, ctx.checkpoints, repo
    turns.id = ctx.chat_history.create_thread(agent="opencode", folder_key=NAME, folder_label=NAME, title="T")["id"]
    turns.turn("the first thing", one_dot_txt="1\n")
    turns.turn("the second", one_dot_txt="2\n", two_dot_txt="2\n")
    page.goto(f"{page.base}/chat?agent=opencode&thread={turns.id}")
    page.locator(".msg-user").first.hover()
    page.get_by_role("button", name="What this turn changed").first.click()
    panel = page.locator("#workbench, [data-workbench]").first
    line, files = panel.locator(".wb-sub"), panel.locator(".wb-file .wb-base")
    expect(line).to_contain_text("Turn 1: the first thing")
    expect(files).to_have_text(["one.txt"])
    line.get_by_role("button", name="Next turn").click()
    expect(files).to_have_text(["one.txt", "two.txt"])
    expect(line.get_by_role("button", name="Next turn")).to_be_disabled()
    line.locator(".wb-sub-pick").click()
    expect(panel.locator(".wb-past-title")).to_have_text(["the second", "the first thing"])
    panel.locator(".wb-past").last.click()
    expect(files).to_have_text(["one.txt"])
    line.get_by_role("button", name="Go back to before this turn").click()          # the same question as on the message
    expect(page.locator(".rw-dialog .rw-files li")).to_have_text(["one.txt", "two.txt"])
    page.locator(".rw-dialog").get_by_role("button", name="Cancel").click()

    scope = panel.get_by_role("combobox", name="Changes")
    scope.select_option("commits")
    expect(panel.locator(".wb-past-title")).to_have_text(["Send the file", "start"])
    panel.get_by_role("searchbox").fill("send")
    expect(panel.locator(".wb-past-title")).to_have_text(["Send the file"])
    panel.locator(".wb-past").click()
    expect(line).to_contain_text("Send the file")
    expect(files).to_have_text(["sent.txt"])
    panel.locator(".wb-fold").click()
    expect(panel.locator(".wb-row.is-add")).to_have_count(1)
    page.evaluate("() => { window.copied = []; window.BatonNotify.copyAndTell = async text => copied.push(text); }")
    line.get_by_role("button", name="Copy its ID").click()
    assert page.evaluate("copied") == [_git(repo, "rev-parse", "HEAD")]
    line.get_by_role("button", name="Back to the commits").click()
    expect(panel.locator(".wb-past.is-on")).to_have_count(1)

    scope.select_option("branch")
    expect(line).to_contain_text("Since origin/main")
    line.locator(".wb-sub-pick").click()
    page.get_by_role("dialog", name="What to compare with").locator(".br-pick", has_text="other").click()
    expect(line).to_contain_text("Since other")
    expect(files).to_have_text(["one.txt", "sent.txt", "two.txt"])
    panel.get_by_role("button", name="How changes are shown").click()
    page.get_by_role("menuitemcheckbox", name="Also what only the other side has").click()
    expect(line).to_contain_text("Against other")
    expect(files).to_have_text(["one.txt", "sent.txt", "theirs.txt", "two.txt"])
    # The branch changes under the page, by the agent: the chat says it as soon as the panel sees it.
    _git(repo, "switch", "-qc", "by-the-agent")
    panel.get_by_role("button", name="Refresh").click()
    expect(panel.locator(".wb-branch-pick")).to_contain_text("by-the-agent")
    assert page.evaluate("document.querySelector('[data-oc-folder]').selectedOptions[0].dataset.branch") == "by-the-agent"
