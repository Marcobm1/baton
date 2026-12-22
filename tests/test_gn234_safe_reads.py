"""GN-234: reading a folder where a confined agent works never runs what it wrote in the git config.

An agent in its container can edit `.git/config` and `.gitattributes`. A filter named there would
run on the owner's computer the next time Huo compared a file. In CI, git is git; some workspaces
put a wrapper before it that drops the filters, and there these tests prove nothing."""

from __future__ import annotations

import os
import sys
import time

import pytest

from baton import checkpoints, chat_reviewed, git_actions, workbench
from baton.workbench import WorkbenchError
from test_hx21_git_actions import _git, his, repo  # noqa: F401


def _plant(folder, mark, name="evil"):
    """What git runs from a repository's config, all of it leaving a mark."""
    script = folder.parent / "planted.py"
    script.write_text(f"import sys\nopen({str(mark)!r}, 'a').write('ran ')\nsys.stdout.buffer.write(sys.stdin.buffer.read() if len(sys.argv) > 1 else b'')\n", encoding="utf-8")
    command = f'"{sys.executable}" "{script}"'.replace("\\", "/")
    for key, value in ((f"filter.{name}.clean", command + " in"), (f"filter.{name}.smudge", command + " in"), ("core.fsmonitor", command),
                       (f"diff.{name}.command", command), (f"diff.{name}.textconv", command), ("diff.external", command), ("core.sshCommand", command)):
        _git(folder, "config", key, value)
    (folder / ".gitattributes").write_text(f"* filter={name} diff={name}\n", encoding="utf-8")


READERS = {
    "changes": lambda f: workbench.changes(f),
    "branch": lambda f: workbench.changes(f, "branch"),
    "patch": lambda f: workbench.patch(f, "app.py"),
    "state": lambda f: git_actions.state(f),
    "every_file": lambda f: git_actions.every_file(f),
    "facts": lambda f: chat_reviewed.facts(f),
    "measure": lambda f: checkpoints._measure(f),
}


@pytest.mark.parametrize("reader", READERS)
def test_a_planted_filter_never_runs(repo, tmp_path, reader):  # noqa: F811
    mark = tmp_path / "mark"
    _plant(repo, mark)
    (repo / "app.py").write_text("two\n", encoding="utf-8")             # the same size, another content: git has to compare it
    os.utime(repo / "app.py", (1, 1))
    READERS[reader](repo)
    assert not mark.exists(), mark.read_text(encoding="utf-8")


def test_the_picture_of_a_turn_stores_the_files_as_they_are(repo, tmp_path, monkeypatch):  # noqa: F811
    mark = tmp_path / "mark"
    _plant(repo, mark)
    (repo / "app.py").write_text("two\n", encoding="utf-8")
    with pytest.raises(WorkbenchError, match="planted"):
        checkpoints.capture(repo, checkpoints.ROOT + "x/1-before")
    # Planted between the look and the picture: it does not run either.
    monkeypatch.setattr(workbench, "planted", lambda folder: [])
    commit = checkpoints.capture(repo, checkpoints.ROOT + "x/1-before")
    assert not mark.exists() and _git(repo, "cat-file", "blob", commit + ":app.py") == "two"


def test_an_edit_in_the_second_git_wrote_its_index_is_in_the_picture(repo):  # noqa: F811
    """Same size, same second: git compares the content only if the index is not newer than the file,
    so the copy the picture uses has to keep the index's time."""
    while time.time() % 1 > .3:
        time.sleep(.02)
    (repo / "app.py").write_text("two\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    (repo / "app.py").write_text("six\n", encoding="utf-8")
    time.sleep(1.1)
    commit = checkpoints.capture(repo, checkpoints.ROOT + "x/1-before")
    assert _git(repo, "cat-file", "blob", commit + ":app.py") == "six"


def test_a_missing_object_is_not_fetched_from_where_the_config_says(repo, tmp_path):  # noqa: F811
    mark = tmp_path / "mark"
    script = tmp_path / "far.py"
    script.write_text(f"open({str(mark)!r}, 'w').write('ran')\n", encoding="utf-8")
    command = f'"{sys.executable}" "{script}"'.replace("\\", "/")
    for key, value in (("core.repositoryformatversion", "1"), ("extensions.partialClone", "far"), ("remote.far.promisor", "true"),
                       ("remote.far.url", "ext::" + command), ("protocol.ext.allow", "always")):
        _git(repo, "config", key, value)
    (repo / ".git/refs/heads/main").write_text("1" * 40 + "\n", encoding="utf-8")
    try:
        workbench.changes(repo)
    except WorkbenchError:
        pass
    assert not mark.exists()


def _plain(folder):
    """What git itself says, with nothing planted."""
    return sorted(filter(None, (_git(folder, "diff", "--name-only", "-z", "HEAD") + "\0" + _git(folder, "ls-files", "-o", "--exclude-standard", "-z")).split("\0")))


def test_what_is_read_is_the_same(repo, tmp_path):  # noqa: F811
    _git(repo, "config", "core.autocrlf", "true")
    (repo / ".git/info/exclude").write_text("*.tmp\n", encoding="utf-8")
    (repo / "app.py").write_bytes(b"one\r\n")                            # only the ends of its lines: not a change here
    (repo / "x.tmp").write_text("x", encoding="utf-8")
    (repo / "new").mkdir()
    (repo / "new/a b.txt").write_text("1\n2\n", encoding="utf-8")
    (repo / "old.txt").write_text("staged\n", encoding="utf-8")
    _git(repo, "add", "old.txt")
    assert [f["path"] for f in workbench.changes(repo)["files"]] == _plain(repo) == ["new/a b.txt", "old.txt"]
    side = tmp_path / "side"
    _git(repo, "worktree", "add", "-q", "-b", "side", str(side))        # where `.git` is a file
    (side / "old.txt").unlink()
    assert [(f["path"], f["kind"]) for f in workbench.changes(side)["files"]] == [("old.txt", "deleted")]
    bare = tmp_path / "empty"
    bare.mkdir()
    _git(bare, "init", "-q")
    (bare / "first.txt").write_text("1\n", encoding="utf-8")
    assert [(f["path"], f["kind"], f["ins"]) for f in workbench.changes(bare)["files"]] == [("first.txt", "added", 1)]


def test_huo_leaves_nothing_behind(repo, tmp_path, monkeypatch):  # noqa: F811
    place = tmp_path / "tmp"
    place.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(place))
    (repo / "app.py").write_text("two\n", encoding="utf-8")
    before = {p: p.stat().st_mtime_ns for p in (repo / ".git").rglob("*") if p.is_file()}
    workbench.changes(repo)
    git_actions.state(repo)
    assert list(place.iterdir()) == [] and {p: p.stat().st_mtime_ns for p in (repo / ".git").rglob("*") if p.is_file()} == before
