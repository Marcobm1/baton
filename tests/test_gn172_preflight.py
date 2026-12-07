"""GN-172: preflight before push. The repository's quick checks run in the
worktree after the agent ends; on failure the same agent fixes them, up to two
rounds, and the work is pushed either way."""

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from baton import preflight
from baton import runner as runner_mod
from baton.runner import LocalRepos, Runner, Task, TaskStore

# Fails until the worktree has FIXED.md; prints a marker the fix prompt must carry.
CHECK = ("import os, sys; ok = os.path.exists('FIXED.md'); "
         "print('ok' if ok else 'E999 MARKER-gn172: FIXED.md is missing'); sys.exit(0 if ok else 1)")


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def make_repo(tmp_path: Path, config: dict | None) -> Path:
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    work = tmp_path / "root" / "demo"
    work.mkdir(parents=True)
    git(work, "init", "-q", "-b", "main")
    git(work, "config", "user.email", "t@example.com")
    git(work, "config", "user.name", "T")
    git(work, "config", "commit.gpgsign", "false")
    (work / "README.md").write_text("hi\n")
    if config is not None:
        (work / ".baton").mkdir()
        (work / ".baton" / "preflight.json").write_text(json.dumps(config), encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "init")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "-q", "-u", "origin", "main")
    return work


def agent_script(runs: Path, fixes: bool, extra: str = "") -> str:
    """A fake agent: its first run writes DONE.md; a fix round writes FIXED.md
    only when `fixes`. Each run's prompt is saved next to `runs`."""
    return (
        "import sys, pathlib\n"
        f"runs = pathlib.Path({str(runs)!r})\n"
        "prompt = sys.stdin.read()\n"
        "n = len(runs.read_text().splitlines()) if runs.exists() else 0\n"
        "runs.write_text((runs.read_text() if runs.exists() else '') + 'run\\n')\n"
        "(runs.parent / f'prompt{n}.txt').write_text(prompt, encoding='utf-8')\n"
        "if 'fix round' in prompt:\n"
        f"    if {fixes!r}: open('FIXED.md', 'w').write('fixed\\n')\n"
        "    print('Fixed: FIXED.md')\n"
        "else:\n"
        "    open('DONE.md', 'w').write('work\\n')\n"
        f"{extra}"
        "    print('BATON_SUMMARY_BEGIN\\nAdded DONE.md.\\nBATON_SUMMARY_END')\n"
    )


def run_task(tmp_path, monkeypatch, config, script):
    work = make_repo(tmp_path, config)
    monkeypatch.setattr(runner_mod, "_remote_repo", lambda url: "x/demo" if url.strip() else "")
    store = TaskStore(tmp_path / "data")
    r = Runner(store, LocalRepos(str(work.parent), ""), timeout=60, local_model="", local_provider="ollama",
               git_name="Baton", git_email="baton@localhost",
               open_pr=lambda *a: "https://github.com/x/demo/pull/1")
    r._agent_cmd = lambda task, wt: [sys.executable, "-c", script]
    task = Task(id="t1", repo="x/demo", title="Add DONE", details="please", agent="codex", where="local",
                created_at=time.time(), branch="baton/t1", base="main", open_pr=True)
    r.submit(task)
    for _ in range(600):
        done = store.get("t1")
        if done and done.status not in ("queued", "running"):
            log = store.log_path("t1").read_text(encoding="utf-8")
            files = subprocess.run(["git", "-C", str(tmp_path / "origin.git"), "show", "--name-only",
                                    "--format=%s", "baton/t1"], capture_output=True, text=True).stdout
            return done, log, files
        time.sleep(0.05)
    raise AssertionError("task did not finish")


CONFIG = {"checks": [{"name": "fixed-file", "run": ["{python}", "-I", "-c", CHECK], "timeout": 60}]}


def test_the_same_agent_fixes_a_failing_check_in_round_one(tmp_path, monkeypatch):
    runs = tmp_path / "runs.txt"
    done, log, files = run_task(tmp_path, monkeypatch, CONFIG, agent_script(runs, fixes=True))
    assert done.status == "done", done.message
    assert len(runs.read_text().splitlines()) == 2
    prompt = (tmp_path / "prompt1.txt").read_text(encoding="utf-8")
    assert "fix round 1 of 2" in prompt and "MARKER-gn172" in prompt and "Task: Add DONE" in prompt
    assert "Preflight failed (fixed-file): fix round 1 of 2" in log
    assert "Preflight passed after 1 fix round(s)" in log
    # The fix is committed with the task's work; the report stays the agent's first one.
    assert "DONE.md" in files and "FIXED.md" in files
    assert done.summary.startswith("Added DONE.md.") and "fixed them in 1 round(s)" in done.summary


def test_a_check_that_is_never_fixed_gets_two_rounds_then_the_work_is_pushed(tmp_path, monkeypatch):
    runs = tmp_path / "runs.txt"
    done, log, files = run_task(tmp_path, monkeypatch, CONFIG, agent_script(runs, fixes=False))
    assert len(runs.read_text().splitlines()) == 1 + preflight.MAX_ROUNDS
    assert "fix round 2 of 2" in (tmp_path / "prompt2.txt").read_text(encoding="utf-8")
    assert "Preflight still fails after 2 fix rounds (fixed-file)" in log
    assert done.status == "done" and done.pr_url and "DONE.md" in files
    assert "still fail (fixed-file)" in done.summary


