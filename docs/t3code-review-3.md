# Ideas from T3 Code, third pass (2026-12-07)

The [first pass](orca-t3code-review.md) (2026-12-01) became GN-81 to GN-95 and
the [second pass](orca-t3code-review-2.md) (2026-12-03) became GN-107 to
GN-121. All of those are merged. This third pass looks at T3 Code only, for new
features and for UI/UX and visual polish, now that Huo has caught up with the
first two lists.

## How it was done

T3 Code (`pingdotgg/t3code`, commit `00ae0f70`, 2026-12-07) was cloned next to
the earlier copies in the analysis work folder. Baton was at `dc56deb`. Five
Claude Sonnet 5.5 subagents worked read-only, one area each:

| Area | T3 Code read (main parts) | Proposals |
| --- | --- | --- |
| V. Visual design and UI polish | `apps/web/src/index.css`, `components/ui/*`, `components/chat/ThreadErrorBanner.tsx`, `Sidebar.logic.ts`, `CommandBlock.tsx`, `docs/internals/10_web-ui.md` | 12 |
| C. Chat and agent conversation | `docs/user/composer.md`, `permission-modes.md`, `portable-handoffs.md`, `components/chat/*` (questions, plans, timeline, side chats) | 16 |
| T. Lists, triage and attention | `docs/user/thread-sidebar.md`, `Sidebar.snooze.ts`, `advanceToNextThread.ts`, `BackgroundThreadAnnouncer.tsx`, `packages/client-runtime/src/state/threadStatus.ts` | 10 |
| P. The phone | `apps/mobile/src/features/*`, `docs/internals/09_connection-runtime.md`, `11_mobile-layout.md`, `apps/server/src/background/KeepAwake.ts` | 12 |
| R. Reviewing work, usage and operations | `docs/user/diffs.md`, `source-control.md`, `reviewCommentContext.ts`, `components/pullRequest/*`, `components/usage/*`, `components/settings/*` | 12 |

Each subagent had the list of what the first two passes did or left out, had to
cover its whole area, cite the file in T3 Code and the Huo file it compared
against, and list the files it read. All five reports came back complete (10 to
16 proposals each, with "considered and dropped" lists), so none was sent back.

### What Claude Code checked in Baton

Before accepting anything, the main claims were checked in Baton's code:

- Copy on code blocks and messages swallows errors: `chat-common.js:148-154`
  (`try { navigator.clipboard.writeText(...) } catch (e) {}`), while a safe
  `copyText` with a fallback exists at `chat-common.js:1969`.
- Real errors are drawn in amber: `<p class="warn" role="alert">` in
  `chat.html:153,181`, `machines.html:11`, `models.html:15`, `notes.html:17`.
  There is one `.toast` (`style.css:601`), used only by `ranking.html`.
- No `:active` rule in any stylesheet, 32 distinct `rem` font sizes, and
  `<meta name="theme-color">` set by the system scheme only (`base.html:7-8`),
  not by Huo's own theme choice.
- `live.js` `busy()` (line 382) waits for typing, selection, edited fields and
  registered holds, but not for a finger on the screen or a scroll.
- No `popstate`, `pushState`, `CloseWatcher` or `wakeLock` in `baton/static`:
  Android Back leaves the page with the "More" sheet or the chat drawer open.
- `runner.recover()` (`runner.py:401-410`) marks every running task "failed"
  with "Baton stopped while this task was running."; nothing keeps the PC awake.
- Sessions are a stateless signed cookie valid 30 days (`auth.py:26`); the only
  way to sign a lost phone out is to rotate `BATON_ACCESS_KEY`.
- No snooze, no `setAppBadge`, no title counter, no scheduled start for tasks
  (`not_before` / `run_at` do not exist); the per-repo mute is permanent
  (`notify_preferences.py:23`).
- `github.merge(repo, number, sha)` (`github.py:779`) exists with the head-SHA
  guard but only auto-merge uses it; the task page links to GitHub to merge.
