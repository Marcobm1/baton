"""HX-90: what the cleaning rules never delete. Each refusal is here before the rule that would delete."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from baton import chat_copies, copy_rules, db, git_actions, own_settings
from baton.chat_history import ChatHistory
from baton.copy_rules import Stay
from baton.workbench import WorkbenchError
from test_hx21_git_actions import _git, his  # noqa: F401

NAME = "u/repo"
DAY = 86400


@pytest.fixture
def repo(tmp_path, his, monkeypatch):  # noqa: F811
    """His clone of github.com/u/repo, which here is a folder of the disk."""
    hub, folder = tmp_path / "github" / "u" / "repo.git", tmp_path / "repo"
    hub.parent.mkdir(parents=True)
    his.write_text(his.read_text(encoding="utf-8") + f'[url "{(tmp_path / "github").as_uri()}/"]\n\tinsteadOf = https://github.com/\n'
                   "[protocol]\n\tallow = always\n", encoding="utf-8")
    named = git_actions._remote_repo
    monkeypatch.setattr(git_actions, "_remote_repo", lambda url: named(url.replace((tmp_path / "github").as_uri() + "/", "https://github.com/")))
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(hub))
    folder.mkdir()
    _git(folder, "init", "-q", "-b", "main")
    (folder / "app.py").write_text("one\n", encoding="utf-8")
    (folder / ".gitignore").write_text("*.log\nnode_modules/\n.env\nout/\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", "start")
    _git(folder, "remote", "add", "origin", "https://github.com/u/repo.git")
    _git(folder, "push", "-q", "-u", "origin", "main")
    _git(folder, "remote", "set-head", "origin", "main")
    return folder


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


@pytest.fixture
def copy(data, repo):
    return chat_copies.create(data, NAME, repo)


def _commit(folder, name="new.txt", *more):
    (folder / name).write_text("x\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", name, *more)


def why(copy, data=None, at=None):
    """The key of the reason to keep it, or "" when nothing would be lost."""
    try:
        copy_rules.lost(copy, at or copy["path"])
    except Stay as stay:
        return stay.key
    return ""


def link(at: Path, to: Path) -> None:
    """A junction on Windows (it needs no permission), a symbolic link elsewhere."""
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True, capture_output=True)
    else:
        at.symlink_to(to, target_is_directory=True)


# ------------------------------------------------------------------ what git says

def test_changes_and_new_files_stay(copy):
    path = copy["path"]
    assert why(copy) == ""
    (path / "app.py").write_text("two\n", encoding="utf-8")
    assert why(copy) == "changes"
    _git(path, "add", "-A")
    assert why(copy) == "changes"                                  # staged is not committed
    _git(path, "reset", "-q", "--hard")
    (path / "deep").mkdir()
    (path / "deep/new.txt").write_text("x", encoding="utf-8")
    assert why(copy) == "changes"
    # His own settings of git that hide new files do not hide them here.
    _git(path, "config", "status.showUntrackedFiles", "no")
    assert why(copy) == "changes"


def test_a_change_git_was_told_not_to_look_at_stays(copy):
    path = copy["path"]
    for flag, off in (("--assume-unchanged", "--no-assume-unchanged"), ("--skip-worktree", "--no-skip-worktree")):
        _git(path, "update-index", flag, "app.py")
        (path / "app.py").write_text("two\n", encoding="utf-8")
        assert _git(path, "status", "--porcelain") == "" and why(copy) == "hidden"
        _git(path, "update-index", off, "app.py")
        _git(path, "checkout", "-q", "--", "app.py")
        assert why(copy) == ""


def test_what_git_ignores_stays_unless_a_tool_makes_it_again(copy):
    path = copy["path"]
    for name in ("node_modules/x/index.js", ".venv/lib/a.py", "__pycache__/a.pyc", ".pytest_cache/v"):
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text("x", encoding="utf-8")
    (path / ".git/info/exclude").write_text(".venv/\n__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    assert why(copy) == ""
    for name in (".env", "out/report.md", "run.log"):
        (path / name).parent.mkdir(exist_ok=True)
        (path / name).write_text("x", encoding="utf-8")
        with pytest.raises(Stay) as stay:
            copy_rules.lost(copy, path)
        assert stay.value.key == "ignored" and stay.value.words["names"].startswith(name.split("/")[0])
        (path / name).unlink()
        if "/" in name:
            (path / name).parent.rmdir()


def test_commits_on_no_remote_stay_whoever_else_has_them(copy, repo, data):
    path = copy["path"]
    _commit(path)
    assert why(copy) == "commits"
    # In his folder too: that is not a remote, and he can delete it there tomorrow.
    _commit(repo, "his.txt")
    second = chat_copies.create(data, NAME, repo)
    assert why(second) == "commits"
    # A branch of its own, a tag, and one not on any branch.
    _git(path, "push", "-q", "origin", "HEAD")
    assert why(copy) == ""
    _git(path, "checkout", "-q", "--detach")
    _commit(path, "loose.txt")
    assert why(copy) == "commits"
    _git(path, "tag", "kept")
    _git(path, "checkout", "-q", copy["branch"])
    assert why(copy) == "commits"


def test_what_the_copy_believes_of_github_is_not_enough(copy, repo):
    """GitHub is asked: a branch deleted there is still in the copy's list, and anybody can write that list."""
    path = copy["path"]
    _commit(path)
    _git(path, "push", "-q", "origin", "HEAD")
    _git(repo, "push", "-q", "origin", "--delete", copy["branch"])
    assert _git(path, "branch", "-r", "--contains", "HEAD") and why(copy) == "commits"
    # After a merge GitHub keeps the commits of a pull request under its number, with the branch gone.
    _git(path, "push", "-q", "origin", "HEAD:refs/pull/7/head")
    assert why(copy) == ""