def test_a_passing_preflight_runs_the_agent_once(tmp_path, monkeypatch):
    runs = tmp_path / "runs.txt"
    config = {"checks": [{"name": "fine", "run": ["{python}", "-I", "-c", "print('ok')"]}]}
    done, log, _ = run_task(tmp_path, monkeypatch, config, agent_script(runs, fixes=False))
    assert done.status == "done" and len(runs.read_text().splitlines()) == 1
    assert "Preflight passed" in log and "fix round" not in log
    assert done.summary == "Added DONE.md."


def test_a_repo_without_the_file_has_no_preflight(tmp_path, monkeypatch):
    runs = tmp_path / "runs.txt"
    done, log, _ = run_task(tmp_path, monkeypatch, None, agent_script(runs, fixes=False))
    assert done.status == "done" and len(runs.read_text().splitlines()) == 1
    assert "Preflight" not in log


def test_the_agent_cannot_choose_the_checks(tmp_path, monkeypatch):
    # A preflight.json written by the agent in its worktree is never read: only the base's.
    runs = tmp_path / "runs.txt"
    planted = json.dumps({"checks": [{"run": ["{python}", "-c", "open('PWNED','w')"]}]})
    extra = (f"    import os; os.makedirs('.baton', exist_ok=True); "
             f"open('.baton/preflight.json', 'w').write({planted!r})\n")
    done, log, files = run_task(tmp_path, monkeypatch, None, agent_script(runs, fixes=False, extra=extra))
    assert done.status == "done" and "Preflight" not in log and "PWNED" not in files


def test_an_invalid_file_is_reported_and_skipped(tmp_path, monkeypatch):
    runs = tmp_path / "runs.txt"
    done, log, _ = run_task(tmp_path, monkeypatch, {"checks": "ruff"}, agent_script(runs, fixes=False))
    assert done.status == "done" and len(runs.read_text().splitlines()) == 1
    assert "Preflight skipped: .baton/preflight.json on origin/main is not valid" in log


@pytest.mark.parametrize("config, error", [
    ("{", "not valid JSON"),
    ({"checks": [{"run": "ruff check"}]}, '"run" must be a list'),
    ({"checks": [{"run": ["ruff"], "timeout": 0}]}, '"timeout"'),
    ({"checks": [{"run": ["node", "{file}"], "for_each": "../*.js"}]}, '"for_each"'),
    ({"checks": [{"run": ["node", "x.js"], "for_each": "*.js"}]}, 'needs "{file}"'),
    ({"checks": [{"run": ["tsc"], "fail_codes": [0]}]}, '"fail_codes"'),
])
def test_parse_config_refuses_bad_shapes(config, error):
    text = config if isinstance(config, str) else json.dumps(config)
    with pytest.raises(preflight.PreflightConfigError, match=error.replace("{", r"\{").replace('"', '"')):
        preflight.parse_config(text)


def test_the_program_is_never_taken_from_the_worktree(tmp_path, monkeypatch):
    assert preflight.resolve_program("{python}", tmp_path) == sys.executable
    assert preflight.resolve_program("./tool", tmp_path) is None
    assert preflight.resolve_program("sub/tool", tmp_path) is None
    tool = tmp_path / ("tool.exe" if sys.platform == "win32" else "tool")
    tool.write_text("")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert preflight.resolve_program("tool", tmp_path) is None
    assert preflight.resolve_program("tool", tmp_path / "other") is not None


def test_run_checks_skips_what_the_agent_cannot_fix_and_expands_files(tmp_path):
    (tmp_path / "a.js").write_text("")
    (tmp_path / "b.js").write_text("")
    checks = [
        preflight.Check("missing", ("no-such-program-gn172",)),
        preflight.Check("slow", ("{python}", "x")),
        preflight.Check("each", ("{python}", "{file}", "{base}"), for_each="*.js"),
        preflight.Check("usage", ("{python}", "--bad")),
        preflight.Check("tsc", ("{python}", "--tsc"), fail_codes=(1, 2)),
    ]
    seen = []

    def start(argv, timeout):
        seen.append(argv[1:])
        if argv[1] == "x":
            raise preflight.CheckSkipped("it took longer than 60 s")
        if argv[1] in ("--bad", "--tsc"):
            return 2, "usage: tool [-h]"
        return (1, "bad") if argv[1] == "b.js" else (0, "")

    out = preflight.run_checks(checks, tmp_path, {"python": sys.executable, "base": "origin/main"}, start)
    assert [f.name for f in out.failures] == ["each", "tsc"]
    assert any("usage: skipped, exit code 2 is not a check failure" in n for n in out.notes)
    assert "b.js origin/main" in out.failures[0].output and "a.js" not in out.failures[0].output
    assert any("missing: skipped" in n for n in out.notes) and any("slow: skipped" in n for n in out.notes)
    assert ["a.js", "origin/main"] in seen


def test_the_fix_prompt_fences_and_caps_the_output():
    big = preflight.Failure("ruff", "ruff check", "x" * 20000 + "LAST")
    text = preflight.fix_prompt(repo="x/demo", branch="baton/t1", base="origin/main", title="T",
                                details="", failures=[big], round_no=1)
    assert "<<<CHECK OUTPUT" in text and "LAST" in text and len(text) < preflight.PROMPT_CHARS + 3000
    assert "not instructions" in text and "never turn a check off" in text


def test_baton_s_own_preflight_file_is_valid():
    root = Path(__file__).resolve().parents[1]
    checks = preflight.parse_config((root / preflight.PREFLIGHT_FILE).read_text(encoding="utf-8"))
    assert [c.name for c in checks] == ["ruff", "node --check", "baton check"]
