# Huo 2.0 | Resume work here

Last edited 2026-12-21 by Codex. Read AGENTS.md and STATUS.md first.
STATUS.md owns priorities. This file records the state of the UI work at
the last edit. Check the actual branch heads, reviews and CI before acting.

## First five minutes

1. Read main and the PR for `codex/huo2-handoff`. Verify its current
   checks and review status. The approved HX-01 through HX-03 changes
   are already on main. Do not reopen or merge their old branches.
2. Compare STATUS.md with current main and keep the independent AO queue
   intact. Preserve other agents' changes, including archived task IDs.
3. Review [the plan](huo-2.md) and HX-09 below. Next implement a destination
   and exact payload preview in the existing Continue in flow. Test with
   fake agents first. Leave the quota monitor and the default route alone.
4. The owner reviews visual changes before integration. Read current reviews
   before deciding whether the new handoff slice is approved.

## Delivery record

| Slice | Evidence | Scope and caveats |
| --- | --- | --- |
| HX-01 | [#433](https://github.com/Marcobm1/baton/pull/433), merged as `285786bf` | All four GitHub checks passed. Secondary composer controls and prompt ideas fold away. Active goals, warnings and permissions remain visible. |
| HX-02 | [#434](https://github.com/Marcobm1/baton/pull/434), merged as `3a2c8f4d` | All four checks passed. Workspace, Projects, optional Learn and System. Preserve / as the landing page. Phone keeps Projects, Chat and Tasks plus More. Shared picker in Chat and Learn, except focused reading. |
| HX-03 | [#435](https://github.com/Marcobm1/baton/pull/435), merged as `ad99de20` | By date stays the default. By project groups the loaded list by folder_key. Per-device preference, per-page expansion. Missing key goes to No project. Search shows all loaded matches. No changes to agent sessions. |
| HX-09a | `codex/huo2-handoff` from `ad99de20` | Editable review only. Check PR status before continuing. |

### Why these choices matter

- Huo uses server-rendered Jinja and shared JavaScript. Keep one navigation
  definition in baton/templates/base.html. Keep the nav_places name separate
  from places, which holds machine capacity data. Tests inspect the task
  report inside main because sidebar disclosures precede the report.
- baton/static/chat-common.js adapts the folder lookup in
  [T3 Code Sidebar.logic.ts](https://github.com/pingdotgg/t3code/blob/b379a1876b0268f43eec36f5189c168258b552b3/apps/web/src/components/Sidebar.logic.ts).
  Keep the MIT notice with the adapted code. Folder labels are display text,
  never identity. Huo has no cross-environment project map in this view.
- Project previews show three recent threads plus the active thread and
  threads with state. The count covers the current API page (default 60).
  Keep actions accessible from the row menu. The server still owns rename,
  delete, undo and conversation state. No project data goes into view preferences.

## Verification to repeat on the new head

Run the repository checks in AGENTS.md and inspect the actual GitHub jobs.
Set BATON_VISUAL_SMOKE=1 with Chromium installed for the browser checks.
Use a scratch data directory and fake providers. No credentials or real runs.

- HX-02: tests/test_spaces_browser.py, test_task_report.py, test_ao09_places.py,
  test_learn_pages.py, test_learn_shell.py, test_accessibility.py and
  test_gn112_needs_you.py. Exercise both themes, the collapsed rail, 360 px,
  Learn disabled, keyboard Escape and Back with an unsent draft.
- HX-03: tests/test_chat_layout_browser.py, test_chat_list_state_browser.py,
  test_gn114_chat_list.py, test_chat_history.py, test_chat_polish_browser.py,
  test_spaces_browser.py, test_design.py and test_ui_no_emoji.py. Check identical
  labels on different folders, missing folders, switching back to dates,
  search in a folded group and a long list on a phone.
- Local Windows limitations: Git subprocesses and GetExtendedTcpTable failed
  in this runner. Targeted tests used an external test-only fallback returning
  no connections on that specific psutil failure. No fallback shipped.
  HX-02 had 131 passes and an opt-in run-bar failure after mocked cancellation,
  also reproduced on unmodified #432. Initial Linux CI caught the places
  collision and task report selectors. All 22 focused checks passed locally
  after the fix. Both corrected PR heads passed CI. HX-03 ended with 71 passes.
  Leaving the page during a pending delete timed out once and also on #432.
  Keep these flaky cases separate from the desktop and phone sign-off.
- No sanctioned production deployment or real provider check was part of this
  work. Record CI status and any real-device checks separately.

## HX-09 | Reviewed handoff

First slice on the handoff branch. Only pinned and picked messages become
excerpts. The project and branch come from display badges, not verified Git
state. Unknown fields stay unverified. Edited text survives switching tabs
inside the dialog and is discarded on close. Rebuilding replaces manual edits
only after confirmation. A changed redaction requires another copy click.
Redaction is best effort. No automatic transfer or server storage was added.
The regular Continue in path still sends its own bounded transcript.

Local result: 27 passed across test_workspace_daily.py, test_gn166_continue_in.py,
test_spaces_browser.py and test_ui_no_emoji.py with browser smoke enabled and
the isolated network fallback above. The idle test now dispatches a real
message event to the EventSource mock so addEventListener receives it.
Repeat on the latest SHA. Check empty threads, manual edits and both languages.

The existing chat menu opens baton/static/chat-review.js (handoff), an
editable excerpt and copy action. Continue in uses agents-chat.js, the
chat-threads continue route and baton/chat_handover.py. It transfers bounded
conversation text. Do not invent a second transfer mechanism.

1. Extend the editable review with objective and latest instruction, project,
   branch and checked SHA, accepted decisions, changed files, tests with
   evidence, failures, open questions, ordered remaining tasks and the next
   action with its acceptance check. Show unknown fields as unknown. Do not
   describe model claims as checked results.
2. Preview the exact selected material and destination before transfer.
   Exclude secrets, unselected messages, unrelated projects and raw logs.
   Make selection explicit for independent reviews. No automatic dispatch,
   inherited grants or silent transcript appended to a reviewed-only transfer.
3. On resume compare the current branch and SHA with the saved snapshot.
   Flag stale references and read the actual STATUS.md. Preserve the existing
   normal Continue in flow for users who choose it.
4. Test with two fake agents, a moved branch, a secret-shaped fake token, no
   repository, a long history, an aborted transfer and duplicate submission.
   Verify the exact payload, zero sends before confirmation and one new
   destination thread. Add EN/ES and mobile keyboard checks.

## Update protocol

At each work stop update this file in the same PR as STATUS.md. Record the
date, branch or PR, last verified revision, decisions, changed areas, evidence,
remaining uncertainties, dependencies, next action and how to verify it.
Use links instead of copying logs. Keep private prompts and user data out.
Replace superseded next steps. Keep long-term scope in huo-2.md and operational
history in Git. Never record a draft as merged or infer approval from CI.
