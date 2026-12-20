# Auto-merge of local tasks (2026-11-23, rules changed 2026-11-25)

Tasks sent from Baton can merge by themselves. Under the 2026-11-25 policy,
Claude Code, Codex and Gemini (Antigravity CLI) run
with **full permissions** and their work merges **without any review**; only
OpenCode and local-AI work is reviewed, always by Claude Code.

## Rules

| Who did the work | Permissions while working | Before merging |
|---|---|---|
| Claude Code | `--dangerously-skip-permissions` | tests pass (or the repository has none) |
| Codex | `--dangerously-bypass-approvals-and-sandbox` + `--search` | tests pass (or none) |
| Gemini (`agy`) | `--dangerously-skip-permissions` | tests pass (or none) |
| OpenCode | Baton's `baton` agent (deny everything, then allow) | Claude Code review (and fixes), then tests pass again |
| Local AI (`codex --oss`) | Codex sandbox `workspace-write` | Claude Code review (and fixes), then tests pass again |

- **Tests.** Baton reads the GitHub check runs and commit statuses of the
  exact commit. If nothing appears within 2 minutes the repository is treated
  as having no tests. Pending tests are waited for up to 30 minutes; failing
  tests leave the PR open (tests are not a review, so they still count
  for Claude Code, Codex and Gemini). Before that, Baton re-runs the failed
  GitHub Actions jobs once per commit; a pass is recorded as a flaky test
  ([GN-173](merge-reliability.md#gn-173)).
- **No tests.** Before 2026-11-25 a Claude Code or Codex task in a repository
  without tests was reviewed by the *other* one. Now it merges directly: these
  three agents already run with full permissions, and the extra review cost
  quota and time on every such task.
- **Reviewer for OpenCode/local AI:** always Claude Code (before: whichever of
  Claude Code and Codex had more 5-hour quota left). If Claude Code isn't
  installed or its 5-hour window shows 0 % left, the PR stays open.
- **Reviewer model:** Opus at medium effort by default (`BATON_REVIEW_CLAUDE_MODEL`
  / `_EFFORT` change it; set them empty for the CLI's own default). A model or
  effort the CLI doesn't list is ignored (CLI default) rather than making the
  review fail and leaving the PR open. The model and effort are saved on the
  task and shown next to "Review by". The Codex reviewer settings were removed
  with Codex reviews.
- **The reviewer keeps limited permissions** (`--permission-mode auto`): it
  reads work by a less trusted model, which could hide instructions for it in
  the files (prompt injection), so it does not get full permissions.
- **Fixes.** The reviewer fixes issues directly rather than leaving the PR open:
  the reviewer edits the same worktree, Baton commits `Review fixes by …`,
  pushes, and the tests must pass again on the new commit. One review round only.
- **Verdict.** The review starts with `Verdict: APPROVE`, `FIXED` or `BLOCK`.
  `BLOCK`, no verdict, a crash or a timeout leave the PR open. The review is
  posted as a PR comment either way.
- **Safety.** The merge call passes the commit Baton checked (`sha`), so if
  anything was pushed to the branch meanwhile GitHub refuses the merge. Merge
  method: a merge commit, like the rest of the history. With auto-merge on,
  PRs are opened as ready (GitHub can't merge drafts).

## Conflicts that are only STATUS.md (GN-76, 2026-12-02)

Every task edits `STATUS.md` (its tick, log line, decision) at the same places
as the tasks that merged while it ran, so Git stops with a conflict and GitHub
refuses the merge (405). On 2026-11-30 GN-50 and GN-71 stopped there and Marco
merged them by hand. Now Baton resolves them when that is safe:

- **When.** Right after opening the PR (so the tests run once, on what will be
  merged), and again if GitHub refuses the merge with 405 because the base
  branch moved during the tests (up to 3 rounds). Baton fetches the base and
  tries `git merge --no-commit` in the task's worktree.
- **Only STATUS.md and its archives** (`docs/tasks-done.md`, `docs/decisions.md`,
  `docs/history.md`). Any other conflicting file: the merge is aborted and the
  PR stays open, naming the files. No conflicts at all: nothing is merged into
  the branch and GitHub merges it as before.
- **How** (`baton/status_merge.py`): the base branch's file wins, and the task's
  own edits are re-applied on top: the diff from the merge base to the task's
  file. Lines it removed go only where they are found without doubt; lines it
  added go after the same neighbour line, or at the top of the newest-first
  sections (Done recently, Decisions, Log), or after the tasks main added at
  the same place. A task entry the task changed (a tick, a new description)
  is taken whole from the task. Front-matter keys it changed take its value;
  `updated` never goes back in time. Then `baton status compact` runs on the
  result.
- **Task IDs.** A new task ID of the branch that the base branch already gives
  to another task gets the next free number for that prefix (counting the
  archive), in every line the task added. GN-71's GN-72 would have become
  GN-75, the number Marco gave it by hand. Other files of the PR that mention
  the old ID are not changed; the step and the merge commit name the rename.
- **Then** Baton commits the merge, pushes, waits for the tests on the new
  commit and merges it with that commit's `sha`.
- **Checked against the real cases**: replaying GN-71's and GN-50's branches
  gives the hand merges' lines (GN-71 would still stay open: it also
  conflicted in `docs/machines.md`).

Alternatives not taken: `git merge-file --union` keeps both sides of every
conflict, so a changed front-matter key or a tick appears twice; asking an
agent to resolve the conflict costs quota and is not predictable.

## What full permissions mean (the accepted trade-off)

The agent still starts inside the task's own git worktree, and Baton still
commits, pushes and merges itself. But with full permissions nothing stops the
agent from running any command, reaching the network, or writing outside the
worktree (for example in your profile or another clone). Codex loses its OS
sandbox; Claude Code loses the auto-mode classifier; Gemini runs every tool
without asking (agy still blocks its own system command denylist). In exchange
tasks never stall on a permission and can install packages, run servers or
search the web. Send these agents only tasks you wrote; content from outside
(web pages, other people's repositories, untrusted data) belongs with OpenCode
or local AI, which keep their limits and get a review. Abliterated local models
never get full permissions.

## GitHub reads that survive a blip (TL-05, 2026-12-20)

Waiting for the tests polls GitHub every 15 s for up to 30 minutes. Before
TL-05, one 502 or one timeout ended the wait and the task said failed with its
pull request open.

- **Retries.** `github.through_blips` wraps each read of the checks, in
  `review_merge.wait_for_tests` and in the map guard's repair
  (`map_guard._land`). A failed read (a `GitHubError`, a network error, bad JSON)
  pauses 15, 30, 60 and 60 s (one, two and four times `ci_poll`); the fifth failure
  in a row ends the wait as before. The task's step says
  "GitHub did not answer (...); trying again in 30 s (2 of 4)".
- **Rate limits.** `github_rate.RateGuard` (standard library only) reads
  `x-ratelimit-limit/remaining/reset/resource` and `Retry-After` from every answer
  `Hub` gets. A 429, or a 403 with nothing left, `Retry-After` or "rate limit" in
  its text, is a rate limit: every read waits until the time GitHub gave (or 60 s),
  and the wait between retries is at least that long (at most 15 minutes).
- **Nothing wrong is cached.** `open_pulls` caches a 401, 403 or 404 as "no open
  pull requests" only when it is not a rate limit. A rate limit, a 5xx or a timeout
  serves the last good list instead of an empty one, and while GitHub is paused
  the list is not asked for again. The project list adds
  "GitHub paused until 14:05" to its errors.
- **A reserve for people.** Under 10 % of the "core" limit left, background reads
  wait for the reset: the checks poll (that time does not count toward the 30
  minutes) and the task inbox (its pass is skipped and logged). Page opens and
  Merge now keep going, so they get the last 10 %.

Alternatives not taken: retrying inside every `Hub` method (it would hide real
errors from pages that must show them), and an httpx event hook (tests replace
`Hub._client`, so the guard is fed explicitly where the reads happen).

## Pull requests that settle by themselves (GN-229, 2026-12-20)

On 2026-12-20 the badge said "Needs you: 40" while none of those 40 pull requests
was open on GitHub (33 merged by hand or by a later sync, 7 closed without merging).
A PR's state was read only when its task page opened, and nothing recorded "closed".

- **The step.** Every minute `LeftOpenWatch.tick` calls `settle_pulls`: it takes
  the finished tasks with a pull request that is neither merged nor closed
  (`TaskStore.unsettled_pulls`, oldest finished first), reads at most `PR_BATCH`
  (5) with `Hub.pr_settle_state` (one `GET /pulls/<n>`), and records the answer
  with `TaskStore.settle_pull`, which writes only `merged` or the new `pr_closed`
  column, so a save elsewhere in between is not undone. 40 old tasks settle in
  8 minutes, at 5 requests a minute.
- **Tiers.** Merged or closed: never read again by this step. Open: read again
  after `OPEN_EVERY` (5 min). A failed read changes nothing, is logged, and pauses
  that task 60 s, doubling to 15 min. A rate limit (or the TL-05 background reserve)
  stops the round until GitHub's time. The schedule lives in memory: after a
  restart each unsettled PR is read once more.
- **What counts.** A closed PR waits on nobody: not in `GET /api/needs` and the
  badge, Projects' attention list, the "PR open" filter on Tasks, the left-open
  sync or its wait alert. Its task page says "PR closed without merging". The
  left-open sync (`sync_one`) records what it learns too.
- **Reopened.** GitHub lets a closed PR be reopened, so the task page still asks
  GitHub when it opens (GN-85) and clears `pr_closed` if the PR is open again.
  Without a token the page shows the recorded close.

Alternatives not taken: the full T3 Code snapshot per task (checks, read times and
failures in the database, pages drawn from it) is more than the badge needs and
would add a JSON column every save carries; one GraphQL query for all open PRs of
a repository (`open_pulls`) cannot tell merged from closed, and a PR missing from
it may only be on a later page.

## After a restart, finish the work (TL-09, 2026-12-20)

A self-update or a reboot during the 30-minute wait for checks used to mark the
task "Interrupted": its pushed pull request stayed unmerged, and the only button,
"Continue from the branch", paid for a new agent. And a failed parent cancels the
rest of its chain, so one reboot at task 2 cancelled tasks 3 to 6.

- **Resume.** `Runner.recover()` keeps a running task running when it is past its
  agent: auto-merge on, a local repository task (not a work folder, not from the
  task inbox, not a managed policy task), a step "Pull request: ...", a `pr_url`
  that is neither merged nor closed, and its worktree still there. Its thread
  (`_resume_pr`) adds the step "Resumed after a restart: waiting for checks",
  asks GitHub whether the PR was merged by hand meanwhile (then it only records
  it), and otherwise runs `finish_pr` (tests, Claude's review when the agent needs
  one, merge) through `_merge_published`, the same code `_run` uses. No worker
  agent starts. The task holds its repository's slot as before.
- **When.** `recover()` only prepares the threads; the first `dispatch()` (the
  server's start-up) starts them, so building the app, as the tests do, starts no
  work. A second `recover()` skips tasks running in this process. After two
  "Resumed" steps a further restart marks the task interrupted, so a restart loop
  cannot keep it running forever.
- **Results.** As in a normal run: merged, "Pull request left open for you: ..."
  (a fix round when the checks failed, GN-176), or Cancel from the task page,
  which keeps the PR open on GitHub. The usual phone notice follows.
- **Chains.** An interrupted parent is treated like a usage-limit stop: its
  dependents stay queued with "Waiting for a predecessor run that a restart
  interrupted: continue it from its branch, or cancel this task." "Continue from
  the branch" (`start_from = interrupted:<id>`) moves them to wait for the
  continuation (`Runner.submit_batch`), as a usage-limit retry does.

Alternatives not taken: T3 Code's intent journal (every side effect written
before it happens and replayed by phase) would cover more steps, but Huo's only
long, agent-free step is the wait on the PR, and its state is already in the
task's `pr_url` and steps. Continuing a task whose agent was cut mid-run stays
the owner's tap: its worktree may be half-written.

## Alternatives not taken

- **GitHub's own auto-merge** needs branch protection with required checks,
  which these repositories don't have, and it can't run a review by an agent.
- **Review in GitHub Actions** (`@claude`) would spend Actions minutes; the
  review runs locally like the task itself.
- **Keep reviewing trusted agents in repositories without tests**: safer, but
  trades away speed and quota for agents that are already trusted.

## Limits

- Cloud tasks (`@claude` in an issue) are not covered: the Claude GitHub
  Action opens its own PR.
- A task can't be cancelled once Baton is committing, reviewing or merging.
