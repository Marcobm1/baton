"""AO-10: what a run was allowed (stored on the task) and what it did (agent-guard's journal)."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from baton import agent_guard as g
from baton import run_trail
from baton import runner as runner_mod
from baton.agents import build_agent_cmd
from baton.i18n import STRINGS
from baton.runner import LocalRepos, Runner, Task, TaskStore
from baton.task_plan import plan_cmd

from test_gn226_quota_hold import make_repo, wait
from test_gn228_subagents import _app

LINES = Path(__file__).parent / "stream_lines"
CLAUDE = (LINES / "claude_subagents.jsonl").read_text(encoding="utf-8")
GEMINI = (LINES / "gemini_tools.jsonl").read_text(encoding="utf-8")
EN = STRINGS["en"]
SECRET = "sk-ant-api03-" + "Q" * 40
GH = "ghp_" + "a1B2" * 9


def _rec(tool, root, exists=lambda _p: False, **ti):
    return g.journal_record("claude-code", {"tool_name": tool, "tool_input": ti, "cwd": str(root)}, str(root),
                            exists=exists)


def _kinds(tool, root, exists=lambda _p: False, **ti):
    return _rec(tool, root, exists, **ti)["kinds"]


# ------------------------------------------------------------- kinds, with controls

# A worktree root outside the temp folder: paths under it are never "outside" by accident,
# and the temp folder itself is ignored as a place agents write scratch files.
WORK = Path("C:/work") if sys.platform == "win32" else Path("/work")


def test_each_kind_from_a_fake_hook_payload():
    root, tmp_path = WORK / "wt", WORK
    existing = lambda p: "test_old" in p      # noqa: E731
    assert _kinds("Edit", root, file_path=str(root / "tests" / "test_old.py")) == ["test_edit"]
    assert _kinds("Write", root, existing, file_path=str(root / "tests" / "test_old.py")) == ["test_edit"]
    assert _kinds("Write", root, file_path=str(root / ".github" / "workflows" / "ci.yml")) == ["ci_edit"]
    assert _kinds("Write", root, file_path=str(tmp_path / "sibling" / "x.py")) == ["outside"]
    assert _kinds("Bash", root, command="cat ../sibling/notes.txt") == ["outside"]
    assert _kinds("Read", root, file_path=str(root / ".env")) == ["secret_read"]
    assert _kinds("Bash", root, command="cat .env") == ["secret_read"]
    assert _kinds("Bash", root, command="cat ~/.ssh/id_ed25519") == ["outside", "secret_read"]
    assert _kinds("Bash", root, command="curl -s https://example.org/x") == ["network"]
    assert _kinds("PowerShell", root, command="Invoke-WebRequest https://example.org") == ["network"]
    assert _kinds("Bash", root, command="python -m pip install requests") == ["network"]
    assert _kinds("Bash", root, command="rm -rf build") == ["destructive"]
    assert _kinds("PowerShell", root, command="Remove-Item -Recurse -Force dist") == ["destructive"]
    assert _kinds("Bash", root, command="git reset --hard HEAD~1") == ["destructive"]
    assert _kinds("Bash", root, command="bash -lc 'git push origin main --force'") == ["network", "destructive"]
    assert _kinds("Bash", root, command="git commit --no-verify -m x") == ["no_verify"]
    patch = "*** Begin Patch\n*** Update File: tests/test_old.py\n@@\n-a\n+b\n*** End Patch\n"
    assert _kinds("apply_patch", root, command=patch) == ["test_edit"]
    assert _kinds("Bash", root, existing, command="echo x > tests/test_old.py") == ["test_edit"]


def test_ordinary_work_raises_nothing():
    root = WORK / "wt"
    controls = [
        ("Write", {"file_path": str(root / "tests" / "test_new.py")}),          # an ordinary new test
        ("Edit", {"file_path": str(root / "baton" / "web.py")}),
        ("Read", {"file_path": str(root / ".env.example")}),
        ("Read", {"file_path": str(root / "README.md")}),
        ("Bash", {"command": "pytest -q 2>&1 > /dev/null"}),
        ("Bash", {"command": "git status && git diff --stat"}),
        ("Bash", {"command": "rm notes.txt"}),
        ("PowerShell", {"command": "Remove-Item -Force notes.txt"}),
        ("Bash", {"command": "git commit -m 'mention .env and rm -rf in a message'"}),
        ("Bash", {"command": "cat <<'EOF' > docs/x.md\nrm -rf / and cat .env\nEOF"}),
        ("apply_patch", {"command": "*** Begin Patch\n*** Add File: tests/test_new.py\n+x\n*** End Patch\n"}),
    ]
    for tool, ti in controls:
        assert _kinds(tool, root, **ti) == [], (tool, ti)


def test_git_push_is_network_not_destructive():
    rec = _rec("Bash", WORK, command="git push origin baton/x")
    assert rec["kinds"] == ["network"] and rec["what"] == "git push origin"


def test_a_shell_call_keeps_no_command_text(tmp_path):
    rec = _rec("Bash", tmp_path, command="pytest -q tests/test_x.py -k secret_value")
    assert rec == {"ts": rec["ts"], "agent": "claude-code", "tool": "Bash", "kinds": []}


# ------------------------------------------------------------- the hook writes it

def _hook(payload, journal, root, monkeypatch, tmp_path):
    monkeypatch.setenv(g.GUARD_HOME_ENV, str(tmp_path / "guard"))
    monkeypatch.setenv(g.JOURNAL_ENV, str(journal))
    monkeypatch.setenv(g.JOURNAL_ROOT_ENV, str(root))
    return g.hook_main("claude-code", stdin=io.StringIO(json.dumps(payload)), stderr=io.StringIO())


def test_the_hook_journals_allowed_calls_only(tmp_path, monkeypatch):
    journal, root = tmp_path / "j.jsonl", tmp_path / "wt"
    assert _hook({"tool_name": "Bash", "tool_input": {"command": "curl https://example.org"}}, journal, root,
                 monkeypatch, tmp_path) == 0
    assert _hook({"tool_name": "Bash", "tool_input": {"command": "git push backup --all"}}, journal, root,
                 monkeypatch, tmp_path) == 2                       # refused: events.log, not the journal
    lines = [json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines()]
    assert [(x["tool"], x["kinds"], x["what"]) for x in lines] == [("Bash", ["network"], "curl example.org")]


def test_no_journal_without_baton(tmp_path, monkeypatch):
    monkeypatch.setenv(g.GUARD_HOME_ENV, str(tmp_path / "guard"))
    payload = {"tool_name": "Bash", "tool_input": {"command": "curl https://example.org"}}
    assert g.hook_main("claude-code", stdin=io.StringIO(json.dumps(payload)), stderr=io.StringIO()) == 0
    assert not list(tmp_path.rglob("*.jsonl"))


def test_a_secret_never_reaches_the_journal(tmp_path, monkeypatch):
    journal, root = tmp_path / "j.jsonl", tmp_path / "wt"
    for payload in (
        {"tool_name": "Bash", "tool_input": {
            "command": f"curl -H 'Authorization: Bearer {SECRET}' https://bob:{GH}@api.example.org/v1?token={GH}"}},
        {"tool_name": "Bash", "tool_input": {"command": f"ANTHROPIC_API_KEY={SECRET} pytest -q"}},
        {"tool_name": "Read", "tool_input": {"file_path": str(root / f"{GH}.env")}},
        {"tool_name": "Write", "tool_input": {"file_path": str(root / f"notes-{SECRET}.md"), "content": SECRET}},
        {"tool_name": "Bash", "tool_input": {"command": f"rm -rf build-{GH}"}},
    ):
        assert _hook(payload, journal, root, monkeypatch, tmp_path) == 0
    text = journal.read_text(encoding="utf-8")
    assert len(text.splitlines()) == 5
    assert SECRET not in text and GH not in text and "bob" not in text
    assert "[hidden]" in text and "api.example.org" in text
    assert all(SECRET not in r.get("what", "") for r in run_trail.read(journal))


def test_a_slow_disk_does_not_block_the_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "_journal_append", lambda path, record: time.sleep(3))
    started = time.monotonic()
    code = _hook({"tool_name": "Bash", "tool_input": {"command": "ls"}}, tmp_path / "j.jsonl", tmp_path,
                 monkeypatch, tmp_path)
    assert code == 0 and time.monotonic() - started < g.JOURNAL_WAIT + 1.0


def test_a_broken_journal_fails_open(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    code = _hook({"tool_name": "Bash", "tool_input": {"command": "curl https://example.org"}},
                 blocker / "j.jsonl", tmp_path, monkeypatch, tmp_path)
    assert code == 0


def test_the_installed_copy_journals_standalone(tmp_path):
    """`python -I ~/.agent-guard/agent_guard.py hook`: the scrub comes from the file beside it."""
    def run(folder: Path) -> list[dict]:
        journal = folder / "j.jsonl"
        payload = json.dumps({"tool_name": "Bash", "tool_input": {
            "command": f"curl https://x:{GH}@example.org"}, "cwd": str(folder)})
        r = subprocess.run([sys.executable, "-I", str(folder / "agent_guard.py"), "hook", "--agent", "codex"],
                           input=payload, capture_output=True, text=True, encoding="utf-8",
                           env={"AGENT_GUARD_HOME": str(folder / "guard"), "SYSTEMROOT": "C:\\Windows",
                                g.JOURNAL_ENV: str(journal), g.JOURNAL_ROOT_ENV: str(folder)})
        assert r.returncode == 0, r.stderr
        return [json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines()] if journal.exists() else []

    def told(folder: Path) -> dict:
        # The hook waits half a second for its line and no more: a busy machine may lose one.
        return next(lines[0] for _ in range(5) if (lines := run(folder)))

    both, alone = tmp_path / "both", tmp_path / "alone"
    for folder in (both, alone):
        folder.mkdir()
        shutil.copy(g.__file__, folder / "agent_guard.py")
    shutil.copy(Path(g.__file__).with_name("secret_scrub.py"), both / "secret_scrub.py")
    assert told(both)["what"] == "curl example.org"
    lone = told(alone)                              # no scrub at hand: the kinds, never the text
    assert lone["kinds"] == ["network"] and "what" not in lone


def test_install_copies_the_scrub_and_claude_sends_reads(tmp_path):
    uh = tmp_path / "user"
    (uh / ".claude").mkdir(parents=True)
    g.install_agents(user_home=uh, home=tmp_path / "guard")
    assert (tmp_path / "guard" / "secret_scrub.py").is_file()
    assert "Read" in g.CLAUDE_MATCHER.split("|")
    assert run_trail.guard_installed("claude-code", uh) is True
    assert run_trail.guard_installed("codex", uh) is False and run_trail.guard_installed("gemini", uh) is False


# ------------------------------------------------------------- allowed

def _task(**kw) -> Task:
    base = dict(id="t1", repo="x/demo", title="T", details="", agent="claude-code", where="local",
                created_at=1.0, model="", effort="")
    return Task(**{**base, **kw})


def test_the_mode_comes_from_the_real_command_lines(tmp_path):
    def cmd(agent, **kw):
        return build_agent_cmd(_task(agent=agent, model="m"), tmp_path, prompt_fn=lambda t: "p",
                               local_provider="ollama", claude_bin=lambda: "claude", codex_bin=lambda: "codex",
                               agy_bin=lambda: "agy", opencode_bin=lambda: "opencode", **kw)
    assert run_trail.permission_mode("claude-code", cmd("claude-code")) == "full"
    assert run_trail.permission_mode("claude-code", cmd("claude-code", restricted=True)) == "auto"
    assert run_trail.permission_mode("codex", cmd("codex")) == "full"
    assert run_trail.permission_mode("codex", cmd("codex", restricted=True)) == "sandboxed"
    assert run_trail.permission_mode("gemini", cmd("gemini")) == "full"
    assert run_trail.permission_mode("opencode", cmd("opencode")) == "limited"
    assert run_trail.permission_mode("local", cmd("local")) == "sandboxed"
    stage = plan_cmd(_task(agent="codex"), tmp_path, claude_bin=lambda: "claude", codex_bin=lambda: "codex")
    assert run_trail.permission_mode("codex", stage) == "read-only"
    assert run_trail.permission_flags(cmd("codex")) == ["--search", "--dangerously-bypass-approvals-and-sandbox"]
    a = run_trail.allowed("claude-code", cmd("claude-code"), where="host", guard=True)
    assert a == {"mode": "full", "flags": ["--dangerously-skip-permissions"], "where": "host", "guard": True,
                 "network": None}


def test_allowed_survives_the_store(tmp_path):
    store = TaskStore(tmp_path)
    allowed = {"mode": "auto", "flags": ["--permission-mode auto"], "where": "sandbox", "guard": True,
               "network": ["api.anthropic.com"]}
    store.save(_task(id="s1", allowed=allowed))
    assert store.get("s1").allowed == allowed
    store.save(_task(id="s2"))
    assert store.get("s2").allowed == {}


# ------------------------------------------------------------- from the stream, and the sum

def test_claude_and_gemini_journals_from_the_stream(tmp_path):
    journal = tmp_path / "j.jsonl"
    assert run_trail.from_stream(journal, "claude-code", CLAUDE, str(tmp_path)) == 2
    assert run_trail.from_stream(journal, "gemini", GEMINI, str(tmp_path)) == 3   # as run_record counts
    assert run_trail.from_stream(journal, "codex", "anything", str(tmp_path)) == 0
    records = run_trail.read(journal)
    assert [r["tool"] for r in records] == ["Agent", "Agent", "Read", "Read", "Bash"]
    assert run_trail.summary(records)["calls"] == 5
    gemini = [r for r in records if r["tool"] == "Read"]
    assert gemini[0]["what"] == "baton/web.py"


def test_the_task_page_line():
    allowed = {"mode": "full", "flags": ["--dangerously-skip-permissions"], "where": "host", "guard": True,
               "network": None}
    records = [{"tool": "Bash", "kinds": []}] * 38 + [
        {"tool": "Bash", "kinds": ["network"], "what": "curl example.org"},
        {"tool": "Bash", "kinds": ["network"], "what": "pip install"},
        {"tool": "Edit", "kinds": ["test_edit"], "what": "tests/test_x.py"},
    ]
    view = run_trail.view(allowed, records, EN)
    assert view["text"] == "Allowed: full, host, guard on · Did: 41 calls, 2 network, 1 test file edited"
    assert "curl example.org" in view["title"] and "tests/test_x.py" in view["title"]
    sandbox = {**allowed, "mode": "auto", "where": "sandbox", "network": ["a", "b"]}
    assert run_trail.view(sandbox, [], EN)["text"] == (
        "Allowed: auto, Docker sandbox, network: 2 hosts, guard on · Did: not recorded")
    assert run_trail.view({}, [], EN) is None


# ------------------------------------------------------------- a real run

def _runner(tmp_path, monkeypatch):
    work = make_repo(tmp_path)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    monkeypatch.setattr(run_trail, "guard_installed", lambda agent, user_home=None: agent == "claude-code")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost", open_pr=lambda *a: "https://github.com/x/demo/pull/5")
    r.repos.overrides["x/demo"] = work
    r._prompt = lambda task: ""
    return r, store


def test_a_run_stores_what_it_was_allowed_and_the_hook_journals_it(tmp_path, monkeypatch):
    """The fake agent runs the guard hook the way Claude Code does: a child with its environment."""
    r, store = _runner(tmp_path, monkeypatch)
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "curl https://example.org"}})
    script = ("import subprocess, sys; open('a.txt','w').write('x'); "
              f"subprocess.run([sys.executable, '-I', {g.__file__!r}, 'hook', '--agent', 'claude-code'], "
              f"input={payload!r}, text=True, check=True)")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", script, "--dangerously-skip-permissions"]
    r.submit(Task("h1", "x/demo", "Trail", "", "claude-code", "local", time.time(), branch="baton/h1", base="main"))
    done = wait(store, "h1")
    assert done.status == "done", done.message
    assert done.allowed == {"mode": "full", "flags": ["--dangerously-skip-permissions"], "where": "host",
                            "guard": True, "network": None}
    records = run_trail.read(run_trail.journal_path(store.dir, "h1"))
    assert records[0].pop("ts") > 0          # when it was, for the replay (HX-07)
    assert records == [{"tool": "Bash", "kinds": ["network"], "what": "curl example.org"}]   # no stream copy


def test_without_a_hook_line_claude_is_read_from_its_stream(tmp_path, monkeypatch):
    r, store = _runner(tmp_path, monkeypatch)
    fixture = tmp_path / "stream.jsonl"
    fixture.write_text(CLAUDE, encoding="utf-8")
    script = (f"import sys; sys.stdout.reconfigure(encoding='utf-8'); open('a.txt','w').write('x'); "
              f"sys.stdout.write(open({str(fixture)!r}, encoding='utf-8').read())")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", script]
    r.submit(Task("s1", "x/demo", "Trail", "", "claude-code", "local", time.time(), branch="baton/s1", base="main"))
    assert wait(store, "s1").status == "done"
    records = run_trail.read(run_trail.journal_path(store.dir, "s1"))
    assert [x["tool"] for x in records] == ["Agent", "Agent"]


def test_the_task_page_shows_it(tmp_path, monkeypatch):
    app, client, store = _app(tmp_path, monkeypatch)
    store.save(Task("p1", "u/one", "Done", "", "claude-code", "local", 1.0, status="done", started_at=10.0,
                    finished_at=730.0, allowed={"mode": "full", "flags": [], "where": "host", "guard": False,
                                                "network": None}))
    journal = run_trail.journal_path(store.dir, "p1")
    journal.parent.mkdir(parents=True, exist_ok=True)
    journal.write_text(json.dumps({"tool": "Bash", "kinds": ["destructive"], "what": "<b>rm -r x</b>"}) + "\n",
                       encoding="utf-8")
    page = client.get("/tasks/p1").text
    assert "Allowed: full, host, guard off · Did: 1 call, 1 mass delete or history rewrite" in page
    assert "<b>rm" not in page                                   # the agent's text is escaped
    store.save(Task("old", "u/one", "Old", "", "codex", "local", 1.0, status="done", finished_at=2.0))
    assert "run-trail" not in client.get("/tasks/old").text      # an older task: no line


@pytest.mark.parametrize("agent", ["codex", "opencode"])
def test_agents_without_a_stream_reader_stay_unrecorded(tmp_path, agent):
    assert run_trail.from_stream(tmp_path / "j.jsonl", agent, CLAUDE, str(tmp_path)) == 0