def test_a_github_that_does_not_answer_keeps_it(copy, repo, monkeypatch):
    path = copy["path"]
    monkeypatch.setattr(git_actions, "_network", lambda *a: (_ for _ in ()).throw(WorkbenchError("git", 502)))
    assert why(copy) == "unasked"
    _git(path, "remote", "remove", "origin")
    assert why(copy) == "unasked"
    _git(path, "remote", "add", "origin", path.as_posix())           # itself: nothing would be left
    assert why(copy) == "unasked"


def test_a_stash_stays_with_its_branch(copy):
    path = copy["path"]
    (path / "app.py").write_text("two\n", encoding="utf-8")
    _git(path, "stash")
    assert why(copy) == "stash"
    # One made on another branch of the copy goes with the copy too.
    _git(path, "checkout", "-q", "-b", "other")
    assert why(copy) == "stash"
    _git(path, "stash", "drop")
    assert why(copy) == ""


@pytest.mark.parametrize("name", ["MERGE_HEAD", "index.lock", "rebase-merge"])
def test_a_git_in_the_middle_of_something_stays(copy, name):
    at = copy["path"] / ".git" / name
    at.mkdir() if name == "rebase-merge" else at.write_text(_git(copy["path"], "rev-parse", "HEAD") + "\n", encoding="utf-8")
    assert why(copy) == "middle"


def test_another_folder_or_repository_that_hangs_from_it_stays(copy, tmp_path):
    path = copy["path"]
    _git(path, "worktree", "add", "-q", "--detach", str(tmp_path / "side"))
    assert why(copy) == "inside"
    _git(path, "worktree", "remove", str(tmp_path / "side"))
    assert why(copy) == ""
    (path / ".git/modules/lib").mkdir(parents=True)
    assert why(copy) == "inside"
    (path / ".git/modules/lib").rmdir()
    # The place of another repository, with something in it: git says nothing of those files.
    _git(path, "update-index", "--add", "--cacheinfo", f"160000,{_git(path, 'rev-parse', 'HEAD').strip()},lib")
    _git(path, "commit", "-qm", "lib")
    _git(path, "push", "-q", "origin", "HEAD")
    (path / "lib").mkdir(exist_ok=True)
    assert why(copy) == ""
    (path / "lib/notes.txt").write_text("x", encoding="utf-8")
    assert why(copy) == "inside"


