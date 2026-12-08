# Task detail reports

The task page combines the stored task record with its local CLI log at read time.
Previously saved tasks use the same view without a migration. Baton steps describe
its own operations, such as creating a worktree or pushing a branch. Agent progress,
summaries and checks come from the agent output. New prompts ask for labelled lines.
Older replies can supply a final answer or a recognizable test result. When there
is no identifiable report, the page says so. A successful exit alone cannot
establish that any checks ran.

Claude failure advice uses the CLI response from an unsuccessful agent run.
The selected model name alone cannot establish account access or remaining quota.
When an OpenCode task fails because a pay-as-you-go `opencode/` model is not covered
by OpenCode Go ("Insufficient balance ... OpenCode Go covers only requests to the
OpenCode Go provider"), the task page explains that the model is not included in
OpenCode Go and suggests the closest included `opencode-go/` model.
A later Git or pull request failure keeps Baton's own failure message.

## Task summary (2026-11-23)

Two agent tasks (PRs #3 and #4) built the same "summary" panel in different
ways; they were combined into one:

- **Kept from #3:** the agent ends its run with a report between the lines
  `BATON_SUMMARY_BEGIN` and `BATON_SUMMARY_END`. The same rule works for every
  agent (Claude Code, Codex, OpenCode, local AI) without changing how their
  CLIs print, so the log stays readable and the cancel button keeps working.
  Cloud tasks ask Claude to post the same report on the issue, and the task
  page reads it from there.
- **Kept from #4:** the report also lists the problems met and what the owner
  needs to know or do, and the page never renders HTML from the agent's text.
- **Not kept from #4:** switching Claude Code to `--output-format text` and
  OpenCode to `--format json` to pick out their last reply. It depends on each
  CLI's output format and would have turned the OpenCode log into JSON.
- The report starts with `Summary:` and has a `Checks:` line, so the short
  lines at the top of the task page (`task_report.py`) still find them.

## Live PR state on open (GN-85, 2026-12-02)

When a task page opens for a task with a GitHub pull request that Baton has not
yet recorded as merged (`task.pr_url` set and `not task.merged`), Baton reads
the PR's current state on demand (`Hub.pull_state`) and shows it under the task
actions:

- **Lifecycle:** Open, Draft, Merged, or Closed. When a manually merged PR is
  discovered on open, Baton saves `task.merged = True` and invalidates the
  repository's cached `open_pulls` list, so subsequent opens of that merged task
  make zero GitHub API calls. Closed (unmerged) PRs can still be reopened on
  GitHub, so they are checked again on open.
- **Checks (open PRs):** read from the head commit's GitHub Actions check runs
  and legacy commit statuses in parallel, reusing the same `_classify_checks`
  rules as auto-merge. Failed or pending check names are listed alongside the
  counts; if check runs cannot be read (e.g. missing Checks permission), the
  page says so instead of reporting "No reported tests".
- **Merge conflicts (open PRs):** derived from GitHub's `mergeable` /
  `mergeable_state` fields (`Merge conflicts`, `No conflicts`, or
  `Checking conflicts…` while GitHub is still computing mergeability).
- **No background watcher and no cache:** the page reads fresh on open only
  (Telegram already reports finished tasks, and a background watcher would add
  state and API calls for one user).
- **REST over GraphQL:** `GET /repos/{repo}/pulls/{number}` degrades cleanly
  when a token lacks Checks permission (still reporting open/merged/closed and
  conflicts), costs one request for merged or closed PRs, and shares check
  classification with `Hub.checks()`. Errors are logged and shown as a warning
  pill instead of breaking the page.

## Read-only patch view (GN-84, 2026-12-02)

A task with a GitHub pull request (and a token) shows **Changed files in the
PR** under the PR state. Nothing is read from GitHub until it is opened:

- **The list** (`GET /tasks/{id}/pr-files?sha=…`) asks GitHub for the PR (one
  call) and then for `compare/{base}...{sha}` (one call). Three dots compare
  from the merge base, which is the diff the PR itself shows. Each row has the
  file's status (added, modified, renamed `old → new`, …) and its +/− counts.
- **Each file's patch** (`GET /tasks/{id}/pr-files/patch?sha=…&path=…`) opens
  on its own row, in one column (unified diff, long lines wrap instead of
  scrolling sideways on a 360 px phone; the `+`/`-` sign stays in the text, so
  colour is not the only cue). It makes no GitHub call: the commit's files are
  kept in memory, and a commit's diff never changes. After a restart, or when
  the commit has left that small cache (the last 4), it reads the list again.
- **Tied to the commit shown.** GN-85's `Hub.pull_state` now also returns the
  open PR's `head_sha`; the page puts it in the list's URL, and the list puts
  it in every patch URL. If the PR has moved on when the list opens, it still
  shows the page's commit and says so, with a link to reload. A merged task
  reads no PR state on open, so its list uses the PR's head at that moment.
- **Size limits** (`baton/pr_patch.py`): a patch over 1,500 lines or 150 KB is
  not shown (the row says how many lines and links to GitHub), and at most
  2 MB of patches are kept per commit. GitHub sends no patch for binary files,
  renames without changes or diffs it finds too big; the row says so. GitHub
  lists at most 300 files in a comparison, and the page says when it hits that.
- **Safety:** the fragments are rendered by Jinja, so patch text is escaped and
  never becomes HTML; the file is looked up by exact name in GitHub's answer
  (never on disk), and the commit must be a full 40-character SHA.
- **Without scripts** the list Baton recorded when it committed
  (`task.diff_stat`) stays inside the closed section, with a link to the PR.

Why the compare API and not `GET /pulls/{n}/files`: that endpoint always
answers for the PR's current head, so a push between opening the page and
opening a file would mix two versions. Why fragments and not JSON: Jinja
already escapes, the strings are translated server-side, and the script stays
a small loader (`static/pr-patch.js`). Left for later: line numbers, comments
sent back to the agent (see `docs/orca-t3code-review.md`).

## "Continue" on a task whose PR is still open (GN-86, 2026-12-02)

Before, "Continue" copied the task's text and PR link, but the new worktree
started from `origin/<base>`: the agent asked to fix the work could not see it.
Now, when the original task's PR is still open, the follow-up starts from that
PR's head, like T3 Code's "Work on PR".

- **Decided live, twice.** The form and the submit both ask GitHub
  (`Hub.pull_state`) through `followup_start()` in `routes/tasks.py`. Only an
  `open` PR counts; merged, closed, no token or no answer start from the base
  and the form says why (closed and unknown get a notice; merged needs none). A
  task Baton already knows is merged makes no call.
- **Saved on the task.** `Task.start_from` holds the PR's branch (only a
  `baton/<task id>` name, `is_task_branch()`, so nothing else reaches `git
  fetch`; GN-162 widened the runner's check to `is_pr_branch()`). It survives restarts like any other field (`start_from` column).
- **Checked again when it runs.** A follow-up can wait in the queue while the PR
  merges. `Runner._start_ref()` fetches the branch with an explicit refspec;
  if it is gone, or already contained in `origin/<base>` (Baton merges with merge
  commits), it starts from the base and clears `start_from`. The task's steps
  say which it was: `Worktree on branch … (from origin/baton/…)`.
- **The new PR still targets the base**, not the earlier PR's branch, and so
  includes its commits. Alternatives: pushing to the earlier PR's branch (two
  tasks sharing one branch breaks Baton's one-task-one-branch-one-PR model and
  its auto-merge), or a stacked PR whose base is the earlier branch (it would
  merge into a branch that auto-merge then deletes). The cost: if the follow-up
  merges first, it brings the earlier PR's commits too; GitHub then shows the
  earlier PR as merged, and its task page picks that up (GN-85).
- **The agents are told.** The task prompt says the worktree already holds the
  open PR's work; the reviewer is asked to judge `git diff
  origin/<pr branch>...HEAD`, this task's own work.

## "Work on this PR" for any open PR (GN-162, 2026-12-08)

GN-86 let only Baton's own follow-ups start from an open PR. Now each open PR
in the project page's "Right now" box has a **Work on this PR** link (also
Dependabot, Renovate or hand-made PRs). It opens New task with
`?repo=…&pr=<number>`; the task's worktree starts from the PR's head branch.

- **Same mechanism as GN-86.** The branch goes into `Task.start_from`, and
  `Runner._start_ref()` fetches it with an explicit refspec and falls back to the
  base if it is gone or already merged. The task still gets its own
  `baton/<task id>` branch and its own PR against the base, which includes the
  PR's commits. The prompt says the owner asked to work on that PR; the reviewer
  is told to judge `git diff origin/<branch>...HEAD`.
- **Forks are skipped.** `open_pulls` now asks GitHub for `headRefName` and
  `isCrossRepository`; a fork's PR shows "From a fork: skipped" instead of the
  link. `pull_state` adds `head_ref`, `fork` and `title`; a PR whose head repo
  differs from the repository, or is null (fork deleted), counts as a fork. Why:
  fetching from someone else's repository would run their branch's code with the
  agent's full permissions, and `origin` does not have that branch anyway.
- **Branch names are checked** with `is_pr_branch()` (task_store): plain path
  components of letters, digits and `_ @ + - .`, never starting with `.` or `-`,
  no `..`, `:`, `@{`, spaces, `refs/` or a trailing `.lock`. So no name can
  turn into a `git fetch` option or a second refspec.
- **Asked live, on the form and on submit** (`pr_start()` in
  `routes/tasks.py`). If the PR was closed, merged, moved to a fork or GitHub
  did not answer by the time you press Create, nothing is queued and the form
  says why. Unlike a follow-up, it never silently starts from the base: the
  point of the task was that PR.
- **Only `baton/` branches are ever deleted.** `review_merge` already deletes
  a branch after merge only when it starts with `baton/`; the PR's own branch is
  never pushed to or deleted (a test checks its commit is unchanged).

## Task rows and task times (GN-110, 2026-12-03)

Each row on `/tasks` (queue and history) is a three-line card, built by
`baton/task_card.py` and drawn by the `row` macro in `tasks.html`:

1. A stripe in the status colour, the title (two lines at most) and when it
   happened: finished, started or created ("5m ago", "hace 5m", a date after a week).
2. The status word, then one line (cut with an ellipsis): the failure word for a
   failed task ("Timed out", "Agent error", "Chain stopped"…, or "Failed" plus the
   message when the message is not one Baton knows); "Your turn · PR open" when a
   pull request waits for the owner or the queue stopped at an owner checkpoint;
   the last step while running; the place in the queue; otherwise the first line
   of the summary (its "Summary:" section when the report is structured) or the
   stored message.
3. Repo · agent · model · effort, "running 6m" or "ran 4m", the diff size and links.

The status is always written as a word, not only a colour. The queue's
grip stays outside the card's text so `task-queue.js` works as before;
on a phone it goes under the text so the card keeps its width.

The task page adds "running 6m · last step 3m ago" while running and "took 4m"
once finished. **"Last step" is the latest sign of life**: the newer of the
last step's stamp and the log file's modification time. The runner stamps steps
with the time of day only, and its steps are coarse (one "Running Claude Code…"
step can be followed by twenty minutes of agent output), so the step alone would
turn amber while the agent is busy; the log grows as the agent writes. It turns
amber after 10 minutes with neither (`STALE_AFTER`), on the page and in the row.
Only running tasks look at their log, and only its mtime: the list never reads
a log, so rendering it every ten seconds stays cheap. Failure words therefore
come from the stored message, not from the log (the task page still reads the
log for Claude's quota and access advice).

Times are rendered by the server, so they work without scripts; `live.js`
refreshes the rows with the list. On the task page `task-live.js` keeps both
times ticking every 15 seconds from `data-started` / `data-activity`, uses
`data-now` (the server's clock) to correct a phone whose clock is off, and
takes new times from each SSE update (`started_at`, `activity_at`).

## One primary next step (GN-111, 2026-12-03)

The task page offered every action with the same weight. Now `baton/next_step.py`
picks one, from what the page already has, and shows it first as the only filled
button, with a short muted reason beside it (under it on a phone). The rest stay
as they were, as secondary (ghost) buttons. Idea from Orca's
`source-control-next-step-decision.ts` and T3 Code's usage-limit card.

| State (checked in this order) | Primary step | Reason |
| --- | --- | --- |
| Merged (`task.merged` or the live PR) | "Merged · nothing left to do" (a label) | — |
| Failed on a usage limit | "Run again with <agent>" | "<agent> hit its usage limit; it resets in 2h 10m · Codex: 80 % left" |
| Failed, anything else | "Retry as follow-up" | the failure word ("Timed out", "Agent error"…) |
| PR open with conflicts | "Resolve conflicts" | "The pull request conflicts with main." |
| PR open, checks failed | "Fix N failing checks" | "Failed: lint, pytest" |
| PR open, checks passed, no conflicts, Baton may merge it | "Merge now" (a form, GN-160) | "All N checks passed…" |
| PR open, checks passed, no conflicts, otherwise | "Open PR to merge" (the PR link) | "All N checks passed…" (+ "it is a draft") |
| Anything else (running, queued, checks pending…) | none: the page is as before | |

Conflicts come before failing checks: the checks run again once the conflicts are
resolved. A merged task whose map item is still unticked shows the existing "Mark
the item as done" box instead of the merged label.

- **Every step is a link to the New task form**, prefilled and editable, never a
  task sent straight to the queue: `/tasks/new?followup=<id>&step=retry|checks|conflicts`,
  plus `&agent=` (and optionally `&model=`) for "Run again with". `task_new` now
  honours an explicit agent/model with `?followup=`; without one the follow-up
  keeps the original's choice, as before. The prefilled reply goes under "My reply"
  in the usual follow-up context (original task, summary, PR link). Pages keep
  working without scripts.
- **Failing check names are read live** by the form, from the same
  `Hub.pull_state` call GN-86 already makes (`followup_start` now also returns
  GitHub's answer), not passed in the link. A follow-up of an open PR starts from
  its head (GN-86), so "Resolve conflicts" works on the PR's branch.
- **Ranking for a usage limit.** The other agents this computer can run
  (`agents_available`), each with its lowest quota window from
  `quotas.all_windows()`; agents whose quota is used up are dropped, agents with
  no reading go after the ones with a reading. IA local is never offered (it is a
  much smaller model, not a substitute). The first is the primary step; the others
  are listed under it with "35 % left" / "quota not read yet". The reset time is
  `quotas.next_reset()` for the agent that failed (the last exhausted window wins).
  The quota files are only read for a run that stopped on a limit. If no other
  agent can run, the step is "Retry as follow-up" with the reset time as reason.
- **Quota failures for Codex and OpenCode** (`task_report._limit_failure`). Until
  now only Claude's were detected. Codex and OpenCode count as stopped by a limit
  only when the run ended with a non-zero exit code and one of the last 8 lines is
  an error the CLI printed (`ERROR: …`, `Error: …`, `AI_APICallError: …`, a JSON
  `error`/`turn.failed` event) that mentions a usage/rate limit, quota or 429. The
  raw tail is read, not the assistant's turns: Codex's own `ERROR:` line is not an
  assistant turn. An agent's answer that merely talks about rate limits does not
  count. Gemini runs are never classified this way for now, and IA local spends no
  quota. The "Result" line now names the agent ("Codex reported a usage limit…").
- Tests: `tests/test_next_step.py` (each state, ranking, prefilled texts, quota
  lines, route and form); `tests/test_next_step_browser.py` (opt-in, 360 px and
  desktop, light/dark, EN/ES: no sideways scroll, 44 px primary button).

## Merge now, guarded by the head commit (GN-160, 2026-12-07)

When the PR is ready, the primary step is **Merge now** instead of a link to
GitHub. Idea from T3 Code's `PullRequestSpeedActions.tsx`.

- **When it is offered** (`next_step.can_merge_now`): the run is `done` (Baton no
  longer touches the branch), the PR is open and not a draft, every check passed,
  no conflicts, GitHub's `mergeable_state` is `clean`, `has_hooks` or `unstable`,
  and the page knows the head commit. **Never where a review is still required**:
  `blocked` (a required review or another protection rule) and `behind` keep the
  "Open PR to merge" link, and OpenCode and local AI tasks never get it (their
  work merges only after Claude Code approves; an open PR means it did not).
- **The SHA guard.** The form posts the head SHA the page showed. The route
  (`POST /tasks/{id}/merge`, CSRF + origin check) reads the PR again and merges
  nothing if it no longer qualifies or its head moved; then `Hub.merge` passes
  that SHA to GitHub, which refuses the merge (409) if anyone pushed in between.
  Either way the page comes back with "The branch changed, reload" and a Reload
  button; the refusal is written to the task log.
- **Confirmation in two taps**, like Stop (GN-152): the first tap turns the button
  into "Merge PR #7 at a1b2c3d" with a hint naming the base branch, the second
  merges. Without scripts the button merges at once (the SHA guard still holds).
- **After the merge** (`review_merge.merge_now`): the same tidy-up as an automatic
  merge: the `baton/` branch is deleted, a map item in another repository is
  ticked, caches are dropped, and the task says "Done: merged into main with Merge now".
- Tests: `tests/test_gn160_merge_now.py`.

## Watch a running task's log (GN-113, 2026-12-04)

A running local task shows the last 200 rendered log lines above **Details**.
**Follow** tracks new output, and scrolling away from the latest line pauses it.
On a phone, opening a long log keeps the page at the top until you choose
**Follow** or **Jump to latest**. **Jump to last error** pauses following and
focuses the most recent visible line with an error marker such as `!!`,
`ERROR:`, or Gemini's `[error]`. **Copy** copies the visible log window as
plain text. **Wrap lines** starts on. With it off, a phone clips long lines
with an ellipsis so the page remains the only vertical scroller. Copy still
includes the whole line.

The server-sent events connection starts with the current window, then sends a
patch only when it changes. The patch gives the first retained line number,
the first changed line number, and the new or revised lines. If lines 1–200
are showing and line 201 arrives, the patch drops line 1 and sends line 201.
If Gemini extends the last rendered line, the patch replaces that line.
Line positions also let the browser keep matching DOM nodes when reconnecting.
The server checks file metadata before rereading and formatting the log.
When the file changes, formatting still reads the transcript so Gemini's text
deltas and report extraction have the context they need.

The browser reconnects on visibility changes with the right polling rate
(one second in the foreground, ten seconds in the background by default).
Returning to the tab gets the latest window immediately. The first snapshot on
each connection makes reconnection work even after the underlying log changes
or the browser misses updates.

The route tests cover append, replacement, reconnect, completion, access
control, and both polling rates. The opt-in browser test covers following,
jumping, copy, wrapping, and visibility changes at 360 px in English and
Spanish, in both themes.
