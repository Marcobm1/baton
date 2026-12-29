# HF-25 | Git and worktrees

[Client PR #22](https://github.com/Marcobm1/huo-client/pull/22) builds on #21.
Baton's `codex/hf25-git` branch starts at `1bcceb59`. The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) pin client
`afacc7ad26036e159093d53aa3e8f265510c0d8b`. The example works offline.
Only the [disposable rehearsal](../../tests/hf22_server.py) can enable the
Git routes. The installed client, update process, desktop and Android shells
are unchanged.

## Try it

1. Open a sample Atlas chat. Select the branch under the composer, type a
   branch name, and use the arrows, Enter or Escape. With two uncommitted
   edits, Atlas blocks switching. The commit button shows the change count.
   The Git icon opens the workspace, also available from **Huo → Git** or
   the command palette.
2. Open **Commit**, uncheck the source file, enter a subject and confirm.
   Only the guide changes in the commit. The source edit remains in Atlas.
   An empty selection or blank subject disables the action.
3. Choose **New worktree**, select **main** and name a fresh branch.
   It starts at the selected commit. Pending edits stay local. Select the
   worktree, then confirm **Set up worktree**. The first Atlas attempt fails
   by design. Retry and confirm again to unlock **Check maps**. Check the
   counter before and after the separate confirmation.
4. Switch between the two checkouts. Remove the clean worktree and check
   the branch list. Its branch and commits survive. In Beacon try creating
   a branch, then switching to main. The work folder has no Git controls.

## Port and limits

The [extraction](https://github.com/Marcobm1/huo-client/blob/afacc7ad26036e159093d53aa3e8f265510c0d8b/huo/prepareGit.mjs)
uses nine additional files from the pinned MIT source at `d43d9ad1`.

| Source | Reused in the pilot |
| --- | --- |
| BranchToolbar and BranchToolbarEnvModeSelector | Context strip typography and checkout icons and labels |
| BranchPicker, BranchToolbar.logic, WorktreeBaseBranchPicker and shared git.ts | Ref rows, badges, search, whitespace normalization and create suggestions for local ASCII names |
| WorktreeSetupCard and ProjectScriptsControl | Stage icons, status row and primary action label |
| GitActionsControl | Commit summary, multi-file selection, indeterminate checkbox and per-file toggles |

Huo supplies the project switcher, confirmation dialogs and action policy.
The browser accepts three fixed project IDs. Each has a separate read,
target and in-flight operation. Commit drafts are scoped by project,
checkout and branch. Closing a dialog keeps its message in the current tab.
Reopening a saved draft starts with no files selected. Navigating away
during a refresh cancels the read and resumes it on return. A write stays
with its original project. An ambiguous result requires a manual refresh.
The portable file uses in-memory examples and loses changes on reload.

## Rehearsal boundary

[The fixture](../../tests/hf25_fixture.py) generates two repositories and
one ordinary folder in the test profile. The Git examples are independent
of the HF-23 file and HF-24 review fixtures. The existing session gate,
same-origin checks and client and server pins apply to reads and actions.
Each POST requires a single CSRF header verified by `ctx.check_post`.
The body has a 64 KiB limit and one exact action schema. No client-supplied
repository path, remote, arbitrary command or project secret is accepted.

Within the test process a per-project lock serializes validation and action.
The revision covers the project instance, refs, status, file contents and
action sequence. A second edit to a file already marked modified invalidates
the selection. A mismatch returns 409. Two tabs cannot submit the same
snapshot twice. The fixture inherits Huo's Git safety options, disables
host Git configuration and transport, checks file and worktree ownership,
limits changes to the exercise inventory and uses literal pathspecs.
A selected commit preserves other staged paths. Cleanup uses
[`remove_clean_worktree`](../../baton/worktree.py) and refuses dirty, redirected
or locked copies. No force removal or branch deletion is exposed.

Setup and script actions only update fixed simulation state. Opening a menu
or creating a worktree never executes a project script. No provider, network
remote or live project key is needed. The test lock is process-local.
Production activation would require the real project's authorization,
locking, lifecycle and recovery rules.

## Verification

Follow [package replay](integration.md#reproduce-in-a-test-checkout) with
the matching client and set `HF04_DIST` to its `huo/dist`. Enable the visual
tests and run

```powershell
python -m pytest -n0 -q tests/test_hf25_contract.py tests/hf25_browser.py tests/hf11_browser.py
```

[Nine contract tests](../../tests/test_hf25_contract.py) cover isolation,
real Git operations, stale or concurrent actions, configuration and linked
file changes, session pins, CSRF and rollback. [Six browser tests](../../tests/hf25_browser.py)
exercise the signed-in flow, a conflict during project navigation and
the offline Spanish example. The extra composer row added 37 px in the
desktop fixture. The [first wheel regression](../../tests/hf11_browser.py)
keeps the original 900 px window and also checks a history shorter than
two viewports at 980 px. Both check return to the bottom after resizing.

The client passed TypeScript and 174 Node tests with 149 pinned sources
and 53 package notices. No new dependency. Using the [same gzip method](review.md#verification-and-limits),
the three web assets grew from 747,261 to 756,821 bytes (+9,560, 1.28%).
The portable HTML grew from 3,743,313 to 3,779,920 bytes.

Private comparisons cover the same chat before and after, branch search,
Git workspace, partial commit, worktree creation, failed setup and recovery
at 390 and 1440 px in both themes. Additional Spanish checks cover 320,
820 and 1920 px, with XL and increased contrast at 320 and 820.
Full matched visual approval, physical devices, live repositories and
production adoption remain open. HF-26 covers pull requests and issues.