def test_what_cannot_be_read_stays(copy, tmp_path):
    path, head = copy["path"], (copy["path"] / ".git/HEAD").read_text(encoding="utf-8")
    (path / ".git/HEAD").write_text("nonsense", encoding="utf-8")
    assert why(copy) == "unread"
    (path / ".git/HEAD").write_text(head, encoding="utf-8")
    # Its git looks at another folder: what it says is not about this one.
    (tmp_path / "elsewhere").mkdir()
    _git(path, "config", "core.worktree", (tmp_path / "elsewhere").as_posix())
    assert why(copy) == "unread"
    _git(path, "config", "--unset", "core.worktree")
    assert why(copy) == ""
    # Without its own .git, git would answer about whatever repository is above.
    (path / ".git").rename(tmp_path / "taken")
    assert why(copy) == "unread"


# ------------------------------------------------------------------ where it is

def test_only_a_folder_of_his_copies_goes(copy, data, tmp_path, repo):
    copy_rules.placed(data, copy)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "his.txt").write_text("his", encoding="utf-8")
    for bad in (repo, outside, data, data / "copies", copy["path"] / "sub", copy["path"].with_name("other")):
        with pytest.raises(Stay, match="outside"):
            copy_rules.placed(data, {**copy, "path": bad})


def test_a_link_is_never_followed(copy, data, tmp_path, repo):
    path, real = copy["path"], tmp_path / "real"
    path.rename(real)
    link(path, real)
    with pytest.raises(Stay, match="outside"):
        copy_rules.placed(data, copy)
    with pytest.raises(Stay, match="outside"):
        copy_rules.take(data, copy, lambda: None)
    assert (real / "app.py").exists()


def test_the_folder_of_copies_as_a_link_is_not_ours(copy, data, tmp_path):
    folder, real = data / "copies", tmp_path / "real"
    folder.rename(real)
    link(folder, real)
    with pytest.raises(Stay, match="outside"):
        copy_rules.placed(data, copy)


def test_a_link_inside_goes_and_what_it_points_at_stays(copy, data, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "his.txt").write_text("his", encoding="utf-8")
    (copy["path"] / "node_modules").mkdir()
    link(copy["path"] / "node_modules/linked", outside)
    copy_rules.take(data, copy, lambda: None)
    assert not copy["path"].exists() and (outside / "his.txt").read_text(encoding="utf-8") == "his"


# ------------------------------------------------------------------ the moment of deleting

def test_it_is_looked_at_again_just_before(copy, data):
    """Something that arrives between the list and the deleting, and even while it is being put aside."""
    path, calls = copy["path"], []

    def used():
        calls.append(path.exists())
        if len(calls) == 1:
            (path / "late.txt").write_text("x", encoding="utf-8")
    with pytest.raises(Stay, match="changes"):
        copy_rules.take(data, copy, used)
    assert (path / "late.txt").exists() and chat_copies.get(data, copy["key"])
    (path / "late.txt").unlink()

    # Put aside under another name, somebody turns out to be in it: it goes back whole.
    def busy():
        if not path.exists():
            raise Stay("chat")
    with pytest.raises(Stay, match="chat"):
        copy_rules.take(data, copy, busy)
    assert _git(path, "status", "--porcelain") == "" and [p.name for p in (data / "copies").iterdir()] == [path.name]
    copy_rules.take(data, copy, lambda: None)
    assert not path.exists() and chat_copies.every(data) == [] and list((data / "copies").iterdir()) == []


def test_a_check_that_breaks_keeps_it(copy, data, caplog):
    def broken():
        raise RuntimeError("a bug")
    with pytest.raises(Stay, match="unread"):
        copy_rules.take(data, copy, broken)
    assert copy["path"].exists() and "RuntimeError" in caplog.text


def test_a_stop_in_the_middle_gives_it_back(copy, data):
    path = copy["path"]
    path.rename(path.with_name(path.name + chat_copies.ASIDE))
    assert chat_copies.every(data) == []
    chat_copies.sweep(data)
    assert [c["key"] for c in chat_copies.every(data)] == [copy["key"]] and _git(path, "status", "--porcelain") == ""