- `pr_patch.patch_lines` gives no line numbers; `task_new.html` shows no quota.
- Chat: Claude Code runs with `--disallowedTools AskUserQuestion`
  (`chat_claude.py:85`; no reason recorded in `docs/agents-chat.md`), the
  server already accepts a deny reason (`chat_claude.py:586`) but the page
  never sends one, photos over 4 MiB are dropped without a word
  (`chat-common.js:913`), and `chat_handover.transcript()` is only used for the
  Confirm → All permissions switch.

## Accepted (GN-146 to GN-169)

Ideas that touch the same files were merged into one task, so each task is one
pull request. UI/UX and visual polish come first.

| Task | What | Proposals | T3 Code reference |
| --- | --- | --- | --- |
| GN-146 | **Notices and Copy.** One `notice` macro (info / ok / warn / bad, icon, tint, `role=status` or `alert`) and one small `notify.js` toast above the tab bar that replaces the ranking toast, `.chat-undo` and `.tm-toast`. Errors in red, not amber. Long error text shows its first readable lines with "Show full error" and "Copy". One copy helper (secure API, then fallback) used by every Copy button, saying "Copied" or "Could not copy". Shell commands in empty states become copyable chips. | V1, V7, V12 | `ui/alert.tsx`, `ui/toast.tsx`, `chat/ThreadErrorBanner.tsx`, `settings/ExpandableText.tsx`, `CommandBlock.tsx` |
| GN-147 | **Touch and small polish.** On coarse pointers: fields at 16 px (no zoom on focus), a press effect (`:active` scale .97, off under reduced motion), invisible 44 px hit areas for small buttons and chips. One rotating chevron for every `<details>` (no more ▸ / › / browser triangle mix), with an animated open where the browser supports it. `theme-color` follows Huo's own theme choice. Pulses pause while the tab is hidden. | V3, V5, V11 (part) | `ui/button.tsx`, `index.css:147`, `ui/collapsible-section-header.tsx`, `hooks/useTheme.ts` |
| GN-148 | **Task rows you read at a glance.** A status glyph by shape (pulsing dot running, dashed ring queued in grey instead of amber, check done, square failed), a monochrome agent mark before the agent name, and a PR checks chip ("✓ ready", "✗ checks failing", "… running") on rows with an open PR, from the cached `open_pulls`. | V2, V8 (part), R4 | `Sidebar.logic.ts:1006`, `sidebar/SidebarThreadRow.tsx:647`, `pullRequest/pullRequestPresentation.tsx` |
| GN-149 | **Type and radius tokens.** About seven font-size tokens and one more radius replace the 32 sizes and hard-coded radii, file by file, with a check in `tests/test_design.py` like the colour one, and the scale in `docs/design.md`. | V4 | `index.css:192-205, 308-313` |
| GN-150 | **Live refresh that keeps still.** No swap while a finger is down or within ~1 s of a scroll; keep the first visible row where it was after a swap; tint rows that changed for 1.6 s (static under reduced motion). | P2, V6 | `hooks/useOrderWhileOpen.ts`, `mobile/.../thread-list-scroll-anchor.ts`, `Sidebar.motion.ts` |
| GN-151 | **A slow link says so.** A 2 px progress bar on navigation, submit buttons disabled while posting with "Still waiting for Huo… Retry" after 8 s, a ~15 s grace before the dot turns amber, a "Why can't I reach Huo?" sheet on the dot (phone online, `/healthz`, last contact, what to try, Copy; honest that it cannot tell a sleeping PC from Tailscale off), and a live refresh that slows down (up to 60 s, with jitter) while answers are slow. | V9, P6, P7 | `SlowRpcRequestToastCoordinator.tsx`, `hooks/useEnvironmentDisconnectDelay.ts`, `mobile/.../ConnectionDiagnosisDetails.tsx` |
| GN-152 | **Phone: Back and a run bar.** Android Back closes the "More" sheet, chat drawer, filters panel and dialogs (`CloseWatcher`, feature-detected). On a running task, a pill above the tab bar: "● Running 6m · last step 3m ago · Stop", with an inline two-step Stop instead of `confirm()`, turning into "Lost contact · Retry now" when the link drops, plus an optional "Keep screen on" in the log controls. | P3, P4 | `mobile/src/lib/backHandler.ts`, `mobile/.../floating-working-control.tsx` |
| GN-153 | **Keep the PC awake while tasks run.** A switch on `/machines` (`SetThreadExecutionState` while tasks run, released 60 s after the last one). After a restart, running tasks become "Interrupted" with "Continue from the branch" as the next step, and one Telegram line. | P1 | `apps/server/src/background/KeepAwake.ts`, `docs/user/updating.md` |
| GN-154 | **Sign out all devices.** A button on `/machines` bumps a counter kept in the signed cookie, so every session ends without rotating the access key. | P5 (part) | `docs/user/remote-access.md` |
| GN-155 | **Needs you: Later and Next.** A "Later" menu on Needs-attention items and "Your turn"/"Failed" rows (1 hour, tonight, tomorrow 09:00, until something changes; Dismiss for failures), per device like the seen state, waking early when the item's key changes; "Snoozed (2)" folded line. On the task page, "Next for you: … →" to the oldest waiting item. | T1, T2, P12 | `Sidebar.snooze.ts`, `advanceToNextThread.ts`, `settleAndAdvance.ts` |
| GN-156 | **Needs you everywhere.** While the page is visible, poll a small `/api/needs` every 30 s to keep the Tasks badge and the page title ("(2) Huo") right on every page, and show a short toast for an item not seen before (silent baseline on load). | T3 | `BackgroundThreadAnnouncer.tsx`, `ThreadNotificationCoordinator.logic.ts` |
| GN-157 | **Chat list: new reply.** A fourth dot "New reply" when the agent answered after you last opened the chat (per device), and "Mark unread" in the row menu. | T4 | `client-runtime/.../threadStatus.ts`, `threadVisits.ts` |
| GN-158 | **Notifications for chats, and a timed mute.** One Telegram line when a chat turn of 2+ minutes ends while no page watches it, when a goal is met or blocked, or when the usage limit hits (first lines clipped, a link back), under the GN-117 settings plus a "Chats" switch. "Mute this repo for 2 h / until tomorrow" next to the permanent mute. | C4, T5 | `ThreadNotificationCoordinator.logic.ts`, `Sidebar.snooze.ts` (`isSnoozedForNotification`) |
| GN-159 | **Review the patch on the phone.** Tap a line number to add a note (kept per task and commit, like Viewed); "3 notes · Ask the agent to fix these" opens a follow-up prefilled with `path:line`, the quoted line and the note, never sent by itself. `patch_lines` gains new-side line numbers. Above the file list, "All / Code only" and a breakdown "Code +80 −10 · Tests +120 · Docs +6", by file name. | R1, C8, P8, R6 | `reviewCommentContext.ts`, `diffs/DiffCommentAnnotation.tsx`, `pullRequest/ChangeBreakdownGrid.tsx`, `shared/src/changedFileKind.ts` |
| GN-160 | **Merge now.** When the PR is open, not a draft, checks passed and no conflicts, the primary step becomes "Merge now" (POST with CSRF and a confirmation naming the PR and short SHA), calling `github.merge` with the checked head SHA; "The branch changed, reload" on refusal. Never offered where a review is still required. | R2 | `pullRequest/PullRequestSpeedActions.tsx`, `docs/user/source-control.md` |
| GN-161 | **Quota-aware New task and "Run again at reset".** Under each agent on New task: "62 % left · resets in 2h 10m" with the reading's age, and a warning plus a one-tap alternative when it is exhausted. A task that failed on quota gets "Run again at 14:00": a queued follow-up with a start-after time that does not block the rest of the queue and survives a restart. | R3, T6, R7 | `chat/ComposerUsageLimits.tsx`, `chat/ComposerHeldSendBanner.tsx`, `usage/UsageLimits.tsx` |
| GN-162 | **Work on any open PR.** On the project page, "Work on this PR" on each open PR (also Dependabot or hand-made ones) starts a task from its head branch; forks are skipped and only `baton/` branches are ever deleted. | R5 | `docs/user/source-control.md` ("Work on PR"), `WorktreeBaseBranchPicker.tsx` |
| GN-163 | **The agent can ask you.** Let Claude Code ask questions (`AskUserQuestion` through the same control channel as approvals) and show them as a card with one button per option, "Something else…", multi-select and "1 of 3"; same timeout rules as approvals, never auto-answered; in "Needs attention" and Telegram. First find out on Marco's PC why the tool was disabled and what Codex sends. | C1 | `chat/ComposerPendingUserInputPanel.tsx`, `pendingUserInput.ts` |
| GN-164 | **Fork from here and Ask aside.** "Fork from here" under an answer starts a new chat from that point (Claude `--fork-session`, Codex fork); "Ask aside" opens a sheet with a read-only fork for a quick question while the main turn runs, with "Add to chat" (as a quote) and "Close" (deletes it). | C2 | `chat/useSideChat.ts`, `chat/SideThreadPane.tsx`, `TimelineAssistantRows.tsx:185` |
| GN-165 | **Fold finished turns.** When a turn ends, its steps fold under "Worked 4m 12s · 14 steps · 3 files +42 −7"; failed steps open the fold; a per-device option "Steps: all / fold finished / only problems". | C3 | `MessagesTimeline.logic.ts`, `TimelineWorkEntryRow.tsx`, `docs/user/activity-log.md` |
| GN-166 | **Carry a chat on.** "Continue in…" (also on the usage-limit card) starts a chat with another agent in the same folder, carrying `chat_handover.transcript()` with the first message, linked both ways, targets ranked by quota left. From 80 % context, the send button offers "Compact first, then send" or "Send anyway". | C5, C14 | `docs/user/portable-handoffs.md`, `chat/ComposerPrimaryActions.tsx:397-431` |
| GN-167 | **Two small chat fixes.** Deny with an optional note to the agent (Claude first). Phone photos shrink in the browser (longest side 2000 px, JPEG ~0.85, orientation kept) and a refused file says why. | C6, C7 (part) | `chat/ComposerPendingApprovalActions.tsx`, `preparingComposerImages.ts` |
| GN-168 | **Prompt links into chat.** `/chat?agent=…&folder=…&prompt=…` fills the composer (cleaned, capped, "Read it before sending", never sent, never changes the permission mode); Telegram failure reports and the share target get "Ask in chat". | C13 | `components/promptLinks/linkedPrompt.ts`, `docs/user/prompt-links.md` |
| GN-169 | **Investigate a caught error.** Under the GN-141 list on `/machines`, "Investigate with an agent" opens New task for Baton with a read-only brief and the error places and types (masked, within the form limits). | T10 | `docs/user/triage.md` |

