"""GN-174: after each merge, check the task maps it touched; repair two known shapes, alert otherwise.

The text repairs are pure functions. `MapGuard` runs with a fake GitHub (files by
path, checks by commit). The Hub's new GitHub calls run against httpx's
MockTransport, and `finish_pr` is run for real (git on disk) to see it start the guard.
"""

import json
import sys
import time

import httpx

from baton import github as github_mod, runner as runner_mod
from baton.map_guard import RESTORED_NOTE, MapGuard, map_paths, project_id, repair_map
from baton.notify import Notifier
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.status_check import map_problems

from test_runner import make_repo

TAG = "(Marco)"
HEAD = "---\nname: Demo\nupdated: 2026-12-07\n---\n\n"
TAIL = """
## Done recently
- Earlier: [finished tasks](docs/tasks-done.md).

## Log
- 2026-12-07 (human): start
"""
GN1 = """- [ ] [GN-1] First task
  Some description.
  Recommended: claude-code, opus, high
"""
VALID = HEAD + "## Next\n### Merge reliability (MR)\n" + GN1 + "- [ ] [GN-2] Second task (after: GN-1)\n" + TAIL
ARCHIVE = "# Finished tasks\n\n### Merge reliability (MR)\n- [x] [GN-0] 2026-12-01 Older task\n"
PASSED = {"pending": [], "passed": ["test"], "failed": [], "failed_ids": []}
FAILED = {"pending": [], "passed": [], "failed": ["test"], "failed_ids": []}


def _valid(status: str, archive: str) -> bool:
    return map_problems(status, TAG, archive) == []


# ------------------------------------------------------------------ the text
def test_a_valid_map_needs_no_repair():
    r = repair_map(VALID, ARCHIVE, TAG, before=VALID)
    assert not r.changed and not r.problem and r.fixes == []


def test_a_plain_checklist_is_not_a_map():
    plain = HEAD + "## Next\n- [ ] do this\nfree text\n" + TAIL
    assert not repair_map(plain, "", TAG, before=plain).changed and not repair_map(plain, "", TAG).problem


def test_a_deleted_unchecked_task_is_restored_as_done_in_the_archive():
    """GN-134 (#264): the run deleted its own line; GN-2 now depends on an unknown task."""
    after = VALID.replace(GN1, "")
    assert not _valid(after, ARCHIVE)
    r = repair_map(after, ARCHIVE, TAG, before=VALID, today="2026-12-07")
    assert r.problem == "" and r.status is None          # STATUS.md already links the archive
    assert r.fixes == ["restored GN-1 as done in docs/tasks-done.md (the merge deleted it unticked)"]
    assert r.archive == ARCHIVE + f"- [x] [GN-1] 2026-12-07 First task\n  {RESTORED_NOTE}\n"
    assert _valid(after, r.archive)


def test_restoring_links_the_archive_when_status_md_does_not():
    before = VALID.replace(TAIL, "\n## Log\n- 2026-12-07 (human): start\n")
    after = before.replace(GN1, "")
    r = repair_map(after, "", TAG, before=before, today="2026-12-07")
    assert r.status is not None and "[docs/tasks-done.md](docs/tasks-done.md)" in r.status
    assert r.archive.startswith("# Finished tasks") and "### Merge reliability (MR)\n- [x] [GN-1]" in r.archive
    assert _valid(r.status, r.archive)


def test_a_task_the_merge_ticked_and_archived_is_not_restored():
    after = VALID.replace(GN1, "")
    archive = ARCHIVE + "- [x] [GN-1] 2026-12-07 First task\n"
    assert not repair_map(after, archive, TAG, before=VALID).changed


def test_a_bare_line_after_a_task_is_indented_into_it():
    broken = VALID.replace("- [ ] [GN-2]", "See the plan in docs/plan.md.\n- [ ] [GN-2]")
    assert not _valid(broken, ARCHIVE)
    r = repair_map(broken, ARCHIVE, TAG)
    assert r.problem == "" and r.archive is None
    assert "  Recommended: claude-code, opus, high\n  See the plan in docs/plan.md.\n- [ ] [GN-2]" in r.status
    line = broken.splitlines().index("See the plan in docs/plan.md.") + 1
    assert r.fixes == [f"indented the bare line {line} into the task above"]
    assert _valid(r.status, ARCHIVE)


