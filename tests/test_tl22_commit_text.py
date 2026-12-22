"""TL-22: commits and pull requests say what was done; a red check shows why."""

from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from baton import commit_text
from baton import runner as runner_mod
from baton.config import Settings
from baton.github import API, Hub, _failed_links
from baton.i18n import strings
from baton.runner import LocalRepos, Runner
from baton.task_store import Task, TaskStore
from baton.web import create_app

WT = r"C:\Users\marco\.baton\worktrees\demo-123"
REPORT = (
    "Summary: Fixed the parser in `" + WT + r"\baton\parse.py`." "\n"
    "Changes:\n"
    "- " + WT + r"\baton\parse.py: handles empty lines" "\n"
    r"- Read C:\Users\marco\Desktop\notes.txt for context" "\n"
    "- Copied `C:\\Users\\marco\\Desktop\\Varios Proyectos\\x.md`\n"
    "Checks:\n"
    "- pytest -q: 12 passed\n"
    "Next:\n"
    "- nothing\n"
)
NUMSTAT = "80\t10\tbaton/parse.py\n120\t0\ttests/test_parse.py\n-\t-\timg/logo.png\n3\t0\tdocs/parse.md\n"


# ---------------------------------------------------------------- the text builder

def test_local_paths_leave_and_worktree_paths_become_repository_paths():
    out = commit_text.strip_local_paths(REPORT, [WT])
    assert "C:\\" not in out and "marco" not in out
    assert "`baton/parse.py`" in out
    assert "- baton/parse.py: handles empty lines" in out
    assert "Read [local path] for context" in out
    assert "Copied `[local path]`" in out           # the space inside backticks went too
    # Unix homes and UNC shares as well; URLs and words with colons stay.
    text = "see /home/marco/x/y.py and /Users/m/z and \\\\server\\share\\a, https://github.com/home/x, ratio 3:/4"
    out = commit_text.strip_local_paths(text)
    assert out == ("see [local path] and [local path] and [local path], "
                   "https://github.com/home/x, ratio 3:/4")


def test_forward_slash_and_other_case_roots_are_found():
    out = commit_text.strip_local_paths("in c:/users/MARCO/.baton/worktrees/demo-123/a/b.py now", [WT])
    assert out == "in a/b.py now"
    assert commit_text.strip_local_paths(WT + " is the folder", [WT]) == ". is the folder"
    # A sibling folder whose name starts like the root is not inside it.
    assert commit_text.strip_local_paths(WT + "-old\\x.py", [WT]) == "[local path]"


def test_size_line_splits_code_tests_and_docs():
    assert commit_text.size_line(NUMSTAT) == "Code +80 \u221210 \u00b7 Tests +120 \u00b7 Docs +3"
    assert commit_text.size_line("") == ""
    assert commit_text.size_line("-\t-\tlogo.png\n") == ""


def test_commit_message_is_summary_changes_and_size_without_paths():
    msg = commit_text.commit_message("Fix the parser", summary=REPORT, details="Please fix it.",
                                     agent_name="Codex", numstat=NUMSTAT, roots=[WT])
    title, _, body = msg.partition("\n\n")
    assert title == "Fix the parser"
    assert body.startswith("Fixed the parser in `baton/parse.py`.")
    assert "- baton/parse.py: handles empty lines" in body
    assert "pytest -q" not in body and "nothing" not in body      # no Checks or Next
    assert "Please fix it." not in body                            # the prompt stays out
    assert "Code +80 \u221210 \u00b7 Tests +120" in body
    assert body.rstrip().endswith("Task from Baton, done by Codex.")
    assert "C:\\" not in msg and "marco" not in msg


def test_commit_message_report_is_cut_and_secrets_hidden():
    long = "Summary: done\nChanges:\n" + "\n".join(f"- line {i} " + "x" * 40 for i in range(200))
    long += "\n- token ghp_" + "a" * 36
    msg = commit_text.commit_message("T", summary=long, details="", agent_name="Codex")
    report = msg.split("\n\n", 1)[1].rsplit("\n\nTask from Baton", 1)[0]
    assert len(report) <= commit_text.COMMIT_REPORT_CHARS
    assert report.endswith("\u2026")
    secret = commit_text.commit_message("T", summary="Summary: key ghp_" + "b" * 36 + "\nChanges: x",
                                        details="", agent_name="Codex")
    assert "ghp_" not in secret and "[hidden]" in secret