Order: tasks that touch the same files wait for each other, so each starts from
the previous merge: GN-146 → GN-147 → GN-149 (stylesheets); GN-148 → GN-150 →
GN-151 and GN-150 → GN-155 → GN-156 (`live.js`, `needs-you.js`, task rows);
GN-152 → GN-160 → GN-161 (task page and next step); GN-167 → GN-163 → GN-165
→ GN-166 → GN-164, then GN-157 and GN-168 (`chat-common.js`).

## Every proposal and its verdict

### V. Visual design and UI polish

| # | Proposal | Verdict | Why |
| --- | --- | --- | --- |
| V1 | One notice and toast component | GN-146 | Four unrelated message looks and errors in amber, checked above. |
| V2 | Status glyphs by shape and motion | GN-148 | Running and queued share amber; Huo already has the shapes in chat. |
| V3 | Touch layer: 16 px fields, press feedback, hit areas | GN-147 | No `:active` rule; per-page 44 px lists can go. |
| V4 | Type and radius scale as tokens | GN-149 | 32 font sizes; colours are test-enforced, type is not. |
| V5 | One disclosure chevron, animated open | GN-147 | Three text markers against the `icons.js` rule. |
| V6 | Highlight what changed after a live refresh | GN-150 | Extends GN-81; same code as P2. |
| V7 | Reliable copy and copyable commands | GN-146 | Silent `catch` in two Copy paths. |
| V8 | Agent marks and project monograms | Part: agent mark in GN-148 | Coloured monograms left out: Marco found provider colours tiring on `/quotas` (2026-12-01), and 8 colour tags need new AA tokens only for decoration. The agent mark stays monochrome. |
| V9 | Navigation and slow-action feedback | GN-151 | A tap gives no response until the server answers; double posts possible. |
| V10 | First-run checklist | Left out | One owner, already set up; empty states and `/machines` show a missing token or agent. |
| V11 | Skeletons, `theme-color`, pausing pulses | Part: GN-147 | `theme-color` and pausing pulses taken. Skeletons left out: the patch view is the only lazy region and its "Loading…" is enough. |
| V12 | Readable first line of long errors | GN-146 | Same component as V1. |