def test_a_bare_line_under_a_group_heading_moves_into_its_first_task():
    """GN-142 (#272): a pointer line right under the heading; #273 moved it into GN-146 by hand."""
    broken = VALID.replace("### Merge reliability (MR)\n", "### Merge reliability (MR)\nDetails: docs/x.md.\n")
    r = repair_map(broken, ARCHIVE, TAG)
    assert r.problem == ""
    # Into the first task, before its closing "Recommended:" line.
    assert ("- [ ] [GN-1] First task\n  Some description.\n  Details: docs/x.md.\n"
            "  Recommended: claude-code, opus, high\n") in r.status
    assert "group's first task" in r.fixes[0]
    assert _valid(r.status, ARCHIVE)


def test_an_unknown_shape_is_reported_with_the_files_line_and_not_changed():
    broken = VALID.replace("- [ ] [GN-2]", "- [ ] Second task without an ID\n- [ ] [GN-2]")
    r = repair_map(broken, ARCHIVE, TAG, before=VALID)
    assert not r.changed and r.fixes == []
    line = broken.splitlines().index("- [ ] Second task without an ID") + 1
    assert r.problem == f"Line {line}: expected a task ID and title."


def test_a_bare_line_in_a_group_without_tasks_is_reported():
    broken = VALID.replace(TAIL, "") + "### Empty (EM)\nJust a note.\n" + TAIL
    r = repair_map(broken, ARCHIVE, TAG)
    assert not r.changed and "expected a group, task, or indented task detail" in r.problem


def test_both_shapes_at_once_are_repaired_together():
    after = VALID.replace(GN1, "").replace("### Merge reliability (MR)\n", "### Merge reliability (MR)\nPointer.\n")
    r = repair_map(after, ARCHIVE, TAG, before=VALID, today="2026-12-07")
    assert r.problem == "" and len(r.fixes) == 2
    assert _valid(r.status, r.archive)


def test_which_files_touch_which_map():
    assert map_paths(["README.md", "STATUS.md", "projects/web/docs/tasks-done.md", "projects/web/a.md"]) == {
        "": "STATUS.md", "web": "projects/web/STATUS.md"}
    assert project_id("x/hub", "projects/web/STATUS.md") == "x/hub/web"
    assert project_id("x/demo", "STATUS.md") == "x/demo"


# ------------------------------------------------------------- the guard
class FakeGitHub:
    def __init__(self, status, archive=ARCHIVE, before=VALID, checks=PASSED, changed=("STATUS.md",)):
        self.files = {"STATUS.md": status, "docs/tasks-done.md": archive}
        self.before, self.result, self.changed = before, checks, list(changed)
        self.repairs, self.merged, self.deleted = [], [], []

    def merge_changes(self, repo, sha):
        return "p1", self.changed

    def map_files(self, repo, path):
        if path not in self.files:
            return None
        return {"branch": "main", "head": "h1", "status": self.files[path],
                "archive": self.files.get("docs/tasks-done.md", "")}

    def file_at(self, repo, path, ref):
        assert ref == "p1"
        return self.before

    def open_map_repair(self, repo, branch, head, files, title, body):
        self.repairs.append({"repo": repo, "branch": branch, "head": head, "files": files, "title": title})
        return {"url": "https://github.com/x/demo/pull/50", "number": 50, "sha": "r1",
                "branch": "baton/map-guard-1"}

    def checks(self, repo, sha):
        return self.result

    def merge(self, repo, number, sha):
        self.merged.append((number, sha))
        return "m2"

    def delete_branch(self, repo, branch):
        self.deleted.append(branch)
        return True


def _guard(gh):
    alerts, repaired = [], []
    guard = MapGuard(gh, TAG, alert=alerts.append, on_repaired=lambda: repaired.append(1))
    guard.ci_poll, guard.ci_grace, guard.ci_timeout = 0.001, 0.01, 2
    return guard, alerts, repaired


def test_a_valid_map_makes_no_pr_and_no_alert():
    gh = FakeGitHub(VALID)
    guard, alerts, repaired = _guard(gh)
    logs = []
    assert guard.after_merge("x/demo", "m1", log=logs.append) == [{"pid": "x/demo", "outcome": "ok"}]
    assert gh.repairs == [] and gh.merged == [] and alerts == [] and repaired == []
    assert logs == ["== Map guard: the task map of x/demo is valid"]


def test_a_deleted_task_is_repaired_by_a_small_pr_that_merges():
    gh = FakeGitHub(VALID.replace(GN1, ""))
    guard, alerts, repaired = _guard(gh)
    [result] = guard.after_merge("x/demo", "m1")
    assert result["outcome"] == "repaired" and result["pr_url"].endswith("/pull/50")
    [repair] = gh.repairs
    assert repair["head"] == "h1" and repair["branch"] == "main"
    assert list(repair["files"]) == ["docs/tasks-done.md"]          # only what changed
    assert "- [x] [GN-1]" in repair["files"]["docs/tasks-done.md"]
    assert gh.merged == [(50, "r1")] and gh.deleted == ["baton/map-guard-1"]
    assert repaired == [1] and alerts == [] and not guard.busy()