def test_a_file_that_is_open_keeps_it(copy, data, monkeypatch):
    monkeypatch.setattr(chat_copies.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(Path, "rename", lambda self, to: (_ for _ in ()).throw(PermissionError()))
    with pytest.raises(Stay, match="busy"):
        copy_rules.take(data, copy, lambda: None)
    assert (copy["path"] / "app.py").exists()


# ------------------------------------------------------------------ the rules

NOBODY = {"threads": [], "used": 0.0}


def test_every_rule_is_off_until_he_turns_it_on(data):
    assert copy_rules.chosen(data) == {} and not any(own_settings.get(data, key) not in (False, "never") for key in copy_rules.RULES)


def test_each_rule_says_which_copies_it_is_about(copy, data, repo):
    now = time.time() + 3 * DAY
    said = lambda on, now=now, pull="", **who: copy_rules.rule(copy, {**NOBODY, **who}, on, now, lambda: pull)  # noqa: E731
    open_, away = {"id": "a", "away": 0, "held": 0}, {"id": "b", "away": 1, "held": 0}
    everything = {"clean_merged": True, "clean_own": True, "clean_closed": True, "clean_quiet": 7}
    assert said({}) == "" and said({"clean_merged": True}) == "" and said({"clean_merged": True}, pull="open") == ""
    assert said({"clean_merged": True}, pull="merged") == "merged" and said({"clean_merged": True}, pull="closed") == "closed_pull"
    assert said({"clean_closed": True}) == "deleted" and said({"clean_closed": True}, threads=[away]) == "away" and said({"clean_closed": True}, threads=[away, open_]) == ""
    assert said({"clean_own": True}) == "own"
    assert said({"clean_quiet": 7}) == "" and said({"clean_quiet": 2}) == "quiet" and said({"clean_quiet": 2}, used=now - DAY) == ""
    # Nothing used in the last day, whatever the rule: the one just made has no conversation and no commits yet.
    assert said(everything, now=time.time() + 3600) == "" and said(everything, used=now - 3600) == ""
    with pytest.raises(Stay, match="held"):
        said(everything, threads=[away, {**open_, "held": 1}])
    _commit(copy["path"])
    _git(copy["path"], "push", "-q", "origin", "HEAD")
    assert said({"clean_own": True}) == ""


def test_what_the_list_says_of_its_conversations(copy, data):
    history = ChatHistory(data)
    one = history.create_thread(agent="codex", folder_key=copy["key"], folder_label="x")["id"]

    def how(**place):
        history.set_place(one, **place)
        told = copy_rules.about(data, copy)["threads"][0]
        return bool(told["away"]), bool(told["held"])
    assert how(pinned=True) == (False, True) and how(pinned=False) == (False, False)
    assert how(snoozed_until=time.time() + 99) == (False, True)
    assert how(done=True) == (True, False) and how(done=False, stays=True) == (False, True)          # taken back from Done: he keeps it
    assert how(archived=True) == (True, False) and how(archived=False, stays=False) == (False, False)


def test_a_copy_whose_facts_cannot_be_read_stays_and_the_others_go_on(data, repo):
    broken, fine, nogit = (chat_copies.create(data, NAME, repo, name) for name in ("broken", "fine", "nogit"))

    def facts(copy):
        if copy["id"] == broken["id"]:
            raise RuntimeError("a bug")
        return NOBODY
    own_settings.put(data, "clean_own", "on")
    (nogit["path"] / ".git/HEAD").write_text("nonsense", encoding="utf-8")
    ran = copy_rules.Cleaner(data, used=lambda copy: None, facts=facts, pull=lambda copy: "").run(time.time() + 2 * DAY)
    assert {one["id"]: one["why"] for one in ran["kept"]} == {broken["id"]: "unasked", nogit["id"]: "unread"} and [one["id"] for one in ran["gone"]] == [fine["id"]]
    assert broken["path"].exists() and nogit["path"].exists() and not fine["path"].exists()


def test_its_own_commits_that_cannot_be_counted_are_not_none(copy):
    (copy["path"] / ".git/HEAD").rename(copy["path"] / ".git/HEAD.taken")
    with pytest.raises(Stay, match="unread"):
        copy_rules.rule(copy, NOBODY, {"clean_own": True}, time.time() + 3 * DAY, lambda: "")


def test_a_run_deletes_what_a_rule_says_and_tells_the_rest(data, repo):
    names = ["goes", "changed", "used", "none"]
    copies = {name: chat_copies.create(data, NAME, repo, name) for name in names}
    (copies["changed"]["path"] / "new.txt").write_text("x", encoding="utf-8")
    (data / "copies" / "repo-99999999").mkdir()                          # nobody knows it: said, never touched
    asked = []

    def used(copy):
        asked.append(copy["id"])
        if copy["id"] == copies["used"]["id"]:
            raise Stay("terminal")
    facts = lambda copy: {"threads": [] if copy["id"] != copies["none"]["id"] else [{"id": "t", "away": 0, "held": 0}], "used": 0.0}  # noqa: E731
    clean = copy_rules.Cleaner(data, used=used, facts=facts, pull=lambda copy: "")
    own_settings.put(data, "clean_closed", "on")
    later = time.time() + 2 * DAY
    look = clean.run(later, apply=False)
    assert all(c["path"].exists() for c in copies.values()) and copy_rules.last(data) == {}      # looking keeps nothing
    ran = clean.run(later, by="hand")
    for told in (look, ran):
        assert [(one["id"], one["why"]) for one in told["gone"]] == [(copies["goes"]["id"], "deleted")]
        assert {one["id"]: one["why"] for one in told["kept"]} == {copies["changed"]["id"]: "changes", copies["used"]["id"]: "terminal", copies["none"]["id"]: "rule", "99999999": "unknown"}
    assert not copies["goes"]["path"].exists() and all(copies[n]["path"].exists() for n in names[1:]) and (data / "copies/repo-99999999").exists()
    assert ran["gone"][0]["size"] > 0 and ran["by"] == "hand"
    assert copy_rules.last(data) == json.loads(json.dumps(ran)) | {"more": 0}
    # Asked before it is put aside and once more after, for the one that went.
    assert asked.count(copies["goes"]["id"]) >= 3


def test_it_runs_by_itself_once_a_day_and_only_with_a_rule(data, repo):
    copy = chat_copies.create(data, NAME, repo)
    clean = copy_rules.Cleaner(data, used=lambda copy: None, facts=lambda copy: dict(NOBODY), pull=lambda copy: "")
    later = time.time() + 2 * DAY
    clean.tick(later)
    assert copy["path"].exists() and copy_rules.last(data) == {}
    own_settings.put(data, "clean_closed", "on")
    clean.tick(later)
    assert not copy["path"].exists() and copy_rules.last(data)["by"] == "self"
    second = chat_copies.create(data, NAME, repo)
    clean.tick(later + 60)
    assert second["path"].exists()
    clean.tick(later + 2 * DAY)
    assert not second["path"].exists()


def test_a_program_that_is_in_the_folder_keeps_it(copy, data):
    """His own terminal or editor, which Huo did not open."""
    assert copy_rules.somebody_in(copy["path"]) is False
    proc = subprocess.Popen([sys.executable, "-c", "import sys; print('in', flush=True); sys.stdin.read()"], cwd=copy["path"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert proc.stdout.readline().strip() == b"in" and copy_rules.somebody_in(copy["path"]) is True
        with pytest.raises(Stay, match="program"):
            copy_rules.take(data, copy, lambda: None)
        assert (copy["path"] / "app.py").exists()
    finally:
        proc.communicate(timeout=20)


def test_the_reasons_have_words_in_both_languages():
    from baton.i18n import STRINGS
    source = Path(copy_rules.__file__).read_text(encoding="utf-8")
    keys = set(re.findall(r'Stay\("(\w+)"', source)) | set(copy_rules.WHYS)
    for lang in ("en", "es"):
        assert not [key for key in keys if f"cr_{key}" not in STRINGS[lang]]


def test_old_databases_are_read(tmp_path):
    copy_rules.keep_report(tmp_path, {"at": 1.0, "gone": [], "kept": []})
    assert copy_rules.last(tmp_path)["at"] == 1.0
    db.set_meta_value(tmp_path, copy_rules.LAST, "nonsense")
    assert copy_rules.last(tmp_path) == {}