### C. Chat and agent conversation

| # | Proposal | Verdict | Why |
| --- | --- | --- | --- |
| C1 | The agent asks with tappable options | GN-163 | Today it cannot ask at all (`AskUserQuestion` disabled); typing answers on a phone is the slow path. Protocol to be checked first. |
| C2 | Side question and "Fork from here" | GN-164 | No way to branch or ask while a long turn runs. |
| C3 | Fold finished work into one row | GN-165 | Long turns are a long scroll on the phone. |
| C4 | Telegram when a chat turn or goal ends | GN-158 | Only waiting approvals reach Telegram today. |
| C5 | "Continue in another agent" with a handoff | GN-166 | Reuses `chat_handover.transcript()`; today only the last message moves. |
| C6 | Deny with a reason | GN-167 | The server already takes it; the page never sends one. |
| C7 | Phone photos: shrink, then draw | Part: shrink in GN-167 | A phone photo over 4 MiB vanishes silently today. Drawing on images left out for now: larger, and less often needed than the resize. |
| C8 | Review notes on a patch | GN-159 | Proposed by three reviewers (C8, P8, R1). |
| C9 | "Plan first", then approve | Left out | The plan panel exists and asking for a plan in words works; Claude's plan-mode messages are unverified. Revisit after GN-163, which opens the same channel. |
| C10 | Smart chat titles by a small model | Left out | Sends the first exchange to another model (free models may keep data) and spends quota; rename in place (GN-115) exists. |
| C11 | Bring another chat or a task into this one | Left out | Quote and "Continue" cover the usual case; it adds a new path for untrusted content. |
| C12 | Tap a file path to read it | Left out | A file-reading endpoint is a path-traversal surface; the patch view already shows changed files. |
| C13 | Prompt link and "Ask in chat" | GN-168 | Small, and links are made by Huo itself; the draft still needs the owner's tap. |
| C14 | Compact and send in one tap | GN-166 | Chains two existing actions; never automatic. |
| C15 | Send later and recurring prompts | Left out | "Send at reset" covers the real case; recurring work belongs to the task queue, and nobody asked for it. |
| C16 | Read an answer aloud | Left out | Not requested; Android's Select to Speak already reads a selection. |

