"""GN-76: STATUS.md-only merge conflicts are resolved instead of leaving the PR open.

The text merge is tested on its own; the whole flow runs with a fake GitHub and
real git repositories on disk (a bare "origin", the owner's clone, and a second
clone that plays "another task merged into main meanwhile").
"""

import subprocess
import sys
import time
from pathlib import Path

from baton import runner as runner_mod
from baton.github import GitHubError
from baton.runner import LocalRepos, Runner, Task, TaskStore
import pytest

from baton import status_merge
from baton.status_merge import MapMergeError, clashing_ids, guard_map, merge_status, merge_text
from baton.task_map import execution_items

from test_runner import git, make_repo

PASSED = {"pending": [], "passed": ["test"], "failed": []}

BASE = """---
name: Demo
status: active
next: First task
updated: 2026-11-29
updated_by: human
---

## Done recently
- 2026-11-29: GN-1: first thing.

## Next
### Work (GN)
- [ ] [GN-2] First task
  Do the first thing.
  Recommended: claude-code, opus, high
- [ ] [GN-3] Second task
  Do the second thing.
  Recommended: claude-code, opus, high

## Decisions
- 2026-11-29 (human): keep it small.

## Log
- 2026-11-29 (human): started.
"""

# The task (GN-2): ticks itself, adds GN-4, a decision, a log line.
OURS = (BASE
        .replace("next: First task", "next: Follow-up from GN-2")
        .replace("updated: 2026-11-29\nupdated_by: human", "updated: 2026-11-30\nupdated_by: claude-code")
        .replace("## Done recently\n", "## Done recently\n- 2026-11-30: GN-2: first task done.\n")
        .replace("- [ ] [GN-2] First task", "- [x] [GN-2] 2026-11-30 First task")
        .replace("  Do the second thing.\n  Recommended: claude-code, opus, high\n",
                 "  Do the second thing.\n  Recommended: claude-code, opus, high\n"
                 "- [ ] [GN-4] Follow-up from GN-2\n  Check the follow-up.\n"
                 "  Recommended: codex, gpt-6.2-sol, medium\n")
        .replace("## Decisions\n", "## Decisions\n- 2026-11-30 (claude-code): GN-2: decided A.\n")
        .replace("## Log\n", "## Log\n- 2026-11-30 (claude-code): GN-2: did it; added GN-4.\n"))

# Main meanwhile (another task, GN-3): ticks GN-3 and gives GN-4 to another task.
THEIRS = (BASE
          .replace("updated: 2026-11-29\nupdated_by: human", "updated: 2026-11-30\nupdated_by: codex")
          .replace("## Done recently\n", "## Done recently\n- 2026-11-30: GN-3: second task done.\n")
          .replace("- [ ] [GN-3] Second task", "- [x] [GN-3] 2026-11-30 Second task")
          .replace("  Do the second thing.\n  Recommended: claude-code, opus, high\n",
                   "  Do the second thing.\n  Recommended: claude-code, opus, high\n"
                   "- [ ] [GN-4] Another idea from GN-3\n  Try the other idea.\n"
                   "  Recommended: claude-code, sonnet, low\n")
          .replace("## Decisions\n", "## Decisions\n- 2026-11-30 (codex): GN-3: decided B.\n")
          .replace("## Log\n", "## Log\n- 2026-11-30 (codex): GN-3: did it; added GN-4.\n"))


def _merged(base=BASE, ours=OURS, theirs=THEIRS, **extra):
    files = lambda status: {"STATUS.md": status, **extra.get("archives", {})}  # noqa: E731
    return merge_status(files(base), files(ours), files(theirs), today="2026-11-30")


# --------------------------------------------------------------- text merge
def test_main_wins_and_the_task_lines_are_reapplied():
    result = _merged()
    status = result.files["STATUS.md"]
    # Both sides' log lines, decisions and "done" lines; the task's on top (it merges last).
    assert status.index("(claude-code): GN-2: did it") < status.index("(codex): GN-3: did it")
    assert "GN-2: decided A." in status and "GN-3: decided B." in status
    assert "GN-2: first task done." in status and "GN-3: second task done." in status
    # Front matter: the task's values, `updated` never older than main's.
    assert "updated_by: claude-code" in status and "next: Follow-up from GN-2" in status
    assert "updated: 2026-11-30" in status and status.count("updated_by:") == 1
    # Both ticks were archived by the compaction; nothing is duplicated.
    done = result.files["docs/tasks-done.md"]
    assert "- [x] [GN-2] 2026-11-30 First task" in done and "- [x] [GN-3] 2026-11-30 Second task" in done
    assert "[GN-2]" not in status and "[GN-3]" not in status
    assert "<<<<<<<" not in status


