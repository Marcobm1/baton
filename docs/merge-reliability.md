# Merge reliability: why task PRs get stuck, and the plan (2026-12-07)

Marco asked for a system so task pull requests stop getting stuck. This page
records what went wrong, why, and the layers that fix it (GN-170 to GN-176).

## What happened

In the 14 days to 2026-12-07 Huo opened 169 task PRs; **30 (18 %) were left
open** ("Pull request left open for you"):

| Cause | Count | Notes |
| --- | --- | --- |
| Tests failed on GitHub | 14 | Real failures and **flaky tests**. All four on 2026-12-07 were flaky: a GN-139 test whose random token contained "c1" by chance (twice), a timing race in `test_chat_goal` (`[1, 1, 2, 3]`), and a 15 s wait in `test_workflow_bridge` that the Windows runner exceeded. |
| Lint failed | 5 | The agent never ran `ruff`: `AGENTS.md` asked for `pytest` only. |
| Merge conflicts / 405 | 9 | Mostly before GN-76 (2026-12-03), which resolves STATUS.md-only conflicts. One code conflict (HU-09). |
| Review blocked or failed | 2 | Working as intended. |

Two more failures did not leave a PR open but **stopped the whole queue**:
a run deleted its own unchecked line (GN-134, #264) and another left a bare
text line under a group heading (GN-142, #272). `baton check` said "ok" both
times, because it parses STATUS.md loosely, while the queue uses the strict
parser (`task_map.execution_items`) and refuses every map run of the project
("Waiting for a valid checklist"). Nobody was told.

A PR left open also **rots**: main keeps moving, so by the time someone fixes
it there are conflicts and another 8-10 minute CI round, and map tasks that
depend on it wait (GN-149 waited for GN-147).

**Worst case, found while writing this page:** #287 (GN-155) and #288 (GN-156)
merged **untested**. GitHub took more than two minutes to start their checks,
and `wait_for_tests` read "no checks yet" as "this repository runs no tests"
(`ci_grace`). Main went red (lint in GN-156's test, a Windows timing flake).
Fixed at once in #289 (GN-177): when a workflow in the branch runs on
`pull_request`, Huo waits for the checks until `ci_timeout` and never merges
without them.

## The plan: catch each problem as early and cheaply as possible

1. **Strict `baton check` (GN-171).** The same parser as the queue, with
   `docs/tasks-done.md`, unknown `after:` IDs and bare lines; with `--base <ref>`
   it also reports an unchecked task that vanished. CI already runs it.
2. **Preflight before push (GN-172).** After the agent finishes and before
   Huo commits and pushes, run the repository's quick checks in the worktree
   (Baton: ruff, `node --check`, strict `baton check`). On failure the same
   agent gets the output and fixes it, up to two rounds. Seconds instead of a
   CI round and a stuck PR; it would have caught all lint failures and both
   broken maps.
3. **Flaky tests (GN-170, GN-173).** Fix today's three flakes. Then, when CI
   fails, re-run only the failed jobs once; if they pass, record the flake
   (`~/.baton/flaky.json`, shown on `/settings`) and merge. A real failure fails
   again, so only chance failures get through, and each one is recorded to fix.
4. **Map guard and queue alerts (GN-174, GN-175).** After every merge, check
   each map strictly; repair the two known shapes, otherwise send one Telegram
   line with the parser error. Keep left-open Baton PRs synced with their base
   when only STATUS.md files conflict, and say on Telegram when a queued map run
   waits on a left-open PR.
5. **One automatic fix round (GN-176).** For a real CI failure, queue one
   follow-up from the PR branch with the failing log's tail, before leaving the
   PR open. Only one round; after that Marco is told.

Quick fixes done with this page: `AGENTS.md` now asks for `ruff check baton
tests` and `baton check STATUS.md` before finishing, and the task prompt says
never to delete a checklist line or leave a bare line under a group heading.

## Tasks

### GN-170

Fix the flaky tests seen on 2026-12-07.
`test_chat_goal::test_the_cap_is_respected_and_every_automatic_message_is_counted_and_shown` (race: `[1, 1, 2, 3]`),
the 15 s wait in `tests/test_workflow_bridge.py:198` that Windows CI exceeds, and any test that checks a substring of a random token or id.
Check: each fixed test passes 30 runs in a row locally; `pytest -q` passes.

### GN-171

`baton check` validates the task map exactly as the queue does.
Use `task_map.execution_items` with `docs/tasks-done.md` next to the file: bare lines, unknown `after:` IDs, structure.
`--base <ref>` also reports an unchecked task on the base that is now neither in STATUS.md nor in the archive.
Check: tests for GN-134's deleted line and GN-142's bare line (both said "ok" before); CI step still passes.

**Done 2026-12-07.** `baton/status_check.py` runs `task_map.execution_items` on `## Next` with the
same owner tag (`BATON_OWNER_TAG`, or `--owner-tag`) and the same archive rule as the queue:
`docs/tasks-done.md` counts only when STATUS.md links it, because the queue fetches it only then.
A plain checklist (no task IDs or groups) is not a map and is not held to its rules. Errors give
the file's line, not the section's. `--base REF` reads the file on `REF` with `git show` and lists
each unchecked `[ID]` of its `## Next` that is now in neither `## Next` nor the archive. CI's lint
job runs `baton check STATUS.md --base FETCH_HEAD` on pull requests after fetching the base branch.
Run on the real commits, the GN-134 map (#264) now fails with "Task GN-135 depends on unknown
task(s): GN-134" and the GN-142 map (#272) with "Line 53: expected a group, task, or indented task
detail". Tests: `tests/test_gn171_strict_check.py`.

### GN-172

Preflight before push: quick repo checks in the worktree, fixed by the same agent.
A repo file (for example `.baton/preflight.json`) lists quick commands with timeouts; Baton's: ruff, `node --check`, strict `baton check`.
Run after the agent ends and before commit/push; on failure, run the same agent again in the worktree with the output tail, up to two rounds.
Not for managed (policy) tasks. Check: tests with a fake agent that fixes on round 1, never fixes, and a repo without the file.

**Done 2026-12-07.** `baton/preflight.py` reads the checks; `Runner._preflight` runs them in the worktree when
the agent changed something, before the commit, and hands failures to the same agent (`_run_agent` with a
fix prompt) up to `MAX_ROUNDS = 2`. After that the work is committed and pushed anyway: CI still decides,
and the task's report gets one "Preflight: …" line. Baton's own file is [`.baton/preflight.json`](../.baton/preflight.json).

The file format:

```json
{"checks": [
  {"name": "ruff", "run": ["ruff", "check", "baton", "tests"], "timeout": 120},
  {"name": "node --check", "run": ["node", "--check", "{file}"], "for_each": "baton/static/*.js"},
  {"name": "baton check", "run": ["{python}", "-I", "-m", "baton", "check", "STATUS.md", "--base", "{base}"]}
]}
```

- `run` is an argument list (no shell). Placeholders, replaced as plain text: `{python}` (Baton's own
  interpreter), `{base}` (`origin/<base branch>`), `{owner_tag}`, `{file}` (each `for_each` match).
- `timeout` is per command (default 60 s, at most 600). `fail_codes` (default `[1]`) are the exit codes
  that mean "found problems"; any other non-zero code (argparse's 2, a crash), a missing program or a
  timeout is logged and skipped, because the agent cannot fix those and CI runs the same checks.

Why it is safe to run on the host, even for OpenCode and local AI, which are otherwise limited:

- the file is read from `origin/<base>`, never from the worktree, so an agent cannot add a command;
- the program is a bare name found on PATH or next to Baton's Python (its venv), never a file inside
  the worktree; `{python} -I` keeps the worktree's packages off `sys.path`;
- the commands should only read code (linters, parsers, `baton check`), never run it: no tests here.

Rejected alternatives: running the checks from the worktree's own copy of the file (the agent would
choose what runs on the host); a shell line per check (quoting differs between Windows and Linux, and a
shell would expand what it finds); failing the task when the checks still fail (it would throw away
work that CI might accept, for example when a tool on this computer is older than CI's).

Note: `baton check --base` needs GN-171 in the Baton that runs the queue; an older copy exits with 2 and
the check is skipped until Baton updates itself.

### GN-173

Re-run failed CI jobs once; record flaky tests.
In `wait_for_tests`, when checks fail, ask GitHub to re-run the failed jobs of that run once; if they pass, record the flake
(test names from the job log's FAILED lines, else the job name) in `~/.baton/flaky.json`, list the latest on /machines, one Telegram line.
Check: tests with a fake GitHub for fail-then-pass, fail-twice, and no second re-run for the same commit.

**Done 2026-12-07.** `wait_for_tests` (`baton/review_merge.py`) re-runs only when every failure is
a GitHub check run (old commit statuses cannot be re-run) and the commit was never re-run before.
It first waits for the other jobs, since GitHub re-runs a workflow only once all its jobs finished.
`Hub.rerun_failed_jobs` lists the commit's failed workflow runs, reads each failed job's log for
pytest `FAILED` lines, then calls `rerun-failed-jobs`. Until the new attempt shows up, the old
failed check runs (known by id, `failed_ids` in `checks()`) count as pending, so the old result is
never taken for the new one. A pass writes the flake to `~/.baton/flaky.json` (`baton/flaky.py`:
newest 100 flakes, and the commits already re-run, so a restart or a second wait never re-runs the
same commit twice), shows it in the "Flaky tests" drawer on `/settings` and sends one Telegram line
(`Notifier.notify_flaky`, filtered like a failure). A second failure leaves the PR open with "failed
on GitHub again after a re-run". The re-run needs **Actions: Read and write** on the token; without
it GitHub answers 403, the task log says so, and the first failure stands as before.

### GN-174

Map guard: check every project map after each merge, repair the known shapes, alert otherwise.
Repair by a small PR: an unchecked task deleted by a run whose PR merged is restored as done in `docs/tasks-done.md`;
a bare line under a group is indented into the task above. Anything else: one Telegram line with the parser error and line.
Check: tests with both shapes and an unknown one; a valid map makes no PR.

**Done 2026-12-07.** `baton/map_guard.py`. After every merge Baton makes (`finish_pr`, and "Merge now"),
`guard_maps` starts `MapGuard.after_merge` in a background thread, so the task ends at once:

- **Which maps.** `Hub.merge` now returns the merge commit. `Hub.merge_changes` reads its first parent
  (main just before the merge) and the files the merge changed; every `STATUS.md` or
  `docs/tasks-done.md` among them (root or `projects/<slug>/`) is one map to check, plus the task's
  own map (`status_project_id`, which may live in another repository). A merge that touched no map
  checks nothing more.
- **The same check as the queue.** `Hub.map_files` reads STATUS.md and its archive at one commit of the
  default branch; `repair_map` runs `task_map.execution_items` with the same archive rule as the queue
  and `baton check` (GN-171).
- **Shape 1, a deleted unchecked task (GN-134, #264).** An unchecked task of the map before the merge
  (the parent's file) that is now neither in `## Next` nor in the archive goes into
  `docs/tasks-done.md` as done, under its group, with today's date and a note line ("Removed from
  STATUS.md without a tick; restored as done by Baton's map guard (GN-174)."); STATUS.md gets the
  archive link if it had none, since the queue reads the archive only then.
- **Shape 2, a bare line in `## Next` (GN-142, #272).** After a task entry it is indented into that
  task. Right under a group heading (the real GN-142 case) it moves into the group's first task, before
  its `Recommended:`/`Repo:` lines, as the hand fix #273 did. Run on the real commits, both repairs give
  the same result as the hand fixes (#265 and #273).
- **A small PR.** When the repaired map is valid, `Hub.open_map_repair` commits only the changed files
  on top of the commit it read (so a later push to main is merged, never overwritten) in a
  `baton/map-guard-…` branch and opens a ready PR. Baton merges it when its checks pass (or, in a
  repository without pull-request workflows, when none started after `ci_grace`), deletes the branch
  and runs the queue again. Self-updates wait while a repair is waiting for its checks.
- **Anything else is one Telegram line** (`Notifier.notify_map_guard`, sent under the "failures"
  setting): the parser's error with the file's line and a link to the STATUS.md, or, when the repair
  PR's checks fail or never finish, the PR's link. The same problem on the next merge stays quiet
  (line numbers are ignored when comparing); once the map is valid again, a new breakage alerts again.
  Each step is also written to the task's log ("== Map guard: …").

Not covered: a PR merged by hand outside Baton (Baton never sees that merge), and a restart or crash
while a repair waits for its checks (self-updates wait for it): that repair PR stays open, and the next
merge that touches the map opens a fresh one; close the old one by hand.
Rejected alternatives: committing the repair straight to the default branch like `tick_map_task` (no CI
and no trace to review, and branch protection may refuse it); asking an agent to fix the map (minutes
and quota for two shapes a parser can fix exactly); checking every project in the hub after each merge
(one merge only changes its own repository's maps, plus the task's map).
Tests: `tests/test_gn174_map_guard.py`.

### GN-175

Left-open PRs stay mergeable; say when the queue waits on one.
Every 30 min, Baton's own left-open PRs whose only conflicts are STATUS.md files are synced with `sync_with_base`.
A queued map run that waits more than 30 min on an item whose PR is left open sends one Telegram line naming the PR.
Check: tests with a fake repo for a STATUS-only conflict, a code conflict (left alone) and the alert sent once.

### GN-176

One automatic fix round for a real CI failure.
Before leaving a PR open for failed tests or lint, queue one follow-up from the PR branch (like "Continue", GN-86) with the
failing job's log tail; never more than one per task; if it fails again, leave it open and send one Telegram line.
Check: tests with a fake runner and GitHub for fixed, failed again, and quota exhausted.

**Done 2026-12-07.** `wait_for_tests` now raises `ChecksFailed` (a `LeftOpen` that knows the commit
and the failing check names) when the checks fail: after GN-173's one re-run failed again, or when no
re-run was possible. `Runner._plan_fix_round` then builds the follow-up (`baton/fix_round.py`):

- **Same agent, model and effort, from the PR's branch** (`start_from`, GN-86), with the map link kept
  (GN-97) and `Task.fix_of` = the first task's id. Its own PR targets the base and includes the first
  PR's commits; when it merges, GitHub marks the first PR as merged too, so a map chain waiting on the
  first run goes on (`refresh_map_merge`).
- **The failing jobs' log tails** (`Hub.failed_logs`: the newest attempt of each failed job, at most 3
  jobs, the last 80 lines and 3,000 characters of each, without timestamps or colour codes) go into the
  task's text between `BATON_CI_LOG_BEGIN` and `BATON_CI_LOG_END`, which the agent is told to treat as
  data. Baton removes those two markers from the log itself, so a log cannot close the block early.
  Without logs (GitHub refused, no "Actions: read") the round still runs and the agent reproduces it.
- **Queued after the first task is saved as finished**, because a map item cannot be queued while its
  own run still counts as running. If the queue refuses it (an update under way), the first task's
  message says so.
- **Never a second round.** A task with `fix_of` never gets one, and a task gets at most one (the store
  is checked). No round either when the agent is unavailable or its quota window shows 0 % left; the
  first task's message says why ("…; no automatic fix round: Codex has no quota left.").
- **If the round fails too**, its PR is left open with "the automatic fix round failed on GitHub too",
  and `Notifier.notify_task` sends one Telegram line ("Automatic fix failed too") instead of the usual
  task notice, under the "failures" setting as well. The first task's own notice is unchanged: it is not
  a failure while its round runs.

Only check failures get a round. Conflicts, a blocking review, or checks that never started still leave
the PR open as before. Rejected alternatives: fixing in the same task and pushing to the same branch (one
long task holding the repository for two CI rounds, and two runs' work under one log and report);
starting the round with the review agent (a different agent would redo the author's reasoning).
Tests: `tests/test_gn176_fix_round.py`.

### GN-183

Fix the flaky `test_gn116_usage_limit::test_send_at_reset_sends_the_last_message_again_once_and_it_is_saved`.
It failed on main's Windows run on 2026-12-07 (`assert None == <reset time>` after a restart) and passed on re-run.
Check: the test passes 30 runs in a row locally; `pytest -q` passes.

### GN-184 to GN-187: preflight in the other repositories

Add `.baton/preflight.json` (format: Baton's own file, GN-172) to Town Hall, Cairn, Honeypot Awareness and the personal
website, with the quick checks their CI runs (lint, fast tests or build, `baton check STATUS.md` where it has a map).
Keep each check under two minutes; long suites stay in CI. Check: every command passes on the repository's main branch.