### T. Lists, triage and attention

| # | Proposal | Verdict | Why |
| --- | --- | --- | --- |
| T1 | "Later" (snooze) and dismiss | GN-155 | Nothing can be put off; a failure stays in the inbox until the next task. |
| T2 | "Next one that needs you" | GN-155 | Saves going back to the list after each item. |
| T3 | Count and alerts on every page | GN-156 | Only `/tasks` and `/projects` refresh. Without `setAppBadge`: the icon badge would stay stale after the app closes (P reviewer). |
| T4 | New-reply dot in the chat list | GN-157 | Only three dots today (approval, running, failed). |
| T5 | Timed per-repo mute | GN-158 | The mute is permanent; six tasks in one repo mean six pings. |
| T6 | "Run again at reset" for tasks | GN-161 | Also R7; only chats have it today. |
| T7 | "Jump back in" recents | Left out | The chat list, task search and "reuse a recent task" cover it. |
| T8 | Rows that don't need you recede | Left out | The phone reviewer found stripes and "New" already separate them; GN-148 adds shapes. |
| T9 | Saved views on `/tasks` | Left out | Five chips; a filtered URL can be bookmarked. |
| T10 | "Investigate with an agent" on `/machines` | GN-169 | A plain prefilled link; the owner still reads and sends. |

### P. The phone

