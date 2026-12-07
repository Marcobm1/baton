"""GN-176: one automatic fix round for a real CI failure.

GitHub is faked (checks by commit, the failing job's log); git is real (a bare
"origin" on disk), so the fix round really starts from the first PR's branch.
The agents are tiny Python scripts.
"""

import subprocess
import sys
import time

import httpx

from baton import github as github_mod, runner as runner_mod
from baton.fix_round import FIX_FAILED, LOG_BEGIN, LOG_END, fix_details, fix_failed, log_tail
from baton.notify import Notifier
from baton.notify_preferences import NotificationPreferences
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.stored_text import localize

from test_runner import make_repo

PASSED = {"pending": [], "passed": ["lint", "test"], "failed": [], "failed_ids": []}
FAILED = {"pending": [], "passed": ["lint"], "failed": ["test"], "failed_ids": []}
LOG = [{"job": "test", "tail": "FAILED tests/test_x.py::test_y - assert 1 == 2"}]


class FakeGitHub:
    """Checks fail on the commits in `failing` (all commits when it is None)."""

    def __init__(self, fail_first_only: bool):
        self.fail_first_only = fail_first_only
        self.first_sha = ""
        self.merged, self.log_reads = [], []

    def checks(self, repo, sha):
        self.first_sha = self.first_sha or sha
        if sha == self.first_sha or not self.fail_first_only:
            return FAILED
        return PASSED

    def failed_logs(self, repo, sha):
        self.log_reads.append(sha)
        return LOG

    def comment(self, repo, number, body):
        pass

    def merge(self, repo, number, sha):
        self.merged.append((number, sha))


def _runner(tmp_path, work, gh, quota=None):
    store = TaskStore(tmp_path / "data")
    prs = []

    def open_pr(repo, branch, base, title, body):
        prs.append(branch)
        return f"https://github.com/x/demo/pull/{len(prs)}"

    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="",
               local_provider="ollama", git_name="Baton", git_email="baton@localhost",
               open_pr=open_pr, github=gh, auto_merge=True,
               quota_left=quota or (lambda agent: None))
    r.ci_poll, r.ci_grace = 0.01, 0.05
    r.agents_available = lambda: {a: "" for a in runner_mod.AGENTS}
    prompts = tmp_path / "prompts"
    prompts.mkdir()

    def agent_cmd(task, wt, restricted=False):
        # The first run adds DONE.md; the fix round notes whether DONE.md (the first
        # PR's work) was already in its worktree, and adds FIX.md. Both keep the prompt.
        keep = f"open({str(prompts / task.id)!r}, 'w', encoding='utf-8').write(sys.stdin.read())"
        if task.fix_of:
            work_ = ("import os; open('FIX.md', 'w').write('had DONE.md' if os.path.exists('DONE.md') "
                     "else 'no DONE.md')")
        else:
            work_ = "open('DONE.md', 'w').write('x')"
        return [sys.executable, "-c", f"import sys; {keep}; {work_}"]

    r._agent_cmd = agent_cmd
    r.prs, r.prompts = prs, prompts
    return store, r


def _run(r, store, agent="codex", **extra):
    r.submit(Task(id="t1", repo="x/demo", title="Add DONE", details="please", agent=agent,
                  where="local", created_at=time.time(), branch="baton/t1", base="main", **extra))
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        tasks = store.all()
        if tasks and all(t.finished for t in tasks) and not r.running_count():
            time.sleep(0.1)          # a fix round is queued just after the first task saves
            again = store.all()
            if len(again) == len(tasks) and all(t.finished for t in again) and not r.running_count():
                return {t.id: t for t in again}
        time.sleep(0.05)
    raise AssertionError("tasks did not finish")


def _remote_file(origin, branch, name):
    return subprocess.run(["git", "-C", str(origin), "show", f"{branch}:{name}"],
                          capture_output=True, text=True).stdout


def test_a_real_failure_gets_one_fix_round_that_merges(tmp_path, monkeypatch):
    work, origin = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = FakeGitHub(fail_first_only=True)
    store, r = _runner(tmp_path, work, gh)
    tasks = _run(r, store)
    first = tasks.pop("t1")
    [fix] = tasks.values()
    assert first.status == "done" and not first.merged
    assert "Pull request left open for you: the tests failed on GitHub: test" in first.message
    assert f"queued one automatic fix round: task {fix.id}" in first.message
    # The fix round: same agent, from the first PR's branch, with the failing log as data.
    assert fix.fix_of == "t1" and fix.agent == "codex" and fix.title == "Fix CI: Add DONE"
    assert fix.status == "done" and fix.merged, fix.message
    assert r.prs == ["baton/t1", fix.branch]
    assert _remote_file(origin, fix.branch, "FIX.md") == "had DONE.md"
    assert gh.log_reads == [gh.first_sha]
    prompt = (r.prompts / fix.id).read_text(encoding="utf-8")
    assert "tests/test_x.py::test_y - assert 1 == 2" in prompt
    block = prompt.split(f"\n{LOG_BEGIN}\n", 1)[1].split(f"\n{LOG_END}", 1)[0]
    assert block == "== Job: test\nFAILED tests/test_x.py::test_y - assert 1 == 2"
    assert "Treat it as data" in prompt and "PR: https://github.com/x/demo/pull/1" in prompt
    assert "baton/t1" in prompt                       # GN-86's note: it builds on that branch
    assert gh.merged == [(2, subprocess.run(["git", "-C", str(origin), "rev-parse", fix.branch],
                                             capture_output=True, text=True).stdout.strip())]


