# Huo workspace plan

Track the UX group in [STATUS.md](../STATUS.md). That map supplies the tasks on the Projects page.
See the [six completed items](tasks-done.md) and [their checks](#delivery-plan).
This document keeps the acceptance criteria and comparison with the upstream code in one place. Keep [team collaboration](team-roadmap.md), owner decisions
and [scope exclusions](t3code-parity.md#stays-out-and-why) separate.

The [fork plan](huo-fork.md) follows #597. HF-05 adds [appearance and visual acceptance](huo-fork/appearance.md). Track the [read-only pilot](huo-fork/pilot.md) separately from the installed client.

## HX-145

This section covers the original rollout in [#596](https://github.com/Marcobm1/baton/pull/596).
The [workspace pass](#delivery-plan) extends the same controls.

### Start with an existing account

1. Choose **Connect accounts** from Projects, Settings → Agents, or a new chat. On a narrow
   screen use the plug icon. Huo checks the three providers on the computer running Huo and
   in its agent container, even when the request came from a phone. Opening a page alone
   does not run this scan. Use the retry beside one provider to check just its two sessions.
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

The endpoint checks the POST token and returns only provider IDs, environments and states. Simultaneous
requests share the active check. Codex and Claude Code use their login status commands.
Gemini uses the same fixed `/usage` query as Huo's existing quota check. No identity,
credential or raw CLI output enters the page, the logs or the project database. A positive
answer confirms a local session only. It does not establish a paid tier or authorize another
environment. See [host permissions](confirm-on-host.md), including Gemini's unprompted edits.

### What changes in daily use

- In a new agent chat, open the model name. Browse provider marks with Left and Right.
  Type parts of a name, select by keyboard and press Enter. Escape restores the trigger.
  The menu and agent button share a catalog per visited provider for the current draft.
  A late reply cannot replace another provider. The editor keeps focus, folder and unsent
  files across a switch. Plain text moves after a verified save. See [conflicts](#ux-01).
  Helpers, session resumes and running chats keep their existing scope.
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

Implemented together on `codex/ux-workspace` from `7194df03` on 2026-12-27. The six checks
below use a local server with temporary data or a fixture page. All published screenshots
show invented projects and results. The [earlier measurements](#verification) are the HX-145
baseline. The final visual pass also used desktop references supplied by the owner.

### Desktop reference

Night now uses a black canvas, neutral layers and muted dividers. Huo keeps its accent,
navigation rail, Paper palette and optional colour schemes. The desktop header is 40px with
a mouse. Details occupies the unused right margin first. The timeline and composer move
together when the pane gets narrower. The panel reuses the active row's PR state, and
opens the existing pull request view only on request. No extra polling.

- [Model menu](screenshots/workspace/menu-1440-dark.png). Providers, results and reasoning
  are vertical columns with separate keyboard access. Speed appears only where supported.
  The four local provider marks preload alongside the chat. The touch layout keeps the
  provider strip above the results. Chat favourites belong to the current provider.
  Form search can aggregate favourites across providers.
- [History preview](screenshots/workspace/after-glance-dark.png). Date rows reserve a full
  line for the title between project and branch or model. The preview shows local facts
  first, then available activity. Compact keeps one line. The history does not have a
  reliable device name, so it displays only known fields.
- [Details and timeline](screenshots/workspace/details-1440-dark.png). A linked pull request
  shares state with the selected conversation. A workbench, tight pane or phone still
  folds the card. Tests verify clear space at 1120, 1440 and 1920px and remove the previous
  link when the active conversation changes.

### UX-01

**Keep drafts when switching providers.** In a new CLI chat, use the agent button, the model
menu or the account panel. [chat-provider.js](../baton/static/chat-provider.js) changes controls
without remounting the input. It shares the catalog while the draft is active, drops it when
the page is hidden and checks replies before transferring text. Escape cancels a pending switch.

The split between [draft state](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/composerDraftStore.ts)
and [applying a choice](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/useApplyThreadModelPick.ts)
keeps the editor, selection, files and folder independent of model and reasoning preferences.
Huo keeps unsent files in this tab only. On a conflict, keep both [text drafts](drafts.md)
and offer to open the existing one. With files attached, stay in the current draft. A switch
also stops if another tab changed the source or text storage cannot be verified.

A new project chat returns to Confirm without inheriting host or open web access. Work
folders keep their host-only rule. Stale container results cannot enable full permissions.
A failed launch stays visible until the context changes. [Tests](../tests/test_ux01_switch.py)
cover cancellation, failed and incomplete replies, two browser contexts, files, pasted text,
images and a late readiness probe. [Draft and model menu, Paper](screenshots/workspace/switch-390-light.png).

### UX-02

**Compare PC and sandbox sessions.** Connect accounts streams each result separately.
The [provider adapters](#source-comparison) informed the independent states.
[agent_accounts.py](../baton/agent_accounts.py) checks the local CLI and the same sandbox
readiness used by chat. Concurrent devices share active checks. A per-provider retry clears
stale readiness for that provider. A broken connection leaves completed cells in place.
Older clients still get PC-only JSON. The explicit scan never transfers a session or
changes permissions. A CLI may still require sign-in outside Huo.

[Tests](../tests/test_ux02_accounts.py) hold one probe while others complete, disable an agent
mid-scan, retry after login, interrupt a stream and check the response fields.
[Gemini ready only on the PC, Night](screenshots/workspace/accounts-390-dark.png).

### UX-03

**Unify task and debate pickers.** [The shared search](../baton/static/form-models.js)
uses the chat ranking and the [provider and model row pattern](#source-comparison).
Open search beside a model in New task, in either debate form, in the chat debate editor
or in a shared agent preset. The existing form keeps its selection and validation rules.
Favourites are shared, usage-based billing is marked and an unavailable choice cannot
start a job. Native fields remain available. [Debate reasoning](townhall.md#picking-models-and-reasoning-ux-03)
is explicit and validated per participant, including on schedules and retries.

[Tests](../tests/test_ux03_form_models.py) cover keyboard use, rejection of duplicate pairs,
effort persistence, settings, billing, favourites and the inline result.
[Desktop search](screenshots/workspace/inline-1440-dark.png) and
[phone editor](screenshots/workspace/editor-390-dark.png).

### UX-04

**Refine chat tools and diffs.** The [timeline](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/MessagesTimeline.tsx)
and [work log](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/chat/WorkLog.tsx) informed the fold and follow behaviour.
[chat-common.js](../baton/static/chat-common.js) updates group counts incrementally and
defers grouped reads and long output until opened. Follow an expanding command only while
reading its end. The file count in a folded turn jumps to the first change. Use previous
and next inside a file. Open the path to inspect it and close the panel to restore focus
and position. Scrolling away or switching conversations cancels the return.

[Tests](../tests/test_ux04_tools.py) cover 160 streamed reads under both scroll preferences,
an expanding 900-line command and a replay with two changed ranges. The replay makes zero
file-content requests until the file opens, then one. Existing approval controls stay live.
[Phone before](screenshots/workspace/before-tools-390-dark.png),
[phone after](screenshots/workspace/tools-390-dark.png) and
[desktop after](screenshots/workspace/tools-1440-light.png).

### UX-05

**Align mobile and keyboard controls.** Compare [the command menu](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/ui/command.tsx),
[search](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/CommandPalette.tsx) and [settings](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/settings/SettingsPanels.tsx).
Use the available pane when the history column grows. At 960px with a 460px history and
XL text the helper details used to collapse to a few letters per line. They now move below
the list. Search stays above a simulated software keyboard and Escape restores focus. A
failed usage filter retains the previous figures, restores the controls and shows an error.

[Tests](../tests/test_ux05_layout.py) exercise eleven views across setup, search, Inbox,
scheduling, workflows, Helpers, Settings, usage and Learn. Check 320 and 960px with XL text,
390, 820 and 1440px, a resized history, 44px touch targets, row bounds, readable line length
and a 360px visual viewport. The scheduling decision stays open.
[Helpers before](screenshots/workspace/before-helpers-960-dark.png),
[Helpers after](screenshots/workspace/helpers-960-dark.png),
[scheduling](screenshots/workspace/plan-390-light.png) and
[usage](screenshots/workspace/usage-1440-light.png).

### UX-06

**Check layout and latency.** Like [SidebarThreadRow](https://github.com/pingdotgg/t3code/blob/d8e25f390d01ffa77e1cbaa92ff47e892d3cea6d/apps/web/src/components/sidebar/SidebarThreadRow.tsx),
[thread-list.js](../baton/static/thread-list.js) preserves unaffected rows. Initial HTML and
subsequent JSON can have different key orders. Compare field values, including the fields of
a pull request. Keep a full redraw for reordering, a change of group or an unstable layout.

[Repeatable probes](../tests/test_ux06_budget.py) count work. In a stable date list with
40 chats, a remote rename refreshes one row. Returning to the tab without changes refreshes
none. Each takes one list request. Switching providers issues no list request, page navigation
or chat start. The first selection requests one catalog. A return to a cached provider requests
none. Quota, readiness and health checks still run independently. A separate check exercises
13 queue rows with long labels, high contrast, reduced transparency and keyboard-only use.

| Chromium sample on Windows, 2026-12-27 | First Codex selection | Return to Codex |
| --- | ---: | ---: |
| 390px | 15.1 ms | 1.7 ms |
| 1440px | 15.7 ms | 2.0 ms |

Each cell is one observation from the start of selection to the updated controls, with a
synthetic catalog and Gemini between selections. Background probes, paint and provider
response time are outside the measurement. No test depends on these timings.

### Local verification

The first full Windows run found two failures. The width checks now use the document's
client width so phone zoom cannot hide an overflow. The duplicate participant error
uses the translated message in both debate forms. Both failures passed on recheck.
The affected default selection passed 448 tests with 203 skips. With Chromium enabled,
the final workspace and width guard run passed 56 tests. A separate set of theme,
Learn, layout and chat checks passed 137. These overlapping suites are reported separately.
The first CI run on `7a94e5aa` passed Linux, Windows and lint. Two browser tests failed.

The wide model picker used a `:has()` selector on the entire chat to hide the greeting.
[HX-107](../tests/test_hx107_use.py) measured 186 elements restyled per response fragment
in CI. On Windows the same 20-fragment trace went from 175.7 to 17.7 after the picker
started toggling a class directly on the greeting. The limit stays at 60. The static
[design check](../tests/test_design.py) also catches the original rule. The keyboard
check covers dismissal in Paper and Night at 390 and 1440px.

Night and Mono now share a black canvas. [HX-30](../tests/test_hx30_look_browser.py)
checks the computed background and accent against each of the four palettes when
cycling, reloading and moving from Chat to Tasks. A follow-up run with Chromium enabled
passed 105 checks across HX-107, HX-30, HX-93 colours, the HX-145 picker, design,
provider switches, picker columns and the UX-06 probes.

With development dependencies and Chromium available, set `BATON_VISUAL_SMOKE=1` and run
`python -m pytest -n 0 -q -rP tests -k "test_ux0 or test_ux_history or test_hx107_use or test_hx30_look_browser"` to reproduce the checks and print
the observations. Leave the variable unset for the default suite. Run `ruff check baton tests`
and `baton check STATUS.md`. Real accounts, Docker logins and a physical phone remain separate
owner checks.