def test_a_new_task_id_taken_on_main_gets_the_next_free_one():
    result = _merged()
    status = result.files["STATUS.md"]
    assert result.renames == {"GN-4": "GN-5"}
    assert "- [ ] [GN-4] Another idea from GN-3" in status          # main's keeps its ID
    assert "- [ ] [GN-5] Follow-up from GN-2" in status
    assert "GN-2: did it; added GN-5." in status                    # the task's lines follow
    # Main's new task stays first: it merged first.
    assert status.index("[GN-4] Another idea") < status.index("[GN-5] Follow-up")


def test_the_next_free_id_skips_archived_and_mentioned_ids():
    theirs_archive = "# Finished tasks\n\n### Work (GN)\n- [x] [GN-7] 2026-11-30 Old\n"
    renames = clashing_ids({"STATUS.md": BASE}, {"STATUS.md": OURS},
                           {"STATUS.md": THEIRS, "docs/tasks-done.md": theirs_archive})
    assert renames == {"GN-4": "GN-8"}


def test_the_same_task_on_both_sides_is_not_renamed():
    theirs = THEIRS.replace("[GN-4] Another idea from GN-3", "[GN-4] Follow-up from GN-2")
    assert clashing_ids({"STATUS.md": BASE}, {"STATUS.md": OURS}, {"STATUS.md": theirs}) == {}


def test_a_task_entry_the_task_changed_is_taken_whole_from_the_task():
    # Seen with GN-71 on 2026-11-30: main shortened GN-2's description while the task
    # ticked GN-2 and dropped it; main's new description lines must not stay orphaned.
    theirs = BASE.replace("  Do the first thing.\n", "  Shorter first thing.\n  See docs/first.md.\n")
    ours = BASE.replace("- [ ] [GN-2] First task\n  Do the first thing.\n  Recommended: claude-code, opus, high\n",
                        "- [x] [GN-2] 2026-11-30 First task\n")
    status = _merged(ours=ours, theirs=theirs).files["STATUS.md"]
    assert "Shorter first thing" not in status and "docs/first.md" not in status
    assert "Do the first thing" not in status and "[GN-2]" not in status   # ticked, then archived
    assert "- [ ] [GN-3] Second task\n  Do the second thing." in status


def test_untouched_files_stay_as_they_are():
    archive = "# History\n\n- 2026-11-01 (human): old line.\n"
    result = _merged(theirs=BASE, archives={"docs/history.md": archive})
    assert result.files["docs/history.md"].startswith(archive)
    assert result.renames == {}


def test_crlf_files_keep_their_line_endings():
    crlf = lambda text: text.replace("\n", "\r\n")  # noqa: E731
    result = _merged(crlf(BASE), crlf(OURS), crlf(THEIRS))
    status = result.files["STATUS.md"]
    assert "GN-2: decided A." in status and "\r\n" in status and "\n" not in status.replace("\r\n", "")


# AO-24, PR #414: the ``## Next`` section at the merge base (7a54457), on main (7bdea58)
# and on AO-02's branch (first parent of 8ab99ae). AO-02 finished and was compacted on
# the branch while main dropped AO-04 and added four tasks. Every entry ends with the
# same "Recommended" line, so a line-by-line delete kept AO-02's last line alone under
# the group heading and `baton check` refused the map.
_REC = "  Recommended: claude-code, opus, high\n"
_AO02 = ("- [ ] [AO-02] A follow-up resumes the agent's own session\n"
         "  First check with the installed CLIs whether `claude -p --resume <id>` works.\n"
         "  Check: a fake CLI that records its arguments: the second run carries the id.\n"
         "  [Plan](docs/agents-plan.md#ao-02)\n" + _REC)