def test_without_a_report_the_prompt_stands_in():
    msg = commit_text.commit_message("T", summary="", details=r"Edit C:\Users\marco\a.txt", agent_name="Codex")
    assert msg == "T\n\nTask:\nEdit [local path]\n\nTask from Baton, done by Codex."


def test_pr_body_has_sections_then_the_folded_prompt():
    body = commit_text.pr_body(summary=REPORT, details="Fix it.\n</details> sneaky " + WT,
                               agent_name="Codex", after="Review it before merging.",
                               numstat=NUMSTAT, roots=[WT])
    order = [body.index(h) for h in ("## Summary", "## Changes", "## Checks", "Code +80", "<details>",
                                     "Review it before merging.")]
    assert order == sorted(order)
    assert "pytest -q: 12 passed" in body
    assert "## Next" not in body
    assert "<summary>The task Baton sent to Codex</summary>" in body
    assert body.count("</details>") == 1 and "&lt;/details&gt; sneaky ." in body
    assert "C:\\" not in body and "marco" not in body


def test_pr_body_without_report_or_prompt():
    body = commit_text.pr_body(summary="", details="", agent_name="Codex", after="Review it.")
    assert body == "Task sent from Baton to **Codex** on my computer.\n\nReview it."


# ---------------------------------------------------------------- the runner uses it

def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def test_the_runner_commits_and_opens_the_pr_with_the_report(tmp_path, monkeypatch):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work = tmp_path / "root" / "demo"
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "T")
    git(work, "config", "commit.gpgsign", "false")
    (work / "README.md").write_text("hi\n")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "init")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "-u", "origin", "main")
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")

    opened: list[str] = []
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost",
               open_pr=lambda *a: opened.append(a[4]) or "https://github.com/x/demo/pull/2")
    # The fake agent writes a file and prints a report naming its own absolute folder.
    script = ("import os, sys; sys.stdin.read(); open('NEW.py', 'w').write('x = 1\\n'); "
              "print('BATON_SUMMARY_BEGIN'); "
              "print('Summary: Added NEW.py in ' + os.path.join(os.getcwd(), 'NEW.py')); "
              "print('Changes:'); print('- NEW.py: one line'); "
              "print('Checks:'); print('- none needed'); print('BATON_SUMMARY_END')")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", script]
    r.submit(Task(id="tl22", repo="x/demo", title="Add a file", details="Please add NEW.py.", agent="codex",
                  where="local", created_at=time.time(), branch="baton/tl22", base="main"))
    for _ in range(1200):
        t = store.get("tl22")
        if t and t.status not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert t.status == "done", t.message

    message = git(origin, "log", "-1", "--format=%B", "baton/tl22")
    assert message.startswith("Add a file\n\nAdded NEW.py in NEW.py")
    assert "- NEW.py: one line" in message and "Code +1" in message
    assert str(tmp_path) not in message and "Please add NEW.py." not in message
    (body,) = opened
    assert "## Summary\n\nAdded NEW.py in NEW.py" in body and "## Checks\n\n- none needed" in body
    assert "<details>" in body and "Please add NEW.py." in body
    assert str(tmp_path) not in body


# ---------------------------------------------------------------- the task page

HEAD = "a" * 40


def test_failed_links_keep_only_https_addresses():
    runs = [{"name": "test", "status": "completed", "conclusion": "failure",
             "html_url": "https://github.com/u/demo/actions/runs/1/job/2"},
            {"name": "lint", "status": "completed", "conclusion": "success", "html_url": "https://x"},
            {"name": "odd", "status": "completed", "conclusion": "timed_out", "html_url": "javascript:alert(1)"}]
    statuses = [{"context": "ci/other", "state": "error", "target_url": "https://ci.example/7"},
                {"context": "ok", "state": "success", "target_url": "https://ci.example/8"}]
    assert _failed_links(runs, statuses) == [
        {"name": "test", "url": "https://github.com/u/demo/actions/runs/1/job/2"},
        {"name": "odd", "url": ""},
        {"name": "ci/other", "url": "https://ci.example/7"},
    ]