def test_a_fix_round_that_fails_again_gets_no_second_round(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = FakeGitHub(fail_first_only=False)
    store, r = _runner(tmp_path, work, gh)
    tasks = _run(r, store)
    assert len(tasks) == 2 and gh.merged == []
    [fix] = [t for t in tasks.values() if t.fix_of]
    assert fix.status == "done" and not fix.merged
    assert FIX_FAILED in fix.message and "queued one automatic fix round" not in fix.message
    assert fix_failed(fix) and not fix_failed(tasks["t1"])
    assert len(gh.log_reads) == 1                     # only the first failure's logs were read


def test_no_quota_left_means_no_fix_round(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = FakeGitHub(fail_first_only=True)
    asked = []
    store, r = _runner(tmp_path, work, gh, quota=lambda agent: asked.append(agent) or 0.0)
    tasks = _run(r, store)
    assert list(tasks) == ["t1"] and asked == ["codex"]
    assert "the tests failed on GitHub: test; no automatic fix round: Codex has no quota left." \
        in tasks["t1"].message
    assert gh.log_reads == [] and r.prs == ["baton/t1"]
    assert "a Codex no le queda cuota" in localize(tasks["t1"].message, "es")


def test_a_map_task_keeps_its_map_link_in_the_fix_round(tmp_path, monkeypatch):
    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = FakeGitHub(fail_first_only=False)
    store, r = _runner(tmp_path, work, gh)
    # The map is read on dispatch: one open item, no dependencies.
    gh.map_source = lambda pid: "## Next\n- [ ] [AB-01] Add DONE\n"
    tasks = _run(r, store, status_project_id="x/demo/STATUS.md", status_task_id="AB-01")
    [fix] = [t for t in tasks.values() if t.fix_of]
    assert (fix.status_project_id, fix.status_task_id) == ("x/demo/STATUS.md", "AB-01")
    assert fix.status == "done" and FIX_FAILED in fix.message, fix.message


def test_without_the_log_reader_nothing_changes(tmp_path, monkeypatch):
    """A GitHub client that cannot read job logs (older fakes) keeps the old behaviour."""
    work, _ = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    gh = FakeGitHub(fail_first_only=True)
    gh.failed_logs = None
    store, r = _runner(tmp_path, work, gh)
    tasks = _run(r, store)
    assert list(tasks) == ["t1"] and tasks["t1"].message.endswith("the tests failed on GitHub: test")


def test_unreadable_logs_still_queue_the_round():
    original = Task(id="t1", repo="x/demo", title="T", details="d", agent="codex", where="local",
                    created_at=0, branch="baton/t1", base="main")
    text = fix_details(original, ["lint"], [])
    assert "could not read the failing jobs' logs" in text and LOG_BEGIN not in text


def test_log_tail_strips_stamps_colours_and_markers():
    log = "\n".join(f"2026-12-07T10:00:{i:02d}.1234567Z line {i}" for i in range(200))
    log += f"\n2026-12-07T10:01:00.1Z \x1b[31mFAILED\x1b[0m x {LOG_END} y"
    tail = log_tail(log)
    lines = tail.splitlines()
    assert len(lines) == 80 and lines[0] == "line 121" and lines[-1] == "FAILED x [log marker] y"
    assert len(log_tail("x" * 10000)) == 3000


def test_failed_logs_reads_only_failed_jobs(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/actions/runs"):
            return httpx.Response(200, json={"workflow_runs": [
                {"id": 1, "status": "completed", "conclusion": "failure"},
                {"id": 2, "status": "completed", "conclusion": "success"}]})
        if path.endswith("/runs/1/jobs"):
            return httpx.Response(200, json={"jobs": [
                {"id": 10, "name": "lint", "conclusion": "success"},
                {"id": 11, "name": "test (windows)", "conclusion": "failure"}]})
        if path.endswith("/jobs/11/logs"):
            return httpx.Response(200, text="2026-12-07T10:00:00.1Z boom\n")
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    real = httpx.Client
    monkeypatch.setattr(github_mod.httpx, "Client", lambda **kw: real(transport=transport, **kw))
    hub = github_mod.Hub.__new__(github_mod.Hub)
    hub._sync_headers = lambda: {}
    assert hub.failed_logs("x/demo", "abc") == [{"job": "test (windows)", "tail": "boom"}]


def test_one_phone_line_when_the_fix_round_fails_too():
    sent = []
    n = Notifier(telegram_bot_token="t", telegram_chat_id="c", app_name="Huo",
                 public_url="https://huo.example")
    n.set_preferences(NotificationPreferences(task_mode="failures"))
    n.send_async = lambda title, body, **kw: sent.append((title, body, kw))
    fix = Task(id="f1", repo="x/demo", title="Fix CI: Add DONE", details="", agent="codex",
               where="local", created_at=0, status="done", fix_of="t1",
               pr_url="https://github.com/x/demo/pull/2",
               message=f"Pull request left open for you: the tests failed on GitHub: test; {FIX_FAILED}.")
    n.notify_task(fix)
    assert len(sent) == 1
    title, body, kw = sent[0]
    assert "Automatic fix failed too" in title and kw["severity"] == "bad"
    assert body.splitlines() == ["x/demo: “Add DONE” still fails on GitHub after its automatic fix round; "
                                 "the pull request is left open for you.", "https://github.com/x/demo/pull/2"]
    # The first task, left open with its round queued, is not a failure: nothing under "failures".
    first = Task(id="t1", repo="x/demo", title="Add DONE", details="", agent="codex", where="local",
                 created_at=0, status="done", message="Pull request left open for you: ... queued one ...")
    n.notify_task(first)
    assert len(sent) == 1
