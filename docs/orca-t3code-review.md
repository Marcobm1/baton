# Ideas from Orca and T3 Code (2026-12-01)

I asked for a review of two open-source tools close to Huo, looking for new
ideas, speed, UI/UX and quality-of-life improvements:

- **Orca** ([stablyai/orca](https://github.com/stablyai/orca), commit `8299a49e`):
  a desktop IDE that runs several coding agents in parallel git worktrees, with
  a mobile companion app.
- **T3 Code** ([pingdotgg/t3code](https://github.com/pingdotgg/t3code), commit
  `a721f863`): a GUI for coding agents with web, desktop and mobile clients.

## How it was done

A Town Hall council in Huo (session `8081ee186f9d`, read-only, both repositories
and Baton `fc233a7` side by side): Claude Sonnet 5.5 on UI/UX (moderator),
GPT-6.2-Sol on the task and agent flow, DeepSeek V4 Pro on speed and
reliability, GLM 5.3 on quality of life. One independent round, three rounds of
cross-critique and a synthesis.

DeepSeek and GLM timed out in every turn: Huo gives each Town Hall turn a fixed
120 s, too short for OpenCode reading two large repositories (GN-92). So the
speed and quality-of-life areas are thin. A second pass with orchestration
(four read-only objectives, one agent each) is planned for when a dedicated
work folder exists (GN-95).

Claude Code then checked each proposal against Baton's code before turning it
into a task. What was verified in Baton:

| Proposal | Checked in Baton |
| --- | --- |
| Full page reloads | `base.html` reloads every page each 300 s; `tasks.html` each 10 s while something runs and the queue is empty. Typing, scroll and open `<details>` are lost. |
| Approvals not in the inbox | `routes/projects.py` builds "Needs attention" from STATUS.md owner tasks, failures and open PRs; chat approvals only reach the chat page and Telegram. |
| No patch view | `task.html` lists changed files with +/− counts and links to the PR; the patch itself is only on GitHub. |
| Follow-up loses the PR | "Continue" (`deps.followup_context`) copies the text and the PR link; the new worktree starts from `origin/<base>`, without the open PR's changes. |
| No manifest shortcuts | `routes/api.py` serves the manifest without `shortcuts`. |
| No connection state | Nothing in `base.html` says the phone lost Huo over Tailscale. |

## Accepted (tasks GN-81 to GN-95 in STATUS.md)

1. **GN-81 Update pages in place.** T3 Code updates its views from state
   (`apps/web/src/components/ChatView.tsx`); Orca's mobile list updates rows
   without navigation (`mobile/src/agents/use-agent-list-row-actions.tsx`).
   Replace the `meta refresh` with a small script that refreshes only
   containers marked `data-live` (the task list, the project inbox), pauses
   while a field has focus, text is typed, a row is dragged or rows are
   selected, drops late answers, and shows "Updated 2 min ago · Retry".
   Swapping the whole `<main>` would break listeners such as `task-queue.js`.
2. **GN-82 Connection indicator.** T3 Code's `ConnectionStatusDot.tsx`
   (connected, reconnecting, error). A dot in the phone's top bar and the
   sidebar with `role="status"`; amber or red when fetches or streams fail;
   retry on `visibilitychange`. Shares GN-81's mechanism.
3. **GN-83 Pending approvals in "Needs attention".** Orca groups what waits for
   the user on the phone, approvals first
   (`mobile/src/bots/items/phone-needs-you-asks.ts`). List chat approvals that
   the server can verify, with agent, waiting time and a link to the thread;
   check again on open and on answer ("Already answered" / "Expired").
4. **GN-84 Read-only patch view.** Orca reviews diffs in-app
   (`docs/site/content/docs/review/annotate-ai-diff.mdx`). On a task with a PR,
   load each file's patch on demand in one column, collapsible, tied to the
   commit shown, with a notice after a new push and a size limit. Annotations
   sent back to the agent are left for later.
5. **GN-85 PR state on the task page.** T3 Code watches PRs
   (`apps/server/src/orchestration-v2/pullRequestWatch.ts`). Read checks,
   conflicts and merged/closed when the page opens; no background watcher
   (Telegram already reports finished tasks).
6. **GN-86 Follow-up on top of an open PR.** T3 Code's "Work on PR"
   (`docs/user/source-control.md`). When "Continue" is used on a task whose PR
   is still open, start from the PR's head so the fix sees what it fixes.
7. **GN-87 Empty states with a next step** (`NoProjectsHero.tsx`,
   `NoActiveThreadState.tsx` in T3 Code).
8. **GN-88 Accessibility of script-built menus and dialogs**: `aria-expanded`,
   Escape, focus return, `<dialog>` for the lightbox, states not by colour
   alone, 44 px touch targets on phones.
9. **GN-89 Home-screen shortcuts** in the manifest (Android long press).
10. **GN-90 Where am I on the phone**: section title and Project › Task in the
    top bar (T3 Code's `WorkspacePageHeader.tsx`).

Found while running the review:

11. **GN-91** A self-update restart killed the first Town Hall session two
    minutes in (`b185da689e40`), and it still says "running". The updater
    only waits for queue tasks (`runner.reserve_update()`).
12. **GN-92** The fixed 120 s per Town Hall turn (`turn_timeout_seconds`)
    made both OpenCode participants time out in all four rounds.
13. **GN-93 / GN-94** The Desktop work folder can't be mounted in the
    orchestration sandbox: Huo refuses folders with hard links (three under
    `Varios\ProxSpace\msys2`), and scanning the Desktop takes ~100 s. The
    objective form should say so before an attempt fails.

## Left out, and why

- **Diff annotations sent to the agent** (Orca): both reviewers deferred it
  until the read-only patch view exists.
- **Background PR watcher** (T3 Code): GN-85 reads the state on open, and
  Telegram already reports when a task ends; a watcher adds state and API calls
  for one user.
- **"Review this version" from a fixed commit**: rarely needed from the phone.
- **Swipe back gesture**: Android already has a back gesture and button in an
  installed web app, and it would fight the queue drag.
- **Account switcher and usage from login files** (Orca `accounts.tsx`): Huo
  never reads provider credentials.
- **Hover-only buttons**: checked; `ol.upcoming .btn.small` only dims to 85 %
  opacity, it is never hidden.