def _setup(tmp_path, monkeypatch, *, lang="en", logs=None, error=None):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/check-runs"):
            return httpx.Response(200, json={"check_runs": [
                {"name": "test (windows)", "status": "completed", "conclusion": "failure",
                 "html_url": "https://github.com/u/demo/actions/runs/1/job/2"}]})
        if path.endswith("/status"):
            return httpx.Response(200, json={"statuses": []})
        if "/pulls/" in path:
            return httpx.Response(200, json={"state": "open", "merged": False, "draft": False,
                                             "mergeable": True, "mergeable_state": "unstable",
                                             "head": {"sha": HEAD, "ref": "baton/t-pr",
                                                      "repo": {"full_name": "u/demo"}}})
        return httpx.Response(404)

    async def no_projects(self, force=False):
        return [], []

    calls: list[tuple[str, str]] = []

    def fake_failed_logs(self, repo, sha, max_jobs=3):
        calls.append((repo, sha))
        if error is not None:
            raise error
        return logs if logs is not None else []

    monkeypatch.setattr(Hub, "load", no_projects)
    monkeypatch.setattr(Hub, "_client", lambda self: httpx.AsyncClient(
        base_url=API, transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(Hub, "failed_logs", fake_failed_logs)
    app = create_app(Settings(data_dir=tmp_path, github_token="ghp_test_token", lang=lang, self_update=False))
    TaskStore(tmp_path).save(Task(id="t-pr", repo="u/demo", title="Red", details="", agent="codex",
                                  where="local", created_at=1.0, finished_at=2.0, status="done",
                                  pr_url="https://github.com/u/demo/pull/42"))
    return TestClient(app), calls


def test_failed_check_links_to_its_job_and_the_log_loads_only_when_asked(tmp_path, monkeypatch):
    logs = [{"job": "test (windows)",
             "tail": "FAILED tests/test_x.py::test_a\n<script>alert(1)</script>\nTOKEN=sk-" + "z" * 30}]
    client, calls = _setup(tmp_path, monkeypatch, logs=logs)
    t = strings("en")
    page = client.get("/tasks/t-pr").text
    assert ('<a href="https://github.com/u/demo/actions/runs/1/job/2" rel="noopener noreferrer" '
            'data-failed-check="test (windows)">test (windows) ↗</a>') in page
    assert f'data-src="/tasks/t-pr/failed-logs?sha={HEAD}"' in page
    assert t["failed_logs_show"] in page and "/static/failed-logs.js" in page
    assert calls == []                                  # nothing read before the button

    fragment = client.get(f"/tasks/t-pr/failed-logs?sha={HEAD}")
    assert fragment.status_code == 200 and fragment.headers["cache-control"] == "no-store"
    assert calls == [("u/demo", HEAD)]
    html = fragment.text
    assert "test (windows)" in html and "FAILED tests/test_x.py::test_a" in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "sk-zzz" not in html and "[hidden]" in html


def test_failed_logs_fragment_refusals_and_errors(tmp_path, monkeypatch, caplog):
    from baton.github import GitHubError

    client, calls = _setup(tmp_path, monkeypatch, lang="es",
                           error=GitHubError("Could not list the workflow runs of aaaaaaa (403).", status=403))
    assert client.get("/tasks/t-pr/failed-logs?sha=abc").status_code == 400
    assert client.get(f"/tasks/nope/failed-logs?sha={HEAD}").status_code == 404
    assert calls == []
    html = client.get(f"/tasks/t-pr/failed-logs?sha={HEAD}").text
    assert strings("es")["failed_logs_error"] in html and "403" in html
    assert "GitHubError" in caplog.text


def test_no_failed_jobs_says_so(tmp_path, monkeypatch):
    client, _calls = _setup(tmp_path, monkeypatch, logs=[])
    html = client.get(f"/tasks/t-pr/failed-logs?sha={HEAD}").text
    assert strings("en")["failed_logs_none"] in html


def test_the_script_waits_for_the_details_to_open():
    js = (Path(__file__).resolve().parents[1] / "baton" / "static" / "failed-logs.js").read_text(encoding="utf-8")
    assert re.search(r'addEventListener\("toggle"', js) and "if (box.open) load()" in js