_AO07 = "- [ ] [AO-07] Plan first, approve on the phone (after: AO-02)\n"
_AO07_DESC = ("  A \"Plan first\" box for Claude Code and Codex: stage one read-only ends with the plan.\n"
              "  Check: a fake CLI in plan mode: no write in stage one.\n")
_AO07_TAIL = "  [Plan](docs/agents-plan.md#ao-07)\n" + _REC
_AO05 = "- [ ] [AO-05] What each task cost\n  [Plan](docs/agents-plan.md#ao-05)\n" + _REC
_AO06 = "- [ ] [AO-06] Who delivers working code (after: AO-05)\n  [Plan](docs/agents-plan.md#ao-06)\n" + _REC
_NEW = "".join(f"- [ ] [{tid}] {title}\n  [Plan](docs/agents-plan.md#{tid.lower()})\n  Recommended: claude-code, opus, {eff}\n"
               for tid, title, eff in (("AO-09", "Places per agent or model", "medium"),
                                       ("AO-08", "An agent asks for a worker; he approves", "high"),
                                       ("AO-11", "Send now without cutting the turn (Claude chats)", "medium"),
                                       ("AO-10", "What it was allowed, and what it did", "high")))
_HEAD = "## Next\n### Agents and orchestrator (AO)\n"
_TAIL = "### Workspace improvements (WS)\n- [ ] [WS-10] Review execution signals\n"
AO24_BASE = (_HEAD + "- [x] [AO-04] 2026-12-20 A task asks him a question while it runs\n"
             "  [Plan](docs/agents-plan.md#ao-04)\n" + _AO02 + _AO07 + _AO07_TAIL + _AO05 + _AO06 + _TAIL)
AO24_OURS = _HEAD + _AO07 + _AO07_DESC + _AO07_TAIL + _AO05 + _AO06 + _TAIL
AO24_THEIRS = _HEAD + _AO02 + _AO07 + _AO07_TAIL + _AO05 + _AO06 + _NEW + _TAIL
# The queue reads the archive only when STATUS.md links it; AO-07 depends on AO-02.
AO24_FRONT = ("---\nname: Demo\nupdated: 2026-12-20\n---\n\n## Done recently\n"
              "- Earlier: [finished tasks](docs/tasks-done.md).\n\n")
AO24_ARCHIVE = ("# Finished tasks\n\n### Agents and orchestrator (AO)\n- [x] [AO-04] 2026-12-20 A task\n"
                "- [x] [AO-02] 2026-12-20 A follow-up resumes the agent's own session\n")
_SIDES = dict(ours_archive=AO24_ARCHIVE, theirs_archive=AO24_ARCHIVE, owner_tag="(Marco)")


def _strict(text: str) -> None:
    execution_items(text, "(Marco)", frozenset({"AO-02", "AO-04"}))


def test_ao24_a_removed_entry_goes_whole_even_when_its_lines_repeat():
    merged = merge_text(AO24_BASE, AO24_OURS, AO24_THEIRS)
    assert merged == _HEAD + _AO07 + _AO07_DESC + _AO07_TAIL + _AO05 + _AO06 + _NEW + _TAIL
    _strict(merged)                     # what `baton check` refused before the fix
    for text in (AO24_BASE, AO24_OURS, AO24_THEIRS):
        _strict(text)                   # each side was valid on its own


def test_ao24_the_whole_status_merge_gives_a_valid_map():
    files = lambda next_: {"STATUS.md": AO24_FRONT + next_, "docs/tasks-done.md": AO24_ARCHIVE}  # noqa: E731
    result = merge_status(files(AO24_BASE), files(AO24_OURS), files(AO24_THEIRS), today="2026-12-20",
                          owner_tag="(Marco)")
    status = result.files["STATUS.md"]
    assert "### Agents and orchestrator (AO)\n- [ ] [AO-07]" in status
    assert "[AO-02]" not in status and result.repairs == []
    execution_items(status, "(Marco)", frozenset({"AO-02", "AO-04"}))


def _guard(broken: str, ours: str = AO24_OURS):
    return guard_map(broken, AO24_ARCHIVE, AO24_FRONT + AO24_BASE, AO24_FRONT + ours,
                     AO24_FRONT + AO24_THEIRS, **_SIDES)


