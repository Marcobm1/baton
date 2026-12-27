# Huo workspace plan

Track the UX group in [STATUS.md](../STATUS.md). That map supplies the tasks on the Projects page.
A check mark there records delivery. This document keeps the acceptance criteria and comparison
with the upstream code in one place. Keep [team collaboration](team-roadmap.md), owner decisions
and [scope exclusions](t3code-parity.md#stays-out-and-why) separate.

## HX-145

### Start with an existing account

1. Choose **Connect accounts** from Projects, Settings → Agents, or a new chat. On a narrow
   screen use the plug icon. All three checks run on the computer running Huo, even when the
   request came from a phone. Opening a page alone does not run this scan.
2. A signed-in CLI can use the session it already manages. For another account, **Chat**
   opens that provider. If signed out, run the command shown in a terminal on that computer,
   finish the provider's own flow, then choose **Check again**. An unavailable program or
   disabled agent links to Settings. An inconclusive reply remains unknown.
3. **Confirm** still runs in the container for a regular project. A host quota and an empty
   container sign-in can coexist. For isolation, complete the indicated
   `baton sandbox-login <agent>` separately. For a new host chat, choose **Connect accounts**
   in the chat and explicitly choose the current provider on this computer. The warning
   explains the boundary before the switch. A rejected launch leaves the draft in place.
   Check the mode, then send. A scan never submits a message.

The endpoint checks the POST token and returns only provider IDs and states. Simultaneous
requests share the active check. Codex and Claude Code use their login status commands.
Gemini uses the same fixed `/usage` query as Huo's existing quota check. No identity,
credential or raw CLI output enters the page, the logs or the project database. A positive
answer confirms a local session only. It does not establish a paid tier or authorize another
environment. See [host permissions](confirm-on-host.md), including Gemini's unprompted edits.

### What changes in daily use

- In a new agent chat, open the model name. Browse provider marks with Left and Right.
  Type parts of a name, select by keyboard and press Enter. Escape restores the trigger.
  The menu caches one catalog per visited provider until close. A late reply cannot replace
  another provider. Selecting a different provider navigates once with the chosen model and
  folder. Plain text moves after a verified save. On a conflict, keep both drafts and offer
  to open the existing one. If storage is blocked, stay on the page and show a warning.
  Helpers, attached files, session resumes and running chats keep their existing scope.
- A running agent confirms settings before a draft can be sent. The chip immediately shows
  the pending choice. Failure restores the previous model. Re-selecting it does no work.
  On eligible provider switches the page paints before the container probe returns. Full
  permissions stay disabled while waiting. The start route still enforces the launch checks.
- Choose **Compact** beside the history search field to put ordinary rows on one line.
  Date and compact views share nodes, preserving focus and avoiding a list request. Switch
  back for project and branch details. Click a saved title to edit it. Enter saves and
  Escape cancels. Search excerpts, project groups and the archived view remain available.
- On desktop, the task header and lists use the same inset. Only a movable queue reserves a
  handle column. Projects, Settings, Helpers, usage, flows and schedules use the available
  pane. Completed debates can show the conclusion beside the transcript at 81rem of usable
  width. Partial results, errors and narrow panes keep reading order. Chat text and input
  share a width up to 62rem at the default setting. Reduced transparency keeps solid surfaces.

### Source comparison

Reference snapshot [`d8e25f39`](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/LICENSE), plus the packaged 0.1.17 desktop interface.
Huo keeps FastAPI, templates, its own identity, Paper and Night, its local policy and its
task, learning and debate tools. No extra runtime or provider library was added.

| Upstream source | Huo implementation |
| --- | --- |
| [modelSearch.ts](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/packages/client-runtime/src/modelSearch.ts) and [searchRanking.ts](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/packages/shared/src/searchRanking.ts) | [chat-models.js](../baton/static/chat-models.js) adapts exact, prefix, boundary and subsequence ranking and the favourite boost. The MIT notice travels with the code. |
| [ModelListRow](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/ModelListRow.tsx), [ModelPickerContent](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/ModelPickerContent.tsx) and [useApplyThreadModelPick](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/useApplyThreadModelPick.ts) | One full-width selection, provider marks, a separate star and a pending choice. Huo keeps its agent acknowledgement and permission checks. |
| [ComposerSurface](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/ComposerSurface.tsx) and [theme variables](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/index.css) | A translucent pseudo-element with blur and a soft outline under the controls. The popover has a separate backdrop to keep text behind it unreadable. |
| [SidebarThreadRow](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/sidebar/SidebarThreadRow.tsx) and [ChatHeader](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/ChatHeader.tsx) | One-line or two-line history, tabular elapsed time and a directly editable title. Huo keeps project marks and keyboard actions. |
| [Codex](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/server/src/provider/CodexProvider.ts), [Claude](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/server/src/provider/ClaudeProvider.ts) and [Antigravity](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/server/src/provider/AntigravityProvider.ts) | Independent session states. Huo asks installed programs for a limited answer. Account identities, credential access, storage and transfer are outside the integration. |

## Verification

Run the three `tests/test_hx145_*.py` modules with `BATON_VISUAL_SMOKE=1`. The tests use fake
programs, held replies and temporary projects. Check stale results, rejection, disabled agents,
CSRF, clipping, keyboard selection, title editing, zero requests when changing row density,
queue alignment and the partial and complete debate layouts. Check the existing keyboard,
composer, quota, project, accessibility and scroll suites as well.

Local Windows validation on 2026-12-27 passed the default suite (4,650 passed, 642 skipped).
The focused Chromium run passed 356 tests with three platform skips. A final run of all
HX-145 and TL-11 cases passed 27 tests, including the saved-mode and first-open checks.
TL-11 waits for the last paragraph before measuring the scroll position. Ruff, JavaScript
syntax checks and the status map passed. CI and real provider sign-ins are separate checks.

The screenshots use the same synthetic projects before and after. The example reset is fixed at
Monday 18:31. In Chromium, the Spanish warning used to overflow its box by 26 CSS pixels at
1440px and 67 at 390px. Both measurements now report zero. At 1920px with the fixture sidebar
open, the task list grows from 1132 to 1556 CSS pixels. These are geometry checks, not latency
measurements on a signed-in workstation.

| View | Before, `2cb3d35b` | HX-145 |
| --- | --- | --- |
| Models and history, 1440px | [Paper](screenshots/hx-145/before-models-1440-light.png) | [Paper, compact](screenshots/hx-145/after-models-1440-light.png) |
| Models and quota, 390px | [Night](screenshots/hx-145/before-models-390-dark.png) | [Night](screenshots/hx-145/after-models-390-dark.png) |
| Tasks, 1920px | [Night](screenshots/hx-145/before-tasks-1920-dark.png) | [Night](screenshots/hx-145/after-tasks-1920-dark.png) |
| Chat, 1440px | [Night](screenshots/hx-145/before-glass-1440-dark.png) | [Night, compact](screenshots/hx-145/after-glass-1440-dark.png) |
| Accounts and Projects, 390px | | [Accounts](screenshots/hx-145/accounts-390-dark.png) and [Projects](screenshots/hx-145/projects-390-light.png) |

## Delivery plan

Each item is an independently verifiable change. For each pass, compare the relevant pinned
source with current Huo, link the modules and any required attribution, capture Paper and Night
at 390 and 1440px and check keyboard and touch input. Keep live account testing optional.

### UX-01

**Keep drafts when switching providers.** Compare a cold and a warm switch across the model
menu and the agent button. Keep provider-specific state separate from text, pasted documents,
attachments, focus and folder. Extend the existing text conflict check to files and draft ownership across devices.
Avoid a second page load where both catalogs are available. Hold and reorder responses in tests.
Verify cancellation, no draft overwrite, no automatic send and no inherited host or web access.

### UX-02

**Compare PC and sandbox sessions.** Show both states together on the account panel.
Render each provider as it answers, with a way to retry just one. Keep the provider sign-in
outside Huo. Test a stalled CLI alongside two healthy ones, an unavailable container, an
interrupted login, a remote phone and an agent disabled during a scan. Check that status
never carries identity, raw output, secrets or permissions.

### UX-03

**Unify task and debate pickers.** Extract the provider row, search, favourite and effort
controls for task creation, the debate editor and shared presets. Retain the distinct execution
rules for each surface. Check usage-based billing labels, hidden and unavailable models,
mixed providers, duplicate prevention, keyboard selection and the chat's inline result card.

### UX-04

**Refine chat tools and diffs.** Compare tool groups, long output and change previews with
the upstream timeline. Keep the current answer visible as tools arrive, allow opening the
relevant file from the turn and preserve position when a panel closes. Test a long simulated
stream, folded tools, diff navigation and both scroll preferences with no extra work for
closed panels. Preserve approval prompts and replay.

### UX-05

**Align mobile and keyboard controls.** Cover setup, search, Inbox, scheduling, Helpers,
Settings, usage and the learning reader. Measure usable pane width with a narrow window,
a resized history column, a software keyboard and XL labels. Verify 44px touch targets,
Escape and focus return, visible errors, no overlapping rows and a readable text measure.
Keep the existing navigation and the owner's open scheduling decision.

### UX-06

**Check layout and latency.** Keep a fixed set of synthetic wide and mobile fixtures. Count
network calls and replaced rows for a warm switch, a history update and a tab return. Record
cold and warm timings outside pass/fail tests. Check reduced transparency, high contrast,
keyboard-only operation, long labels and a busy queue. Link the results from this plan and
update the project map as work lands.