| # | Proposal | Verdict | Why |
| --- | --- | --- | --- |
| P1 | Keep the PC awake; "Interrupted" after restarts | GN-153 | A sleeping PC kills running tasks and they look like real failures. A visible switch, since it overrides the power plan. |
| P2 | Don't move rows under the thumb | GN-150 | `busy()` ignores touches and scrolls. |
| P3 | Android Back closes overlays | GN-152 | No history handling at all today. |
| P4 | Floating run bar with Stop | GN-152 | Cancel scrolls away and uses `confirm()`. |
| P5 | Lost phone: sign out all, pairing link, device list | Part: sign out all in GN-154 | Pairing links and a device list add a new way in: left out until Marco wants them (`docs/security.md`). Typing the key once every 30 days is rare. |
| P6 | "Why can't I reach Huo?" and a grace period | GN-151 | One missed fetch turns the dot amber, with no explanation. |
| P7 | Slow-link aware refresh | GN-151 | Fixed 10 s polling and 15 s timeout. |
| P8 | Line notes on the patch | GN-159 | Same as C8, R1. |
| P9 | Thumb-reach "New task" button | Left out | The tab bar, the manifest shortcut and the share target reach New task; a floating button would sit on the GN-109 search bar. |
| P10 | Severe host alert banner | Left out | Telegram sends alerts and the More/Machines badges show them; another banner competes with the stale-code one. |
| P11 | Customizable bottom tabs | Left out | Chat is already a tab; little gain. |
| P12 | Snooze with a Telegram reminder | Part: GN-155 | Snooze taken (per device); the extra Telegram reminder left out: the item simply comes back. |

### R. Reviewing work, usage and operations

| # | Proposal | Verdict | Why |
| --- | --- | --- | --- |
| R1 | Line comments sent to the agent | GN-159 | The patch view (GN-84, GN-120) made this possible; the first pass deferred it until then. |
| R2 | Merge from the task page | GN-160 | `github.merge` with the SHA guard is already there. |
| R3 | Quota left on the agent picker | GN-161 | Readings exist but are only used after a failure. |
| R4 | PR checks on task rows | GN-148 | `open_pulls` already fetches checks per repo, cached. |
| R5 | Start a task from any open PR | GN-162 | Only Huo's own follow-ups can start from a PR today. |
| R6 | Change breakdown and "Code only" | GN-159 | Same file list as the notes. |
| R7 | "Run again at reset" for tasks | GN-161 | Same as T6. |
| R8 | Tokens used per task | Left out | Marco is on subscriptions; tying Codex and OpenCode logs to a worktree is fragile; `/quotas` covers the windows. Revisit if ranking needs cost. |
| R9 | "Why Huo was slow" stall recorder | Left out for now | GN-151's sheet first; add a recorder if it shows Huo itself is the slow part. |
| R10 | Agent health card | Left out | New task already says when a CLI is missing, `/quotas` shows readings with their age, and task failures carry their kind. |
| R11 | Agent processes on the PC, with Stop | Left out | Mapping processes to tasks is fragile; per-task Cancel and the RAM/CPU alerts exist. |
| R12 | Mark up a screenshot, then continue | Left out | Needs attachments on tasks first. |

## Also seen and dropped by the reviewers

Themes, custom CSS, font and contrast pickers (Huo's palette is tested for AA);
hover cards and rich tooltips (no hover on a phone); Lucide, Shiki, Mermaid and
other large libraries; project favicons fetched from repos; welcome-page
importers; pin, settle and archive sections and bulk selection (they clash with
the queue); multi-repo projects, `t3.json` scripts, project settings; desktop
notifications and the dock badge; side panels, terminal, preview browser,
device streaming and SnapShots; guest links, T3 Connect, pairing relays; secret
stores and provider sign-in (Huo never handles credentials); usage in dollars
and reset credits; review guides written by an AI; a manual commit/push menu;
stacked PRs, labels and reviewers; diff tree, split view and find in diff;
workflows (TypeScript scripts), MCP and skills settings, outside agents over
MCP; prompt stash, ArrowUp recall and suggested next prompts (keyboard habits);
"always allow" approvals (Huo allows once only); haptics, screen-reader
announcements, swipe history navigation; the native mobile apps themselves.