def test_ao24_the_guard_drops_an_orphan_copied_from_a_removed_entry():
    # What #414 got: AO-02's last line alone under the heading (file line 11).
    broken = AO24_FRONT + _HEAD + _REC + _AO07 + _AO07_TAIL + _AO05 + _AO06 + _TAIL
    fixed, repairs = _guard(broken)
    assert fixed == AO24_FRONT + _HEAD + _AO07 + _AO07_TAIL + _AO05 + _AO06 + _TAIL
    assert len(repairs) == 1 and "line 11" in repairs[0] and "Recommended" in repairs[0]


def test_ao24_the_guard_names_the_line_it_cannot_repair():
    broken = AO24_FRONT + _HEAD + "  Something nobody wrote before\n" + _AO07 + _AO07_TAIL + _TAIL
    with pytest.raises(MapMergeError, match=r"Line 11: expected a group, task, or indented task detail"):
        _guard(broken)


def test_ao24_the_guard_leaves_a_map_alone_when_a_side_was_already_broken():
    broken = AO24_FRONT + _HEAD + "  Something nobody wrote before\n" + _AO07 + _AO07_TAIL + _TAIL
    assert _guard(broken, ours=broken[len(AO24_FRONT):]) == (broken, [])


# ---------------------------------------------------------- the whole flow
class FakeGitHub:
    """Merges like GitHub: refuses (405) when the branch conflicts with main."""

    def __init__(self, origin: Path, before_merge=None):
        self.origin, self.before_merge = origin, before_merge
        self.merged, self.refused = [], 0

    def checks(self, repo, sha):
        return PASSED

    def comment(self, repo, number, body):
        pass

    def invalidate(self):
        pass

    def merge(self, repo, number, sha):
        if self.before_merge:
            hook, self.before_merge = self.before_merge, None
            hook()                       # main moves while the tests ran
        probe = subprocess.run(["git", "-C", str(self.origin), "merge-tree", "--write-tree",
                                "main", sha], capture_output=True, text=True)
        if probe.returncode:
            self.refused += 1
            raise GitHubError("GitHub did not merge the pull request (405: merge conflicts).", status=405)
        self.merged.append((number, sha))


def _seed(work: Path) -> None:
    (work / "STATUS.md").write_text(BASE, encoding="utf-8", newline="")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "status")
    git(work, "push", "-q", "origin", "main")


def _push_to_main(tmp_path: Path, origin: Path, files: dict[str, str]) -> None:
    other = tmp_path / "other"
    if not other.exists():
        subprocess.run(["git", "clone", "-q", str(origin), str(other)], check=True)
        git(other, "config", "user.email", "o@example.com")
        git(other, "config", "user.name", "O")
        git(other, "config", "commit.gpgsign", "false")
    git(other, "pull", "-q", "origin", "main")
    for name, text in files.items():
        (other / name).write_text(text, encoding="utf-8", newline="")
    git(other, "add", "-A")
    git(other, "commit", "-qm", "another task")
    git(other, "push", "-q", "origin", "main")


def _run(tmp_path, monkeypatch, *, task_files, main_files=None, before_merge=None, agent="codex"):
    """Start a task whose agent writes `task_files`; `main_files` land on main while it runs."""
    work, origin = make_repo(tmp_path)
    _seed(work)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = FakeGitHub(origin, before_merge and (lambda: before_merge(tmp_path, origin)))
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="",
               local_provider="ollama", git_name="Baton", git_email="baton@localhost",
               open_pr=lambda *a: "https://github.com/x/demo/pull/9", github=gh,
               auto_merge=True, quota_left=lambda agent: None)
    r.ci_poll, r.ci_grace = 0.01, 0.05
    r.agents_available = lambda: {a: "" for a in runner_mod.AGENTS}
    script = tmp_path / "agent.py"
    lines = ["import sys", "sys.stdin.read()"]
    for name, text in task_files.items():
        lines.append(f"open({name!r}, 'w', encoding='utf-8', newline='').write({text!r})")
    script.write_text("\n".join(lines), encoding="utf-8")

    def agent_cmd(task, wt, restricted=False):
        if main_files:                  # another task merged while this one worked
            _push_to_main(tmp_path, origin, main_files)
        return [sys.executable, str(script)]

    r._agent_cmd = agent_cmd
    r.submit(Task(id="t1", repo="x/demo", title="GN-2", details="", agent=agent, where="local",
                  created_at=time.time(), branch="baton/t1", base="main"))
    for _ in range(600):
        t = store.get("t1")
        if t and t.status not in ("queued", "running"):
            return t, gh, origin
        time.sleep(0.05)
    raise AssertionError("task did not finish")


