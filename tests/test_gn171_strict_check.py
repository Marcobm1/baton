"""GN-171: `baton check` validates the task map exactly as the queue does."""

import subprocess
from pathlib import Path

from baton.__main__ import main
from baton.task_map import execution_items

FRONT = """---
name: Demo
status: active
priority: medium
summary: A demo project.
next: First task
updated: 2026-12-07
updated_by: human
---

"""

GOOD = FRONT + """## Next
### Work (GN)
- [ ] [GN-1] First task
  Recommended: claude-code, opus, medium
- [ ] [GN-2] Second task (after: GN-1)
- [ ] [GN-3] Third task (after: GN-2)

## Log
- 2026-12-07 (human): mentions [GN-9] in passing
"""


def check(tmp_path, text, *args, archive=None):
    path = tmp_path / "STATUS.md"
    path.write_text(text, encoding="utf-8")
    if archive is not None:
        (tmp_path / "docs").mkdir(exist_ok=True)
        (tmp_path / "docs" / "tasks-done.md").write_text(archive, encoding="utf-8")
    return main(["check", str(path), *args])


def test_a_valid_map_is_ok(tmp_path, capsys):
    assert check(tmp_path, GOOD) == 0
    assert ": ok (Demo" in capsys.readouterr().out


def test_a_deleted_line_others_wait_for_fails_like_the_queue(tmp_path, capsys):
    """GN-134 (#264): the run deleted its own unchecked line; GN-135 still waited for it."""
    text = GOOD.replace("- [ ] [GN-2] Second task (after: GN-1)\n", "")
    try:
        execution_items(text, "(Owner)")
        raise AssertionError("the queue should refuse this map")
    except ValueError:
        pass
    assert check(tmp_path, text) == 1
    out = capsys.readouterr().out
    assert "task map: Task GN-3 depends on unknown task(s): GN-2." in out
    assert ": ok (" not in out


def test_a_bare_line_under_a_group_fails_with_the_file_line(tmp_path, capsys):
    """GN-142 (#272): a text line right under a group heading stopped the queue."""
    text = GOOD.replace("### Work (GN)\n", "### Work (GN)\nDetails: see docs/work.md.\n")
    assert check(tmp_path, text) == 1
    out = capsys.readouterr().out
    line = text.splitlines().index("Details: see docs/work.md.") + 1
    assert f"task map: Line {line}: expected a group, task, or indented task detail." in out


def test_a_group_without_prefix_fails(tmp_path, capsys):
    assert check(tmp_path, GOOD.replace("### Work (GN)", "### Work")) == 1
    assert "expected ### Group name (PFX)." in capsys.readouterr().out


def test_dependencies_on_archived_tasks_count_only_when_status_links_the_archive(tmp_path, capsys):
    text = GOOD.replace("[GN-1] First task", "[GN-1] First task (after: GN-0)")
    archive = "# Finished tasks\n\n### Work (GN)\n- [x] [GN-0] 2026-12-01 Setup\n"
    # Not linked: the queue does not fetch the archive, so GN-0 is unknown to it.
    assert check(tmp_path, text, archive=archive) == 1
    assert "depends on unknown task(s): GN-0" in capsys.readouterr().out
    linked = text.replace("## Next", "## Done recently\n- Earlier: [finished tasks](docs/tasks-done.md).\n\n## Next")
    assert check(tmp_path, linked, archive=archive) == 0


def test_a_plain_checklist_is_not_held_to_map_rules(tmp_path, capsys):
    text = FRONT + "## Next\n- [ ] Write the README\nSome note.\n- [x] Start\n"
    assert check(tmp_path, text) == 0
    assert ": ok (" in capsys.readouterr().out


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def repo_with(tmp_path, text):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.com")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "commit.gpgsign", "false")
    (tmp_path / "STATUS.md").write_text(text, encoding="utf-8")
    git(tmp_path, "add", "STATUS.md")
    git(tmp_path, "commit", "-q", "-m", "base")


def test_base_reports_an_unchecked_task_that_vanished(tmp_path, capsys):
    """A deleted line nobody waits for passes the parser; only the base shows it is gone."""
    repo_with(tmp_path, GOOD)
    text = GOOD.replace("- [ ] [GN-3] Third task (after: GN-2)\n", "")
    assert check(tmp_path, text) == 0
    capsys.readouterr()
    assert check(tmp_path, text, "--base", "HEAD") == 1
    out = capsys.readouterr().out
    assert "unchecked task GN-3 on HEAD is gone" in out
    assert "GN-9" not in out                              # IDs outside ## Next never count


def test_base_accepts_ticked_moved_and_archived_tasks(tmp_path, capsys):
    repo_with(tmp_path, GOOD)
    ticked = GOOD.replace("- [ ] [GN-3] Third", "- [x] [GN-3] 2026-12-07 Obsolete: covered. Third")
    assert check(tmp_path, ticked, "--base", "HEAD") == 0
    archived = GOOD.replace("- [ ] [GN-3] Third task (after: GN-2)\n", "")
    archive = "### Work (GN)\n- [x] [GN-3] 2026-12-07 Third task\n"
    assert check(tmp_path, archived, "--base", "HEAD", archive=archive) == 0
    assert "is gone" not in capsys.readouterr().out


def test_base_handles_a_new_file_and_an_unknown_ref(tmp_path, capsys):
    repo_with(tmp_path, GOOD)
    other = tmp_path / "sub"
    other.mkdir()
    (other / "STATUS.md").write_text(GOOD, encoding="utf-8")
    assert main(["check", str(other / "STATUS.md"), "--base", "HEAD"]) == 0   # not on the base yet
    capsys.readouterr()
    assert check(tmp_path, GOOD, "--base", "no-such-branch") == 1
    assert "git does not know the ref 'no-such-branch'" in capsys.readouterr().out
    assert check(tmp_path, GOOD, "--base=--upload-pack=x") == 1
    assert "not a git ref" in capsys.readouterr().out


def test_this_repository_map_passes_the_strict_check(capsys):
    assert main(["check", str(Path(__file__).parent.parent / "STATUS.md")]) == 0
    assert ": ok (" in capsys.readouterr().out
