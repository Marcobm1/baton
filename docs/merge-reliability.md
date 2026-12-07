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
   (`~/.baton/flaky.json`, shown on /machines) and merge. A real failure fails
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