def _show(origin: Path, ref: str, name: str) -> str:
    return subprocess.run(["git", "-C", str(origin), "show", f"{ref}:{name}"], capture_output=True,
                          text=True, encoding="utf-8", check=True).stdout


def _head(origin: Path, ref: str) -> str:
    return subprocess.run(["git", "-C", str(origin), "rev-parse", ref], capture_output=True,
                          text=True, check=True).stdout.strip()


def test_status_only_conflicts_are_merged_and_the_pr_merges(tmp_path, monkeypatch):
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": OURS, "DONE.md": "x"},
                         main_files={"STATUS.md": THEIRS})
    assert t.status == "done" and t.merged, t.message
    head = _head(origin, "baton/t1")
    assert gh.merged == [(9, head)] and gh.refused == 0
    # The branch now has main as a parent: a merge commit Baton pushed.
    parents = subprocess.run(["git", "-C", str(origin), "rev-list", "--parents", "-n", "1", head],
                             capture_output=True, text=True, check=True).stdout.split()
    assert _head(origin, "main") in parents[1:]
    status = _show(origin, "baton/t1", "STATUS.md")
    assert "GN-2: decided A." in status and "GN-3: decided B." in status
    assert "- [ ] [GN-5] Follow-up from GN-2" in status and "- [ ] [GN-4] Another idea" in status
    assert "[GN-2]" in _show(origin, "baton/t1", "docs/tasks-done.md")
    assert "<<<<<<<" not in status


def test_other_conflicts_leave_the_pr_open_as_before(tmp_path, monkeypatch):
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": OURS, "README.md": "mine\n"},
                         main_files={"STATUS.md": THEIRS, "README.md": "theirs\n"})
    assert t.status == "done" and not t.merged and gh.merged == []
    assert "merge conflicts" in t.message and "README.md" in t.message
    assert "STATUS.md" not in t.message
    # Nothing was merged into the branch or pushed.
    assert _show(origin, "baton/t1", "STATUS.md") == OURS


def test_a_clean_branch_is_not_touched(tmp_path, monkeypatch):
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"DONE.md": "x"},
                         main_files={"OTHER.md": "y"})
    assert t.status == "done" and t.merged, t.message
    head = _head(origin, "baton/t1")
    assert gh.merged == [(9, head)]
    # No merge commit: GitHub merges it as it is.
    parents = subprocess.run(["git", "-C", str(origin), "rev-list", "--parents", "-n", "1", head],
                             capture_output=True, text=True, check=True).stdout.split()
    assert len(parents) == 2


def test_main_moving_during_the_tests_is_merged_on_the_next_round(tmp_path, monkeypatch):
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": OURS},
                         before_merge=lambda tmp, origin: _push_to_main(tmp, origin, {"STATUS.md": THEIRS}))
    assert t.status == "done" and t.merged, t.message
    assert gh.refused == 1 and gh.merged == [(9, _head(origin, "baton/t1"))]
    status = _show(origin, "baton/t1", "STATUS.md")
    assert "GN-2: did it; added GN-5." in status and "GN-3: did it; added GN-4." in status


def test_ao24_a_merge_that_breaks_the_map_stops_before_pushing(tmp_path, monkeypatch):
    real = status_merge.merge_text

    def breaks_the_map(*args, **kwargs):  # a merge bug the guard cannot repair
        return real(*args, **kwargs).replace("### Work (GN)\n", "### Work (GN)\n  A stray line\n")

    monkeypatch.setattr(status_merge, "merge_text", breaks_the_map)
    t, gh, origin = _run(tmp_path, monkeypatch, task_files={"STATUS.md": OURS},
                         main_files={"STATUS.md": THEIRS})
    assert t.status == "done" and not t.merged and gh.merged == []
    assert "broke the task map" in t.message and "Line 17:" in t.message, t.message
    # Nothing was merged into the branch or pushed.
    assert _show(origin, "baton/t1", "STATUS.md") == OURS
