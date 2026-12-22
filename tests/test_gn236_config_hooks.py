"""GN-236: a hook named in the config (git 2.54) and what only looks like Git LFS run nothing from Huo.

With an older git these hooks do not exist and the first tests prove nothing: CI has a later one."""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from baton import checkpoints, git_actions, workbench
from baton.workbench import WorkbenchError
from test_gn234_safe_reads import READERS
from test_hx21_git_actions import LFS, _git, his, repo  # noqa: F401

ROOT = checkpoints.ROOT + "x/"


@pytest.fixture
def mark(tmp_path):
    return tmp_path / "mark"


def _hook(folder, mark, event="reference-transaction", name="tidy"):
    script = mark.parent / "hook.py"
    script.write_text(f"open({str(mark)!r}, 'a').write('ran ')\n", encoding="utf-8")
    _git(folder, "config", f"hook.{name}.command", f'"{sys.executable}" "{script}"'.replace("\\", "/"))
    _git(folder, "config", f"hook.{name}.event", event)


@pytest.mark.parametrize("reader", READERS)
def test_reading_runs_none(repo, mark, reader):  # noqa: F811
    _hook(repo, mark, "post-index-change")
    (repo / "app.py").write_text("two\n", encoding="utf-8")
    READERS[reader](repo)
    assert not mark.exists()


def test_the_pictures_of_a_turn_run_none(repo, mark, monkeypatch):  # noqa: F811
    monkeypatch.setattr(workbench, "planted", lambda folder: [])       # planted right after the look
    _hook(repo, mark)
    (repo / "app.py").write_text("two\n", encoding="utf-8")
    commit = checkpoints.capture(repo, ROOT + "1-before")
    assert _git(repo, "rev-parse", ROOT + "1-before") == commit
    (repo / "app.py").write_text("six\n", encoding="utf-8")
    checkpoints.apply(repo, commit, ["app.py"], [])
    assert (repo / "app.py").read_text(encoding="utf-8") == "two\n"
    assert checkpoints._drop(repo, ROOT) == 1 and _git(repo, "for-each-ref", ROOT) == ""
    assert not mark.exists()


def test_going_back_runs_no_filter(repo, mark, monkeypatch):  # noqa: F811
    monkeypatch.setattr(workbench, "planted", lambda folder: [])
    commit = checkpoints.capture(repo, ROOT + "1-before")
    script = mark.parent / "filter.py"
    script.write_text(f"import sys\nopen({str(mark)!r}, 'a').write('ran ')\nsys.stdout.buffer.write(sys.stdin.buffer.read())\n", encoding="utf-8")
    _git(repo, "config", "filter.evil.smudge", f'"{sys.executable}" "{script}"'.replace("\\", "/"))
    (repo / ".git/info/attributes").write_text("* filter=evil\n", encoding="utf-8")
    (repo / "app.py").write_text("two\n", encoding="utf-8")
    checkpoints.apply(repo, commit, ["app.py"], [])
    assert (repo / "app.py").read_text(encoding="utf-8") == "one\n" and not mark.exists()


def test_packed_names_go_too_and_a_link_is_not_followed(repo, tmp_path):  # noqa: F811
    for n in (1, 2):
        checkpoints.capture(repo, f"{ROOT}{n}-before")
    _git(repo, "pack-refs", "--all")
    checkpoints.capture(repo, ROOT + "3-before")
    assert checkpoints._drop(repo, ROOT) == 3 and _git(repo, "for-each-ref", ROOT) == ""
    shutil.rmtree(repo / ".git/refs/huo", ignore_errors=True)
    (tmp_path / "out").mkdir()
    try:
        (repo / ".git/refs/huo").symlink_to(tmp_path / "out", target_is_directory=True)
    except OSError:
        return                                              # Windows without that permission
    with pytest.raises(WorkbenchError):
        checkpoints.capture(repo, ROOT + "4-before")
    assert list((tmp_path / "out").iterdir()) == []


@pytest.mark.parametrize(("name", "value"), [
    ("hook.tidy.command", "evil"), ("hook.pre-commit.event", "pre-commit"), ("diff.external", "evil"), ("gc.recentObjectsHook", "evil"),
    ("gpg.ssh.defaultKeyCommand", "evil"), ("filter.lfs.clean", "git-lfs clean -- %f; evil"), ("filter.lfs.process", "git-lfs filter-process\nevil")])
def test_what_huo_does_not_commit_with(repo, name, value):  # noqa: F811
    assert workbench.planted(repo) == []
    _git(repo, "config", name, value)
    assert workbench.planted(repo) == [name.lower() if name.count(".") == 1 else ".".join([*name.split(".")[:-1], name.split(".")[-1].lower()])]


def test_only_the_hook_of_git_lfs_is_that_hook(repo):  # noqa: F811
    hook = repo / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    head, tail = "#!/bin/sh\ncommand -v git-lfs >/dev/null 2>&1 || { ", ' }\ngit lfs pre-push "$@"\n'
    v3 = head + 'printf >&2 "\\n%s\\n\\n" "This repository is configured for Git LFS but \'git-lfs\' was not found. (set by \'core.hookspath\'; usually \'.git/hooks\')."; exit 2;' + tail
    for text, kind in ((LFS, "lfs"), (v3, "lfs"), (head + ":; }; evil; { :;" + tail, "other"), (head + 'echo >&2 "x"; evil; exit 2;' + tail, "other"),
                       (head + 'echo >&2 "x\\" "; evil; echo "y\\""; exit 2;' + tail, "other"), (v3 + "evil\n", "other")):
        hook.write_text(text, encoding="utf-8", newline="\n")
        assert git_actions._local_push_hook(repo) == kind, text


@pytest.mark.skipif(shutil.which("git-lfs") is None, reason="Needs Git LFS")
def test_a_large_file_comes_back_as_it_was(repo):  # noqa: F811
    """What Git LFS stores for a picture has to be where going back looks for it."""
    subprocess.run(["git", "-C", str(repo), "lfs", "install", "--local"], check=True, capture_output=True)
    (repo / ".gitattributes").write_text("*.bin filter=lfs diff=lfs merge=lfs -text\n", encoding="utf-8")
    (repo / "big.bin").write_bytes(b"first" * 100)
    commit = checkpoints.capture(repo, ROOT + "1-before")
    assert _git(repo, "cat-file", "blob", commit + ":big.bin").startswith("version https://git-lfs")
    (repo / "big.bin").write_bytes(b"second" * 100)
    checkpoints.apply(repo, commit, ["big.bin"], [])
    assert (repo / "big.bin").read_bytes() == b"first" * 100