def test_an_unknown_shape_sends_one_line_once():
    broken = VALID.replace("- [ ] [GN-2]", "- [ ] No ID here\n- [ ] [GN-2]")
    gh = FakeGitHub(broken)
    guard, alerts, _ = _guard(gh)
    [result] = guard.after_merge("x/demo", "m1")
    assert result["outcome"] == "invalid" and gh.repairs == []
    assert alerts == [{"pid": "x/demo", "kind": "invalid", "problem": result["problem"]}]
    assert "expected a task ID and title" in result["problem"]
    # The next merge finds the same broken map: no second line.
    guard.after_merge("x/demo", "m3")
    assert len(alerts) == 1
    # Once it is fixed, a new breakage alerts again.
    gh.files["STATUS.md"] = VALID
    guard.after_merge("x/demo", "m4")
    gh.files["STATUS.md"] = broken
    guard.after_merge("x/demo", "m5")
    assert len(alerts) == 2


def test_a_repair_whose_checks_fail_stays_open_and_alerts():
    gh = FakeGitHub(VALID.replace(GN1, ""), checks=FAILED)
    guard, alerts, repaired = _guard(gh)
    [result] = guard.after_merge("x/demo", "m1")
    assert result["outcome"] == "repair_open" and gh.merged == [] and repaired == []
    [alert] = alerts
    assert alert["kind"] == "repair_open" and alert["pr_url"].endswith("/pull/50")
    assert "its checks failed on GitHub: test" in alert["problem"]


def test_a_repo_without_checks_merges_after_the_grace_only_when_no_ci_is_expected():
    gh = FakeGitHub(VALID.replace(GN1, ""), checks={"pending": [], "passed": [], "failed": []})
    guard, alerts, _ = _guard(gh)
    assert guard.after_merge("x/demo", "m1", expects_ci=False)[0]["outcome"] == "repaired"
    gh2 = FakeGitHub(VALID.replace(GN1, ""), checks={"pending": [], "passed": [], "failed": []})
    guard2, alerts2, _ = _guard(gh2)
    guard2.ci_timeout = 0.05
    assert guard2.after_merge("x/demo", "m1", expects_ci=True)[0]["outcome"] == "repair_open"
    assert gh2.merged == [] and "had not finished" in alerts2[0]["problem"]


def test_a_merge_that_did_not_touch_a_map_checks_only_the_tasks_own_map():
    gh = FakeGitHub(VALID, changed=["baton/x.py"])
    guard, _, _ = _guard(gh)
    assert guard.after_merge("x/demo", "m1") == []
    assert guard.after_merge("x/demo", "m1", also="x/demo") == [{"pid": "x/demo", "outcome": "ok"}]


def test_without_the_github_calls_the_guard_does_not_start():
    class Old:
        def checks(self, repo, sha):
            return PASSED

        def merge(self, repo, number, sha):
            pass

    assert MapGuard(Old(), TAG).start("x/demo", "m1") is None
    assert MapGuard(None, TAG).start("x/demo", "m1") is None


# ------------------------------------------------------------ the phone line
def _notifier():
    n = Notifier.__new__(Notifier)
    n.lang, n.app_name = "en", "Baton"
    return n


def test_the_alert_is_one_line_with_the_error_and_a_link():
    title, body = _notifier().format_map_guard(
        {"pid": "x/hub/web", "kind": "invalid", "problem": "Line 53: expected a task ID and title."})
    assert "Task map broken" in title
    line, url = body.splitlines()
    assert line == "x/hub/web: the queue waits until STATUS.md is fixed. Line 53: expected a task ID and title."
    assert url == "https://github.com/x/hub/blob/HEAD/projects/web/STATUS.md"
    _, body = _notifier().format_map_guard({"pid": "x/demo", "kind": "repair_open", "problem": "its checks failed",
                                            "pr_url": "https://github.com/x/demo/pull/50"})
    assert "could not merge the repair (its checks failed)" in body
    assert body.splitlines()[1] == "https://github.com/x/demo/pull/50"


