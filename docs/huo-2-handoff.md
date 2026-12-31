# Huo 2.0 | Resume work here

Last edited 2026-12-31 by Codex. Read AGENTS.md and STATUS.md first.
STATUS.md owns priorities. This file records the state of the UI work at
the last edit. Check the actual branch heads, reviews and CI before acting.

## First five minutes

1. Compare main and the open pull requests with the latest entry below. HX-04 to HX-08 and the
   [workbench](workbench.md) have shipped. Keep the historical delivery record for context.
2. Compare STATUS.md with current main and keep the independent AO queue intact.
   Preserve other agents' changes, including archived task IDs.
3. Use the current request and the first independent task in STATUS.md. The [roadmap](huo-2.md)
   and [parity table](t3code-parity.md) explain earlier choices. Leave live checks and owner decisions to Marco.
4. Capture the page before and after, in Paper and Night, at 390 and 1440 px, with
   invented data. Put what changed on screen in the pull request.

## Delivery record

| Slice | Evidence | Scope and caveats |
| --- | --- | --- |
| HX-01 | [#433](https://github.com/Marcobm1/baton/pull/433), merged as `285786bf` | All four GitHub checks passed. Secondary composer controls and prompt ideas fold away. Active goals, warnings and permissions remain visible. |
| HX-02 | [#434](https://github.com/Marcobm1/baton/pull/434), merged as `3a2c8f4d` | All four checks passed. Workspace, Projects, optional Learn and System. Preserve / as the landing page. Phone keeps Projects, Chat and Tasks plus More. Shared picker in Chat and Learn, except focused reading. |
| HX-03 | [#435](https://github.com/Marcobm1/baton/pull/435), merged as `ad99de20` | By date stays the default. By project groups the loaded list by folder_key. Per-device preference, per-page expansion. Missing key goes to No project. Search shows all loaded matches. No changes to agent sessions. |
| HX-09a | [#436](https://github.com/Marcobm1/baton/pull/436), commit `561a522` | Editable review only. Its commit is in the HX-09b branch. |
| HX-09b | [#437](https://github.com/Marcobm1/baton/pull/437) | Facts, choice of agent, exact preview, one new chat. Fake agents only; not tried with two real ones. |
| HX-10, HX-11, HX-14 | [#438](https://github.com/Marcobm1/baton/pull/438) | Pin, archive, older conversations and states in words, in one change: they are the same rows of the same list. |
| Delete on leaving | [#439](https://github.com/Marcobm1/baton/pull/439) | A deleted chat came back when he left the page at once. |
| HX-13 | [#440](https://github.com/Marcobm1/baton/pull/440) | One-row phone composer, effort beside the model, quieter answers. |
| HX-12 | [#441](https://github.com/Marcobm1/baton/pull/441) | Chat approvals and questions in Needs you, counted on Chat. Not tried with a real agent waiting. |
| HX-15 | [#442](https://github.com/Marcobm1/baton/pull/442) | The title of a new chat names its folder and changes it. |
| HX-16 | [#443](https://github.com/Marcobm1/baton/pull/443) | Long chats: measured before and after. |
| HX-20 | [#444](https://github.com/Marcobm1/baton/pull/444) | Side panel: changes and files. |
| HX-22 | [#445](https://github.com/Marcobm1/baton/pull/445) | Go back to before a message, files too. |
| HX-21 | [#446](https://github.com/Marcobm1/baton/pull/446) | Commit, push, pull and PR from the panel. |
| HX-23 | [#447](https://github.com/Marcobm1/baton/pull/447) | Terminals of the PC in the chat. |
| HX-25 | [#448](https://github.com/Marcobm1/baton/pull/448) | "/" and "@" in the message box. |
| HX-24 | [#449](https://github.com/Marcobm1/baton/pull/449) | A page of the PC in the panel, from any device. |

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
  threads with state. The count covers the loaded threads (60, then "Show older").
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
  Leaving the page during a pending delete timed out once and also on #432: it was
  a real loss, not the test. The offline page's service worker took every request and one
  sent while a page closes died with it, so the deleted chat came back. Fixed after HX-10
  (`baton/pwa.py`, `noteDelete` in `chat-common.js`). Keep the other flaky cases separate from the desktop and phone sign-off.
- No sanctioned production deployment or real provider check was part of this
  work. Record CI status and any real-device checks separately.

## HX-09 | Reviewed handoff

"Continue in…" now offers two ways: the whole conversation (GN-166, unchanged) or a
handoff he reviews. The second opens the conversation dialog on its Handoff view.

1. **Edit.** Headings to fill in, plus the messages he pinned or picked; buttons add his
   first or latest message or the last answer. A heading left empty does not go. Above the
   text, what Huo read from Git in the chat's folder: branch, commit, files not committed.
   The draft stays in this tab (`sessionStorage`) until the new chat is made.
2. **Preview.** `POST /api/chat-threads/{id}/handoff` returns the exact block the next agent
   will read, and a stamp of it. Nothing is saved. Text that looks like a secret comes back
   masked and he reads it again: Huo never changes the text behind his back.
3. **Confirm.** `POST …/continue` with the text and the stamp makes the chat. If the folder
   changed since the preview the stamp differs, and he gets the new preview (409) instead of a
   chat. A repeated press with the same request id opens the chat the first one made.
4. **Send.** Still his: the block goes before his first message, once, and the conversation
   does not. If the folder moved in between, the page says so and so does the block.

Why a stamp and not only a text: the block also holds the branch, the commit and the files,
which can change while he reads. Comparing the whole text is what makes "you saw exactly
this" true. Why not send at once: the model, the effort and the permissions are chosen in the
new chat, as for any other.

Code: `baton/chat_reviewed.py`, the routes in `baton/routes/chat.py`, `chat-review.js`
(dialog), `createContinueCard` in `chat-common.js`, `reviewedCard` in `agents-chat.js`.
Tests: `tests/test_hx09_reviewed_handoff.py`, `test_planner_and_chat_review`.

Also fixed: changing the permission mode before the first message lost what that message was
going to carry, in both ways of continuing.

Not done: a check with two real agents.

## HX-10, HX-11, HX-14 | The list of conversations

- **One menu per row.** The three dots, or a right click, open Pin, Mark as unread, Rename,
  Archive and Delete. There is one menu in the page (`#row-menu`), filled for the row that
  opened it, so sixty rows do not carry three hundred buttons.
- **Pin** keeps a chat at the top in every view. **Archive** takes it out of the list and
  offers Undo; it does not touch the messages or the session. Search finds archived chats and
  says so. Writing in one brings it back. A chat that is working or asks for permission
  cannot be archived (409): it would hide a question.
- **What waits for him comes first**: a permission to answer, or a failure he has not
  opened. Opening the failure ends its warning; the red mark in the chat stays.
- **States are words** ("Working", "Needs you", "Failed") in the place of the time. Below
  960 px a dot on the button that opens the list says there is something in it.
- **Older conversations**: the API answers `total` and `archived`, and "Show older (n)" asks
  for sixty more. The list also refreshes when he comes back to the page.

Data: `pinned_at` and `archived_at` in `chat_threads` (added to an older database at start).
They are times and not yes/no, so the archive can show the last archived first; the
pinned are ordered by their last message, like the rest.
Changing them is not activity: `updated_at` stays. Tests: `tests/test_hx10_pin_archive.py`.

## HX-13 | Composer and answers

- **One row on a phone once the chat has started**: attach, model, permissions, options and
  send. Who answers and in which folder cannot change any more, so they wait in Options and
  the folder is also written under the title. A new chat shows them, in a row of their own.
- **Permissions never fold away.** "Confirm" stays in the row, and a wider mode in red or
  amber may take a second row so that it is read whole.
- **The effort is part of the model**: one chip ("Opus 5.6 · High") and one popover, the
  models above and the efforts below. The default effort is not written in the chip.
- **Actions of an answer** are an icon and a word. The last answer keeps them in sight. The
  older ones show icons, and with a mouse only when he points at the answer or reaches it
  with the keyboard. On a touch screen each one measures at least 44 px.

Code: `renderAlso` and `answerAction` in `chat-common.js`, `.has-thread` (set with the
title of the chat) and the end of `chat.css`. Tests: `tests/test_hx13_composer.py`.

## HX-12 | Chat approvals in Needs you

A chat that waits for a permission or an answer is now an item of `GET /api/needs`, so it
counts in the badge and in the page title, pops up on any page and reaches the read-only
token of a Telegram assistant. Before, only the projects page and Telegram said so.

- **It counts on Chat, not on Tasks.** A key that starts with `chat-` (also a worker a chat
  asks for) goes to the badge of the place where he answers it. The bar on Tasks and its
  "Mark all seen" speak only of tasks.
- **Quiet while he looks at it.** What the open conversation asks is on screen, so it neither
  counts nor pops up until he leaves that conversation (`HuoNeeds.viewing`).
- **One source.** The item is read from the live conversation's `pending` map, the same one
  the projects page and Telegram use. An answer anywhere empties it, so it cannot be answered
  twice, and an expired one is not listed. Its link checks again before showing the buttons.
- **The name, never the command.** The title is the conversation's name: a toast and a
  read-only token must not carry what the agent wants to run.

Also here, from Codex's #343: the "Later" menu closed at once on a phone when a scroll from
before the tap arrived late. It closes now only when its button really moved.

Tests: `tests/test_hx12_chat_needs.py`.

## HX-15 | Where a new chat will run

The title of an empty agent chat is "Start a conversation in <folder>", with the branch under
it. The folder is a button that opens the same list as the composer's chip, so there is one
choice and two ways to it. The local chat keeps its plain title: it has no folder.
Tests: `tests/test_hx15_where.py`.

Also here: the group of the menu says "Trabajo" in Spanish, and the long sentence about
dragging the queue on Tasks is now its tooltip.

## HX-16 | Long chats

Measured on a chat of 150 turns with a changed file of 450 lines in each, on a processor
slowed down four times: the page was blocked for 2.2 s while opening on a phone, and now
0.8 s; a line added to the last answer took 42 ms and now takes 17 ms.

- **Diffs** compare only what lies between the equal lines at both ends of a file. The table
  they need costs lines by lines, and nearly all of a changed file is the same.
- **Answers off screen are not drawn** (`content-visibility`), except the last two, whose
  heights the page needs to follow an answer. Only where the browser keeps the reading place
  while heights settle.
- **The list of chats** compares what it is about to draw with what is drawn, and does nothing
  if it is the same: the focus and the pointer stay on their row.
- **A piece of reasoning** no longer draws the answer again, with its buttons and cards.

The first, third and fourth are ideas of Codex's #346, written again on the current code.
Tests: `tests/test_hx16_long_chats.py`. "Newest messages first" was not needed after this.

## HX-31 | Claude Code's answers while they are written

Codex, Gemini and OpenCode already sent their answers in pieces; Claude Code's came one whole
block at a time, so a long answer was a wait and then a wall of text. Huo now starts it with
`--include-partial-messages` (in the help of 2.1.331 and 2.1.354) and shows its stream.

- **The finished message decides** (`baton/claude_live.py`). What was shown before it is only
  completed. If the request failed half way and Claude Code sends it again, the first try is
  taken back: a `text` event may carry `undo`, the number of characters to remove. The page,
  the saved history, the notices and the cards read it the same way (`grown`).
- **At most twenty events a second**, because every event is kept for the pages that join
  later. Past half of a chat's event limit, answers come whole again.
- **A subagent's stream is left out**: it is not the conversation.
- A stopped answer now keeps what was already written.
- Also fixed: the notice of a finished turn had only the last piece of the answer, so with
  Codex it was a word or two. It is now everything since the last step.

Not tried with the real Claude Code yet. Tests: `tests/test_hx31_live_claude.py`.

## HX-32 | Drawing only what is needed

Measured with an answer of 58 KB arriving live and with a saved chat of 150 turns, five
sections and six steps in each. "Phone" is the same page on a processor slowed four times.

| | Before | Now |
| --- | --- | --- |
| Live answer on the PC: slowest frame, time in long tasks | 83 ms, 1.3 s | 17 ms, none |
| Live answer on the phone: slowest frame, 95th percentile | 483 ms, 233 ms | 117 ms, 67 ms |
| Opening the long chat, PC and phone | 0.77 s, 2.2 s | 0.47 s, 1.5 s |
| Elements in the long chat's page | 82,000 | 37,000 |

- **An answer that grows keeps its finished parts** (`drawMd`). Markdown comes out in pieces,
  one per top-level element, and only those that changed are drawn again; a code block gets
  its new text added. What he selected or scrolled in the part above stays put. The result was
  compared with a full drawing on 176 documents, whole and growing.
- **A saved step is filled when it is seen.** Folded turns had every diff built and hidden.
- **The last 24 messages first**, the older ones right after in the page's free time, from the
  newest up. Only where the browser holds the reading place.
- **One `:has()` on the options button** made the browser restyle the composer with every
  piece of an answer: 80 % of the style time. It is a class now (`options-open`).

Tests: `tests/test_hx32_render_browser.py`.

## HX-30 | The chat's new frame

Marco asked for the closest thing to T3 Code and to see versions first. Three were built on the
real page (branch `claude/hx-30-looks`, not merged) and he chose B on 2026-12-22: T3 Code's shape
with Huo's colours, keeping A (black and white, blue accent) one press away. What it is, piece by
piece, is in [design.md](design.md#one-quiet-frame-two-sets-of-colours-hx-30-2026-12-22).

- **What made it feel different**, found by reading T3 Code's styles value by value: the icons
  (now Lucide's, as there), Poppins at 14.5-15 px (now Inter at 14), headings and spacing of the
  text, code without colours, and every row of the list with the same weight.
- **Where.** `chat-frame.css` over `chat.css`, `thread-card.js`, `code-colour.js`,
  `data-look` in `paper-night.css` and `theme.js`; the rows in `dressRow` (`chat-common.js`).
- **On a phone** the spaces are at the foot of the list, and the folder of a new chat only in
  its question ("Start a conversation in ...").
- **Not taken:** T3 Code's name, logo or drawings; its black as the default; a syntax library.
- **Also fixed:** "Explore and hand off" missed the answers of a long chat that were off the
  screen (their `innerText` is empty since HX-16).

Tests: `tests/test_hx30_look_browser.py`, and `tests/test_design.py` measures both sets of colours.

## HX-04 | One conversation through delivery

**First piece: what came out of a chat is linked to it.** A conversation now knows its tasks, its
workers, its Town Hall debates and its objectives, and each of them knows the way back.

- **Links, not a new store** (`chat_work.py`). A task already carried its conversation since CH-07
  (`Task.chat_thread_id`), but only when launched as a worker: "Convert to a task" lost it. Now the
  form sends `from_thread`, and follow-ups, automatic fix rounds and continuations after a restart
  stay in the same conversation (the quota retry already did). A debate or an objective has a row
  in `chat_links`; deleting the conversation deletes that row and nothing else.
- **Three ways on**, in the card and in the chat's menu: a task, a debate between models, a team
  with a plan. HX-143 brings the debate form into the chat, with an explicit choice to add context.
  Tasks and objectives keep their own forms. Plan mode stays in the message box.
- **`GET /api/chat-threads/{id}/work`** reads the three stores and writes none. Follow-ups say
  which run they go on from (`continues`); the earlier run keeps its own report and log.
- **The way back** opens the conversation at the card of that work (`#work-<id>`).
- **Not linked on purpose:** a conversation that a Town Hall objective manages. Its work is that
  objective's, so a task sent from its form starts without the link.

Tests: `tests/test_hx04_links.py`, `tests/test_hx04_links_browser.py`.

**Second piece: the Work tab of the side panel**, the one place to look inside that work.

- **A timeline** of what came out of the conversation, newest first, each with its kind, who does
  it, when and its state. One press in, a task has Summary, Plan (when it planned first), Changes,
  Checks and Log; a team, its plan by steps with what each part waits for; a debate, its end.
- **Read only.** Every address is a GET (`routes/work.py`). Merging, approving, answering and
  cancelling stay on each page. A terminal inside a worker's copy needs its own permissions design
  and is not here.
- **Changes** come from the task's own copy while it exists, then from its pull request at one
  commit; the same file card as the Changes tab (`fileCard`), so a comment on a line goes to the
  message of this chat. Files that hold keys are named, never opened.
- **Checks** says who says each thing: GitHub, Marco's own named checks, the reviewer, the agent.
- **Each run keeps its evidence.** A retry names the run it goes on from (its automatic round, its
  retry after a quota stop, its continuation, or the branch it started from) and links to it.
- **Quiet.** It asks again every 4 s only while something is unfinished and the tab is in sight;
  the log uses the task page's stream and closes with the view.
- **Open it** from the card, from a worker's "Details", with `/work`, or from the panel's "+".

Tests: `tests/test_hx04_inspector.py`, `tests/test_hx04_inspector_browser.py`.

## HX-33 | The quiet frame on the other pages

After HX-30 only the chat had the new shape; Tasks, Projects, Town Hall and System kept the older
one, so moving between them felt like two apps. `pages-frame.css` carries it over
([design.md](design.md#one-quiet-frame-two-sets-of-colours-hx-30-2026-12-22)). Only the look
changed: no template was rewritten and no control moved.

- **One sheet, last.** It loads after a page's own styles, so removing its line in `base.html`
  brings the older look back.
- **Not taken in:** Learn, which has its own shell, and the map's own drawing of tasks.

Tests: `tests/test_hx33_pages_browser.py`; `tests/test_design.py` reads the new sheet too.

## HX-05 | Team controls

What was already there and is reused: plans and their replanning (AO-12), worker requests
(AO-08), named checks (AO-13), side questions ("Ask aside"), the plan by steps in the Work tab
(HX-04), and the mandate form, where the owner edits every limit before approving.

- **Saved teams** (`teams.py`, table `saved_teams`, up to 20): worker and model, who may lead and
  the limits, saved from the mandate form under a name. Choosing one only writes in the fields.
  It unticks the approval, it never puts in a worker this plan does not offer, and it holds no
  capability and no budget: those belong to each plan. `approve_mandate` checks every value again.
- **Before you approve.** The form says the most the mandate could take (runs, and time by steps
  of the plan, how many at once and attempts), whether that is longer than the approval lasts, and
  apart what this agent and model usually took: medians of at least five runs, or that there are
  not enough. A share of the 5-hour window is a measured share and is never turned into a balance;
  what is left is the provider's own last reading, with its age.
- **When a quota runs out**, the card in the chat also offers "Review a handoff first…", which
  opens HX-09's reviewed packet for the agent with the most quota left. The other ways stay.
- **Checked:** reading a preview, choosing or saving a team approves and queues nothing; an agent
  that cannot work is said on the form (and refused by the server as before).

Not done here: a team chosen before there is a plan. The lead is recommended for each objective
from who is ready that day, and a saved team would go stale there.

Tests: `tests/test_hx05_teams.py`.

## HX-06 | Context and comparison

**What Huo adds to a chat** (`chat_given.py`, the Context tab, `/context`).

- The tab lists each piece that goes before his first message: his notes for everywhere, the
  project's, a profile, the conversation it comes from, and Huo's own rules. Each one opens to
  its exact text, with where it was written and its size. Below, the names of the files of the
  folder that the agent reads by itself (`CLAUDE.md`, `AGENTS.md`…): Huo says they exist and does
  not claim to know what the agent does with them, nor to see its provider's instructions.
- Before the first message he can leave a piece out, for that conversation only. The page sends
  the choice and the server builds the text from it, so a note that is out never reaches the
  agent. After the first message the tab shows what went (`chat_given`), not what would go now.
- **Profiles** are notes he picks for one chat (`notes/profiles/<name>.md`, Notes page), such as
  "Reviewer". They are text and grant nothing. A note that an agent proposed keeps its origin and
  waits for his approval as before (CH-09).
- `STATUS.md` is still the source for a project's state. Notes are not a copy of it.

**Two answers, no names** (`chat_compare.py`, `routes/compare.py`, `workbench-compare.js`; under
one of his messages, in the chat's menu, or `/compare`).

- He writes one question and picks two sides: Claude Code and Codex, or two models of one. Both
  get the same text: the conversation up to that point with neutral names, and the question. Not
  his notes, and not the other answer.
- Each side is its own throwaway session, read-only, as "Ask aside" (GN-164): the CLI saves
  nothing and Huo declines whatever asks for permission. Claude Code starts in plan mode with
  `--no-session-persistence`; Codex with an `ephemeral` thread.
- The page shows A and B, in an order drawn at random. The server does not send the agent, the
  model, the time or the reason of a failure until he has chosen, so there is nothing to find in
  the page. An agent can still give itself away in its text; both are asked not to.
- **Go on with A** makes a new chat for that agent with the conversation, the question and that
  answer; its first message carries them as text. The chat it came from stays as it was, with a
  link. **Neither** makes nothing. Both answers are kept with the names (`chat_compares`), and
  the new chat can show them again.
- Before he chooses, a comparison lives in memory: a restart of Huo drops it.
- Not AO-15: that one races tasks that change files, with a judge. This compares two texts and he
  is the judge.

Tests: `tests/test_hx06_context.py`, `tests/test_hx06_compare.py`, `tests/test_hx06_compare_browser.py`.

## HX-07 | Supervision

**Replay** (`replay.py`, `GET /api/work/task/<id>/replay`, `workbench-replay.js`): a tab of the
task in the side panel, and a section of the task's own page. It draws, in order, the steps Huo
saved and the tool calls of the run's journal (AO-10), each with its number and the time since the
start. Play and the slider only move the page: the test checks that playing asks the server for
nothing, starts no agent and sends nothing.

- **What stands out** comes from fixed rules and each line names the events it rests on; pressing
  a number goes there. "On record" is what the journal holds (a bulk delete, a file outside the
  folder, a file that looks like it keeps secrets, `--no-verify`, a report that contradicts the
  change). "Can be ordinary" is a pattern that often is (existing tests or CI edited, the network,
  the same call four times or more, ten minutes with nothing recorded).
- **What the record lacks is said first.** No journal: only Huo's steps. Calls read from the
  output at the end have an order and no time, and are put in the longest stretch between two
  steps. An agent can write in its own journal, so it is a lead and not a proof.
- Texts go through `secret_scrub` again. The raw log and the commands stay where they were.

**Another opinion** (`POST …/observe`), only when he asks: one Claude Code or Codex in a
read-only session of its own, in an empty folder, gets the numbered record, what was asked and the
agent's report, without the agent's name. Its points count only if they name events that exist;
the others are left out and counted. They are shown apart as "Not checked", are kept in
`run_opinions` (the last one of each task) and change nothing: no state, no verdict, no merge.

WS-10 (real cases with labels) is still open: the rules here are not measured on them.

Tests: `tests/test_hx07_replay.py`, `tests/test_hx07_replay_browser.py`.

## HX-08 | Other spaces and performance

What the plan asks of Projects was mostly there: the map's graph and board over the same task IDs,
the list of what comes next, and each group with its progress as a milestone. The filter and the
selected task survive a change of view.

**Tasks that look like the same one** (`similar.py`). The map says "2 pairs look alike" and each
press shows the next one; in the task's panel he goes to the other or says "Not the same", which
Huo keeps (`tasks_apart`) and STATUS.md does not. While he writes a new task, the form says what is
already on the map, in `docs/tasks-done.md` or on its way in Tasks. Neither stops anything.

Titles are compared by their words, without endings or accents, and a word weighs by how rare it is
in that project, so "Live check: …" does not make two tasks alike. Two tasks where one waits for the
other are steps, not copies. Tried on this repository's 360 tasks: 13 pairs, each of them about the
same thing.

**What the provider says of itself** (`provider_status.py`, `/api/providers/status`). Claude's and
OpenAI's public status pages, read when he opens Quotas, when a chat of Claude Code or Codex ends in
an error, and on the page of a task that failed in the last two hours. The agent's own part of the
page ("Claude Code", "Codex") counts before the page as a whole, and its incident is linked. After a
failure the line only shows when something is wrong. A page that cannot be read says nothing about
the service: Quotas then has only the link. The request has no key, cookie or data of his, follows
no redirect, and one reading serves five minutes.

Not tried against the real pages (this was written where they cannot be reached). If OpenAI's page
stops offering `api/v2/summary.json`, Codex will show the link and nothing else.

**Where the pace ends** (`evidence.ahead`). Each window in Quotas says when it runs out at the
average pace since it began, and how long before its reset, or with how much it gets there. Only
from a reading of the last 15 minutes, with at least a tenth of the window gone; otherwise it says
nothing.

**A saved chat whose agent is not there** (`chat-saved.js`). With its CLI gone, or listing no
models, the page showed only "Choose how to chat" and the conversation could not be read. Now it is
shown, says why it cannot go on, and offers the agents that can take it ("Continue in…", GN-166).

**Measured on 2026-12-22**, with 500 conversations (one of 800 messages) and 3,000 tasks, on a
2-core Linux machine. Once warm, the server answers every page in under 60 ms (Projects 57, Ranking
28, Tasks 23) and a conversation in 8. In Chromium, until the page has loaded:

| Page | Desktop | Phone, CPU 4 times slower |
| --- | --- | --- |
| New chat | 227 ms | 591 ms |
| Chat of 800 messages | 278 ms | 1,108 ms |
| Tasks | 126 ms | 446 ms |
| Projects | 138 ms | 448 ms |

So: no virtualization of the messages for now. HX-32 already draws only the end of a long chat
and the rest while the page is idle; what is left on a slow phone is making 800 rows (18,000 nodes),
and 800 messages is far from a usual chat. No desktop shell either: it would not open sooner. The
panel's tabs, the comparison and the replay are separate files, read the first time they open.

**A page nobody looks at asks for nothing:** over two minutes, 0 requests from every page
(`tests/test_hx08_hidden_pages.py` keeps it so). The one exception is on purpose: the page of a task
that is running keeps its stream, slower, so its tab can say when it ends.

Tests: `tests/test_hx08_similar.py`, `tests/test_hx08_provider_status.py`,
`tests/test_hx08_saved_chat.py`, `tests/test_hx08_hidden_pages.py`.

## HX-35 | A chat opens at its end

A conversation was put at its end before the last cards had their buttons, so its last lines stayed
under the box (21 px on a desktop, 56 on a phone). `createScroller` now keeps it there for five
seconds, or until he touches the page, whichever comes first: opening something near the end never
moves it. The card at the side no longer says "+0 −0" when nothing changed.

Test: `tests/test_hx35_chat_end_browser.py`.

## HX-36 | Finding what was said

The list only knew titles, and in a long chat there was nothing but the browser's own search.

- **In the list and in Ctrl+K**, a search of three letters or more also looks at what he and the
  agents wrote, with or without accents (`ChatHistory._said`). Titles go first; then the
  conversations where it was said, the latest first, each with the words around it. Archived ones
  too, as before. On 20,000 messages it takes at most a quarter of a second.
- **Opening one of them** goes to the place, with the find bar open.
- **The find bar** (`static/chat-find.js`): Ctrl+F, or "Find in this conversation" in the ⋯ menu.
  Enter and Shift+Enter move, Esc closes. It counts what arrives while it is open without moving
  him, opens what is folded, and paints with the CSS Custom Highlight API, so the page is not
  changed. Steps and their output are not searched. In a terminal or the web view, Ctrl+F is theirs.

Tests: `tests/test_hx36_find.py`.

## HX-37 | The chat from the keyboard

`static/chat-keys.js`. Each command presses the control he would press, so it cannot do more than
that control. `Ctrl+/` (or `?` when he is not writing) shows them all, only those that exist on that
page; `Ctrl+K` offers them by name with their keys.

| Keys | |
| --- | --- |
| Ctrl+Shift+O | New conversation |
| Alt+↑, Alt+↓ | The conversation above or below in the list, also while he writes (the draft stays) |
| Ctrl+B | Show or hide the list |
| Ctrl+F | Find in this conversation (HX-36) |
| ↑, with the box empty | What he sent before (HX-45) |
| Ctrl+Shift+M | Model and effort |
| Ctrl+D, Ctrl+P | Changes; find a file |
| Ctrl+O | Open the folder in his editor, on the PC (HX-40) |

Ctrl+Alt+B, Ctrl+J, Ctrl+K, Shift+Tab and Esc were there. They follow T3 Code's where a browser tab
lets them; Ctrl+N, Ctrl+T, Ctrl+W and Ctrl+1 to 9 belong to the browser. Inside a terminal, the web
view or an open dialog none of them acts.

**Behind a dialog** the page is now darker in both themes (`--scrim`). It was mixed from the ink, so
at night the page got lighter. The palette lost the ring inside its own box and the red row.

Test: `tests/test_hx37_keys_browser.py`.

## HX-38 | His commands for a project

T3 Code has the project's scripts in the header; Huo has now "Project commands" (the play button;
on a phone, in the ⋯ menu), wherever there are terminals: with an access key and `BATON_TERMINAL` on.

- He writes a name and a command of one line; they are kept by folder (`project_commands`,
  `baton/project_commands.py`), at most 20 in each.
- **Pressing one** opens a terminal of its own, with its name, and types the command there: it is
  seen, answered and stopped like anything he typed. If that terminal is open, it goes to it;
  "again" types it once more. The page only sends the id, never a command.
- **What the project offers** (scripts of `package.json` with its package manager, targets of the
  `Makefile`, Django's server) is a suggestion. An agent can change those files, so it cannot be run
  from there: he adds it, and what is kept is the text he saw.

Tests: `tests/test_hx38_commands.py`.

## HX-39 | A chat in a copy of its own

T3 Code can start a thread in a new worktree, so two agents change one repository at the same time.
In an empty conversation of a repository Huo asks where it works: "Your folder" or "A copy apart".

- **A clone, not a worktree** (`baton/chat_copies.py`, `<data>/copies/<repo>-<id>`). A worktree keeps
  its history in the first folder: git would not work in it from the container where Confirm runs,
  and a command there could change his branches. The files are copied, never hard-linked.
- **What it takes:** the commit his folder is on, in a branch `huo/<words of the message>-<id>`, with
  `origin` pointing at GitHub. **What it does not:** changes without a commit, ignored files (`.env`,
  `node_modules`), Git LFS contents, any other local branch, and a password or token in the address.
  The page says the first two before he sends.
- It is made with the first message, one at a time, at most 20, and not when the history is over 2 GB.
- After that it is one more folder of `ctx.chat_folders()` (kind `copy`, key `owner/repo@id`), so the
  side panel, Git, files, terminals and approvals need nothing new. `agents.repo_key` gives the
  repository back for its notes, checks, commands and tasks. A debate cannot choose a copy.
- **Deleting it** is his, from the ⋯ menu or from an empty conversation in it. Not while an agent
  works there. It says what would be lost and asks again: a terminal that is open (HX-44); files not committed;
  commits (stashes, tags and other worktrees too) that neither GitHub nor his folder has; and ignored
  files by name, except dependencies. Deleting a conversation leaves its copy.
- **Whole or not there.** A copy being made is `<name>.making` and one being deleted `<name>.gone`, so a
  stop in the middle, or a file open on Windows, never leaves half a copy in use. The start clears them.
- The conversation stays. Going on from it is a new session in his folder, with what was said. The
  server decides the folder from the conversation, not the page: one drawn before the copy was made
  goes on in the copy, and one whose copy is gone goes on in that repository and nowhere else.
- He can leave while it is made: the message waits as a draft there, and nothing starts elsewhere.
- agent-guard's audit looks in `copies` as it does in `worktrees`.

Not tried on Windows with a real agent (HX-34): that a deleted copy really goes, since Windows keeps
the folder of a program that is still closing. Tests: `tests/test_hx39_copies.py`.

## HX-40 | His editor

T3 Code opens the project, or a file at its line, in the editor. So does Huo: from the details card,
from a file in the side panel, with Ctrl+O and from Ctrl+K.

- **Huo starts no program.** The page opens the address the editor registers in the system
  (`vscode://file/<path>:<line>`); the browser asks the first time. VS Code by default; Cursor,
  Windsurf, Zed, VSCodium and VS Code Insiders are behind the arrow, and the choice stays in the browser.
- **Only on the computer that has the files** (`baton/same_computer.py`): a browser on a phone does
  not see it, and is not told where the folder is.
- A conversation in its own copy (HX-39) opens the copy.

All of them use VS Code's form of address. None was opened with a real editor yet, and Zed on Windows
is the one to doubt (HX-34).
Tests: `tests/test_hx40_editor.py`.

## HX-41 | The ⋯ menu and the notices

- **The menu** had up to fifteen lines in the order they were built. It has now five groups, each
  line with its icon: this conversation; where it goes on; asking apart; how it is read; deleting.
  "Continue in" names its ways as the details card does. "Delete" says what it deletes.
- **Notices** ("Copied", "Undo"...) come out under the header of the chat. They used to cover the
  message box and its buttons, on a phone the whole row. The other pages keep them at the bottom.

Test: the menu's walk in `tests/test_accessibility.py`; `tests/test_hx41_menu_browser.py`.

## HX-42 | Diagrams in the answers

A ` ```mermaid ` block of an answer is drawn, in a chat and in a debate, with the colours of the
theme. "Code" turns it back, a press on it opens it larger, and "Copy" copies its text.

- It is drawn when its block is closed and near the screen; until then, and when the text is not a
  diagram, the code is what is seen. A wide one scrolls before its letters are too small.
- **The text is an agent's, so Huo never puts Mermaid's drawing in its page.** `/diagram-frame` is a
  frame without origin whose policy allows Huo's two scripts and nothing else (`static/diagram-frame.js`);
  what comes back is shown as an image (`static/diagram.js`), which runs and loads nothing. A diagram
  cannot change Mermaid's safe settings with a directive.
- Mermaid is 2.7 MB in the repository, 0.9 MB as it travels, and only a page with a diagram asks
  for it ([dependencies.md](dependencies.md)).

Tests: `tests/test_hx42_diagrams.py`, with a diagram that tries to run and to call out.

## HX-43 | The queue on a phone

A queued task took two more lines on a phone: one for "Priority · normal" and one for the handle.
The handle is now beside the task, and only a high or a low priority is written, on every screen.
Three tasks fit where one and a half did. In a task's page the three folds at the end look the same.

## HX-44 | A copy that prepares itself

A new copy (HX-39) has no dependencies. A project command (HX-38) can be marked "Run it when a copy is
made", as T3 Code's scripts for a new worktree: `npm install` then starts in each new copy, in a
terminal of its own that a notice opens. The agent does not wait for it.

- The server starts it when it makes the copy, only with terminals on, and only lines he wrote.
- Deleting a copy with a terminal open is no longer refused: the question says, at once, that the
  terminal would be closed and what work would be lost. An agent at work still stops it.

Tests: `tests/test_hx44_prepare.py`.

## HX-45 | Reading and writing

Small things T3 Code has and one misses at once (`static/chat-hands.js`):

- **Selecting in an answer**, with a mouse, brings up "Quote", "Ask aside" (with the selection in the
  question) and "Read". On a phone the system has its own menu, and "Quote" under the answer stays.
- **Typing or pasting anywhere** in the chat goes to the message box. Not from another field, a menu, a
  dialog, the terminal or the web view.
- **↑ in the empty box** brings back what he sent before in this conversation, ↓ the way back. Once he
  changes the text, the arrows move in it.
- **Read aloud**, under each answer: without its code, in the language of the text, with a voice of the
  device. The browser's online voices send the text to their maker, so they are never used; with no
  other voice for that language, it says so.

No voice was heard: the test browser has none (HX-34). Tests: `tests/test_hx45_hands_browser.py`.

## HX-46 | The marks of a long conversation

On a PC, from four of his messages on, each has a small mark at the left edge, as in T3 Code
(`static/chat-marks.js`). Passing over one shows how it begins and how it was answered; pressing it
goes there. The longer mark is the one he is reading under. With the keyboard they are one stop, with
the arrows inside. Without room beside the text (a narrow window, the details card open) there are none.

Test: `tests/test_hx46_marks_browser.py`.

## HX-47 | A task in two lines

In /tasks each task was three lines with its state in the middle of the text. Now it is as a conversation
in the chat's list: the state in a column of its own, the title and when it was, and under them one quiet
line with what it says, the repository, the agent, the model and the time. A long message takes a line for
itself and is cut. The markup is the same (`tasks.html`); the change is in `pages-frame.css`.
A queued task says "starts tomorrow at 06:28" and not the whole date (`next_step.soon`, filter `soon`).

Tests: `tests/test_task_rows_browser.py`, `tests/test_next_step.py`.

## HX-48 | The machines page in rows

It was one box for each setting, of three widths. Now, as T3 Code's settings: groups with a name ("This
computer", "Access and security", "Notices", "Upkeep"), each a box of rows with what the setting is and does
at the left and its control at the right (`machines.html`, `.set-row` in `machines.css`). A switch, and the days
beside it, are saved when they change; without scripts each keeps its Save. The forms, their addresses and
the anchors (`#keep-awake`, `#notify`...) are the same. The guard's row is with the other access settings; what
it refused is still an alert at the top. The numbers of a machine are in one line when they fit.

Tests: `tests/test_worktree_cleanup_browser.py`.

## HX-49 | A task's page is the page

The whole task was a box with more boxes inside. Now the page itself is the task (`article.detail[data-task-id]`
in `pages-frame.css`): its title, the next step, what the agent said, and the long parts (timeline, the run
again, details) as rows of one box. "Next for you" is beside "← Tasks" on a PC. When the page already has a next
step, "Mark as done" is no longer a second filled button.

Tests: those of the task page; `test_gn155_snooze.py` for "Next for you".

## HX-50 | A new task is written as a message

The form was a box with another box inside. What to do is now one box, as the chat's: the title and under it
the rest (`.task-compose`, `task_new.html`). The repository is above it, with "Reuse a recent task" beside.
Under it, who does it: each agent with its logo, and in one line the model, the effort and the priority. The
fields, their names and the scripts are the same; the labels are there for a screen reader and as hints.

Tests: those of the form (`test_gn121_new_task_browser.py`, `test_drafts_browser.py`, `test_ao15_race_browser.py`).

## HX-51 | A project's page is the page

As HX-49 for a task: the box around everything is gone (`.project-detail` in `pages-frame.css`), so the map has all
the width and a phone does not lose its margins twice. "Your turn" and "Right now" are rows of one box, and so are
the tasks that come after the next one. The markup is the same.

## TC-17 | The team's history

`/townhall/history` (from "Search it" in Town Hall): the debates and the orchestrated objectives in one list, newest
first, by what, project, agent, result and days, and by text. The text is looked for in the question, the result, the
next steps and what each one said, without accents; an objective, by its goal. It is a plain form: an address is a
search, and it works without scripts. A value it does not know is no filter.

- `team_history.py` only reads the two stores. A folder Huo no longer has keeps its own name.
- **Which tasks came out of a debate** is remembered from now on (`debate_tasks`): "Turn into a task" sends it, the
  history and the debate list them with their state, and the task links back. Either one may go first.
- An objective is read by replaying its journal, so a search looks at the 500 newest.

It also mends `chat_history.around` (HX-36): a mark in the middle of a line took the space after it.

Tests: `tests/test_tc17_team_history.py`.

## HX-146 | Long debates are not cut

Town Hall moved to `67a9a400`. Answers have 10 minutes by default and a debate has no limit of its own unless Marco
writes one ([why](townhall.md#long-debates-hx-146-2026-12-31)). `ActiveTownHall.begin(config)` asks Town Hall's
`longest_run` for the latest end, `clamp_debate_limit` reads the form (empty or 0 = no limit), and contained colleagues
declare `max_prompt_chars`. `HostEvidenceReader` marks what it cuts, and the lead's amendment no longer carries the plan
twice, because Town Hall shows it whole. The [HX-147 live check](townhall.md#hx-147-live-check) passed on
2026-12-31 with Codex and OpenCode. A separate simulated turn crossed the old 120-second limit.
Tests: `tests/test_tc14_time_limits.py`, `tests/test_hu08_containment.py`, `tests/test_hu09_publication.py`.

## TC-14 | How long a debate can take

HX-146 changed the numbers: no round starts after the limit, and up to two more turns can follow it.


"Total limit" was not the total: it closes the debate, and the moderator's synthesis is one more turn with its own limit
(`engine.py` gives it the whole turn even when the debate used all its time). The field is now "Debate limit", both forms
say what the two limits add up to (`[data-th-limits]`, kept up to date by `townhall.js`), and a debate under way says
until when it debates and by when the synthesis ends at the latest. Those two hours are of the run (`ActiveTownHall`), so
one continued after an interruption counts from there. The bound is checked against the engine itself with a clock of our
own. Tests: `tests/test_tc14_time_limits.py`.

## HX-52 | Recurring tasks

`/tasks/recurring`: each template is a row of one box with its switch (a form's button with `role="switch"`, so it works
without scripts); the form is written as a new task (HX-50) and waits folded once there is a template; the days are
buttons in one row; choosing OpenCode or a CLI shows only its own models (CSS `:has`); and the rules are behind "How they
work". Nothing changes in when they run. Test: `tests/test_hx52_recurring_page.py`.

## GN-238 | The same form sent twice

T3 Code's C3, for the forms that start work: a new task, a debate and an objective (`routes/once.py`). Each page's form
carries a mark; a second post with the same mark and the same content waits for the first and goes where that one went,
with a line that says it was already sent. The same page with anything changed is another send, and a refused one is not
kept. What was made is remembered for two days (`sent_forms`), so it also covers a restart in between.

A new form that starts work takes `@once.post(router, path)` and a hidden `once` field. Merging is not here: GitHub
already refuses to merge twice. Tests: `tests/test_gn238_sent_once.py`.

## HX-53 | What a message can bring

- `@` in the box also lists his other conversations (what was said goes as a document, the message names it by its title) and his
  other folders (their path); `#` lists the open pull requests of the chosen folder's repository and writes number, title and link.
  With no pull request the menu says nothing, because `#` also starts a heading. `baton/chat_mentions.py`; `GET /api/workbench/mentions`,
  `GET /api/workbench/pulls`, `GET /api/chat-threads/{id}/document`; `composer-menu.js`.
- A document keeps the first request and the end of a long conversation and says how many messages are left out. Cards, tools and
  reasoning are not in it. It is a photograph: what is said there later does not arrive.
- Files dropped anywhere on the chat are attached; so is a conversation dragged from the list, and one whose link is pasted in an empty
  box (`createAttachments` in `chat-common.js`, `window.HuoAttach`). Only links of this same Huo count.
- Tests: `tests/test_hx53_mentions.py`.

## HX-54 | Pictures and files of a message

- What goes with a message stays with it. `chat_messages.files` holds a JSON list (`at` = `<chat>/<name>` under `<data>/chat-uploads/`, name,
  kind, size), events of type `user` carry `files`, and the page draws them above the text (`attachments.renderSent`). Closing the agent no
  longer deletes them; deleting the conversation does, unless a fork still shows them (`chat_files.forget`).
- An agent takes any file: what is not text (or is too long) is uploaded raw to `POST /api/chat-files` with its progress, waits in
  `chat-uploads/held/<token>` (a day at most) and moves beside the others when the message goes. 50 MB a file, 10 files, 10 pictures.
  `GET /api/chat-files/{chat}/{name}` serves pictures as pictures, documents as plain text and everything else as a download, always sandboxed.
- `static/viewer.js` is the one picture viewer (it replaced `lightbox.js`): wheel, pinch, double click, arrows, copy, download, and marks
  (pen, arrow, box, text). It opens `.shot`, `.md-shot`, `.wb-image` and `[data-lightbox-src]`; `m.viewer()` puts it in a page.
- `![alt](path)` in an answer shows a picture of the chat's folder (`workbench.named` reads the path as agents write it). One from the web
  stays a link: loading it would tell its server that the answer was read.
- Tests: `tests/test_hx54_pictures.py`.

## HX-55 | What an answer names can be used

- A file or folder of the chat's folder named in an answer (in `code`, as a link, in the head of a diff) or in the terminal's output opens in
  the side panel, at its line. The page asks for all the names of a moment at once (`GET /api/workbench/said`); only what exists is
  underlined. `Names.said` takes paths as agents write them, `file.py:42`, `#L42`, `(42,7)`, and a bare name when one file only has it.
  Ctrl+click opens it in the editor on this computer.
- "To the terminal" on a shell block writes the command without pressing Enter. Several lines go in as one text where the shell takes them so
  (`bracketedPasteMode`); elsewhere each one would run, so the button asks first. It uses a terminal that is not one of his named commands.
- The corner of a table copies it for a spreadsheet or a document (HTML and tabs), as Markdown, or downloads a CSV (";" and a BOM in
  Spanish, for Excel).
- `static/menu.js` (`HuoMenu.open`) is the small menu for scripts from now on.
- Tests: `tests/test_hx55_named_files.py`.

## HX-56 | The panel shows, edits and gives away files

- A file opens as it is best seen: Markdown (with its header, diagrams, pictures and links from where the file is), a page in a closed frame,
  CSV and spreadsheets as tables, notebooks with their outputs, the words of docx, pptx, odt and epub, what a zip holds, PDF, sound and
  video. The eye goes back to the text; it is remembered. `baton/file_views.py` reads them with limits; `static/workbench-views.js` draws.
- `static/frame.js` (`HuoFrame.make`) shows a page written by somebody else: `sandbox="allow-scripts"`, its own policy first, no network.
- Code and changes have the chat's colours (`paintLines`, `paintRows`). `code-colour.js` no longer ends a text or a comment of several lines
  at its first line.
- The pencil edits a UTF-8 file up to 2 MB: `POST /api/workbench/file` saves only over the version he saw (`mark`, its sha256), keeps CRLF,
  BOM and permissions, and never a file with keys. If somebody else wrote it meanwhile his text stays and he decides.
- A comment can take several lines: drag over the numbers, Shift+click, or its + and −.
- Changes can hide the ones in spaces (`spaces=false`, git's `-w`). Any file downloads (`GET /api/workbench/raw?download=1`). A tab has a menu:
  close others, those on the right, open the last closed one again.
- Tests: `tests/test_hx56_file_views.py`.

## HX-57 | A model names each conversation

- When the first answer of a conversation ends, one of his models for short texts writes a name of a few words (`baton/chat_titles.py`): the
  agent that is already there goes first, then the small ones, three tries, his quota floor. A chat with a local model is only read by a local
  model, and only when he asks. `chat_threads.title_by` says who wrote a name ("" its first message, `model`, `owner`, `given`); one of his
  is never changed by itself. "Another name" in both menus asks again (`POST /api/chat-threads/{id}/name`).
- Renaming no longer moves a conversation to the top of the list.
- `baton/own_settings.py`: one list for his small choices (a switch, one of a few, a number), kept in `meta`, drawn by `own_row` on /machines
  and saved by `POST /machines/own`. A new one is a line there, its texts and nothing else.
- The shared stream says `chats` when something the list shows has changed, on any device, and the list follows at once.
- Tests: `tests/test_hx57_chat_names.py`.

## HX-58 | The list of conversations does what T3 Code's does

- **Put off:** `chat_threads.snoozed_until`. One put off leaves the list (`list_threads(snoozed=False)`), shows behind "Put off N", and comes back first when its time ends (`back`), marked until he opens it. Writing in it, or a turn of its own, brings it back. A search finds it anyway.
- **Several at once:** "Select", or Shift+click for a range; a bar archives, puts off, marks unread or deletes, each with one Undo. Ctrl+Z takes back the last thing put away while its Undo is there.
- **States:** a question of the agent, a usage limit, a draft in this browser and "Back" have their word where the time goes; a goal at work says its turn.
- **By project:** one line per conversation; the header has a new chat, "keep first" (kept on the server, `POST /api/chat-projects`), "only this", and archive all. A header folded still says that something in it waits.
- **Glance:** resting the pointer on a row shows how it ends, its folder, branch, model and pull requests (`GET /api/chat-threads/{id}/card`), in plain words.
- **The last ones:** Alt and the key to the left of 1 (`chat-recent.js`), as Alt+Tab. The list's width is dragged, or changed with the arrows on its edge.
- **Old ones archived by themselves:** `chat_tidy` on Computers, off unless he chooses 14, 30 or 90 days; pinned, put off and working ones stay.

Two mistakes found on the way: the page of the chat never loaded `workspace-events.js`, so HX-57's change was only seen each minute; and a message saved while a name arrived wrote the old name back (`title` is now only set when it is empty).

## HX-59 | Huo's own notices, on each device

Read [own-notices.md](own-notices.md). `Notifier.push` is a third channel; `send_async(own=…)` says it otherwise, or `False` for none. `notify_unseen` is the approval told at once. Anything new that tells him something passes by `Notifier`, never by `WebPush` alone, so that his mutes and quiet hours hold.

## HX-60 | Writing: kept for later, into the turn, another at once, suggested, and a key noticed

- **Kept for later:** Ctrl+S (or `/keep`) puts what is in the box, with its pictures and files, in `chat_stash`; Ctrl+S on an empty box, the chip or `/kept` lists them. On the server, so the phone and the PC share them. An upload waits as long as its message (`chat_files.tidy(keep=…)`).
- **While an agent works:** `chat_busy` on Computers says what Enter does: wait (as before) or go into the turn. Ctrl+Enter does the opposite. "Into the turn" (`queue_steer`) never cuts it: an agent that cannot take it leaves the message waiting; "Now" on a waiting one still interrupts, as before.
- **Send and start another:** Alt+Enter. "New" used to end the agent of the conversation on the screen even in the middle of a turn; one at work now goes on, as in the list.
- **A suggested message:** `chat_suggest`, off by default as it uses quota. Asked only when an answer ends in a page he is looking at with an empty box. Tab or a press takes it, Escape or writing drops it. A local conversation is only read by a local model.
- **A key in the box** is noticed on the page (nothing is sent to look at it), before it goes. He takes it out or leaves it.
- **Links:** can name the model and an existing conversation; a draft there is never replaced without asking; invisible characters (zero width, direction, tags) are taken out and counted. "Copy as a link" makes one.
- Holding the send button on a phone, or its right click, opens all of it.

Left out: storing a noticed key to hand it to the agent (a store of secrets is another piece of work and another risk).

## HX-61 | Subagents, each apart

**What he gets.** When Claude or Codex sends subagents, each one is a row in the conversation with its name, what it is
doing now, its steps and its time. While any works there is a strip above the box ("2 subagents working"); it, or a row,
opens the panel tab *Subagents*: the list, and inside one what it was asked, everything it says and does, and its answer.
Stop is on each. An approval says which subagent asks. A subagent in the background goes on after the turn ends, the
conversation stays "working" in the list and is not closed for being idle, and when it finishes the agent answers by itself.

**How.** `baton/chat_helpers.py` (`Helpers`, a mixin of both live chats) keeps `helpers` with their own log, outside the
events of the conversation; when one ends it is saved in the table `chat_helpers`, which goes with the conversation.
Claude: `forwardSubagentText` in `initialize`, messages with `parent_tool_use_id`, `task_started/progress/notification`,
`stop_task`. Codex: the child threads of `collabAgentToolCall`/`spawn_agent`, `turn/interrupt` to stop. A child's
`turn/completed` does not end the conversation's turn. The page asks for the progress every 2 s only while one works and
the tab or the strip shows it: `GET /api/chat-threads/{tid}/helpers`, `/{id}?after=N`, `POST …/stop`.

**Kept on purpose.** Stop (Esc) of the turn stops its subagents too. A subagent's words are no longer mixed into the
answer, so what a card or a notice reads as "the last answer" is the conversation's own. At most 60 per conversation, and
400 steps or 200,000 characters of log each; the rest says it was cut.

**Also.** On a phone the buttons of a short message are in one row, the model's name is read before its effort, and the
working line leaves out the keys.

## HX-73 | Usage by period, with its own history and what it would cost by API

Read [usage.md](usage.md). The logs are read behind, only what is new, into `usage_hours`; the page and `baton usage` read from there, never from the logs.

- **Nothing twice:** each answer has a key and the last 40 days are kept one by one. A reader for another agent gives `Answer`s with a key that is the same in every copy of the log.
- **Prices:** only in `usage_prices.py`, each with its maker's page and the day it was read; a model that could not be confirmed there has none. His own (`usage_prices` table) wins. A price that changes goes in with `since`, beside the old one.
- **The page:** all it shows is in the address (`period`, `by`, `agent`, `model`); `usage.js` asks for the new address and changes `#usage`. Each press replaces the entry of the browser's history, so Back and Escape leave the page.
- **His choices:** how long it is kept is `usage_keep` (Computers); models left out and prices are for every device; "left" or "used" is per device (`huo-limits-as`) and the chip of a chat follows it.
- **Fixed on the way:** a Codex session taken up again with lower totals counted all of them a second time, and so did a fork; archived Codex sessions were not read. What a fork, a rewound session and `token_usage_record` look like comes from T3 Code's reader, not from a real log of his: compare the first totals on his PC.
- **Left out:** mapping one model to another (his own price does it), the premium for fast modes (Huo has none), several computers, asking leave to read each agent's logs, and the dialog of one model (its name filters the page by it).
- Tests: `tests/test_hx73_usage.py`.

## HX-72 | Search inside the files of a project

Read ["Search in files" in workbench.md](workbench.md#search-in-files-hx-72). A tab of the panel (Ctrl+Shift+F, "/search", Files, Ctrl+K with the words) with
match case, whole word, expression, and where to look; results by file, a press opens the line, @ adds it to the message.

- `text_search.py` asks `git grep` in a repository and `text_grep.py` anywhere else, or where git has no PCRE. Both print the same records, with git's own
  colour around each match, so the marks are the engine's and an expression of his is never run in Huo's process. 15 s, 500 lines, 100 a file, 2 at once.
- `request.is_disconnected()` never answers yes behind the app's `@app.middleware("http")`: a route that is not a stream waits for `receive()` (`_left`).
- A file opened at a line past where it is cut now asks for the whole of it.
- T3 Code searches in a dialog over the page; here it is a tab, because the panel is where files open and the list is wanted again. It keeps an index of
  the project in memory (fff) and falls back on git: Huo only asks git. Not brought: `.ignore` files, and an invalid expression searched as plain text.
- Tests: `tests/test_hx72_search_in_files.py`.

## HX-71 | Terminal: search, split, keys, shell

Read ["The terminal" in workbench.md](workbench.md#the-terminal-hx-23-hx-71). Several together (side by side or stacked, up to four, an edge to drag, kept on the device), find,
clear, a name, the size of the letters, a question before several lines run, the shell, and Alt, Paste, Home, End and pages in the phone's row.

- `workbench-screen.js` is one terminal and `workbench-terminal.js` the tabs, the groups and the drawer. A group is `{ids, dir, sizes}` in `huo-terminal-groups`,
  by folder; under 600 px each terminal has the whole space and the groups wait.
- One stream for all the terminals of a page: `GET /api/terminals/events?of=<id>:<from>,…` replaced `/{id}/events`. The cursor names each one's place.
- The search is `@xterm/addon-search` 0.16.0, of the same release as xterm.js 6.0.0; its marks need `allowProposedApi`.
- Shells: `terminals.shells()`; the page sends an id and gets 404 for anything else. Choosing one makes it the one of "+". Saved commands keep the usual one.
- Not T3 Code's keys: Ctrl+Alt+[ writes "[" on his keyboard and Ctrl+D ends a session. A browser keeps Ctrl+N and Ctrl+W for itself.
- Left out: what was printed does not outlive a restart of Huo (its shell does not either); links opened by a command going to the web view is Linux only in
  T3 Code; the family of the letters goes with the settings page (HX-75).
- Not tried on Windows: Git Bash in ConPTY, and "Clear" in cmd (`cls`, only when nothing runs in it).
- Tests: `tests/test_hx71_terminal_split.py`.

## HX-86 | What he attaches reaches an agent in its container

Confirm and All permissions run in Docker with only the folder mounted, but a message said "[Attached image: C:\…\chat-uploads\…]", a path that does not exist in there. The agent could not open anything he attached. Nobody had seen it because "On this computer" worked.

- **Mounted:** the folder of this start of the agent (made before the container, empty) and those of the files of its earlier messages, at most 20, each at `/uploads/<chat>`, read-only (`sandbox._uploads_args`). Never the whole `chat-uploads`: other conversations stay out.
- **Named:** `chat_documents.seen_path(chat, path)` is the only way to write a file's path for an agent. Use it for anything new that hands a file over. `own_upload(chat, path)` is the same the other way: reading it back asks nothing.
- **An empty folder** goes when the conversation's agent closes.
- Not tried with a real Docker here: the arguments are tested, and the paths with the fake agent.

## HX-62 | What a conversation asks him

Read [confirm-on-host.md](confirm-on-host.md), its last section, before touching this: it is a safeguard.

- **One place:** `chat_rules.Asks`, a mixin of the three live chats. An agent's request becomes an `Ask` (`_ask_of` in each chat); `goes_on(ask)` says whether it waits for him, `offers(ask)` what its card can offer. A kind of request nobody described is `ASK`, which always asks.
- **`ordinary_file`** decides what "editing" covers. A new agent must hand over **all** the files of a change, or none.
- **`PROGRAMS`** is a list on purpose: a program that is not there can only be allowed as that exact command. A compound command never matches.
- **`auto`:** `set_permission_mode` for Claude (if its answer names another mode, nothing changes and it says so); for Codex it goes in each `turn/start`, and going back is sent too because Codex keeps it. In the container Codex has no sandbox of its own, so there is nothing its reviewer would see: not offered.
- **Kept** in `chat_threads.asks` with the place it was allowed in; new conversations start with `chat_asks` (Computers).
- **On the page:** `static/chat-asks.js` (the menu), `ruleText` and the third row of the card in `chat-common.js`; keys 3 to 5; Shift+Tab goes round.
- **Answers with files:** saved like a message's (`_save_attached`) and named with `seen_path`.
- Left out: "always allow in this project" (it is per conversation), and showing Codex's reviewer's reasons.
- Not tried with the real Claude Code and Codex from here; the messages come from the types of its SDK (0.3.355) and T3 Code's schema.

## HX-74 | Agents: version, update, on or off, models, what is first, speed

The chat did not offer Opus 5.6 because Claude Code had gone a month without an update and nothing said so. Read
[machines.md](machines.md#agents-hx-74) for how each one is updated.

- **Told where it matters:** the list of models of the chat has a line when its agent has a newer version, with Update; it goes away for
  that version. When the update ends, an open list has the new models without a reload (`renewModels` in `agents-chat.js`).
- **Update:** fixed orders in `agent_updates.plan`, one at a time, only when he presses it. `Runner.agent_held` keeps that agent's queue
  waiting and `AgentChats.updating` refuses a new chat on this computer meanwhile. Before npm, `held_open` looks for a program of that
  installation: on his PC something else keeps Codex's `codex.exe` open, and npm would leave it half installed. It names it and stops.
- **On or off:** `agents_available` says "turned off", so every picker and new task follows. A conversation it already has goes on.
- **Models:** favourites are a group of their own at the top; a hidden one still shows where it is in use; one of his own takes the
  same shape as the lists. Pickers use `ctx.offered`, checks `ctx.catalog_fn`.
- **What is first:** a model for new chats, one for new tasks, and one for when the quota runs out. That one goes first on the limit card
  and takes the place of the other two while their agent has none, saying so. Nothing under way changes agent.
- **Speed:** Claude's `fastMode` (`apply_flag_settings`) and Codex's `serviceTier` (`turn/start`), only for models whose CLI lists it, for
  one conversation, off until he says, and off again when it is reopened.

Left out: updates by themselves (he said no); `winget upgrade` from the page (it accepts terms in his name and could not be tried);
the order of models by hand; speed in tasks. The CLI inside the containers' image is another one and is not updated here.
Not seen on Windows yet: npm by `npm-cli.js`, `held_open` on real processes, `agy update` where winget put it, both speeds live.

Tests: `tests/test_hx74_agents.py`.

## HX-76 | A chat goes on after a restart, after a usage limit, and compacts by itself

**Before.** An update did not wait for chats: it cut the turn, lost what the agent had said in it, the messages
waiting and a goal. An answer that ended with no page open was saved only when a page asked for it. An agent
closes after half an hour of silence, and the next message failed the first time.

**Now.** `chat_kept.Keeper` saves each answer when its turn ends and keeps one row per chat at work
(`chat_midway`). An update waits for chats. After any stop, the chat opens again with its session, folder,
permissions, queue and goal, and an open page follows it. When it cannot, it says why, with "Go on".
`/restart` ends an agent by hand. Off at first, in Machines: go on after a limit, compact from a share of
the context, compact before the cache goes cold.

**Decided alone.** It uses the switch the interrupted tasks already had (on). Twice in half an hour at most.
The agent is told in English to check whether its last step already happened.

**Not tried.** A real Claude Code or Codex across a restart of the real Huo, nor Windows.

Details: [chat-goes-on.md](chat-goes-on.md).

## HX-66 | Pull requests and issues of every repository

Read [pull-requests.md](pull-requests.md): what it does, the rules it keeps, what it asks of GitHub and the permissions of a token.

- `pulls.py` reads (GraphQL, one question each) and changes (REST, GraphQL where REST has none); `static/pulls.js` is one view, mounted by the
  page and by the panel, that reuses the panel's file card (`fileCard(..., drawn)`, `box._comment`) and the chat's Markdown.
- **Time instead of ETag:** GraphQL has none, and the REST answers would be some 12 reads for one pull request. Kept 45 s (a list) and 15 s (one).
- **Never over a rule:** `merging()` decides from `mergeStateStatus` and `_do_merge` reads it again. A REST merge by an owner would skip a protection in silence.
- **Outside text:** `readable()` for the page, `as_document()` for an agent; a task from an issue in which somebody else wrote is `untrusted`, like the inbox.
- A link that fills the chat's box now makes it grow: it was filled before the box listened.
- **Not tried against the real GitHub:** the questions were checked against its published schema and the tests use a GitHub in memory. Look first
  at a pull request with checks on his PC, with his `gh` login.
- **Left out:** see the end of its page. Watching one from a chat and opening one in a copy are HX-67.
- Tests: `tests/test_hx66_pulls.py`.

## HX-67 | Watch a pull request from a chat; open one in its own copy

Read "Following one from a chat" and "Opening one in a copy of its own" in [pull-requests.md](pull-requests.md).

- `pull_watch.news()` compares a pull request with what the conversation knows; `routes/pull_watch.py` looks from the minute's tick, on the server's loop, and saves
  before it writes, so a stop in the middle loses a card and never repeats one. A card is a `system` line (`pull-news`, JSON) only the server writes.
- **The agent is told nothing by default.** With his switch, `for_agent()` says what may start it: never a fork's pull request, never the words of somebody without a
  place in the repository, 10 messages each time. It goes with what the conversation allows, so in All permissions it pushes without asking.
- `chat_resend.resume()` opens a closed conversation on its session; it was inside the send at reset, which uses it too.
- **A copy on a pull request:** `chat_copies.create(..., pull=)`. His commands for a new copy (HX-44) do not start in it. From a fork, `_leave_out` keeps the files that
  give orders to an agent off the disk where the fork changed them: Claude Code would run the hooks of a committed `.claude/settings.local.json` at its first message.
- The list of conversations closed any open menu of the page when it drew itself again; now only its own (`HuoMenu.close(within)`).
- **Not tried:** the real GitHub, and Windows (the sparse checkout and the fetch with his login). Look first at a copy of a pull request of his.
- **Left out:** following by itself the pull request a chat opens, more than one for each chat, and webhooks (Huo asks; GitHub cannot reach his PC).
- Tests: `tests/test_hx67_watch_pull.py`.

## HX-65 | Branches, commits, any earlier turn and another base

Read ["Branches, commits and turns" in workbench.md](workbench.md#branches-commits-and-turns-hx-65).

- **One list of branches** (`static/branches.js`, `HuoBranches.open(button, …)`): any button with `data-branches` opens it, and with `pick` it only
  chooses (where a copy starts, what to compare with). When the folder's branch changes, here or by the agent, `huo:branch` tells the page.
- **`baton/branches.py`** does the git: `every`, `switch`, `create`, `delete`, `commits`, `commit`, `against`. A new write goes through
  `git_actions.Actions.alone()`, which has the checks of a commit. A branch of the list is always named in full (`refs/heads/…`).
- **A switch never forces**, and `--no-overwrite-ignore` is there on purpose: git replaces an ignored file (a `.env`) without a word. The route
  also refuses with an agent at work in the folder, and in the folder Huo runs from (`own_home`). `ways` in a refusal are the buttons it offers.
- **Changes** takes `scope` and `at` (`Compared` in `routes/workbench.py`): `turn` + a turn's id, `commit` + an ID, `branch` + the other side,
  with `exact` and `committed`. `Checkpoints.pair()` and `listed()` give the turns; going back is HX-22's own question (`HuoRewind`).
- **Fixed on the way:** while a turn ran, a file git does not follow yet showed as deleted and new (`workbench._known`).
- Left out: checking out a pull request from the list (HX-67), deleting a branch on GitHub (HX-66), tidying squash-merged branches (their commits are
  not in the main one, so nothing says they are safe), names with a prefix of his (done in HX-68), and commits by file.
- Not tried on Windows: a switch with a file open in another program, and a big repository with Git LFS (900 s at most).
- Tests: `tests/test_hx65_branches.py`.

## HX-75 | One settings page with search: language, type and widths, logs, processes, charts, storage

- `/settings` is a page of its own (`baton/routes/settings.py`, `templates/settings.html`, `static/settings.js`, `settings.css`) with nine
  sections, a search box and one section at a time; `/machines` keeps the alerts and the computers, with the last 24 hours of each. An old
  address (`/machines#self-update`) is sent to the same row by `machines.js`. The forms keep their addresses under `/machines/…`.
- A new row goes in `_ROWS` of `routes/settings.py` too (Ctrl+K reads it; a test checks that every one is on the page). One of `own_settings`
  is added there by itself.
- `ctx.speak(lang)` changes the language of all that is running: it replaces the words inside the same dictionaries. Whoever is built with
  `strings(...)` or `lang=` and lives as long as the app has to be in its list in `web.py`.
- Sizes, widths and letters are of each device: `baton-type` in `localStorage`, `data-type-…` on `<html>` (`base.html` before the first
  paint, `theme.js` to change it, `style.css` for what each does). In the chat use the `--fs-…` steps and `--chat-w`, never a size of its own.
- `baton/diagnostics.py`: the log (hidden keys, and the search looks only into what is shown), the programs Huo opened and whose they are,
  the disk by parts, `VACUUM`, what the last updates brought, the licences and the charts.

## HX-81 | Change the shortcuts; F6 between areas; the missing keys

- `baton/keys.py` is the one list of shortcuts and `ctx.shortcuts` what the owner changed. **A script never compares `event.key` for a shortcut:
  it asks `HuoKey.is(event, "name")`** (`static/keys.js`, on every page). `docs/shortcuts.md` says how to add one.
- `static/chat-keys.js` has the actions of the chat by name; `keys.js` the ones of every page (F6, settings, usage, Paper or Night).
- `window.HuoRow` has the actions of the open conversation (pin, archive, rename, link), set when the list draws it.
- `data-key-title="terminal"` on a button writes its shortcut in its title; `data-key-text` writes only the keys.
- The setting `chat_enter`: with "line", Enter starts a line and Ctrl+Enter sends.

## HX-77 | Phones: pair with a QR, list and close sessions, how to reach this computer

- A session cookie is `v4.<gen>.<first>.<exp>.<device>.<nonce>.<sig>`. **Ask `ctx.read_session(request)`, never `read_session_token` alone**: it also
  refuses the devices that were signed out (`baton/devices.py`) and notes their last use.
- To sign a browser in use `routes/auth.sign_in`, which puts it on the list too.
- `/pair` is public like `/login`, with the same limit; its page needs `Referrer-Policy: same-origin`, because with `no-referrer` a browser
  sends `Origin: null` in the form and `check_origin` refuses it.
- `baton/reach.py` asks the `tailscale` program at most once a minute; tests replace `reach.program`.
- `baton/qr.py` draws any short text (`qr.svg(text, label)`), up to 213 bytes.

## HX-63 | Visuals an agent draws, in a closed frame; formulas

Read [visuals.md](visuals.md): the mark, the wall around a page, what is a formula and what was left out.

- **A mark in the answer** (```` ```html visual <title> ````), not a tool as in T3 Code: nothing new can call into Huo, and it works with every agent.
  `AgentChats.chat_hint` is the one place that says what Huo adds to an agent's instructions; `chat.hint` is what that chat got.
- **`HuoFrame.make` is the one way to show a page somebody else wrote.** It is two frames now. The HTML view of HX-56 was one, and a page in it could
  send itself to another address with what it knew. A test that looks inside goes through both (`frame_locator("iframe")` twice).
- `drawMd(body, text, live)`: `live` says more is coming, so a block without its end is a quiet place and not a cut one. `huo:grew` tells the
  scroller that a drawing got its height.
- **`<huo-math>`** draws itself wherever it is put, by the page (`HuoMaths`) or the server (`maths.enable(md)`). The two have the same rules on purpose: change both, and
  the list in the test.
- **Not solved:** on a phone a visual that never ends stops the page until the browser closes it; after the reload it waits for him. On a computer it does not.
- **Not tried:** a real agent writing one, real Android and iPhone, Firefox and Safari (whether they stop a page from leaving its frame was read, not run).
- Learn's widgets keep their single frame and still have the hole above; they come from his own repository.
- Tests: `tests/test_hx63_visuals.py`.

## HX-70 | Web view: point at an element, forward, console, sizes, light and dark, recent; an agent can drive it

Read ["A page of the PC"](workbench.md#a-page-of-the-pc-hx-24-hx-70), above all its Safety, before touching this.

- **Where it goes:** `web_view.outside(url, …, held)` is the one list. He opens any site (never Huo's own port); with an agent on it (`held`), only this
  computer's addresses. `Fetch.requestPaused` asks it for each document of the page, so links, redirects and forms pass by it too; a popup is closed and
  opened here. A page out of the back/forward cache asks nothing, so `Page.frameNavigated` looks again and takes the page from the agent.
- **Pointing:** `web-inside.js` runs in an isolated world (`Page.inside(name, …)`), `workbench-web-pick.js` draws over the picture and cuts it there.
  Coordinates are always those of what is seen; `zoomed()` turns them into the page's for a press (a page wider than a phone was pressed in the wrong place before).
- **A note** is `HuoAttach.addNote({kind, text, title, about, image, block})` on both chats. `attachments.words(typed)` is the message with its notes, and
  `list()` has their pictures: use both wherever a message is taken from the box. `BC.foldNotes` draws the blocks folded in what was sent.
- **What a page says** goes through `web_log.tidy` or `one_line`, always. While he types in a password field `PageLog.typing` keeps its value in memory to hide it.
- **Errors:** `why()` turns Chromium's code into one of nine; a new one is a pattern there and its two texts (`wb_web_t_…`, `wb_web_d_…`).
- **The agent** (`web_agent.py`): a `Driver` joins one page and one live chat. `ClaudeChat.give_web` adds the tools with `mcp_set_servers` and
  answers `mcp_message` from its own pipe; `take()` ends it from the page, the chat or the browser. Tried with Claude Code 2.1.331 against a pretend API, not with a model.
- **Decided alone:** with an agent, only this computer's addresses; the permission is for one page and is not kept; recent
  addresses stay on each device and without what looks like a key.
- **Left out:** the agent for Codex, OpenCode, Gemini and any container (see the page: they need a door into Huo, HX-69 or HX-78); drawing on the page and
  changing its styles; recording; profiles that keep a session; several pages at once; the floating view.
- **Not tried:** Edge on Windows, and a real phone (its keyboard under the box where he writes).
- Tests: `tests/test_hx70_web_view.py`.

## HX-83 | Reading aloud with a bar, starting over in a conversation, answers as files

Read [reading-aloud.md](reading-aloud.md) before touching any of it.

- **A mistake found on the way:** a Gemini or OpenCode conversation taken up again after closing had lost all it knew, and nothing said so. `chat_handover.reopened` gives it the conversation as text.
- **`/clear`** is one saved line (`chat_fresh.META`) and `chat_handover._body` starts after it. A new way of giving a conversation to an agent has to go through `_body`, or through `chat_fresh.since`.
- **Reading** pauses by stopping: the place is the word, kept from `onboundary`. A voice without word marks starts again at the sentence.
- **Left out:** voices that send the text away; MCP or cloud ones. T3 Code's "proposed plan" card: here an agent's plan is a list of steps, and a written plan is an answer like any other, kept with "Keep as a file".
- Tests: `tests/test_hx83_reading.py` (the voices are a stand-in: no test hears a real one).

## HX-82 | On the phone: messages that wait for the connection, rows moved with a finger, screen and vibration

Read [on-the-phone.md](on-the-phone.md).

- **`once`** goes with each message to an agent. `agents_prompt` checks it and calls `_prompt`; whoever sends again after a lost answer has to send the same mark.
- `huo:busy` is an event of both chats: an agent began or ended in front of him.
- The row is `overflow: clip` while it moves, not `hidden`: in the list, a flex column, `hidden` lets it shrink to nothing.
- **Left out:** reading conversations without a connection (nothing of his is stored on the phone, on purpose: `pwa.py`), a queue of several messages, and a new task without a connection (its form keeps the draft).
- Tests: `tests/test_hx82_phone.py`, with the network cut in the browser. Not tried on a real phone.

## HX-78 | Other agents and the terminal in Huo's conversations

Read [outside-agents.md](outside-agents.md): how it is turned on, what holds it and why.

- `baton thread` and `baton mcp` ask the running Huo at `/api/outside/…` with a token of their own (scopes `chats` and `chats-read` of `api_tokens`,
  checked in the middleware and again in the route, so also without an access key). `routes/outside.caller` (`WHO`) is what refuses: any new route takes it.
- **One way to open and to write:** `open_chat()` and `say()` came out of the page's own routes in `routes/chat.py`. `say(..., by=name)` marks a message of
  another agent: framed for the agent, `by:<name>` in the saved message, its name on the page. `chat_history.written_by()` tells it from his; whoever gives a
  conversation to another agent must use it (`chat_handover` and `chat_mentions` do).
- **How free it is never comes from the request**: `outside.ceiling()` for one they start, `too_free()` for one they write in.
- **His Stop** is a date (`chat_threads.stopped_at`) compared with his last message, so writing again is what lifts it; it also stops what that chat had started.
- **Who is calling** is asked to the system (`diagnostics.opener`: the port, its program, the ones that opened it), not to the caller.
- The commands say `python -P -m baton`: with `-m` alone a `json.py` of the repository where the agent starts would run.
- **Fixed on the way:** a chat he had set to ask about everything took his setting for new ones when it was opened again, if that asked less (`chat_rules.keep(always=)`).
  A page with a closed conversation did not show a turn that somebody else started in it.
- Left out: remote clients with OAuth (no public address), events for bots (HX-79 has an address that starts something), archive, rename, change of model, answers with a fixed shape, and answering an agent's question.
- **Not tried:** a real Claude Code or Codex as client, Windows (the port's program, PowerShell's pipe), and where `agy` and OpenCode read their MCP file. Codex inside Huo should
  not get these tools because the plan's server has the same name, `huo`: look at that first with a chat "On this computer".
- Tests: `tests/test_hx78_outside.py`.

## HX-68 | Projects from the page: add, clone, create, publish; what each one starts with; kept current

Read [chat-projects.md](chat-projects.md).

- **`baton/projects.py`** keeps what is his (`own_projects`) and says which folders can be projects; **`project_sources.py`** clones, creates, publishes
  and follows; `routes/chat_projects.py` has the addresses. A folder is always (root, relative path) and goes through `projects.place()`; a stored
  path is checked again on each use (`_added`).
- **`ctx.chat_folders()` is still the one list.** `_local/<name>` is a project without a repository: ask `projects.is_local(key)` before anything of
  GitHub. One he took out has `hidden` and stays in the list, because its conversations need it; a picker skips it (`ctx.folder_choices()`).
- **A start is a first value.** His hand in the conversation, the project, HX-74's, the last used, in that order (`startIn()` in `agents-chat.js`; `byHand`).
  `projects.freer()` decides what is asked first, and only the page's press saves it: never read a start from a file of a repository.
- **`HuoProjects`** (`projects-loader.js`, every page): `mark()` is the only drawing of a project's icon, `chat(key)` the address of a new conversation there,
  `open("sources" | "settings" | "publish", {key})` the dialog. `huo:projects` tells the page of a change; `huo:project-moved`, that it has another key.
- **Fixed on the way:** the start of Settings (HX-74) lost to the last agent used on the device; a link to a folder lost the folder when it changed
  agent; Pull could replace an ignored file (a `.env`) with GitHub's.
- Left out: turning a provider off for one project, several repositories in one project, ssh and other hosts than GitHub, submodules and partial clones,
  a file of the repository that sets its options (it would decide permissions), publishing in an organisation, uploading an icon.
- Not tried on Windows: a clone cancelled half way, and the login of Git Credential Manager in a clone of a private repository.
- Tests: `tests/test_hx68_projects.py`; "github.com" there is a folder of the disk.

## HX-85 | Share files and pictures from another app to a chat or a task

- The browser sends a share by itself, without Huo's token. So the service worker takes the form and Huo never sees it; the page asks the worker and attaches
  the files as if he had chosen them. The alternative, a route that stores uploads without a token, was not worth its risk.
- In memory only: the rule that the worker stores nothing stays. The cost: after a few minutes, or if the browser stops the worker, he shares again.
- Another conversation is picked in the list itself (its search, groups and projects are there already), not in a second list.
- Fixed on the way: `/chat?prompt=…` went into the last open conversation, and without `agent` it was lost in the hop to the last agent used.
- Left out: files into a task (a task takes only words), and iOS, where a web app cannot be in the share sheet.
- Not tried on his phone: the share sheet itself. The form it sends is what the test sends.

## HX-64 | Dictation, with the voice turned into text on this computer

- llama.cpp's own server writes down speech, and he has it for the local models: no other program to install, trust or keep up to date.
- The models are pinned (commit, size, SHA-256) and come at his press. Tried for real: the download from Hugging Face and the 0.6B with llama.cpp of 22/12, on a processor.
- The server lives five minutes after the last word, has its own port and its own key for each run, and uses the graphics card only when it fits beside what is there.
- The recording is never on the disk. When something fails, the page still has it and offers to try again.
- Left out: the recording itself to a model, services on the internet with keys, going over the text with another model, and writing while he speaks.

## HX-69 | One list of MCP servers for every agent

**How it works.** `/settings#mcp` keeps one list (`mcp-servers.json` in the data folder, 0600, outside the database). A server is a program of
this computer or an http(s) address, with its agents, its projects and a switch. When a conversation opens, `mcp_servers.give` decides which it
gets and each agent takes them its own way, always through its standard input: Claude Code by `mcp_set_servers`, Codex by the `config` of
`thread/start|resume|fork`, the ACP agents by `session/new`. A task of Claude Code or Codex reads a private file that goes when it ends. His own
config files and terminals are never touched. The whole of it is in `docs/mcp-servers.md`; the risks, in `docs/security.md`.

**Decisions.**
- *They ask in every mode that asks.* Claude Code would accept a rule of the repository that allows a server's tools, so Huo adds an `ask` rule
  for each server, which wins. Codex is told `prompt`, and its question arrives as an `mcpServer/elicitation/request`. OpenCode gets an `ask` rule.
- *One switch, off, for where nobody is asked*: the tasks and the conversations with All permissions. Two switches would be the same question twice.
- *In a container only https addresses work*, and their site is let through for that conversation. A program is not there: the page says so and
  the conversation has a notice.
- *No value comes back to the page*, so there is no "secret" box to tick. A name in `${NAME}` is shown, since it is not the value. If an
  address moves to another site, its saved headers are dropped, or they would be sent there.
- *Keys of Anthropic, OpenAI and Google AI are refused*, by their shape and by the name of the variable.
- *A server that fails is a notice.* Claude Code's first message waits for them up to 25 s; the others do not wait.

**Checked with the real Claude Code** (2.1.355, no network, an invented API). Codex, OpenCode and Gemini only against their published schema and
the fake ones of the tests: the first real conversation of each with a server is worth a look.

**Left out.** Signing in to a server with OAuth (it is said when one asks), SSE, MCP Apps, a marketplace, T3 Code's gateway that starts servers on
demand and its list of tools per conversation, and the servers in the tasks of OpenCode and Gemini.

## HX-79 | Scheduled: messages to a conversation, every so often, once, and when another program calls

Read [recurring-tasks.md](recurring-tasks.md): its first half is this piece.

- **One mechanism.** A template (`recurring_templates`) queues a task or sends a message, and says when: days and times, every so often, once, or when it is
  called. "Send later" is a template that goes once; `chat_resend` keeps only one message per conversation, his last one, so it did not serve.
- **Where things are:** `recurring_when.py` has the slots and nothing else; `recurring.py` the minute, the history and how runs ended;
  `routes/recurring_chat.py` what looks at a conversation before, sends and looks after; `hooks.py` with `routes/hooks.py` the address.
- **It sends through `open_chat()` and `say(..., sched=)`.** The message keeps `timer:<id>:<title>` or `hook:…`. A timer's text is his; a call's is not, and
  `written_by()` says so: whoever gives a conversation to another agent, or repeats "his last message", must ask it. The page cannot send those marks.
- **His Stop, the drawer and the messages of his that wait come first**: nothing is sent, and the history says why. `chat_history.stopped()` does not count what
  came by itself, so a timer never lifts a Stop.
- **Not a pile:** marked before it is sent; one run at a time; one for what was missed, and only up to 10 minutes late (what goes once, a day);
  three failures in a row switch it off and he is told.
- **The address:** the middleware lets by `POST /api/hooks/<8 hex>` and nothing else. The hash that is kept is enough to check a signature, because the secret is
  longer than a block, and enough to make one: written in `hooks.py` and in the doc. What came goes only where he wrote a placeholder, in a frame. It never
  writes where the agent asks him less than the template says, nor on this computer itself. Called tasks are `untrusted`, like the inbox's.
- **Fixed on the way:** a menu made with `<details>` has to be in the exceptions of `::details-content` in `style.css`, or its rows take no focus for a moment.
- Left out: joining calls, other signatures, a secret of the sender's, a fresh session in the same conversation, sending into the turn that runs, files in "Send
  later" and "Send later" before a conversation begins. An agent that makes its own schedules was left out on purpose; workflows are HX-80.
- **Not tried:** a real sender of webhooks, real agents, Windows with Tailscale, a real phone. A very short answer in an open, idle page shows only at the next
  load (it was so in HX-78).
- Tests: `tests/test_hx79_scheduled.py`.

## HX-84 | A window or the screen in the message, with /capture

- The browser asks him what to show each time. Huo takes one frame, ends the capture at once and gives the picture to the message as if he had pasted it, so the
  same limits hold. Tried here with a real screen and a real tab in Chromium.
- *Offered only where it works:* a phone, or Huo opened by http from another device, has no such thing in the browser, and the command is not in the list.
- **Left out:** the shortcut that works outside Huo and the text of the window (T3 Code has a desktop program for them; in Windows, `Win+Shift+S` and paste does the
  first). The emulator of a phone beside the chat, because his computer has no Android tools. The link for a guest, because it needs his computer open to
  the internet: that is his to decide.
- Tests: `tests/test_hx84_capture.py`.

## HX-87 | OpenCode opens without the plugins and servers of the folder

- OpenCode 2.6.6 runs what `opencode.json` and `.opencode/` of a folder say as soon as it opens there, before any message (tried here without network). A folder can come
  from anybody, so Huo starts it with `OPENCODE_DISABLE_PROJECT_CONFIG=1` everywhere: conversations, tasks, `baton delegate` and the containers.
- That switch also leaves out the folder's `AGENTS.md`. A conversation gets it (or `CLAUDE.md`) with his first message, as one more piece of the Context tab; a task was already told to read it.
- **The others, tried on the same day:** Claude Code had the same and more (`baton/claude_own.py`). Codex 0.179 runs nothing of a folder he has not trusted in Codex, and
  Huo opens it in a way that does not trust it. Gemini (agy 1.6.2) ran nothing when it opened; what it does after a message was not tried.
- Tests: `tests/test_hx87_opencode_folder.py`.

## HX-88 | What he does with an answer, and how each message is

- **Links.** With a mouse, each link of an answer has a menu: in the web view, in the browser, copy. From another
  device a link to `localhost` opens in the web view, as those of the terminal did. A finger held on a link keeps the phone's own menu.
- **Comment a part.** The bar over a selection has "Comment": the part goes in his message as one more note (the ones of the web view, HX-70), he writes what he says of it, and a
  press on it goes back to where it was. For the agent it is a `cite` block under his words.
- **Its Markdown** is in the menu of "Keep as a file". **Its folder** is in "Copy" of a conversation's menu. **Copy as a link** is under each message he sent.
- **How his message is.** It is in the conversation as soon as he sends it, and the box keeps it until somebody has it (`sending()`). One slipped into a turn says that it waits
  until Claude Code reads it (`taken`, from the echo it already gave); the others give no such sign, and nothing is said. A turn that ended because of "Send now" says so (`cutting`).
- **Long outputs** keep their beginning and, more of it, their end (`_clip_output`): that is where a test says what failed. The box of an output grows by its corner.
- **Left out:** loading older turns on demand (only what is seen is drawn since HX-16, and that was the slow part); T3 Code's card to link two computers, its messages between
  threads and its templates, which Huo has no use for.
- Tests: `tests/test_hx88_answers.py`.

## HX-80 | Workflows he writes

Read [workflows.md](workflows.md) first: the steps, what a run does and what holds it.

- **Data, not a program.** `flows.clean()` is the only reader (the page, a text and a copy go through it) and says all that is wrong at once, with keys the page
  puts in words. The text form is JSON: the standard library reads it, and an agent writes it without mistakes of indentation.
- **Where things are:** `flow_runs.py` is the engine and knows nothing of chats or terminals; `routes/flow_steps.py` (`Doer`) does the steps with what there was:
  `recurring_chat.Chats` for messages, `terminals.py` with the saved command for commands. The tests of the engine use a pretend `Doer`.
- **What begins one by itself is a template of Scheduled** with the kind `flow`: switch, most per week, history and secret were there. The new timing `opened`
  asks GitHub once a minute, only while one is on, through `ctx.pulls` (its cache and its pauses), and goes in by the same `hooks._take` as a call.
- **A restart.** Each step is a row, written before it is done. `sending` with no answer: the mark `<run>.<line>` is looked for in the messages and in what
  waits, and it is sent again only if nobody has it. `sent`: HX-76 goes on with the conversation and the run waits
  (`chat_keeper.going_on()` is asked before anything else: the conversation is open and quiet for an instant before it is told to go on). A command: it pauses, nobody knows how far it got.
- **Somebody else's words** make a run `others`: they go in a frame, and before a command it pauses for *Run it*. A fork's (`fork`) never runs one.
- **Decisions he may want to change:** one that waits for him keeps its place, so with "runs at once" 1 the next waits in the queue; a command that fails pauses unless
  a later condition looks at it; a step never works on this computer itself; the page is a tab of Scheduled, not another entry of the menu.
- **Left out:** the list is at the end of the doc. The largest are code in a step, steps at the same time and a workflow inside another: each needs an engine
  of another size, and a loop with a limit and a condition cover the chains he asked for.
- **Not tried:** real agents, real GitHub, a real phone, and Windows: there the exit code of a command comes from the line `terminals.ending()` adds for PowerShell.
- Tests: `tests/test_hx80_flows.py`. The restart one builds Huo twice on the same data, with an update and with a power cut.

## HX-90 | Copies: how one is prepared, and which ones go by themselves

**What wins over every rule and button** (`copy_rules.py`, read its first lines before touching it). Looked at when listed, again before deleting, and once more when the copy has
another name (`.aside`), so whoever was about to write in it no longer finds it. If that look finds something, the copy gets its name back.

- *Only there:* files changed, new or ignored (but what a tool makes again), one hidden from git, a stash of any branch, a merge half done, a worktree or submodule inside, a
  commit that GitHub has no name for **now** (`ls-remote`; what the copy remembers of GitHub does not count, and neither does his own folder having it).
- *In use* (`routes/cleaning.used`): being prepared, a chat, a terminal, a message that waits, a task of its branch, a workflow or a scheduled message that names it, a followed
  pull request, a program inside it. A conversation he pinned, put off or took back from Done holds it too, and so does anything used in the last day.
- *Outside* his folders of copies, or a link at any point of the way: never. Folders like a copy that are on no list are said and not touched.
- *What cannot be checked stays,* and the report says why. Huo has no mode that throws changes away.

**The rules** (Settings > Storage), each apart and off: pull request merged or closed, no commits of its own, its conversations archived, done (HX-91) or deleted, quiet for N days. Once a day, or
now with a look first; the report says what went, what stayed and why. The worktrees of tasks have the same report, and now keep one with a stash of its branch or a stash nobody knows whose.
Old logs of tasks that ended (days chosen, off) and files nothing shows go from the same place, saying how much first.
**Where new copies live** is chosen there (`copy_place.py`: absolute, not in a repository, not of the system, not Huo's own); the old ones stay and are still known.

**Preparing one** (`copy_setup.py`, `static/chat-setup.js`). A card under his first message: making it, then each saved command marked for it, with what it prints, retry, its terminal, cancel, and
"work in the folder itself". A command he marks "the agent waits" holds the message; without the mark the agent starts meanwhile, as before. Cancel deletes the copy through
`copy_rules.take`, so one with something only there stays and says so: also one that began from a commit he has not pushed.

- The branch gets its name from the model that names conversations (`chat_copies.call_it`), **after** the copy exists: nothing waits for it, and it is renamed only while nobody has
  moved, committed or pushed it. No answer: the words of his message, as before. Off in Settings > Conversations.
- The files a project's copies have are lines in its settings (sparse checkout). Not for the worktrees of tasks: an agent there needs the whole of it.
- A saved command has an icon, a key, an address for the web view (Huo asks only addresses of this computer whether they answer), its own button at the top (one per project), and
  runs or stops when the last open conversation of a copy is archived, done or deleted. All of it is his; nothing a folder brings is read.
- Marked "tasks too", it prepares a task's worktree: only one that starts from the main branch of GitHub, never of the inbox or a policy. If it fails, the log says so and the agent starts.

**Also:** the PC awake while a pull request is followed (off; it needs the switch above it). What a command printed is made taller by its lower edge with the mouse, a finger or
the arrows (`HuoGrip`, instead of HX-88's corner, which only a mouse had). Keys for its own window, another name, where its folder is, and the number of its pull request.

**Decisions he may want to change:** "waits" is off for each command; a copy used in the last day never goes by itself; a stash keeps a copy whatever its branch.

**Left out**
- T3 Code's mode that deletes with local changes: against the rule above.
- A key to open the copy's folder in the file explorer: Huo starts no program for that. `Ctrl+O` opens it in his editor, and the new key copies where it is.
- The card for scheduled messages, conversations of other agents and copies of a pull request. The first two make their copy as before; the last runs none of his commands (HX-67).
- A page closed while the first message waits: the preparation goes on, the message is still in the box and he sends it. The card comes back only if something goes on or failed.

**Not changed:** deleting one copy by hand (HX-39) still asks and, with his yes, deletes what is only there.

**Not tried:** a real agent, the real GitHub, a real `npm install`, a phone, and a disk that is disconnected in the middle of a run.

- Tests: `tests/test_hx90_*.py`. `test_hx90_rules.py` has the refusals and `test_hx90_cleaning.py` those of use and of the worktrees of tasks. Each check of a
  copy was taken out once, one by one, and a test failed each time.
- Found while merging: a page of Learn read the marks and the corrections at the same time, so a correction that arrived in between came with its step not done
  (`test_learn_correct_browser` failed now and then). Corrections are read first now. The Windows job of the CI may take 45 minutes, not 30: the suite grew and nothing hung.

## HX-92 | The message box: what was still missing against T3 Code

The rows of [recount.md](t3code-parity/recount.md) are in brackets.

- **A goal waits and goes on** (a30). Pause ends the turn that is running and nothing follows; a goal that stopped before it was met keeps its bar with "Go on" until he ends it,
  also when its agent closed or Huo restarted (`chat_goal.keep`, column `goal_kept`). Going on counts from zero: it is his decision each time.
- **What he writes** (a2, a10, a1). Ctrl+Shift+V leaves a long text as text. An upload that failed has "Try again". A message takes 120,000 characters: every agent
  reads it from its stdin, never from its command line.
- **Another agent gets the conversation** (a62, a63, a65). His first request always goes, then the latest messages with what was run and changed, up to a size he chooses
  (10k tokens). What does not fit is a file among the conversation's attachments, and the new agent is told where it is.
- **In the box** (a27, a33). `:` writes what a skill says, where he can read and cut it: any agent takes it and nothing of the skill runs (`chat_skills.py`).
  `@model:agent` asks for a worker with that model. Only his own words choose it, never an answer; he approves the worker as always.
- **A denial with a note also in Codex** (a69): its answer has no room for a reason, so the note goes into the turn before the answer, or waits for the next one.
- **Compare takes three models** (a25). Two is still what it opens with.
- **Files** (c20, a17, a19, c30). A row of the tree is dragged to the message as its `@`. A file he sent opens in the panel. One **outside the project** is `elsewhere.py`: the page
  shows the whole path as this computer resolves it, and only his "Open" gives a ticket, for that one file, to read. A press made by a script does not count.
  Only from a browser of this computer and with the page's token. Files that look like keys, the folders where programs keep theirs, Huo's data, network and device paths stay
  closed, and are refused before the disk is touched. The tickets are in memory and are not in what the page remembers.
- **The context meter** (d20) opens: from the cache, new, the answer and what is free. The parts are kept only when they add up to the figure in use, so Gemini, OpenCode and local
  models show the total alone.
- **Smaller:** 1 to 9 choose a favourite model, with Alt while he searches (a95); "Take a photo" on a phone (e5); each paragraph runs the way it is written (a4).
- **Dictation** (a88, a86). Settings chooses the microphone of that browser and shows how loud it hears. It is asked for with `exact`: told only which one is preferred, Chromium (with pretend ones) gave
  another. When it cannot be used it is said, and the usual one listens. A project keeps 400 characters of names (`own_projects.words`), which go to the speech model before his own;
  the copies of the project share them.
- **Found on the way:** on a phone the model's name ran under Send in a new conversation, and with a local model it left the page. It is cut now; with a local model, who answers and the
  effort wait in Options. The page's colour for buttons under the pointer hid the text of a goal.
  A project added while Huo was looking at the folder could be missing for five minutes (`LocalRepos.all`).
- **The tests cannot start his agents:** `conftest.py` stops any test that would run the Claude Code, Codex, Gemini or OpenCode of the computer. One of these did, once (Gemini, a made-up text).
- **Left out:** choosing the size of the context (a39): none of the models his Claude Code lists has a second size, and compacting earlier is there since HX-76. Reading a QR code with
  the camera (rest of e5): the phone's own camera opens Huo's. Translating what he dictates and taking out fillers (rest of a86): the model writes what it hears, and changing
  his words needs another model and his eyes on it.
- **Limits:** a phone has no drag, and Firefox may not drag the rows, which are buttons: `@` does the same. A list that mixes both directions takes that of its first item.
- **Not tried:** a real phone and its camera, real microphones, Safari and Firefox, macOS and Linux, and real agents with any of it.
- Tests: `tests/test_hx92_*.py`. `test_chat_browser.py` changed: a goal that used up its turns no longer goes away by itself.

## HX-89 | Git and pull requests: written before, stopped, read at ease

[workbench.md](workbench.md) (the Git button, reading many changes) and [pull-requests.md](pull-requests.md) say what each thing does.

- **Stopping a push** (`git_actions.Stop`, `_live`). Git on the network is now heard while it runs, in its own group of processes, so its hooks and `git-remote-https` end
  with it. The question of a hook is known by git's own trace (`GIT_TRACE2_EVENT`) plus a line that stands four seconds without an end, never by its name.
- **Whose word counts.** His rules are the only instructions of the texts. The template, the subjects and the lines of the changes go in as data, and the template comes from
  the base commit: an agent cannot change what his next pull request says by writing one in the folder.
- **Only what is committed** goes in the text of a pull request: before, what was in the folder without a commit was told as if it were in it.
- **The boxes** are sent as a list with how each is; when it and the page do not agree in number the page draws them and nothing more (`tickable()`).
- **Found on the way:** a button that is disabled while it works loses the focus, and the next key goes to the page. The boxes use a mark instead.
- **Left out:** signing in to GitHub from Huo with a code (c44): `gh auth login` does it and keeps the token where the system says; Settings shows with which account
  and what to run. Several accounts (c45) and other hosts (c42): he has one, on GitHub. Pull request tools for the agents (c65): they have `gh`, and what they can do
  with it is already held by the permissions of the conversation; tools of Huo's would be a second way in to keep safe.
- **Not tried:** a real push stopped on GitHub, the workflows of a real fork, a real model with his rules.
- Tests: `tests/test_hx89_git.py`, `tests/test_hx89_pages.py`.

## HX-91 | The list in his hands

[chat-list.md](chat-list.md#in-his-hands-hx-91) says what each thing does.

- **Done is not Archived.** Archived leaves the list; Done stays at its foot and comes back by itself when he writes. Both are dates in `chat_threads`, never both at once.
- **What ends one by itself** is the pull request of the branch where its last turn with changes left its work, not the branch the folder is on now: his folder may be on
  another since. It is noted once for each pull request, so one he takes back out of Done is not put there again.
- **Moving one** takes its session away (each CLI keeps it by folder): the agent starts again with what was said and a line that says where it was. Only the server writes that line.
- **The weight** asks only about the programs Huo opened. Asking about all 580 of a Windows took ten seconds.
- **While he drags nothing moves**: the places to drop on appear under the list. Above it, every row went down 46 px as the drag began and it fell on the wrong one.
- **A message that waited could be lost:** one written just before its conversation closed was kept as the keeper's last look had it, a look too early. The conversation says now
  what was left when it closed (`queue_left`). The checks on Linux found it.
- **Going back could say that the files cannot:** on a loaded computer a turn was noted as begun after its message was saved, and then it was the turn before that counted. It begins
  now when he sends (`checkpoints.attach`).
- **A piece of a password in the console list of the web view:** a key goes to the page without waiting, so what the field held was read a key late. In a password each key waits now, two
  seconds at most, until the page has dealt with it (`Page._dealt`).
- **Left out:** ordering by hand the active ones (they go by their latest, which is what says what is new); agents that arrange the groups (his list, his order); dragging
  to a time to put one off; choosing the links of the sidebar (b14: there are few, and all in use); bringing in the CLIs' old sessions in bulk (b66: the last fifteen are already offered).
- **What it does not see:** a pull request whose branch no turn of the conversation was on, as when the agent went back to `main` before the turn ended. He can press Done.
- **Not tried:** a real pull request merged on GitHub while its conversation is in the list.
- Tests: `tests/test_hx91_list.py`, `tests/test_hx91_pages.py`.

## HX-93 | Agents, devices and look: the last piece of the count

[command-line.md](command-line.md), [devices.md](devices.md#one-that-only-looks-hx-93) and [design.md](design.md) say what each thing does.

- **What is wrong with an agent** (`agent_health.py`) is asked of its own program and kept as a yes or a no: the answer has his e-mail and plan. An agent that has no such
  command is "not known", which is not told as a problem.
- **From a terminal**: `baton status`, `baton doctor`, `baton service` (`service.py`). The task is the one the updater already knew, so an installation made by hand is
  recognised and not made again. A task of that name that runs another thing is not touched.
- **A device that only looks** says so in the name its cookie signs, not in the list. Reading is let through except for a closed list, and writing is refused: a new page that only reads
  is open to it, so one that shows the computer's own things has to be added to `CLOSED` in `devices.py`.
- **The language of each device** (`tongue.py`): `ctx.t` and `lang` ask a context variable each time. In a route use `ctx.lang`; `ctx.settings.lang` is Huo's own, for what it writes
  by itself. Anything kept for everybody must not have words in it.
- **Colours**: two sets more, another by night, more contrast. All in `paper-night.css`, all read by the contrast tests.
- **The list of programs** in Diagnostics took about ten seconds on Windows and takes 30 ms: one call for all of them (`processes.py`) and not one for each.
- **Found on the way:** the list of conversations stayed empty wherever the message box was not drawn, so also with an agent that is not installed (since HX-08). The Git menu
  closed by itself when the state was read again. A test of HX-90 opened its conversation only where Codex is installed: run the browser tests with the agents hidden too.
- **Left out:** "this version is too old" for an agent (a72: Huo keeps no list of the oldest that works, and a new one is already told); a code to add a device from the terminal
  (e37: an agent runs there as him and could give itself a session); a level between looking and everything (e24: whoever writes to an agent can have it do anything); approving each
  device with a short code (e23: the code he shows is already asked for by him); starting with the system out of Windows (d83); an agent that looks into Huo's own
  problems (b69: Diagnostics has the log and he can paste it, and it would hand an agent a log by itself); a file of shortcuts with conditions (b47: Settings has them all);
  an editor of colours, his own CSS, a picture behind and transparency (d51, d52, d53, d55: each can leave text that is not read, and no test could tell).
- **Not tried:** a real tablet that only looks, a Windows restarted with a task made by `baton service install` (it was made, read and taken away with a harmless program), and
  an agent that is really signed out.
- Tests: `tests/test_hx93_*.py`.
- Found while merging: a message sent while the conversation was still opening could stay without its answer until the page was loaded again. The stream of a page that opens ends
  at once if nothing runs, and that end crossed his message. `listen()` looks once more now (`agents-chat.js`, `more`; `test_hx82_phone.py`). It was there before HX-93.
- Found right after: his computer refused this version at night. `test_learn_reminder` read the real time and failed in quiet hours, and `test_hx81_keys_browser` failed now and then because
  the list, drawn again with something new, lost the row he was on with the keyboard. It keeps it now (`render` in `chat-common.js`).

## HX-95 | An update that is told, and a page ready for its apps (2026-12-23)

Marco asked for a desktop app and one for Android, and for a notice whenever something changes. [apps.md](apps.md) is the contract the two apps are made
against (HX-96, HX-97), and [self-update.md](self-update.md#what-he-sees-of-an-update-and-when-it-goes-in-hx-95-2026-12-23) what he sees of an update.

- **The apps are a shell.** The pages stay on the server, so a change of Huo needs no new app. Rewriting them for each system would be two more Huos to keep.
- **Server:** `update_view.py`, `app_feed.py` (table `app_notices`), `routes/app.py`. **Page:** `static/update.js` (button and card), `static/shell.js` (`window.HuoApp`).
  A page must never need the shell: `HuoApp.is` is "" in a browser and all works.
- **The bars leave room for the window's buttons** with `--wco-right`, `--wco-left` and `--wco-high` (`style.css`), which are 0 in a browser. A new bar at the top right has to use them.
- **A row of the list counts its turn** and has the number and the colour of its pull request. What it knows of it is kept (`chat_threads.pull`) when Huo asks GitHub anyway:
  the list asks nothing by itself.
- **Every event of a chat has its time now** (`ts`), also with Claude Code and Codex. Without it a turn that was folded after a reload counted from the reload.
- **Not tried:** a real update of his computer with the button in front of him. It is checked with an updater of the tests and real temporary checkouts.
- **Done since (HX-99):** during the tests of an update the files on disk were new and the process old, for 25 minutes. They are tested in a copy apart now.
- Tests: `tests/test_hx95_update.py`, `tests/test_hx95_update_browser.py`, `tests/test_hx95_rows_browser.py`.

## HX-98 | Lighter to open (2026-12-23)

[performance.md](performance.md#opening-a-page-on-a-slow-phone-hx-98-2026-12-23) has the causes, the numbers and what was left. For whoever goes on:

- Several settings at once: `own_settings.everything()` or `db.meta_values()`. A program of the PATH in something a page asks: `programs.which()`, not `shutil.which()`.
- `python -m scripts.bench_open --only chat` before and after a change of the chat page. `tests/test_hx98_light.py` fails if a page opens the database many more times.

## HX-94 | What was left, by eye (2026-12-23)

The two windows side by side, and every page measured in five looks at 1440 and 390 px (contrast, what is cut, what has no name, the size of what is pressed).

- **Answers:** headings a step bigger, and a file that opens has the picture of its kind and the colour of a link. The picture is out of the line (`position: absolute`): inside it, it was
  left alone at the end of a line on a phone.
- **A new model is marked** for 14 days (`new_models.py`, meta `models_seen_<agent>`). The first list ever seen marks nothing.
- **Back and forward** (`.lk-steps`) only where Huo has a window of its own; a browser has them already.
- **The whole row of a task opens it** (`.task-title::after` over the row). It lit up under the pointer and only its title did anything. A row of the queue keeps only its title: it is dragged.
- **On a phone, 40 px** for what is pressed outside the chat, in one rule at the end of `style.css`. It is inside `:where()` so that it weighs nothing and a page that asks for 44 keeps them.
- **A press outside "More" only closes it.** Before, it also opened what was under the finger.
- **For its Windows app:** every page says its colours (`shell.js` is also in the pages of signing in, a new device and an error), and in a narrow window `.mobile-top` leaves room for
  the window's buttons.
- Tests: `tests/test_hx94_look.py`, `tests/test_hx94_models.py`.

## HX-94 | The rest of the comparison (2026-12-23)

- **Pictures and the whole output of a step** (`step_output.py`). What a tool answers with besides text (a screenshot of an MCP server, a picture that Codex looked at or made) was thrown away.
  - `add()` is the one way in, for Claude Code, Codex and ACP. A step gets `pictures` and `whole`: names under `<data>/chat-uploads/<chat>/`, which `chat_files.find()` serves.
  - A picture is named by what is in it, so the same one twice is one file; six a step, checked as his own are. An SVG is not kept.
  - The page takes both ends of a long output. All of it is kept from 4,000 characters to 4 MB, but not of a file that was read (it is there) nor of anything that names a `.env`.
  - They go with the conversation: `chat_files.forget()` asks `step_output.used()`, which looks at saved messages and saved subagents.
- **The side panel:** the list of what it opens takes a letter or the arrows. Its tabs are carried with the mouse, or moved from their menu (a finger, the keyboard). No library: 30 lines of pointer events.
- **What an update stops:** `/api/update` has `stops`, the conversations at work and whether each goes on by itself (Claude Code and Codex, with the switch on). The feed of the apps does not have it.
- Tests: `tests/test_hx94_steps.py`, `tests/test_hx94_panel.py`.

Left out, and why:

| row | what | why |
|---|---|---|
| a55, a74 | a card where the agent asks him to open a link or use a template | a link in an answer already opens in the panel with a press; a card would bring what a web told the agent one press closer |
| a73 | what the agent says in the middle of its work, apart | it is already between its steps, and the fold shows it |
| a81 | a box of its own for each subagent | they run inside the agent's process; the conversation has the box, and a task its own copy |
| c127 | settings of every project, and what each changes | what a project can set already starts from Huo's own; a third place to look for one is worse |
| d1, d4 | more sources of quota, or one by address and token | only what the official programs say (`AGENTS.md`), and no more tokens to keep |
| d30, d31 | variables and launch options of each agent | with them an agent could be started with less protection than the page says |
| d44, d45 | Codex's extras, OpenCode's own agents | Huo starts OpenCode with its `baton` agent, which denies first; another would drop that |
| d62 | 12 or 24 hours | the hour follows the language |
| d73, d74 | less in the background on battery or locked | his is a desktop computer with no battery, and a page out of sight already asks for nothing |
| e4 | the last three chats on the icon | the Android app has three fixed ones (new chat, tasks, quotas); names of chats outside the app would be read by the launcher |
| e12 | what each device shows | how the list is grouped is already of each device; the rest is the same everywhere, on purpose |
| e28 | a port of the PC on the phone | the web view already shows it, and nothing is opened to the network |
| e39 | `baton` on the PATH | it changes his system for a command he hardly writes; it runs from the `.venv` of its folder |
| e40 | devices from the terminal | the list lives in the server; Settings, Devices does it from any of them |

## HX-96 | The Windows app (2026-12-23)

[Its README](../apps/desktop/README.md) has the options, what is where, the release and the security. For whoever goes on:

- It is a window around the pages: a change of Huo reaches it with no new version of the app. A new version is only for what is in `apps/desktop`: the push to main makes it, tests
  it and publishes it in the release `desktop`, which each installed copy looks at.
- It opens at `/chat`. The clipboard may be read by the page itself (Paste in the terminal), never by a frame.
- Its tests of the window, against a real Huo and of the installer run only on GitHub Actions. On his PC only `npm test`, the rules, which need nothing installed.
- **Not seen yet by anybody:** an update brought from GitHub itself (it was tried with a server of the test), what SmartScreen shows, a real microphone, waking from sleep, starting with Windows.
- A notice that comes while the app is closed is not shown later: it would tell of what he has already seen in the page.

## HX-97 | The Android app (2026-12-23)

[Its README](../apps/android/README.md) has where everything is, the options, the release and the security. For whoever goes on:

- As the Windows one, a window around the pages: a change of Huo needs no new version of it. One of `apps/android` does, and the push to main makes it.
- **The owner's key:** the release needs `make-key.ps1`, once, on his PC. Without it the job ends well and says so.
- Notices: every 15 minutes until he chooses; "at once" keeps a question open. No service of Google in between.
- Everything is built and tried on GitHub Actions, in an emulator with Android 17: against a pretend Huo, against the real one of the same commit and from outside (a restart, a new version, a VPN).
- **Not seen yet by anybody:** a real phone, the splash and the shortcuts of the icon, a photo taken from the file chooser, an update through its own button, the release job with his key, what "at once" costs in battery.
- Left out: pull to refresh, Allow and Deny on a notice, video over the whole screen, more than one Huo.

## HX-100 | What only his PC showed (2026-12-23)

The whole suite was run on the owner's PC and each failure was explained. Four were faults of Huo:

- **A page that left before its answer** wrote a long "No response returned" in the log, the only error that came back in his: `require_auth` in `web.py` now answers 499 to nobody.
- **Ctrl+C in his terminal** did nothing if whatever started Huo had it off (a service, a background shell): Windows hands that on. `WindowsPty` turns it on again.
- **"Send now" in the first moments of an answer** cut it and began again, instead of joining it: it did not know its number yet. Now it waits for the number (`steer` in `chat.js`).

- **A drawing of an agent that never ends** was closed, but on Windows its process went on for ever with a whole core, and the drawings beside it were not seen again: the
  browser takes ten seconds to end a process, and Huo drew in it again after two and a half. Now it waits (`REST` in `visuals.js`), and those out of sight let go of it too.

The rest was the suite using his programs, his GitHub token and his graphics card: [testing.md](testing.md#the-programs-of-the-computer-hx-100-2026-12-23).

## HX-102 | Where the apps are, and a look at every page (2026-12-23)

Every page was photographed at 390 and 1440 px in both themes, and looked at. What came out:

- **Settings, Updates** says where the two apps are, and leaves out the one he is in. The QR page sent a phone without the app to an address with nothing until the
  first Android release; it is now the search of releases, which is always there.
- **The first page after a start** waited up to 8 s for the agents to say their models: [performance.md](performance.md#the-first-page-after-a-start-hx-102-2026-12-23).
  The examples of the workflows waited for them too, with an empty space: `/api/workflows/examples` gives them alone.
- **An address with nothing** says so in his language and offers Projects. It said "Not Found" in red with a Reload that does not help. Programs get the JSON of always.
- Smaller: a short text shared from another app came twice, two forms of the ranking had a button across the page, a long path went out of its card, the title of a
  chat with nothing under it was 6 px high, "PR" in a task was hard to press with a finger.
- Three tests depended on the hour or on being quick: quiet hours "to 23:59" leave a minute out, and the update button goes off before its request arrives.

## HX-103 | The pages once they have data (2026-12-23)

The look of HX-102 was at pages with little in them. With tasks in every state, objectives and finished sessions:

- **Ranking** made the page 437 px wide on a phone as soon as it had costs, and "Who delivers working code" would have been worse. Below 900 px each row of
  `.tok-table.rows` is a small list, "column: value" (`data-th`).
- **An objective** showed the journal in UTC beside dates of his clock, and `quota_percent:codex`. The filter `here` writes the core's time in his; the quota has a name.
  The six limits of a mandate are one group, with room before the boxes.
- Smaller: the project of a task with a long title was one letter in the bar, "Priority: low" was pale, "Cancel task" and "PR open" were small for a finger, the three
  things over Tasks did not fit at 320 px, a button of Learn touched its text.
- **A chat took him back to its end** when something grew in the moment between his scroll up and the event that tells of it (3518 px in the test). `follow()` in
  `chat-common.js` looks at where he is first. GitHub found it: a drawing up there was never made.
- **139 checks of "it fits the screen" could not fail** on a phone: they compared with `innerWidth`, which in the emulator grows with the page.
  They use `documentElement.clientWidth`; `tests/test_hx103_look.py` refuses the other.
- **A test that held a request sometimes never got it** (`test_hx60_writing.py`, twice on GitHub). Repeated 1,150 times there with a record of the page: Huo sent the
  request; Chromium had not begun to hold it, because `page.route()` on an open page returns before. `tests/conftest.py` holds from the start in the files that use it: 0 of 250.
- PowerShell drops what is typed while it deals with a Ctrl+C: the test of the terminal waits for its prompt, not for a quiet second.

**Seen once and not explained:** `test_hx68_projects.py::test_a_new_one_goes_to_github_as_he_chooses[1280]` stayed 20 s on "Put it on GitHub" with six workers here;
62 more times with eight passed. If it comes back, print `.cp-problem`.

## HX-104 | What he likes most of that app (2026-12-23)

Marco asked for a whole comparison of Huo's window with T3 Code's, and named what he likes: in the list "Working" and its time, "Done" at the end, "Waiting"
while something goes on; the usage; the letters and the look. Both were put side by side (his own window is private: no picture of it goes anywhere).

- **The list** ([chat-list.md](chat-list.md)): `waiting` is a state of its own (a subagent, a task or the checks of its pull request), each state has a drawing, a word and a
  time, and what needs nothing from him steps back. "Done" is the word of an answer he has not read, so in English the group at the foot is now "Settled"
  (Spanish keeps "Listo" and "Hechas").
- **The usage** ([usage.md](usage.md)): a line for each agent, the figures under the pointer, a breakdown by model or by day, taller limits with the mark of an even
  spend. That mark goes against his decision of 2026-12-01 (no tick on the bars): he was told, and it is one line to take away (`.q-even`).
- **A step at work** is in the grey of its row. Amber is only for what asks him something.
- A merged pull request has a colour of its own, `--merged`, in every look.
- What was already there: the rail of ticks beside a long chat (HX-46), "Worked 1m · 5 steps", the terminal and the panel in the bar.

**A real race, found by a test that failed once in the whole suite:** "Go on" with a goal while the page still listened to
the agent that had closed started a new one, and the end of the old channel then took it for closed too: the agent worked
and the page showed nothing. The same path served a message sent just after Huo restarts. `leave()` in `agents-chat.js`
drops the old channel first; `test_hx92_goal.py` holds that channel open on purpose.

## HX-105 | The other windows of the desktop app (2026-12-23)

- **A conversation he takes out to its own window** had the plain bar of Windows over the bar of the page. Now it is like the main one: `bar.js` paints it with
  the colours that page says, and `more-windows.js` keeps what each one has in front, so a notice of what he is reading there is not shown. The count is of the main one.
- The right button copies a picture or saves it. A video of the page may fill the screen; a frame in it may not.
- What a page makes itself (a `blob:`) opened an empty window. Nothing in Huo opens one, so it is refused.
- **Electron 45 falls** when a page closes itself in the same instant that the theme changes. Five ways, three times each, with a real Huo on GitHub: with our bar,
  without it and with the plain one of Windows it falls; closing the window as he does, never. It is not ours, and the test closes it as he does.
- GitHub found a race of HX-90: the card of a copy's preparation, put away while its thread was ending, was written again and came back (`Setup.hidden`).
- Left out: a menu bar with Alt (the page has the search of everything), Ctrl+, (the page has it), pasting without format (Ctrl+Shift+V is Chromium's), SSH, WSL,
  accounts, telemetry, release channels, macOS and Linux.

## HX-106 | The logo (2026-12-23)

Marco asked for something more minimal that goes with the interface, and chose among nine drafts (six drawn by hand, three with an image
generator that was told of a flame and a message and never the name of the project).

- **The chosen one** is a green flame with the tail of a message and two eyes, on a near-black tile. It was traced to one path (98.7 % of it is the same) and two colours.
- **One source:** `baton/static/huo-icon.svg`. `python scripts/make_logo.py` makes the PNGs, the badge and the icons of the Windows app with the Chromium of the tests;
  the Android drawables hold the same path. `tests/test_hx106_logo.py` fails when one of them is of another flame.
- The phone gets `huo-mask-512.png`, without corners of its own: the old one was cut twice.
- An installed page changes its icon when the browser reads the manifest again, which may take a day.

## HX-107 | A general review (2026-12-23)

Marco asked for a review of the page and the apps, and to make lighter what can be ([numbers](performance.md)).

- **Writing and answers:** a letter costs the page a fifth of what it did and a piece of an answer less than half, on a slow phone. The rule that came out of it:
  no `:has()` on something large. `tests/test_hx107_use.py` counts elements and fails with the old sheets.
- **At rest:** the check of agent-guard, every ten minutes, went from a minute of processor to some 3 s.
- **All the pages**, light and dark, at 390 and 1440 px: no error in the console, nothing out of the screen, no control without a name. Fixed: the chosen filter of Models, white on light
  grey (`tests/test_hx107_pages.py` now reads the contrast of every page as it is drawn), "GiB free" in Spanish,
  and the model and effort of a new task, cut with room beside them.
- **An update whose tests did not end in time** is tried once more two hours later ([why](self-update.md)). It happened to #552: another program and the measuring of this work had his
  processor and Huo took the version for a bad one.
- **"Put off until" in Settings** sent each change by itself, so of two at once the older could arrive last and stay, with "Saved" under it. A red of
  the CI showed it: a time he writes and the x he presses next are one click. Now they go one at a time (`tests/test_hx107_settings.py`).
- Rules of `style.css` and `chat.css` that nothing used are out, and the README shows the page of today.
- The two apps wait for news with one long request, and hidden they look at nothing else but a new version every few hours: nothing to change.
- **For him:** `~/.baton/worktrees` has 270 folders of finished tasks, 21 GB. Settings has their clean-up, off until he turns it on. Nothing was deleted.

## HX-108 | Helpers (2026-12-23)

Marco asked whether the bots of Orca would suit Huo, and approved four pieces, one pull request each. This is the first ([how and why](helpers.md)).

- **What there is:** `/helpers`, the job and the memory in front of the first message, its conversations by how they stand, a section in the list, its name over the
  title and over the question of a new chat, and "Keep it for …" in the card of a proposed note.
- **In the code** it is an aide (`baton/aides.py`, `routes/aides.py`, `static/aides.js`), because "helper" names the subagents.
- **Decided:** Huo works out how each conversation stands; the agent is not asked to note it. What it remembers goes through his click, as his notes do.
- A run of `chat_list.along` is what makes a fork or a handover of the same helper: a new way to make one conversation out of another has to call it.

## HX-109 | Helpers that work by themselves (2026-12-23)

The second of the four ([how and why](helpers.md#by-itself-hx-109)): "Schedule" on the page of a helper, at a time or when a pull request or an issue is opened.

- **No second clock.** Each one is a message of Scheduled with `aide_id`. `recurring.RecurringTasks.list()` puts the agent, the project and the permissions of the helper in it each
  time, so there is one place where they are written.
- **What somebody else opened** goes in the frame of what comes from outside, and that conversation asks him about everything (`_careful`), whatever the helper says.
- **Also better for the workflows:** something opened that a condition left out was read from GitHub again every minute for six days, with a line in the log each time. Now it is
  read once, and one that could not start is tried again ten minutes later (`hooks.Calls.settled`).
- **Also fixed:** a project of this computer that got a repository on GitHub left behind what was scheduled in it (`projects.rekey`).
- Not tried with a real Claude Code, Codex or GitHub: the tests have a pretend one of each.

## HX-110 | Helpers that propose (2026-12-23)

The third of the four ([how and why](helpers.md#what-it-proposes-hx-110)): "Look now" on the page of a helper, and at most five proposals to start or dismiss.

- **Built on what there was:** the read-only session is that of the comparisons (`agent_chats.create(aside=True)`), its times are rows of Scheduled with `look`, and "Start" is a link
  to the chat that fills the box (`/chat?aide=&proposal=`). The proposal counts as started when its conversation is made, not when it is opened to read.
- **Decided:** it does not send by itself on "Start". Part of the text may come from what the agent read on GitHub.
- `aide_looks.Looks` keeps the ones at work in memory. `settle` closes and reads them each minute and whenever the page asks.
- Not tried with a real Claude Code or Codex: whether what they propose is any good is for Marco to say. The tests have a pretend one that tries to write first.

## HX-111 | Six helpers to begin from (2026-12-23)

The last of the four ([how and why](helpers.md#six-to-begin-from-hx-111)). `baton/aide_starts.py` has the texts; the page gets them with the rest of its first data, and `write()` in `aides.js` fills the form.

- **Decided:** a template brings a name, an icon and a job. No agent, no time and no permissions: those are his, and a new helper asks about everything.
- **Also fixed:** a new helper began with OpenCode, whose model has to be chosen, so saving was refused at the first press. It begins with the agent he talks to.
- Not tried with a real agent: whether the six jobs give good work is for Marco to say, and each one can be changed on its page.

## HX-112 | Helpers with the layout of Orca (2026-12-23)

Marco: "los helpers tienen que tener el estilo que tuviera en orca pero adapta a T3 […] muy profesional y corporativo" ([what and why](helpers.md#how-it-looks-hx-112)).

- `aide-parts.js` (small pieces), `aide-home.js` (one helper) and `workbench-aide.js` (its tab in the panel) came out of `aides.js`, which keeps the list, the form and the address.
- `/api/aides?words=1` gives the texts of the page, so that the chat does not carry them until the tab opens. `huo:aide` says that the conversation is of another helper.
- The side list gets `proposed` and `looking` of each helper; what waits and what works it counts from its own rows.

## HX-113 | One frame for every page (2026-12-23)

Marco: "quiero que la app tenga un estilo muy profesional y corporativo, al estilo de t3code o orca" ([the rules](design.md)).

- Every page was drawn with data in it and put side by side. What was wrong was always the same: six kinds of head, boxes inside boxes, and the accent on buttons that repeat in each row.
- The head is one bar (`pages-frame.css`, `m.up` in `_macros.html`); Town Hall, Pull requests, a debate and an objective have it now too. The tab "Town Hall" inside Town Hall is "Sessions": the section keeps its name.
- A debate shows the logo of each agent: Codex and Claude Code were both a "C".
- Found on the way: `.pl`, the class of a line of a patch, was also the box of Pull requests, which got its padding and its `pre-wrap`. It is `pre.patch .pl` now.
- Learn keeps its own shell; there only today's card and an empty review lost their colour.
- Not changed: the chat, which already was the model of the frame.

## HX-115 | A picture for each helper (2026-12-23)

Marco: "haz como en orca y ponle a los agentes imágenes así monas" ([how](helpers.md#its-picture-hx-115)).

- **Decided:** a set of Huo's own and not Orca's files. ChatGPT's image tool drew the twelve on one sheet, so that the line, the eyes and the colours are the same in all; a script cut the sheet and took the ground away.
- Marco asked for a better outline: the cut had left a tint of the ground on it, and the dark lines were lost on the dark theme. The edge takes the colour of its own line now, and there is a fine rim.
- The twelve icons a helper could have are gone: a picture and an icon to choose would be two answers to one question. One that had an icon shows the flame until he chooses.
- Verified: at 390 and 1440 px, light and dark, with the keyboard; the twelve weigh 113 KB together, and a page loads only those it shows.

## HX-114 | The tests with the clock ahead (2026-12-23)

`clock.yml` runs the suite once a month 40 days ahead ([testing](testing.md)). The note of this task said that fifteen tests of usage
expire in a year: they do not. `faketime` leaves the dates of files alone, and a log that looks over a year old is not read.

## HX-116 | What a helper finds by itself is told (2026-12-23)

`Looks.on_news` (`aide_looks.py`) and `notify_aide` (`notify.py`), joined in `web.py` ([when](helpers.md)). `Look.alone` is only for a look
at one of its times; `take` returns the titles that are new, so a list that comes out the same each morning says nothing.

## HX-117 | An update that did not start (2026-12-23)

`164da26` passed its tests on Marco's PC and was rolled back: "failed to start". Nothing was wrong in it ([what happened](self-update.md)).
The watchdog runs with the code of the new commit, so the first update that brings this already ends an old process that hangs.
Open: which thread it was. The next time, `baton.log` says it after "still here 10 s after closing".

## HX-118 | Late answers (2026-12-23)

A browser check failed once ("Send now" did nothing on a held queue) and it was the page, not the test: two tellings of the queue in the
wrong order. With it came a worse one, that a message landing after he had moved to another conversation wiped what he was writing there
([both](agents-chat.md#messages-while-the-agent-works-ch-02-2026-11-29)). `tests/test_hx118_order.py` holds the answers back, so the order is the same in every run.

## HX-119 | What a visit of the web view leaves (2026-12-23)

The profile of the browser behind the web view is deleted when it ends, by the thread that listens to it. An event that came while it was
being closed ended that thread first, and a Huo that is ended at once deletes nothing: 26 profiles (155 MB) were on Marco's PC. An event that
fails no longer ends the thread, and Huo deletes as it starts what an earlier one left (`sweep` in `web_view.py`): the name of the folder says which Huo made it.

## HX-120 | Helpers recommended in the chat (2026-12-23)

Marco: "recomiéndame un par de helpers" in the chat should give him a button, chosen for his projects; that is the first of three pieces he said yes to
([how it works](helpers.md#recommended-in-the-chat-hx-120)). `aide_cards.py` says when he asks, what the agent is told and what is read of its answer; `routes/aide_cards.py`
gathers his projects and makes the one he presses; `static/aide-cards.js` draws the cards. Tried with two cheap models over invented projects: both answered with a valid block.
With it, the line "Filled from a link… nothing has been sent" goes when the message does; it stayed. **Next of it:** HX-121, skills of a helper, and HX-122, more events that wake one.

## HX-121 | The skills of a helper (2026-12-23)

The second of the three ([how it works](helpers.md#its-skills-hx-121)). A column more in `aides` (`skills`, JSON), `aides.block` puts them after the job, `static/aide-skills.js` is the
part of the form, and the templates and the cards bring theirs. They are copies he has read, never read again from the folder: a project must not change what a helper is told.

## HX-122 | What else wakes a helper (2026-12-23)

The third of the three ([how it works](helpers.md#by-itself-hx-109)): a pull request is merged, the checks of the main branch fail, a task ends. They are more values of the timing `opened`
(`recurring.WAKES`; a workflow keeps the first two), read once a minute by `_look` in `routes/flow_steps.py` with one source each. `Pulls.main` asks GitHub for the last commit of the main
branch; the tasks come from Huo's own table and spend nothing. The cards of the chat can propose them (`"when"`). For later, if he wants it: the same for a workflow.

## HX-123 | A helper made with its skills and its hours (2026-12-23)

Marco: "if I tell it to recommend skills and hours too, can it create the helper with them?" The cards had one schedule, never ticked, and the form could not ask an agent
([how it works](helpers.md#recommended-in-the-chat-hx-120)). `by_itself` of a card is now a list (`_plans`), `wants_hours` reads his own words from the history (`ChatHistory.asked_before`), the page sends
`plans: [{n, at}]`, and "Let an agent complete it" in `aides.js` opens the chat with his text. Tried with a cheap model over invented projects: skills and hours on both cards, and it kept to "not in the afternoon".
With it, the pictures of "Begin from" have a size: since HX-115 they came at 192 px in the form of a new one. Adding skills or hours to a helper that exists, by asking for it in the chat, is not there.

## HX-124 | An update has time to finish (2026-12-23)

Three versions in a row did not reach Marco's PC: `pytest -q timed out`. The suite grew from 4029 to 4908 tests in a day and he was using the PC, so runs that were going well were cut at 30 minutes. Now 60,
and up to three tries two hours apart ([the evidence](self-update.md#test-time-limit-2026-12-03)). The version that brings this is still tested by the old limit. HX-99, below, ends it for good.

## HX-99 | A new version is tested in a copy apart (2026-12-23)

Marco said yes to it. `update_copy.py` makes the copy (`<data folder>/update-copy`: a clone with no remote and its own environment) and `self_update.py` has two halves: `prove` tests there while Huo works,
`apply` moves the folder that runs, only if it passed and nothing is at work ([how, and why a clone](self-update.md#tested-in-a-copy-apart-hx-99-2026-12-23)).

- The reason `testing` no longer means that the files are new: that is `moving`, and it lasts seconds. The 503 of a new task and the hidden "Restart to update" hang from `moving`.
- A version tested while something works waits as `busy` and is not tested again (`self.proved`).
- Checked with the whole suite inside a real copy, besides the tests with temporary checkouts.
- **The version that brings this is still tested by the old way**, in the folder that runs. The first one tested apart is the next.
- GN-213 (queue instead of a 503) is his, and is worth little now.

## HX-125 | One word and one colour for "it works" (2026-12-24)

From a review of Huo beside the app it takes after, and of Orca's repository, both asked for by Marco. The small and clear defects were mended here; the rest is
[a list for him](task-notes.md#hx-126).

- **Working is blue** in Tasks, the map and the Town Hall, as it was in the list of chats. Amber meant "it works" and "it waits for you" ([colours](design.md)). One word too: `st_running`, `tm_running`.
- A task that works says so at the right of its row, with its time, instead of when it began.
- **A wrong time:** "39 % left, comes back in 2 h" joined what is left of the week with the reset of the 5 hours. `quota_lines` gives the reset of the window of its figure.
- **The history goes by when a task ended**, which is the age a row shows. By when it was made, the ages went up and down.
- "Execution" of a task was a table full of "not recorded": now what was recorded, and one line for the rest. Its buttons have one height.

## HX-126 | One frame (2026-12-24)

The first thing of the review, with his yes ([what it is and why](design.md#one-frame-hx-126-2026-12-24)).

- **Where things are now:** the strip in `_rail.html`, the list in `_threads.html`, both put by `base.html` in every page but Learn's. The script of the list left
  `chat-common.js` for `thread-list.js`. A chat starts it with what is open; on any other page it starts itself.
- **Its words travel apart.** A page without a chat gets only those of the list (`list_words` in `routes/chat.py`, `#list-strings`). A test reads the scripts and
  fails when one asks for a word that is not there. `/pulls` and a debate have a small `#chat-strings` of their own, and the list took it for its words
  and was not drawn, without a sound: it reads its own first now, and a list that is not drawn says so in the console.
- **The rows of the page before** are shown until the new ones come (`huo-list-was` in `sessionStorage`). They are our own markup, so nothing of a conversation runs.
- **Gone:** `.sidebar` and `side-*` in style.css, `baton-sidebar`, `history-folded`, the "back to Huo" button of the chat, and the "On this computer" mark of its header
  (his choice: the box he writes in says it). "All permissions, Docker" stays there.
- **Seen** at 390, 920, 1024, 1440 and 1920 px, in Paper and Night, with the side panel open and with helpers in the list.
- **Left out:** Learn, which is for reading and has the course at its side.

## HX-127 | One inbox (2026-12-24)

The second thing he said yes to ([what it is and why](inbox.md)).

- **Where things are now:** `baton/inbox.py` (what goes in, in what order), `baton/routes/inbox.py` (the page and the count of the dot), `templates/inbox.html`,
  `static/inbox.js` and `.css`. It keeps nothing: each thing is read from where it lives, and each press uses the call of its own page.
- **Seen and put off are one state for all his devices** (`baton/marks.py`, table `workspace_marks`). The box "share alerts" of View and the `baton-chat-seen` of
  each browser are gone. `HuoNeeds.see` and `unsee` are the only ones that say it; the list of conversations says its own.
- **A permission is allowed in the row only when all of it is there** (`whole`).
- **Found on the way:** the list of conversations thought it was drawn when the mark of the open one had just been taken away (`markActive`), which only showed once
  opening a chat stopped writing something each time.
- **Left out:** the attention blocks of Projects and the bar of Tasks stay as they are. If he uses the inbox, they can go.

## HX-128 | Write from Telegram (2026-12-24)

The third ([how it goes and what holds it](telegram-write.md)). Off until he turns it on.

- **Where things are:** `baton/telegram_write.py` (`Writer`: whom it is for, whether it may), `baton/routes/telegram_write.py` (`Sends`: `open_chat` and `say`). `TelegramApprovals`
  hands it the messages, polls all the time while it is on, and tells the bot's menu its command.
- **The way back:** the message carries `tg` (its number in Telegram) through the queue to the `user` event; `chat_notify.attach` hands over the whole answer of that turn, and
  `Notifier.tell_back` sends it under the message. A notice remembers its conversation (`telegram_messages`), so a reply to it goes there, also after a restart.
- **Not tried with the real Telegram** (HX-130): it needs his bot.
- **Left out:** voice messages (Huo can already turn voice into text on this computer, so they would be the next step), photos and files.

## HX-131 | What his own log said (2026-12-24)

Asked to go on making the pages better, first they were measured: with 150 conversations every page is drawn in under 0.2 s, so there was little to win there. The log of
the Huo that runs on his PC had more to say.

- **Each update cut a page's stream by force**, after waiting five seconds for it, with an error of forty lines. `baton/closing.py` ends them at once
  ([how](self-update.md#restarting-with-pages-open)).
- **17 folders were asked about every ten minutes, for ever.** Their files are of another Windows account and git refuses to work there ("dubious ownership"). That is an
  answer: `GitLines.watch` keeps it until the files change, and it is no news for the log. Nothing in those folders was touched.
- **The watch of the remotes stopped at the first folder where git did not answer in time** (a PC that was testing an update), eight times in two days, and that round said
  nothing of the others. Now it goes on, keeps what was known of that one, and gives up at the third.
- **The fonts of Learn were asked about at each page**: the browser had them from before they were kept for good, and a 304 did not say so.

## LE-21 | A part by its sections (2026-12-24)

What he opens most these days is Learn ([how it goes and why](learning.md#by-sections-le-21-2026-12-24)). `learn_steps.py` has the sections, their minutes and which is next;
`learn_reading.py` keeps the marks; the reading screen of `static/learn.js` decides when one is read. Looked at with his real course, only reading: 38 parts of
20 to 60 minutes give steps of 1 to 19.

- **For whoever changes a page of Learn:** a template there cannot use the name `sections`; `base.html` has it for the places of the menu, and a list came out empty.

## HX-133 | Where he is (2026-12-24)

A look at every page at 1440 and 390 px with the new frame ([what was found and why it is so](design.md#where-he-is-hx-133-2026-12-24)). The heading of a page with a
name of its own has the class `page-name`, and its bar is `m.back(address, label, name)`; the rest is in `pages-frame.css`.

- **For whoever adds a page under another:** give it `{% block mobile_loc %}`. Its `h2` is folded on a phone and the page would have no name.

## HX-134 | A helper changed from the chat (2026-12-24)

The other half of what he asked in HX-123: the cards made new helpers, and one that was there could only be changed by hand ([how it goes and what holds it](helpers.md#changed-in-the-chat-hx-134)).
`aide_changes.py` says when he asks, what the agent is told, what is read of its answer, and keeps what was before; `routes/aide_changes.py` has the card, the press and the undo;
`static/aide-change.js` draws it. The block of the agent is the same (`huo-helpers`), and an element with `"helper"` is a change.

- **Not tried with a real agent**: the tests write the answer themselves. If an agent writes the block badly he sees what it wrote.

## HX-135 | The words of a page (2026-12-24)

A page went over all the words of Huo about nine times to pick those of its scripts, and a chat more than twenty ([numbers](performance.md#the-words-of-a-page-hx-135-2026-12-24)).

- **For whoever gives words to a script:** `under(ctx.t, "xx_")` from `tongue.py`, not `for k, v in ctx.t.items()`. A test looks for the second one.
- A Learn test failed twice in CI and it was the page, not the test: "Leave it here" sent the place and asked for home at the same time, and home could come with the
  place of before. It saves first, and then goes (three seconds at most, so that with no network he goes too).

## HX-136 | The same connection again (2026-12-24)

While Huo serves, `db.connect` gives a connection that is already open ([numbers, and what could go wrong](performance.md#the-same-connection-again-hx-136-2026-12-24)).
Nothing changes for who calls it: a block, a transaction, and after it the connection and its cursors are not to be used.

- **For whoever writes a query:** take the rows inside the block (`fetchall`, `fetchone`). A cursor carried out of it is closed, as it always was. The connection
  itself is not to be used after its block: it may be somebody else's by then, and nothing would say so.
- `lastrowid` says something only after an `INSERT` that did insert. After an `INSERT OR IGNORE` that did not, it has the number of an earlier one: look at `rowcount`.

## HX-137 | The tests of an update (2026-12-24)

The suite that Huo runs before each update takes half of what it took, or less ([what each test begins with](testing.md#what-each-test-begins-with-hx-137-2026-12-24)). It is all in
`tests/conftest.py`; in Huo only `web.TICK_AT_START` is new, and it is on.

- **For whoever writes a test:** the connections to its database stay open until it ends. If it deletes the folder of the database, its name goes in `_NOT_HELD`.
- If a test needs the round of the minute, it calls it: the app of a test begins without it.

## HX-138 | How a repository stands (2026-12-24)

`git_actions.state` starts 4 to 6 git programs and not 9 to 14 ([numbers](performance.md#how-a-repository-stands-hx-138-2026-12-24)).

- **For whoever asks git something:** `workbench.look(folder)` and `workbench.refs(folder, "refs/heads", ...)` have nearly all of it already; pass `seen` to `status` and `apart`.
  What they say is of that moment: ask again after a write.
- Left as it was: a press asks before and after it writes. The second one is what tells him the truth.

## HX-132 | A voice message to the bot (2026-12-24)

He said yes to the package `av`. What he says to the bot is written down here, shown to him, and sent when he presses ([how, and what holds it](telegram-write.md#with-his-voice-hx-132-2026-12-24)).

- `voice.from_ogg` is the only place that opens a sound that came from outside. It says which box and which sound it takes; keep it so.
- `Writer._heard` runs in the writer's own thread: what fails there is said to him, because nobody else would see it.
- **Not tried** with a real voice message and the real model (HX-130).

## HX-139 | Projects has only the projects (2026-12-24)

He agreed to take "Needs attention" and "Activity" out of Projects: the inbox has them ([what went where](inbox.md#projects-has-only-the-projects-hx-139-2026-12-24)).

- `daily.js`, `_daily.html` and `/api/workspace/activity` are gone. `daily.css` has the name of before and is what the dialogs of the chat and of a new task share.
- A choice of a device goes in `TYPE` of theme.js **and** in the list of base.html; a test looks that they are the same.

## LE-30 | What just ended in Readings (2026-12-24)

An answer that ended while its page was being written was told as cut off, and sending it again deleted it ([why, and what holds it now](learning.md#readings-le-26-2026-12-22)).
Found because the browser check of #587 failed once and the same code passed in #588.

- **For whoever shows a reading:** ask `ctx.learn_log.get`, `all` or `asks`, never its `store`: the store says what the row says, which is not who is at it.
- Corrections of exercises do not have it: they go by the hour a correction began.
- **Seen and left:** `baton status compact` moves lines with `](docs/...)` as they are, so those links are broken on GitHub in the archives. Rewriting them there makes `status_merge.clashing_ids` see one task with two titles; it goes first.

## LE-22 | Python he writes (2026-12-24)

He said yes to code he edits, isolated and with no network. A `python check` block has a statement, a box and tests he does not see ([the format, and the two rules that changed](learning.md#python-he-writes-le-22-2026-12-24)).

- **For whoever draws, sends or indexes a part:** of a `PythonCheck` only `prompt` and `start` go out. The rest has `repr=False` so that it does not slip into a log; a test looks for it in every page.
- `learn_judge.py` is sent to the container as text: standard library only, and nothing in Huo calls it.
- Tried in real containers, and since LE-17 with the runner's own image; **not** on his phone.
- **His first five blocks (LE-31)** are in the NumPy topic of `Marcobm1/aprendizaje` (pull request 37). Each one was tried there with the code it starts with, right answers written in more than one way and the usual mistakes: 12 pass, 21 do not. `[[id]]` alone in a text writes the glossary's own words ("rebanada (slice)"), so mind the article before it or give the words: `[[slice|slice]]`.
- In his answer of 2026-12-24 he also decided HX-129: secrets of a project, yes (HX-140); sessions begun outside Huo, not now; the guest link and the Android emulator, no; Learn with his projects, later.

## HX-140 | Keys of a project (2026-12-24)

He writes a key once, in the settings of a project; its tasks get it as an environment variable ([how, who gets it and what it does not stop](project-keys.md)).

- `project_secrets.py` has all of it: `Dpapi` (Windows' encryption), `ProjectSecrets` (the table `project_secrets`), `Hider` (takes the values out of a text
  or of what a program writes) and `in_push` (looks in the commits that would go). The runner asks once for a task (`_keys`) and forgets them when it ends.
- **For whoever starts a program for a task:** its environment is `self._keys(task).over(agent_env())` only for the agent, the quick checks and the
  preparation of the worktree. Anything else gets `agent_env()`. What such a program prints goes through `given.hider` before it is kept.
- **For whoever pushes the work of a task:** through `_write_git(task, …, "push", …)`, which is where the commits are looked at.
- `secret_scrub.scrub` also hides the keys that tasks have got since Huo started.
- Tried with invented agents; **not** with the real ones. Conversations do not get them.

**Next:** nothing of HX is open for an agent. What waits for Marco: HX-34, HX-101, HX-129 and HX-130.

## HX-141 | A busy PC does not refuse a good version (2026-12-24)

Two updates in a row did not go in on his PC: one ran out of its hour, and in the other 17 tests with nothing in common failed, and failed again. One by one they all passed, with the PC still busy (processor at 97 %, 4 GB of memory free: other heavy programs were running).

- The second run of the updater used every core again, so it met the same crowd. Now it runs one test at a time (`-n 0`) when up to `ONE_BY_ONE` (60) failed; with more it stays as it was, for that is no accident and one by one would take too long.
- A test that fails for a real reason fails alone too, so nothing bad gets in by this.
- **Open:** the updater keeps only the names of what failed, never the output (it can hold private data), so why each one failed is not known afterwards.

## HX-142 | The conversation list and everyday pages (2026-12-26)

Branch `codex/hx-142-workspace` from `0596e478`. See [the design](design.md#reading-and-navigating-the-workspace-hx-142-2026-12-26),
[captures](screenshots/hx-142/) and [measurements](performance.md#conversation-list-hx-142-2026-12-26).

- The rail and selected chat use separate cues. Search, New chat and the project picker are easier to
  find. The composer, code blocks, Projects, Tasks and Inbox share the same spacing and state colours.
- The list reuses the first response and preserves rows as time passes. Arrow keys move through visible
  results. F6 skips closed drawers. The details card follows the conversation and shares Git counts.
- Dated rows lead with the title. Projects has a local filter that survives live updates. Tasks aligns
  the queue, project and time columns. Inbox counts unread work. Settings, helper templates and the
  agent picker use the same search, selection and touch cues. At 960 px with the list widened to
  460 px, priorities, progress and task search still fit, including at the largest UI text size.
  At 320 px task search keeps a short prompt and an accessible description of the fields.
  The project tests stub the destination's open PRs and close the tab before the local server.
- The task grid leaves visibility to the snooze list. The browser test for Later, Dismiss and Undo
  covers a phone, a laptop and a wide desktop (390, 1200 and 1440 px).
- A clone failure under a path containing `4037` exposed a false sign-in message on the base version.
  Match an HTTP error in Git's output. The allowed clone protocols have not changed.
- Two full runs exposed the same race during test cleanup in different chat tests. The database fixture
  now lets an opening connection finish before closing the test's connections. Production storage is unchanged.
- Checked with invented data and a local Chromium, Paper and Night, including 390 and 1440 px, keyboard
  navigation, empty and active conversations, snoozed work and late responses. No new dependency.
- Shipped in [#593](https://github.com/Marcobm1/baton/pull/593). The independent queue still starts at TC-15.

## HX-143 | Start a debate from the composer (2026-12-26)

Branch `codex/hx-143-chat-debates` builds on HX-142. [Behaviour and limits](townhall.md#start-a-debate-in-chat-hx-143)
and [captures](screenshots/hx-143/) use examples with invented data.

- A chat can start a debate with `/debate` or a direct request in Spanish or English.
  The local parser can fill the question, participants, moderator, mode and count. It can also open
  two to four empty slots. Context, a read-only project and outside-plan OpenCode models need a choice.
  Common timing and permission phrases stop at review. This command never schedules work.
- A new chat can hold the link before its first message. It keeps its helper and pending copy.
  The card shows live progress and the conclusion. Work opens the summary, Town Hall the transcript.
  A saved chat without its agent can still read the result. Rejoining a live agent restores the
  same card and respects the tab's choice to keep it folded. When a result arrives in a long
  conversation, the card follows the chat's scroll rules and leaves earlier messages in place.
- The same Town Hall admission gate protects updates. The chat uses GN-238 receipts and HX-04 links.
  No new provider, credentials, writable workspace, schema change or automatic guest.
- `tests/test_hx143_chat_debate.py` covers both chat types, retries after a lost response, consent,
  cancelled drafts and the return trip. `tests/test_hx39_copies.py` checks the next message reaches
  the chosen copy. The full form test covers keyboard access and keeping the moderator after a removal.
  At XL text size, the phone editor keeps the focused question and actions within reach at 285 px
  of available height. The debate actions fit beside a 460 px conversation list at 960 px.
  The shared chat test server bounds shutdown and checks that its thread exits. On Windows,
  a closed test tab could otherwise leave a server pool waiting with zero requests or connections.
  The list tests cancel their simulated turn before the server closes, waking any pending stream.
  The phone also ignores a late busy check from the list once the conversation has advanced.
  `tests/test_hx82_phone.py` delays that reply and checks that the activity indicator stays off.
  In the terminal, Clear returns focus immediately. The next split shortcut works even when
  the server reply is held back, and the reply leaves the new pane focused (HX-71).
  Use `BATON_VISUAL_SMOKE=1` for Chromium. No live model or user account is needed.
- Shipped in [#594](https://github.com/Marcobm1/baton/pull/594) at `f3520969`. The optional live
  check is to try a short question with two installed models.

## HX-144 | More room for conversations and results (2026-12-27)

Branch `codex/hx-144-compact-ui` from `f3520969`. See [layout and measurements](design.md#content-first-hx-144-2026-12-27)
and [before and after captures](screenshots/hx-144/).

- Search, grouping and project filters fit in one row. The smaller composer keeps the model and
  permissions within reach. Details is opt-in. The existing device preference survives a narrow
  window, a wider history, a change to XL type and opening the workbench. Escape closes a focused
  panel and returns to the header. Closed panels skip the related-work request.
- Projects line up the next action with its name where space allows. Tasks, Inbox, Helpers,
  quotas, Settings and creation forms use less space. Both debate views lead with the conclusion.
  The transcript and model choices remain available. No change to routing, consent or execution.
- Checked locally in Chromium with sample data at 390 and 1440 px in Paper and Night, plus narrow
  and large-type cases from 320 px. Run `tests/test_hx144_content.py` with `BATON_VISUAL_SMOKE=1`
  for keyboard access, resizing, XL labels, request counts and layout. No new dependency.
- Merged in [#595](https://github.com/Marcobm1/baton/pull/595) at `2cb3d35b`.

## HX-145 | Model selection, accounts and workspace (2026-12-27)

Merged in [#596](https://github.com/Marcobm1/baton/pull/596) as `7194df03`. [Workspace plan and upstream sources](huo-workspace.md).

- Model search ranks matches and shows provider marks. A new draft can preview another provider
  without leaving the page. A running chat holds Send until its settings change is acknowledged.
  Docker readiness can arrive later on a provider switch. The server still checks every launch.
- Connect accounts asks the three local programs in parallel. A ready local session says nothing
  about a sandbox login or a subscription tier. Only an explicit choice can switch a new chat to
  the host. See [the boundary](confirm-on-host.md). No credentials, account names or live prompts.
- The composer and menu have separate backdrops. History has a compact view, titles can be
  edited in the header and task lists share the width of the page. Wide debates use two columns.
- Recheck `tests/test_hx145_*.py` with `BATON_VISUAL_SMOKE=1`, then lint, Ubuntu, browser and Windows
  on the PR head. The [evidence](huo-workspace.md#verification) uses fake CLIs and projects.
  The next entry supersedes the first version of switching and account discovery.

## UX-01 to UX-06 | The same workspace across surfaces (2026-12-27)

[PR #597](https://github.com/Marcobm1/baton/pull/597) merged as `75770ae8` after the four checks passed on `244d148d`.
See the [source comparison, measurements and screenshots](huo-workspace.md#delivery-plan).
Both initial failures passed on recheck. The [local results](huo-workspace.md#local-verification)
include 56 workspace and regression checks plus 137 theme and layout checks.
CI caught two more cases on `7a94e5aa`. Keep the greeting toggle local to the picker
and compare accents as well as backgrounds when cycling looks. Recheck HX-107 and HX-30
with Chromium alongside the UX tests.

- A new chat can switch among installed CLI providers in place. The editor keeps files in
  memory, the provider has its own model and reasoning choice, and launch checks remain on
  the server. An old reply must never enable broader access. Connect accounts now checks
  the PC and the container independently, with a retry per provider.
- Tasks, debates and agent presets share the model picker. A debate validates reasoning
  per participant and keeps the existing start action. A closed tool group defers large
  bodies. The chat can open a change and return to it after closing the file.
- The mobile pass covers eleven views, including Learn and scheduling. Test a reduced
  viewport above the keyboard and a resized sidebar. Ordinary history updates keep
  unaffected rows. Other layouts keep the full redraw when grouping can change.
- [The desktop pass](huo-workspace.md#desktop-reference) uses neutral Night colours,
  three model columns, hover details and a floating card. Keep visible PR data scoped to
  the active thread. Test date and compact history with and without the side panel.
- Run `tests/test_ux0*.py` and `tests/test_ux_history.py` with `BATON_VISUAL_SMOKE=1` and check all four CI jobs
  on the same head. Local checks use synthetic data. Real sessions, a physical phone and
  the decision on scheduling still belong to Marco. TC-15 remains independent and unstarted.

## HF-01 to HF-04 | Read-only client pilot (2026-12-27)

[PR #598](https://github.com/Marcobm1/baton/pull/598) on branch `codex/huo-fork-study`.
Base `75770ae8`. [Study](huo-fork.md), [static audit](huo-fork/audit.md) and
[source map](huo-fork/sources.md) cover the pinned parent `d43d9ad1`. The owner selected
the first four slices. Keep HF-05 onward and TC-15 outside this pilot.

- [HF-02](huo-fork/baseline.md) passed six Chromium runs and produced 42 synthetic
  captures outside Git. A 390px focus race in the original browser job reproduced
  locally. The fix and the deterministic keyboard regression passed with the tools suite.
- [HF-01, HF-03 and HF-04](huo-fork/pilot.md) use [client PR #1](https://github.com/Marcobm1/huo-client/pull/1)
  at `c0a77b57` against `huo`. Ancestry and disabled fork Actions were verified.
  Baton pins the web client and compares the exported text and icon. A clean offline
  build, three adapter tests, two HTTP checks and seven Chromium cases passed locally.
  Drafts, selection and scroll survived switching. Empty and missing threads stayed
  isolated. The standalone sample passed at 320, 390, 1440 and 1920 in both themes.
- Ubuntu exposed a viewport assertion that could miss overflow and a completion race
  in an existing recovery test. Compare with the requested width and wait for the
  actual callback. Both targeted cases passed locally. Check all five jobs on #598
  and review the isolated sample before taking on the next client slice.
- No application cutover, account connection or desktop build. Keep automatic updates,
  existing clients and production permissions unchanged. Recheck all gates before merge.

## HF-05 | Visual fidelity and appearance (2026-12-27)

Baton #598 merged as `604983a0` with all five checks passing.
Branch `codex/hf05-appearance` pins [client PR #2](https://github.com/Marcobm1/huo-client/pull/2)
at `8463c9249` on top of client PR #1. [Acceptance and evidence](huo-fork/appearance.md)
record the owner's 100% visual target, measured anchors and unresolved screens.
The client uses the upstream stylesheet and Huo's existing font, palettes and translations.
Six Node and 101 focused Python checks passed locally. The first #599 pilot job exposed
an ambiguous status locator during history loading. Holding the detail request reproduced
the failure. The dialog-scoped regression and all 13 pilot cases then passed locally.
Verify all five jobs on the updated revision before merging.
The next slice is HF-06, shared controls and visual states. Keep the full visual review
open. Neither this integration nor the client branches enable sending or change the installed UI.

## HF-06 | Shared controls (2026-12-27)

Baton #599 merged as `4b9c1285` after all five checks passed.
Branch `codex/hf06-controls` pins [client PR #3](https://github.com/Marcobm1/huo-client/pull/3)
at `d5b2738c2` on top of client PR #2. The fork stack remains open with inherited Actions off.
[Controls and evidence](huo-fork/controls.md) covers the original primitives, Huo translations,
read-only switcher, keyboard and touch, pending reads and visual measurements.
Six Node and 96 focused Python checks passed locally, including 27 browser cases.
On [Baton #600](https://github.com/Marcobm1/baton/pull/600), four checks passed on
`d551428a`, including the pilot. The browser job caught a duplicate count in the existing chat.
Holding the deferred chat script and advancing the browser clock reproduced both requests.
The [loader](../baton/static/workbench-loader.js) now reads the restored folder once.
The [regression](../tests/test_hx142_workspace.py) also checks a later refresh in that folder.
The follow-up passed 55 local checks with one Windows symlink exclusion.
Verify all five checks again on the updated revision before merging.
The installed app keeps its current interface, provider connections and update path.

## HF-07 | One window layout (2026-12-27)

Baton #600 merged as `bedd94b4` after all five checks passed on `d0de3f1`.
Branch `codex/hf07-frame` pins [client PR #4](https://github.com/Marcobm1/huo-client/pull/4)
at `e9b2f934e` on top of client PR #3. The fork stack remains open with inherited Actions off.
The [frame record](huo-fork/frame.md) covers the single sidebar, Projects home, Huo menu,
navigation, browser overlay geometry and chat lane. The integration checks the read-only
build against synthetic data. Six Node and 112 focused Python checks passed locally,
including 43 Chromium cases. Verify all five Baton checks on the final revision before merging.
Physical desktop hit tests and full visual acceptance with matched reference captures remain open.

On [Baton #601](https://github.com/Marcobm1/baton/pull/601), the pilot and three other
jobs passed on `fa4aff9a`. The browser job caught two independent problems in existing pages.
[AO-23](agents-plan.md#ao-23) now pauses the whole notification stack under the pointer.
The [terminal check](../tests/test_hx71_terminal_split.py) waits for Bash and searches four
output lines. Sending the previous command before the prompt reproduced a fifth match
in a Linux pseudo-terminal because both the terminal and Readline echoed the command.
Paste checks now observe the prompt and outgoing text instead of two fixed delays.
The follow-up passed 63 distinct local checks. Both Bash cases skipped on Windows also passed
with Chromium connected to Linux pseudo-terminals through a temporary WSL test adapter.
The installed UI keeps its existing client with the notification fix. The terminal
implementation, update path and provider sessions are unchanged. Check all five jobs again.

## HF-08 | Conversation history and previews (2026-12-27)

Baton [#601](https://github.com/Marcobm1/baton/pull/601) merged as `418392a2` after
all five checks passed on `1531a5d`. The two `codex/hf08-history` branches build on this
and client PR #4. [Client PR #5](https://github.com/Marcobm1/huo-client/pull/5) is open.
The integration pins [client commit 94a46e251](https://github.com/Marcobm1/huo-client/commit/94a46e25134542d954a183fa93fc12410a19f4ba).
The fork stack remains open with inherited Actions off. The
[history record](huo-fork/history.md) covers the pinned source, local provider marks,
read-only integration, keyboard and touch controls and the simulated latency comparison.
Ten Node checks and 135 focused Python checks passed locally. The installed client,
desktop builds, auto-update path and provider sessions are unchanged.

On [Baton #602](https://github.com/Marcobm1/baton/pull/602), Ubuntu caught an HX-62
test race on `da9366ca`. Holding the fake agent's permission event after registration
reproduced the previous card's extra program offer. The HX-62 and HX-69 tests now use
`pending_permission` to match the pending ID. The compound command must match the
displayed command and its only offer exactly. The delayed event check passed, as did
49 local tests with Chromium enabled. Windows skipped one unrelated symbolic link case.
No permission rules changed.

Check all five jobs on the Baton revision before merging. Visual approval and native device
tests remain open. Next is HF-09, commands and routes. Keep project identity for HF-29.

## HF-09 | Workspace commands and routes (2026-12-27)

Baton [#602](https://github.com/Marcobm1/baton/pull/602) merged as `182f34b3` after
all five checks passed on `934990c`. Both HF-09 branches use `codex/hf09-commands`.
[Client PR #6](https://github.com/Marcobm1/huo-client/pull/6) builds on client PR #5.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/a294da4472894a4420c59b60f08e5c554c678649).
The client stack stays open with inherited Actions disabled.

The [command record](huo-fork/commands.md) explains the original palette, local ranking,
F6 focus model, browser history and legacy entry links. Tasks and files are fixtures.
The live application, updater and account boundaries are unchanged. The local build,
17 Node tests and 154 focused Python checks passed, including 17 new browser cases.

Ubuntu on [#603](https://github.com/Marcobm1/baton/pull/603) caught a UX-02 test race
on `dcf60673`. Holding the PC worker until after the preference change reproduced it
locally. A sandbox answer does not imply the PC check has started. The
[concurrency test](../tests/test_ux02_accounts.py) now holds the shared worker before
its first preference read or inside the fake CLI. Both devices share one task.
Disabling the provider produces zero or one fake CLI call respectively, and the
remaining client receives `off` in both cases. All 37 targeted checks passed locally
with Chromium enabled. Production account behaviour is unchanged.

Check the five Baton jobs before merging. Matched visual approval and device checks
remain open. HF-10 follows with adaptive details, child views and checks for stale PR data.

## HF-10 | Adaptive details and child views (2026-12-27)

Baton [#603](https://github.com/Marcobm1/baton/pull/603) merged as `4ce395f1` after
all five checks passed on `ce727d8a`. Both HF-10 branches use `codex/hf10-details`.
[Client PR #7](https://github.com/Marcobm1/huo-client/pull/7) builds on client PR #6.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/fa84852f7cb23ee10dfcdb0a7ccb28342b292014).
The client stack stays open with inherited Actions disabled.

The [details record](huo-fork/details.md) covers the original adaptive card, sheet,
tabs and child header. Open the fourth pull request, then switch from a completed
worker to a waiting worker without a pull request. The test host uses real task to
thread links in a disposable database. All content and checks are synthetic. No
live actions, production routes or updater changes are included.

The local build, 23 Node tests and 164 focused Python checks passed, including nine
new Chromium cases. They cover keyboard and touch, preserving the draft and reading
position, delayed reads, the transition to a sheet and 320 px with XL type.
Check all five Baton jobs before merging. Matched visual approval and device checks
remain open. HF-11 covers the virtual timeline. HF-21 covers live worker relationships.

## HF-11 | Conversation timeline (2026-12-27)

Baton [#604](https://github.com/Marcobm1/baton/pull/604) merged as `49edaa1f` after
all five checks passed on `97df9a30`. Both HF-11 branches use `codex/hf11-timeline`.
[Client PR #8](https://github.com/Marcobm1/huo-client/pull/8) builds on client PR #7.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/4d890edc67e6d8ab9ed0f9470b94b714a771cf90).
Keep the client stack open with inherited Actions disabled.

The [timeline record](huo-fork/timeline.md) covers the original virtual list,
message layout, reading position, search, range selection, copy and local speech.
Try finding `amber lighthouse` in the offline chat. The loopback fixture opens
with 48 of 1,248 messages and reads earlier pages only on demand. All messages
are fictional. Production routes, account handling and the updater are unchanged.

The local build, 33 Node tests and 175 focused Python checks passed, including
ten new Chromium cases. The first upward wheel on a short chat now stays up.
The Windows suite passed 4,665 tests with 703 skips. Check all five Baton jobs
before merging. Matched visual approval, device and real voice checks remain
open. HF-12 covers work logs and rich output.

## HF-12 | Work log and rich output (2026-12-27)

Baton [#605](https://github.com/Marcobm1/baton/pull/605) merged as `f656ad13` after
all five checks passed on `8a04c6c3`. Both HF-12 branches use `codex/hf12-output`.
[Client PR #9](https://github.com/Marcobm1/huo-client/pull/9) builds on client PR #8.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/0554fa01c7b043b2bdfe7544db49520c1302efc1).
Keep the client stack open with inherited Actions disabled.

The [output record](huo-fork/output.md) covers grouped tool activity, commands,
formatted answers, file and image previews, maths, diagrams and isolated HTML.
Stage the existing renderer with `python tests/hf04_export.py PATH_TO_CLIENT/huo`
before building. Replay 160 synthetic reads in Atlas and check Release notes for
the rich answer. Persistence still limits saved tool snapshots to 80 per message.
The server fixture simulates a longer stream without changing production storage.

Local TypeScript, bundle and 42 Node checks passed. The Windows suite passed
4,665 tests with 703 skips. A separate browser-enabled run passed 192 focused
checks, including 17 new Chromium cases. Check all five Baton jobs before merging.
The pilot remains read-only. Matched visual approval, real devices and live tool
traffic remain open. HF-13 covers the composer and drafts.

## HF-13 | Composer and drafts (2026-12-28)

Baton [#606](https://github.com/Marcobm1/baton/pull/606) merged as `74475141` after
all five checks passed on `c461cce2`. Both HF-13 branches use `codex/hf13-composer`.
[Client PR #10](https://github.com/Marcobm1/huo-client/pull/10) builds on client PR #9.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/cce9760eb1ac746bb76c407567ed013536c32e40).
Keep the client stack open with inherited Actions disabled.

The [composer record](huo-fork/composer.md) covers the original rich editor,
plain Markdown, project paths, attachments, quoting and optional text recovery.
Try the first local turn in Atlas → New conversation. The editor stays mounted.
Only the offline example can add messages to this tab. The loopback server and
installed app have no new write path. Files and quotes never enter draft storage.

Local TypeScript, bundle and 50 Node checks passed. The general Windows suite
passed 4,665 tests with 703 skips. All 213 focused checks passed across two
runs, including 21 new Chromium cases for native composition, cold recovery
and failed or superseded local submissions.

Require all five Baton checks before merging. Device tests, live sends and
matched visual approval remain open. HF-14 covers models and reasoning.
Use one unsent draft and check all four providers, unsupported options,
keyboard, touch and explicit confirmation before switching an active session.

## HF-14 | Models and reasoning (2026-12-28)

Baton [#607](https://github.com/Marcobm1/baton/pull/607) merged as `e016aeac` after
all five checks passed on `9c9a9ef`. Both HF-14 branches use `codex/hf14-models`.
[Client PR #11](https://github.com/Marcobm1/huo-client/pull/11) builds on client PR #10.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/3239478c07597c05d6187302ff350688549bb21d).
Keep the client stack open with inherited Actions disabled.

The [picker record](huo-fork/models.md) covers the provider rail, search, favourites,
model rows, supported reasoning levels and speed. Start with a draft in Atlas →
New conversation. Check four providers and the local examples. Conversations
with messages ask before applying a change. Open Settings → Default models
and compare tasks, schedules and the three debate roles. All choices stay
in the tab. Examples use synthetic catalogues. There is no live discovery,
new permission control, account action or write request.

Local TypeScript, bundle and 56 Node checks passed. The general Windows suite
passed 4,665 tests with 703 skips. All 236 focused checks passed together.
The 22 new Chromium cases cover response reordering, retry, keyboard, touch,
editor identity, independent defaults and confirmation.

Require all five Baton checks before merging. Physical devices, production traffic
and matched visual approval remain open. HF-15 covers explicit account readiness.
Keep the host and container separate and preserve Confirm.

## HF-15 | Account readiness (2026-12-28)

Baton [#608](https://github.com/Marcobm1/baton/pull/608) merged as `c7900692` after
all five checks passed on `e5b8e41`. Both HF-15 branches use `codex/hf15-accounts`.
[Client PR #12](https://github.com/Marcobm1/huo-client/pull/12) builds on client PR #11.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/eeda00b75cacba3b725b9a24e03dd2461c8b3f7f).
Keep the client stack open with inherited Actions disabled.

The [account record](huo-fork/accounts.md) covers the provider panel, independent
session checks, setup and PC quota. Try Connect accounts in Projects and in a
chat with a draft and an attachment. Check Claude Code's signed-in PC and
signed-out container. Return to the draft. Settings, command search and reload
never trigger checks. Confirm stays in the container. Both sample transports use
fixed data. No provider tools, credentials, installation or host fallback.

Local TypeScript, bundle and 63 Node checks passed, as did all 255 focused tests.
The general Windows suite passed 4,667 tests with 703 skips and six warnings.
The 18 new Chromium cases cover explicit checks, retry, cancellation, delayed
replies, touch, keyboard and larger type. On phones Clear draft moved into
Draft options to preserve full-size controls at 320 px with XL text.
The local gallery covers 48 combinations.

Require all five Baton checks before merging. Physical devices, production traffic
and matched visual approval remain open. HF-16 depends on HF-12, HF-13 and HF-15.
Replay a dropped turn, a server restart and late events after switching threads.
Check for lost text, crossed updates and duplicate subscriptions.

## HF-16 | Live reads and recovery (2026-12-28)

Baton [#609](https://github.com/Marcobm1/baton/pull/609) merged as `2d897e39` after
all five checks passed on `08c9535`. Both HF-16 branches use `codex/hf16-live`.
[Client PR #13](https://github.com/Marcobm1/huo-client/pull/13) builds on client PR #12.
The Baton workflow pins [the client revision](https://github.com/Marcobm1/huo-client/commit/6e8066b3bf379e92366c1bd014f04b7a538e58f9).
Keep the client stack open with inherited Actions disabled.

The [recovery record](huo-fork/live.md) covers the opt-in loopback streams and
the portable example. Open the first Atlas conversation, leave a draft and choose
Replay a disconnection. Watch the partial answer become a single saved message.
Visible tabs share ownership and only exchange change names. The owner shows
partial replies. Each tab reads its own committed data. Hidden pages release
their watchers. No live agent, provider session, Telegram delivery or writes.

TypeScript, 115 input checks, 53 package notices and 73 Node tests passed.
All 273 pilot and UI checks passed, including 16 HF-16 Chromium cases.
The local gallery covers seven states, three widths and two themes.
On [#610](https://github.com/Marcobm1/baton/pull/610), the pilot at `75535f57`
timed out reopening Quick switch. A slow-frame replay showed Enter reaching
the new composer. The keyboard test now verifies focus after each navigation
and when the search reopens. All 61 focused checks passed locally.
At `8ea18b9a` that case passed, but the plain editor check timed out after the
toggle closed its own menu. Verify the Markdown and rich text in their editors
and inspect the checkbox on reopening, including the phone layout. The 43
editor, keyboard, replay and width checks passed together locally.

A mobile regression showed why the footer must follow a growing live answer
only when the reader was already at the bottom. Keep the saved view and the
editor mounted through refresh failures.

Require all five Baton checks before merging. Physical devices, production traffic
and matched visual approval remain open. HF-17 depends on HF-16. Check pending
decisions across panel changes and phone widths, read-only denials and Stop
while a reply is arriving. Keep sends for HF-18.

## HF-17 | Review requests before sending (2026-12-28)

Baton [#610](https://github.com/Marcobm1/baton/pull/610) merged as `c44e88e8` after
all five checks passed on `6fec257`. HF-17 uses `codex/hf17-decisions` in both
repositories. [Client PR #14](https://github.com/Marcobm1/huo-client/pull/14)
builds on client PR #13. The Baton workflow pins
[the client revision](https://github.com/Marcobm1/huo-client/commit/812c1c58a87ee315814e1ad71e6699937ab52ecb).
Keep the client stack open with inherited Actions disabled.

The [decision record](huo-fork/decisions.md) maps each control to its production
checks. In Atlas → Release notes, choose Review sample requests. Keep a draft
while reviewing a command, answering a question, checking a plan or choosing a
worker. Mode changes require an idle turn. End a goal independently of Stop.
A covering panel identifies the parent conversation and can stop its reply.
The first Atlas chat also retains partial answers when a replay is stopped.

Only an explicit loopback test profile can accept decisions. It defaults to a
read-only device. The exercise rechecks the token, device, turn, request, offer
and revision on the server. Losing a confirmation triggers a read and never a
second POST. Keep the offline build free of transports. Real sends, agents,
credentials, device permissions and self-update stay outside this exercise.

TypeScript, 122 pinned source checks, 53 package notices and 81 Node tests passed.
Seven contract tests and 14 browser cases cover decisions, including old turns,
lost receipts, a revoked device, simultaneous answers and a late denial after
Stop. The offline comparison covers 390, 1440 and 1920 px in both themes and
the Huo palette at XL size. The 320 px check covers the compact request header
and a wrapping model name. Long drafts leave the last reply in view. Keep the
synthetic example in the selected language.

All 294 pilot and UI checks passed before the final long-draft adjustment.
The 71 focused checks then passed on the pinned build, including the added
XL draft case. The full local run had 4,675 passes, 703 skips and one timeout
in HX-70 on Chromium's cache clear. Its module passed on retry (13 passed,
two skipped) and the affected case passed again alone. Ruff and STATUS passed.

Require all five Baton checks before merging. Physical devices and matched
visual approval remain open. HF-18 follows HF-17. Verify one turn per user
action across retries, disconnections, rejection and failed launch, including
local models, helper threads, worktrees and host mode.

## HF-18 | Send, queue and resume (2026-12-28)

Baton [#611](https://github.com/Marcobm1/baton/pull/611) merged as `d381bcb4`
after all five checks passed on `c2d2a6f`. HF-18 uses `codex/hf18-turns` in both
repositories. [Client PR #15](https://github.com/Marcobm1/huo-client/pull/15)
builds on #14. The Baton branch pins `f054bd4651056fc74f636cdbcd6ac7e4b4bb6331`
for review. Keep the client stack open. Require all five Baton checks.

In Beacon → Flight board, choose Try sending and queuing. The [turn pilot](huo-fork/turns.md)
adapts the primary action and queue rows. Stop holds pending messages even
after Resume. Send now releases a message. The sidebar follows the exercise.
Try steering, a helper and local delivery. Fork and rewind preserve the
original. A handoff carries just the reviewed note. Each version owns its draft.
The dedicated loopback profile checks device and launch policy, message
identity and revision. A lost acknowledgement triggers a read before manual
retry. Only the matching draft version may clear. Both exercises are synthetic
and text-only. Production delivery and the installed app remain unchanged.

Local checks passed for the build, 123 pinned inputs, 53 package notices,
89 Node tests and 320 pilot and UI checks. After the sidebar and quote fixes,
70 focused checks passed on the pinned build including 13 HF-18 contract and
13 HF-18 Chromium cases. The full Python run had 4,676 passes and 703 skips.
Ruff and STATUS passed. Reviewed 390 and 1440 px in both themes and checked
keyboard submission and 320 px XL. The offline gallery has 48 examples
across three widths and two themes. Physical devices and matched visual
approval remain open.

HF-19 follows HF-18. Check thread isolation, cancelled paste, denied device
access and unsent files. Keep downloads, capture, uploads and delivery explicit.
The production session rehearsal belongs to HF-22.

## HF-19 | Files, voice and sharing (2026-12-29)

Baton [#612](https://github.com/Marcobm1/baton/pull/612) merged as `9b528904`
after all five checks passed on `5abf645`. HF-19 uses `codex/hf19-media` in
both repositories. [Client PR #16](https://github.com/Marcobm1/huo-client/pull/16)
builds on #15. Baton pins `1a8c66a44aea216714e8b1ecaa89a6672844e1e5`
for review. Keep the client stack open. Require all five checks in Baton.

Try Beacon → Flight board → Draft options → Try receiving a share.
The [media pilot](huo-fork/media.md) adds file viewing, slash suggestions,
paste review, one-shot share intake, local speech and screenshot capture.
Only explicit Send and Queue can carry files to the disposable test server.
It drops bytes after verification and binds the receipt to the conversation.
The portable build keeps files in the tab. Dictation requires installed
on-device browser recognition. No provider, real microphone, external share,
device download or production session was used during validation.

The full local suite passed with 4,696 tests and 703 skips. The first pilot
and UI run passed 328 checks. On the final build 82 focused checks passed,
including seven new file contract cases and eleven new browser cases.
TypeScript, 126 pinned inputs, 53 package notices, 106 Node tests, Ruff and
STATUS passed. Checked keyboard and 390 and 1440 px in both themes. The
48 local previews include 1920 px and XL. Physical devices, production
integration and matched visual approval remain open.

## HF-20 | Model debates from chat (2026-12-29)

Baton [#613](https://github.com/Marcobm1/baton/pull/613) merged as `7f604a6a`
after all five checks passed on `25efd43`. HF-20 uses `codex/hf20-debates` in
both repositories. [Client PR #17](https://github.com/Marcobm1/huo-client/pull/17)
builds on #16. Baton pins `eee65482122b124aa3607fe66de4e731b44dfd02`
for review. Keep the client stack open and require all five checks in Baton.

Try the [debate examples](huo-fork/debates.md) in New conversation.
A complete request can start immediately. Incomplete requests keep the
matched choices and use the shared model picker. The card keeps progress
and the conclusion available outside the transcript. Town Hall links back
to visited chats. The disposable fixture checks live turns, synthesis failure,
retry, Stop and recovery by request ID. Files, quotes and later edits stay
in the chat. The portable file uses scripted replies and forgets debates
on reload. There is no production connection or change to the installed app.

Local checks covered the Python suite (4,703 passed, 703 skipped), 119 Node
tests, TypeScript, 126 pinned inputs and 53 package notices. All 355 pilot
and UI checks passed after correcting the mobile width assertion. A final
22 focused checks passed, including edits during both server requests.
The 18 debate cases cover keyboard, 320 px XL, phone and desktop in both themes.
The 48 local gallery captures include 1920 px. Physical devices, production
sessions and matched visual acceptance remain open.

## HF-21 | Related agents and conversation versions (2026-12-29)

[Baton #614](https://github.com/Marcobm1/baton/pull/614) merged as `f2685c3c`
after all five checks passed on `573d0e9`. HF-21 uses `codex/hf21-lineage`
in both repositories. [Client PR #18](https://github.com/Marcobm1/huo-client/pull/18)
builds on #17. Baton pins `cdaae2961277ef0ece9ae84628c6e653c47ded43`
for review. Keep the client stack open and require all five checks in Baton.

Try the [related agents and handoffs](huo-fork/lineage.md) in Atlas and
Beacon. Atlas has an agent with a report and a pending question. Switch to
another tab and collapse to recover the draft and selection. In Beacon,
stop one helper, create a handoff and return to it from the original chat.
Only the selected version exposes recent messages. Original task reports
and PRs stay with the original. The offline exercise has no real agents.
The loopback fixture also simulates results and failures independently.
There is no production route, account connection or installed client change.

Local checks covered 4,710 Python passes and 703 skips, 127 Node tests,
TypeScript, 126 pinned upstream sources and 53 package notices. All 373
pilot and UI checks passed after synchronising the test responses. The nine
new browser cases cover keyboard navigation, phone and desktop layouts,
version isolation and individual helper controls. Private comparisons cover
390, 1440 and 1920 px in both themes and the narrow 320 px XL view.
Real devices and matched visual approval remain open.

## HF-22 | First signed-in chat rehearsal (2026-12-29)

[Baton #615](https://github.com/Marcobm1/baton/pull/615) merged as `6a7d513d`
after all five checks passed on `a2a820b`. HF-22 uses `codex/hf22-rehearsal`
in both repositories. [Client PR #19](https://github.com/Marcobm1/huo-client/pull/19)
builds on #18. Baton pins `185a7941f4070c80a48b03fa2f33102fb69f3a05`.
Keep the client stack open and require all five checks in Baton.

The [rehearsal](huo-fork/integration.md) packages the web client with its
licences, lockfile and hash manifest. Test only in a fresh loopback profile.
Both clients share the real Baton login and synthetic history. Return to the
same chat by keyboard, disable the preview and check a stale tab containing
a draft and a local file. The installed app has no preview route and needs
no new runtime. No real accounts, agent writes or rollout are involved.

Local checks passed for TypeScript, 130 Node tests, 433 pilot and UI cases,
Ruff and the status map. The general Python run had 4,752 passes, 704 skips
and one lost worker in an unrelated resume case. The serial rerun passed
all 86 selected cases that ran, including that one, with three skips.
The matched trial lowered the median across 90 cross-provider switches
from 326.65 to 49.55 ms. Investigate the 30.4% cold transfer increase before
deployment. Private captures cover 390 and 1440 px in both themes.
Matched visual approval and device checks remain open.

## HF-23 | Files and project search (2026-12-29)

[Baton #616](https://github.com/Marcobm1/baton/pull/616) merged as `fe10326f`
after all five checks passed on `727c8ce`. HF-23 uses `codex/hf23-files`
in both repositories. [Client PR #20](https://github.com/Marcobm1/huo-client/pull/20)
builds on #19. Baton pins `6bfa585baf004057969d62b108f183262dec5c8a`.
Keep the client stack open and require all five checks in Baton.

[Files and search](huo-fork/files.md) covers the lazy explorer, line jumps,
tabs, editing and previews. Search for Waypoint 180. Edit the line, switch
tabs and return to check the draft, caret and scroll. Change the same file
from a second tab before saving to verify the conflict keeps both versions.
Only the opt-in signed-in rehearsal writes to disk, inside a temporary project
with seven invented files. The portable example resets edits on reload.
Live projects, device checks, visual acceptance and production remain open.

Local checks covered 4,769 Python passes and 703 skips, 141 Node tests,
TypeScript, 133 pinned sources and 53 package notices. All 450 pilot checks
passed, including ten new contract and seven browser cases. Private comparisons
cover 390 and 1440 px in both themes. Spanish offline checks also cover
320, 820 and 1920 px, with XL at 320 and 820.

## HF-24 | Changes and review (2026-12-29)

[Baton #617](https://github.com/Marcobm1/baton/pull/617) merged as `089166ee`
after all five checks passed on `c2c95704`. HF-24 uses `codex/hf24-review`
in both repositories. [Client PR #21](https://github.com/Marcobm1/huo-client/pull/21)
builds on #20. Baton pins `e31074705ec7db6fc03c746a96005318d1697efc`.
Keep the client stack open and require all five checks in Baton.

[Review](huo-fork/review.md) compares a 100-file task or a three-file turn.
The first read fetches the inventory and one patch. Use Alt+Down to skip to
the next change, hide whitespace and add a local comment. Change the test
revision before confirming another note. Both notes must stay readable
without linking to the replacement lines. Check Back with an unsent draft.
Only the opt-in test profile and the offline example expose this viewer.
Live repositories, physical devices, matched visual approval and production
activation remain open.

Local checks covered 156 Node tests, TypeScript, 140 pinned sources and 53
package notices. All 395 pilot checks and 78 related UI checks passed.
Ten new contract and seven browser cases cover review. The extra Back
and comment focus assertions also passed on the packaged portable file.
The general Python run passed 4,778 tests and skipped 703. A temporary
worktree verification failed during one queue test. All 81 cases in the
serial rerun passed, including the full queue module. No queue code changed.
Private comparisons cover 390 and 1440 px in both themes. Spanish offline
checks also cover 320, 820 and 1920 px, with XL at 320 and 820.

## HF-25 | Git and worktrees (2026-12-29)

[Baton #618](https://github.com/Marcobm1/baton/pull/618) merged as `1bcceb59`
after all five checks passed on `c0cffa8`. HF-25 uses `codex/hf25-git`
in both repositories. [Client PR #22](https://github.com/Marcobm1/huo-client/pull/22)
builds on #21. Baton pins `afacc7ad26036e159093d53aa3e8f265510c0d8b`.
Keep the client stack open and require all five checks in Baton.

The [Git rehearsal](huo-fork/git.md) adds branch search and change counts
under chat, worktrees from a chosen base and commits of selected files.
The portable sample keeps state in memory. The opt-in server uses real Git
in two temporary repositories plus a plain folder. Setup and checks are
simulated and require confirmation. Cleanup preserves the branch and
refuses dirty or redirected copies. A conflict keeps the draft and clears
the selection. Returning during an interrupted refresh resumes only the read.

Local checks covered TypeScript, 174 Node cases, 149 pinned sources and
53 package notices. The general Python run passed 4,788 and skipped 703.
The pilot run passed 409 cases including all nine new Git contract and
six browser tests. One short history fixture crossed two viewports with
the Git row. The scrolling test now covers both the original 900 px window
and a short history at 980 px. All 11 history cases passed on rerun.
A separate package and Git run passed 94 cases and skipped nine. All
eight classic browser cases then passed with visual testing enabled.
The POSIX hook test is platform-specific.
Private comparisons cover eight states, 390 and 1440 px, both themes,
and additional Spanish checks at 320, 820 and 1920 px. Physical devices,
matched visual approval, live projects and production activation remain open.

## HF-26 | Pull requests and issues (2026-12-29)

[Baton #619](https://github.com/Marcobm1/baton/pull/619) merged as `4c192c59`
after all five checks passed on `dbd6fbf`. HF-26 uses `codex/hf26-pulls`
in both repositories. [Client PR #23](https://github.com/Marcobm1/huo-client/pull/23)
builds on #22. Baton pins `3fcfbea66c6321dc5c7739e922d46f20ae02d970`.
Keep the client stack open and require all five checks in Baton.

The [PR and issue rehearsal](huo-fork/pulls.md) adapts list rows, filters,
detail tabs, comments, checks and review choices to the existing GitHub
policy. The original conversation can link to entries and follow one
open PR at a time. Changing the link stops the watch. The signed-in
fixture validates session, package, origin, CSRF, revision and commit
against invented entries and a fake transport. A moved commit rejects the
action and preserves the draft. The portable sample stays in memory.

Local checks covered TypeScript, 194 Node tests, 162 pinned inputs and
53 package notices. The general Python run passed 4,788 and skipped 703.
Another 140 checks covered the existing PR and watch code, packaging and
contracts. The first pilot run found that linked rows displaced the agent
controls at 320 px with XL text. The upstream scrolling treatment fixed
the regression and all 429 pilot cases passed on rerun. After the final
narrow header adjustment, 93 checks passed against the pinned client,
including the 18 HF-26 cases and a new check for split PR numbers.
Private comparisons cover eight views, two widths and both themes.
Additional Spanish checks cover 320, 820 and 1920 px. Physical devices,
matched visual approval, persistent watches and live adoption remain open.

## HF-27 | Terminal drawer (2026-12-29)

[Baton #620](https://github.com/Marcobm1/baton/pull/620) merged as `de20b99c`
after all five checks passed on `c40950c`. HF-27 uses `codex/hf27-terminal`
in both repositories. [Client PR #24](https://github.com/Marcobm1/huo-client/pull/24)
builds on #23. Baton pins `db277c29a7d15050cf43393d73ed2e6872d6fece`.
Keep the client stack open and require all five checks in Baton.

The [terminal rehearsal](huo-fork/terminal.md) adapts drawer controls,
group navigation, splits and focus. Each chat keeps its own drafts.
Opening only reads sessions. Reconnect recovers a lost reply by reading
the latest state. The signed-in fixture requires explicit opt-in and
uses Huo's terminal with a simulated device. The portable sample stays
in memory. Neither starts a shell. Live streams, interactive rendering,
physical devices and matched visual approval remain open.

Local checks covered TypeScript, 216 Node tests, 166 pinned inputs and
53 package notices. The general run passed 4,808 and skipped 703. A
sidebar test now verifies focus after modal dismissal. A mobile split
keeps the latest output visible unless the user scrolled up. All 19
terminal checks and four sidebar cases passed on the final client.
The full rerun passed all 448 pilot tests. The private gallery covers
eight views, two widths and both themes.

## HF-28 | Browser previews (2026-12-29)

[Baton #621](https://github.com/Marcobm1/baton/pull/621) merged as `9686ba93`
after all five checks passed on `18b466bf`. HF-28 uses `codex/hf28-browser`
in both repositories. [Client PR #25](https://github.com/Marcobm1/huo-client/pull/25)
builds on #24. Baton pins `a4ee740b7df2915283bd0061129d482e647779f3`.
Keep the client stack open and require all five checks in Baton.

The [browser rehearsal](huo-fork/browser.md) ports navigation, device
controls, scaling and focus return. Signed-in tests use Huo's WebViews
for an isolated snapshot of either Atlas example. No arbitrary address,
shell or agent action reaches the guest. The portable file has script-free
sandboxed frames, fixed selection regions and simulated logs. Session
streaming, physical devices and matched visual approval remain open.

Local checks covered TypeScript, 234 Node tests, 173 pinned inputs and
53 package notices. The general run passed 4,818 and skipped 703. All
21 focused checks passed after correcting the 320 px header and focus
return. Opening the console keeps the selection and reuses the capture.
The pinned client passed all 469 pilot checks. The private gallery spans
eight states, two widths and both themes. The separate [browser job](testing.md#browser-tests-in-ci)
now has 30 minutes including setup after a cancellation at 94% progress.
The 180-second limit on each test stays in place.

## HF-29 | Projects and task maps (2026-12-29)

[Client PR #26](https://github.com/Marcobm1/huo-client/pull/26) stacks
on #25. Both repositories use `codex/hf29-projects`. Baton pins
`f9fda63ea66dfc74674c753ea85924da1e9dcb6b`. Keep the fork stack
open. Require all five checks before merging the Baton branch.

The [Projects rehearsal](huo-fork/projects.md) reuses the table, pin button,
settings and inspector. Two sample STATUS plans feed an editable graph,
a grouped list, owner actions and task drafts. Only an explicit action
can fill an empty Atlas chat. The signed-in rehearsal stores defaults by
repository and generates demonstration keys behind a metadata-only API.
The portable HTML uses in-memory examples. Real projects and keys stay
in the existing app. Physical checks and visual sign-off remain open.

Verified 175 source pins, 53 package notices, 252 Node tests and 4,828
general Python tests with 703 skipped and all 492 pilot checks against
the pinned package. The targeted checks cover project
isolation, stale revisions, focus return and retained drafts. The private
gallery covers 48 screenshots. See the project notes for limits.

[Baton #622](https://github.com/Marcobm1/baton/pull/622) and
[#623](https://github.com/Marcobm1/baton/pull/623) merged in order as
`d1e96c2f` and `a72f7b92`. Both passed all five checks. The final tree
matched the tested HF-29 tree.

## HF-30 | Inbox and notifications (2026-12-29)

Both repositories use `codex/hf30-inbox`.
[Client #27](https://github.com/Marcobm1/huo-client/pull/27) builds on #26.
Baton pins `39854c5aabdec87afb1e0198092f101adce298b6`. Keep the fork
stack open and wait for all five checks before merging Baton.

The [inbox rehearsal](huo-fork/inbox.md) adapts the workflow list, keyboard
navigation and notification gate. A visible tab can claim one synthetic
alert. Following a link, reading and snoozing never answer a request.
The sample is tab-local. The signed-in rehearsal synchronizes decisions,
read marks and snooze across tabs. The existing inbox, Telegram, voice,
desktop and mobile integrations and automatic updates remain in service.

Verified 178 pinned inputs, 53 package notices, 267 Node tests, 21 new
contract cases and 12 new browser cases. The general suite passed 4,849
tests with 703 skipped. All 525 automated pilot cases passed. Checked
keyboard, touch and a 67-image gallery at 390 and 1440 px, with additional
XL and contrast cases.
Physical device checks, native delivery and final visual sign-off remain open.

## HF-31 | Task history and queue (2026-12-29)

[Baton #624](https://github.com/Marcobm1/baton/pull/624) merged HF-30 into
main at `de5ddf31`. Both HF-31 branches use `codex/hf31-tasks`.
[Client #28](https://github.com/Marcobm1/huo-client/pull/28) builds on #27.
Baton pins `df2928b0daab6ff7ef6496ff927d0a31e3633814`. Keep the fork
layers open and merge Baton only after all five checks pass.

[Tasks](huo-fork/tasks.md) fills the available pane. The inspector switches
to a single view on narrow screens. History has 381 sample records and
the queue starts with 13 rows. Check a failed task, replay the last step,
queue a retry, follow it to the original and move it using the keyboard.
Filters disable reordering. A stale write triggers a fresh read and a lost
create reply can be recovered without a second submission. Only the opted-in
test server shares queue state across tabs. Production tasks are unchanged.

Local verification covered the build, 286 Node tests, 4,880 general tests,
565 pinned pilot cases and the 39-image gallery at two primary widths and
three XL widths. Real execution, device tests and final visual approval
remain open.

During [Baton #625](https://github.com/Marcobm1/baton/pull/625) the
[390 px browser case](https://github.com/Marcobm1/baton/actions/runs/52614312568/job/162812293981)
failed when reopening a chart after viewing its code. Delaying the height
report locally reproduced the miss. The toolbar moved 22 px between aiming
and pressing. The [HX-63 test](../tests/test_hx63_visuals.py) now waits for
the same layout signal on both mounts. All three delayed runs and 58 local
HX-63 and HF-31 cases passed with the original click and timeout. Production
chat behavior is unchanged.

## HF-32 | Helpers and notes (2026-12-29)

[Baton #625](https://github.com/Marcobm1/baton/pull/625) merged HF-31 into
main at `bf14da0f` after five green checks. Both HF-32 branches use
`codex/hf32-helpers`. [Client #29](https://github.com/Marcobm1/huo-client/pull/29)
builds on #28. Baton pins `fa378cc347a801cda85a1dc673e4aa2cb3806c68`.
Keep the fork stack open and merge Baton only after all five checks pass.

[Helpers](huo-fork/helpers.md) opens from the Huo menu, quick switch or
Alt + H. Dismiss the reviewer's proposal and undo it in Inbox. Save a
suggestion, toggle a skill and try an in-app reminder. Check that the
editor has a separate draft, memory, skills and alerts. Shift Left shows
a recorded check and a reversible memory choice. Only the opted-in
rehearsal shares helper data across tabs. Live helpers, notifications,
global rules and the installed app are unchanged.

The build, 301 Node tests and 4,900 general tests passed. The 594 pilot
cases passed across runs after correcting a conflict test that omitted
build headers. The final test uses the real rehearsal response.
The 50-image gallery includes 390 and 1440 px in both themes and three XL
widths. An extra 7 px of overflow at 320 px went away when the note row
reserved space for its touch target. Live integration, physical devices
and final visual acceptance remain open.

## HF-33 | Town Hall, schedules and teams (2026-12-29)

[Baton #626](https://github.com/Marcobm1/baton/pull/626) merged HF-32 at
`6e74d65f`. Both HF-33 branches use `codex/hf33-debates`. [Client #30](https://github.com/Marcobm1/huo-client/pull/30)
builds on #29. Baton pins `57f162762b1343f4ceb853eff5d856f675c9576d`.
Keep the fork stack open and merge Baton only after all five checks pass.

[Town Hall](huo-fork/town-hall.md) shares turn rendering with the chat.
Search for a sentence in the transcript. Compare the completed discussion
with the stopped debate and failed synthesis. Check the original turns
and dissent, then open a separate team goal. Recommendations have no
action. New debate can stage a command in an empty draft. A simulated
run survives deletion of its schedule. Only the opted-in test server
shares schedule changes across tabs.

Local checks covered the build, 318 Node tests, 4,914 general tests and
619 pilot cases. The 53-image gallery includes 390 and 1440 px in both
themes plus XL text at three widths. The narrow reader keeps focus after
Enter and wraps long questions. Live agents, timers, physical devices
and final visual acceptance remain open. The TC roadmap is independent.

## HF-34 | Scheduled tasks, chat reminders and workflows (2026-12-30)

[Baton #627](https://github.com/Marcobm1/baton/pull/627) merged HF-33 at
`b5b45f10`. Both HF-34 branches use `codex/hf34-schedules`.
[Client #31](https://github.com/Marcobm1/huo-client/pull/31) builds on #30.
Baton pins `d90e1aeb6adce809bac59a7aadb27e8f81bf0538`. Keep the fork stack
open and merge Baton only after all five checks pass.

[Schedules](huo-fork/schedules.md) share the form, test clock and run
feed across three separate routes. From 08:00 UTC on 28 March 2026,
advance an hour and check that tomorrow's Madrid run stays at 10:00
local time. Cancel the reminder, retry the failed webhook and inspect
both attempts. The sample and opt-in rehearsal use invented data only.
Leave the real scheduler, updater, Town Hall and helper entry points
alone. HX-129 and a live cutover remain open. Verified the build,
334 Node tests, 21 contract cases, nine dedicated browser cases and
the local 53-image gallery including both themes and XL text. The
full pilot suite passed all 649 cases.

## HF-35 | Learn and Readings (2026-12-30)

[Baton #628](https://github.com/Marcobm1/baton/pull/628) merged HF-34 at
`9ded15ba`. Both HF-35 branches use `codex/hf35-learning`.
[Client #32](https://github.com/Marcobm1/huo-client/pull/32) builds on #31.
Baton pins `9a6fcb0740040114b7e0635e1200f0eb14efdbaa`. Keep the fork stack
open and merge Baton only after all five checks pass.

[Learn and Readings](huo-fork/learning.md) cover subjects, lessons,
a searchable library, review, notes and the reading log. Mark a lesson
as read and verify the demonstrated count stays separate. Miss a question
and find it in Review. Try editing the same note in two signed-in tabs.
The isolated index exercise, hints and Python check use fixed examples.
The live course, helper, runner and updater are unchanged. Keep project
links deferred. Verified the build, 348 Node tests, 17 contract cases,
nine dedicated browser cases and the local 60-image gallery at mobile
and desktop widths including light, dark and large text in forced colors.
All 675 pilot cases passed together.

## HF-36 | Settings and access (2026-12-31)

[Baton #629](https://github.com/Marcobm1/baton/pull/629) merged HF-35 at
`1dd2dcf1`. The branch also includes the Town Hall changes from
[#630](https://github.com/Marcobm1/baton/pull/630) at `3bce8150`.
Both HF-36 branches use `codex/hf36-settings`.
[Client #33](https://github.com/Marcobm1/huo-client/pull/33) builds on #32.
Baton pins `9650470b5cd5315ce8b4f0c6a1ef4c5819dd647e`. Keep the fork stack
open and merge Baton only after all five checks pass.

[Settings and access](huo-fork/settings.md) reuse upstream search ranking,
keyboard navigation and section controls. Open Alt+S, find a setting,
remap Projects, reload and reset. In Devices, approve a read-only sample
request and revoke it from a second tab. The signed-in rehearsal requires
`access=True`. A stale write must wait for a fresh read and a new action.
No real device is paired, no guest link is created and the live app is
unchanged. Verified the build, 365 Node tests, 18 contract tests, 11
dedicated browser cases and the local gallery with 78 images. HF-09 now
selects the exact command button to distinguish it from its shortcut editor.

## HF-37 | Usage, models and ranking (2026-12-31)

[Baton #632](https://github.com/Marcobm1/baton/pull/632) merged HF-36 at
`80b191ce`. Both HF-37 branches use `codex/hf37-usage`.
[Client #34](https://github.com/Marcobm1/huo-client/pull/34) builds on #33.
Baton pins `36643b52783bb5e0a3351dc6009f010e66e7dc45`. Keep the fork stack
open and merge Baton only after all five checks pass.

[Usage, models and ranking](huo-fork/usage.md) reuse the provider chart,
share bar, quota bars and tables. Compare the 5% window, a pending reset
and a missing report. Check that prices only affect estimates. Rate one
delegation and inspect its evidence from a second tab. The signed-in
rehearsal requires `usage=True`. Only invented data is used. Keep the
even-pace decision open and the existing app in place. Verified the build,
381 Node tests, 13 contract cases, 12 dedicated browser cases and the
local gallery with 71 images. All 729 pilot cases passed together.

## HF-38 | Machines and tools (2026-12-31)

[Baton #633](https://github.com/Marcobm1/baton/pull/633) merged HF-37 at
`378df3eb`. Both HF-38 branches use `codex/hf38-machines`.
[Client #35](https://github.com/Marcobm1/huo-client/pull/35) builds on #34.
Baton pins `1fe4c4bf1204f31deddf0b4fca9e04d35fe3ff32`. Keep the fork stack
open and merge Baton only after all five checks pass.

[Machines and tools](huo-fork/machines.md) adds six sections. Inspect and
stop the indexer, filter the logs, review tool and MCP permissions, clear
the sample cache and check the update status. The signed rehearsal needs
`machines=True`. A confirmation expires after 60 seconds and can be used
only once. No host action or key handling changed. Verified the build,
395 Node tests, 14 contract cases, 10 browser cases and a local gallery
of 133 images across both themes and the neutral and Huo palettes. The
full rerun passed all 753 pilot cases after synchronizing the sidebar test
with focus restoration when closing Details.

## HF-39 | Windows shell (2026-12-31)

[Baton #634](https://github.com/Marcobm1/baton/pull/634) merged HF-38 at
`1a32eba2`. Both HF-39 branches use `codex/hf39-windows`.
[Client #36](https://github.com/Marcobm1/huo-client/pull/36) builds on #35.
Baton pins `96d385fc6d86ca3aa6029fc3e00975e8312d72e2`. Keep the fork stack
open. Merge Baton only after all six checks pass, including windows-pilot.

The [Windows rehearsal](huo-fork/windows.md) needs `desktop=True` and the
signed-in package. F10 opens the menu. The native shell handles notices,
editing, options, pop-outs, tray and updates. Only a user action asks for
an update check. No installed copy, installer or startup path changed.
Local checks include the web build, 403 Node tests, 56 desktop rules,
5,004 general tests before the final browser assertions and 763 pilot cases.
Ubuntu caught a mobile width assertion that could miss overflow. Compare
content against the root client width and bound that by the test viewport.
All 23 focused width, session and bridge cases passed after the fix,
including both pop-out variants. Rechecked the gallery at 390 and 1440 px
in both themes and palettes. Electron runs only in the hosted Windows job.

## HF-40 | Android and installed web app (2026-12-31)

[Baton #635](https://github.com/Marcobm1/baton/pull/635) merged HF-39 at
`715fd8a7`. Both HF-40 branches use `codex/hf40-mobile`.
[Client #37](https://github.com/Marcobm1/huo-client/pull/37) builds on #36.
Baton pins `26844bbf5214545080d0083366eb7430e4dad392`. Keep the fork stack
open. Merge Baton only after all six checks pass, including windows-pilot.

The [mobile rehearsal](huo-fork/mobile.md) uses `mobile=True` and a temporary
signed-in profile. The existing worker handles sharing and offline recovery.
The native bridge, keyboard and safe insets are simulated. Receipt retries
keep text and files in the browser. The installed apps, update policy and
network access stay unchanged.

Local checks passed for the web build, portable client, 415 Node cases,
5,017 general tests and 789 pilot cases. A final run of 96 focused checks
includes all 13 mobile contract cases and 13 browser cases, with previous
Android versions and offline startup added after the full run. Reviewed
the local gallery and checked its controls at 390 and 1440 px. Physical
Android acceptance is HF-45, pending an opt-in build.

## HF-41 | Pilot parity audit (2026-12-31)

[Baton #636](https://github.com/Marcobm1/baton/pull/636) merged HF-40 at
`d055ab4f`. Both HF-41 branches use `codex/hf41-parity`.
[Client #38](https://github.com/Marcobm1/huo-client/pull/38) builds on [#37](https://github.com/Marcobm1/huo-client/pull/37).
Baton pins `c7fe11e6b3df5d6112960bfa0d83d455b951e755`. Keep the fork stack
open and merge Baton only after all six checks pass.

The [feature register](huo-fork/parity.md) reconciles 662 historical
rows, 115 route and template files and 464 method/path pairs. All 20
destinations opened in both builds at 390 and 1440 px in both modes.
The six served files and notices match HF-40. No live services were
connected. The quota chip, send limits, durable history changes, real
adapters and visual matching remain open. No cutover or device approval.

Local checks passed for 417 Node tests, both builds, the sealed package,
799 pilot cases and 108 final focused cases. The private gallery opened
all 188 images with responsive layout, keyboard navigation and zoom at
390 and 1440 px. The general run had one delayed Chromium profile cleanup on
Windows after 5,016 passes. That module passed alone (10 passed, two
skipped). Keep the original assertion.

## HF-42 | Reversible release rehearsal (2026-12-31)

Baton [#637](https://github.com/Marcobm1/baton/pull/637) merged at
`496e6a54`. Both HF-42 branches use `codex/hf42-release`. The open
[client #39](https://github.com/Marcobm1/huo-client/pull/39) builds on
#38. Baton pins `c17cc782f9da36793b6705ce23a91119a8540c20`.
The [release checks](huo-fork/release.md) run in a disposable profile.
A synthetic job keeps its progress during a return to classic chat.
A fresh app opens the same data. Update, boot and shell outcomes are
simulated. The existing updater and default routes are unchanged.

The old candidate hid a background draft after rollback in all four
size and theme combinations. The new one keeps the local editor and
attachment available, blocks stale saves and drops retries tied to a
retired ledger. An offline installed web entry can recover to classic.
Keep the tab open for attachments held only in memory.

Local checks passed for 419 Node tests, the build and offline sample,
and 840 pilot and appearance cases across two runs. A general run
passed 5,033 cases before the last contract additions. The final
focused checks exercise those additions with and without a built package.
The 46 offline regression cases passed. A private gallery opened all 25
captures at 390 and 1440 px, including zoom and keyboard navigation.

## HF-43 | Opt-in owner review (2026-12-31)

Baton [#638](https://github.com/Marcobm1/baton/pull/638) merged at
`564c97d0`. The branch `codex/hf43-owner` reuses the exact HF-42 client
from [#39](https://github.com/Marcobm1/huo-client/pull/39). The
[owner launcher](huo-fork/owner.md) signs in to an isolated profile
with invented conversations. The review tab controls activation, return
to classic and local feedback. It can never select an existing profile.
The default app and automatic updates stay unchanged.

The general run passed 5,067 cases with 703 skipped. Local checks also
covered the launcher, 151 candidate and appearance cases and 155
overlapping package, design and review cases. The private gallery
opened 28 captures at both widths. An early Windows shutdown interrupted
the last classic reads. The smoke check now waits for those reads and
closes both pages before shutting down the local listener.

Next, rehearse an upstream update on a disposable copy in HF-44.
Owner feedback (HF-46), the [HF-41 defects](huo-fork/parity.md#open-defects-and-acceptance-gates),
visual acceptance and the physical Android check (HF-45) remain open.
Neither a default change nor later removal of classic has been approved.

## Update protocol

At each work stop update this file in the same PR as STATUS.md. Record the
date, branch or PR, last verified revision, decisions, changed areas, evidence,
remaining uncertainties, dependencies, next action and how to verify it.
Use links instead of copying logs. Keep private prompts and user data out.
Replace superseded next steps. Keep long-term scope in huo-2.md and operational
history in Git. Never record a draft as merged or infer approval from CI.
