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