# ---------------------------------------------------------- the real GitHub
def _hub(monkeypatch, handler):
    real_client = httpx.Client
    monkeypatch.setattr(github_mod.httpx, "Client",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    hub = github_mod.Hub.__new__(github_mod.Hub)
    hub.settings = type("S", (), {"github_token": "t", "owner_tag": TAG})()
    return hub


def test_hub_reads_the_merge_and_the_map_at_one_commit(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        path, ref = request.url.path, request.url.params.get("ref", "")
        if path == "/repos/x/demo/commits/m1":
            return httpx.Response(200, json={"parents": [{"sha": "p1"}, {"sha": "b1"}]})
        if path == "/repos/x/demo/compare/p1...m1":
            return httpx.Response(200, json={"files": [{"filename": "STATUS.md"},
                                                       {"filename": "b.md", "previous_filename": "a.md"}]})
        if path == "/repos/x/demo":
            return httpx.Response(200, json={"default_branch": "main"})
        if path == "/repos/x/demo/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": "h1"}})
        if path == "/repos/x/demo/contents/STATUS.md" and ref == "h1":
            return httpx.Response(200, text=VALID)
        return httpx.Response(404)

    hub = _hub(monkeypatch, handler)
    assert hub.merge_changes("x/demo", "m1") == ("p1", ["STATUS.md", "b.md", "a.md"])
    assert hub.map_files("x/demo", "STATUS.md") == {"branch": "main", "head": "h1", "status": VALID, "archive": ""}
    assert hub.map_files("x/demo", "projects/none/STATUS.md") is None


def test_hub_opens_the_repair_on_top_of_the_commit_it_read(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else {}
        calls.append((request.method, path, body))
        if path == "/repos/x/demo/git/commits/h1":
            return httpx.Response(200, json={"tree": {"sha": "t1"}})
        if path == "/repos/x/demo/git/trees":
            return httpx.Response(201, json={"sha": "t2"})
        if path == "/repos/x/demo/git/commits":
            return httpx.Response(201, json={"sha": "c1234567890"})
        if path == "/repos/x/demo/git/refs":
            return httpx.Response(201, json={})
        return httpx.Response(404)

    hub = _hub(monkeypatch, handler)
    opened = []
    hub.open_pr = lambda repo, branch, base, title, body, draft=True: (
        opened.append((branch, base, draft)) or "https://github.com/x/demo/pull/51")
    pr = hub.open_map_repair("x/demo", "main", "h1", {"docs/tasks-done.md": "x\n"}, "Map guard: repair", "why")
    assert pr["number"] == 51 and pr["sha"] == "c1234567890" and pr["branch"].startswith("baton/map-guard-")
    commit = next(b for m, p, b in calls if p == "/repos/x/demo/git/commits")
    assert commit["parents"] == ["h1"] and commit["tree"] == "t2"
    tree = next(b for m, p, b in calls if p == "/repos/x/demo/git/trees")
    assert tree["base_tree"] == "t1" and tree["tree"][0]["path"] == "docs/tasks-done.md"
    assert opened == [(pr["branch"], "main", False)]


def test_hub_merge_returns_the_merge_commit(monkeypatch):
    real_client = httpx.Client
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"sha": "m9", "merged": True}))
    monkeypatch.setattr(github_mod.httpx, "put",
                        lambda url, **kw: real_client(transport=transport).put(url, **kw))
    hub = github_mod.Hub.__new__(github_mod.Hub)
    hub.settings = type("S", (), {"github_token": "t"})()
    assert hub.merge("x/demo", 3, "abc") == "m9"


# ------------------------------------------------------------- after a merge
class MergingGitHub:
    def checks(self, repo, sha):
        return PASSED

    def comment(self, repo, number, body):
        pass

    def merge(self, repo, number, sha):
        return "merge123"

    def map_source(self, pid):              # what the queue reads before it starts a map run
        return VALID

    def map_archive(self, pid):
        return ARCHIVE


def test_finish_pr_starts_the_guard_with_the_merge_commit(tmp_path, monkeypatch):
    work, _origin = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "https://github.com/x/demo/pull/1",
               github=MergingGitHub(), auto_merge=True, quota_left=lambda agent: None)
    r.ci_poll, r.ci_grace = 0.01, 0.05
    r.agents_available = lambda: {a: "" for a in runner_mod.AGENTS}
    r._agent_cmd = lambda task, wt, restricted=False: [sys.executable, "-c", "open('DONE.md', 'w').write('x')"]
    started = []
    r.map_guard.start = lambda repo, sha, **kw: started.append((repo, sha, kw["also"], kw["expects_ci"]))
    r.submit(Task(id="t1", repo="x/demo", title="Add DONE", details="", agent="codex", where="local",
                  created_at=time.time(), branch="baton/t1", base="main", status_project_id="x/demo",
                  status_task_id="GN-1"))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and not (store.get("t1") and store.get("t1").finished):
        time.sleep(0.05)
    task = store.get("t1")
    assert task.merged, task.message
    assert started == [("x/demo", "merge123", "x/demo", False)]

