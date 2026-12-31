# Agents and orchestrator: new capabilities (2026-12-20)

Marco asked on 2026-12-20, with the second T3 Code batch running, for the next tasks to be
**new functionality**: the orchestrator, the agents and what surrounds them. The
[fourth study](t3code-review-4.md) was about interface, speed and reliability. This one
looks for things Huo cannot do yet.

## How it was done

Five readers (Claude Sonnet), each with one area, read T3 Code (`pingdotgg/t3code` at
`48de72d4`), Huo and Town Hall, with the open plans as the list of what not to repeat
(TC-13 to TC-30, DV-06 to DV-16, the fourth study). Four read T3 Code and returned 32
proposals; the fifth read what other tools for running several coding agents document today
and returned 8. Claude checked the claim behind each task below in today's code. What the
fifth reader says about other tools comes from the pages it names and was not checked again.

| Area | T3 Code read (main parts) | Proposals |
| --- | --- | --- |
| H. One agent coordinates others | `mcp/toolkits/orchestrator`, `OrchestratorMcpService.ts`, `delegatedTaskModes.ts`, `workflows/workflowAgent.ts` | 7 |
| J. What each agent can do | the Claude, Codex and Antigravity adapters, `ClaudeTextGeneration.ts`, provider capabilities in `contracts` | 8 |
| K. Tools and context for agents | every MCP toolkit, `McpToolAccess.ts`, `agentContextBudget.json`, `runOutput.ts` | 9 |
| L. Measure, choose, keep in check | `evals/`, `RunMetrics.ts`, `usage/`, `RuntimePolicy.ts` | 8 |
| M. Other tools (web) | the documentation of Claude Code agent teams, `/goal` and permission modes, the Codex and Conductor changelogs, Cursor's multi-agent judging, Kandev, Cline Kanban, Bernstein | 8 |

Two things shaped the proposals. First, Marco's decision of 2026-11-30 stands: no tool of
Baton's is offered to the CLI agents, so nothing new can call into Baton. Where T3 Code
gives agents an MCP server, the tasks here use what Huo already has: a fenced block in the
agent's answer, or a file in a folder of its worktree, read afterwards as hostile input and
acted on only after the owner's tap. Second, T3 Code has almost nothing for measuring
agents: no stored number per run, no anomaly signal, no routing from evidence. That part
comes from data Huo already keeps.

## First batch

Marco asked on 2026-12-20 to keep the queue supplied until 01:00 while quota lasts, so the
tasks enter `STATUS.md` a few at a time, as finished ones leave room (its 10 KB limit), in
this order: AO-01, AO-03, AO-04, AO-02, AO-07, AO-05, AO-06, AO-09, AO-08, AO-11, AO-10,
AO-12, AO-14, AO-13, AO-15, then AO-16, AO-19, AO-20, AO-17, AO-21, AO-22, AO-18 (written the
same evening from the "Later" table). AO-13 to AO-15 came from the fifth reader. One pull request per task. English and Spanish in `baton/i18n.py`; colours only in
`static/paper-night.css`; no emoji; no explanatory paragraphs on screen. Tests never need
the PC's real CLIs: use the fake CLIs under `tests/`.

State at 01:00 on 2026-12-21, when the launching stopped: merged AO-01 to AO-12 (all but the
ones below), AO-24 and AO-26; AO-14 and AO-13 were launched and still running. Not launched
yet, in this order: AO-40, AO-23, AO-30, AO-15, AO-16, AO-19, AO-20, AO-17, AO-21, AO-22,
AO-18. The tasks' agents took AO-25, AO-27, AO-28, AO-29 and AO-31 for Marco's live checks
in `STATUS.md`, so the tasks written here later are numbered AO-30 and AO-40. AO-23, AO-24,
AO-26, AO-30 and AO-40 are faults found that evening while the queue ran (PRs #413, #414,
#417, #427).

### AO-01

**A retry is told what the reviewer found** (H-02). In T3 Code an agent step with a typed
result gets up to two corrections on the same thread, each saying what did not fit
(`workflows/workflowAgent.ts:40, 382-416`). In Huo, `_build_scoped_prompt(task_spec,
workspace, mandate)` (`workflow_bridge.py:335`) takes no attempt number and no verdict:
attempt 2 of an orchestration task gets the prompt of attempt 1. The reviewer's findings are
stored (`orchestration_review.recorded_verdicts`) and used only to draw the page.

Work: for an attempt above the first, add to the prompt one block, fenced and labelled as
untrusted notes from a reviewer: the previous verdict's summary, each finding (criterion,
status, reason) and the masked end of any failed named-check output, 2,000 characters at
most. The attempt row says "Retried with the reviewer's notes".

Check: a unit test of the prompt builder with a stored rejected verdict: the findings are
there, a secret-shaped value is masked, attempt 1 has no block.

Done (2026-12-20, claude-code). `baton/retry_notes.py` builds the block: the summary, one
line per finding (`- criterion [status]: reason`), then the end of each named check whose
outcome is not `pass` (the end, because that is where a failure usually prints), all through
`secret_scrub.scrub` and cut at 2,000 characters. The fence markers are removed from the
notes, so a reviewer's text cannot close the block early. The bridge gets the verdicts from
the orchestration journal through `PolicyExecutionBridge.review_verdicts`, which
`OrchestrationService` sets; it reads the earlier attempts on the same database connection
inside `build_sandbox_run`, so no second lock is taken. It walks back from the attempt before
this one to the latest that has a verdict; an accepted verdict gives no notes. Any error
there is logged and the retry runs with the plain prompt, as before. When the notes went in,
`host_attempts.reviewer_notes` becomes 1 and the attempt row shows "Retried with the
reviewer's notes". Tests: `tests/test_ao01_retry_notes.py`, with a real first run, a real
host review and a real second sandbox launch.

### AO-02

**A follow-up resumes the agent's own session** (J-01). T3 Code re-attaches to the
provider's conversation (`ClaudeAdapter.ts:1335`, Codex `thread/resume`). Huo's chats
resume (`chat_claude.py:104`), but a task keeps no session id (none in `runner.py`,
`task_store.py`, `agents.py` or `next_step.py`): "Continue from the branch", a fix round and
the continuation after a restart each start a cold agent that reads the repository again.

Find out first, with the installed CLIs: whether `claude -p --resume <id>` works from a
worktree other than the one the session started in (Claude keys sessions by folder), and
whether `codex exec` prints a thread id it can resume. Write what you find in
`docs/agents-plan.md` under this heading.

Work: keep the session id from the Claude task's `system/init` line in a new
`tasks.agent_session` column (and Codex's, if the check allows). A follow-up of the same
agent runs with `--resume` and only the new instruction, in the original worktree when it
still exists. Whenever resuming is not possible or fails, today's text path runs. The task
page says "Resumed session". The id never goes to Telegram.

Check: a fake CLI that records its arguments: the second run carries the id; a missing
worktree or a failed resume falls back.

Findings (2026-12-20, Claude Code 2.1.330 and codex-cli 0.171.0, two empty folders A and
B, a code word said in A and asked for in B):

- Claude Code: `claude -p --resume <id>` run from B found the session started in A and
  answered with the code word; its `system/init` line showed B as `cwd`, so it works in
  the new folder. The id is in every stream-json event (`init`, `result`). An unknown id
  exits 1 at once with "No conversation found with session ID: …" and a `result` with
  `num_turns: 0`.
- Codex: `codex exec` prints `session id: <uuid>` in its header (`thread.started` with
  `--json`). `codex exec resume <id> -` from B remembered the code word, and `pwd` in it
  printed B: it works in the process's folder. `resume` takes `-m`, `-c` and
  `--dangerously-bypass-approvals-and-sandbox`, but no `-C`, `-s` or `--color`. An
  unknown id exits 1 with "thread/resume failed: no rollout found for thread id …".

So the original worktree is not needed: the follow-up runs in its own new worktree, which
already holds the earlier work (the PR branch, or the interrupted run's files), and the
prompt names the new folder and says the old one is no longer the agent's.

Done (2026-12-20, claude-code). `baton/agent_session.py` reads the id from the run's own
output (the start and the end of its log, only a UUID is kept) into `tasks.agent_session`;
`Runner.recover` also reads it from the log of a run a restart interrupted. A task whose
`start_from` still names an earlier task once its worktree exists (its open PR branch: a
follow-up or the CI fix round; `interrupted:<id>`: "Continue from the branch" or the
retry after a usage limit) resumes that task's session when it is the same agent (Claude
Code or Codex, with full permissions), trusted, not managed and not in a work folder.
The prompt (`agents.build_resume_prompt`) keeps the rules and gives only the text after
"My reply". If the CLI refuses the resume, the step says so and the whole prompt runs;
a branch or worktree that is gone already clears `start_from`, so it starts cold. The id
is passed only to the CLI: `tasks.resumed_from` names the earlier task, and the task page
shows "Resumed session" linking to it. Tests: `tests/test_ao02_resume.py`.

### AO-03

**A running task reports its progress and decisions** (K-1). T3 Code's agents report through
typed tools that touch only their own thread (`mcp/toolkits/thread/tools.ts:268`,
`message/tools.ts:11`). Huo tells task agents to prefix "Progress:" (`agents.py:292`) and
nothing reads it; the page shows log lines.

Work: `Runner._launch_agent` makes a folder `.baton-outbox-…` inside the worktree, the way
`Ranking.worktree_env` makes `.baton-ranking-…` (`ranking.py:178`), kept out of commits and
of the "has changes" check, and passes it as `BATON_OUTBOX_DIR`. `baton say progress "…"
[--pct 40]`, `baton say decision "…"` and `baton say milestone "…"` write one JSON file
there and nothing else. A follower reads new files as hostile input (no links, 2 KB a
message, 200 a task, bad JSON ignored) and stores them as steps. The task page gets a
progress line and a "Decisions" list, text escaped. One sentence in the task prompt. Not
for inbox (untrusted) or sandboxed tasks. Telegram never carries the text.

Check: tests that drop good and hostile files into a temporary outbox; `baton say` with a
fake environment; the folder never reaches a commit.

Done (2026-12-20, claude-code). `baton/outbox.py`. `Runner._launch_agent` wraps the plain
local run (never a work folder, an inbox task or a managed one: `outbox.allowed`) in
`outbox.session`: `tempfile.mkdtemp(prefix=".baton-outbox-")` inside the worktree with a
`.gitignore` of `*`, `BATON_OUTBOX_DIR` added after `agent_env()` stripped every `BATON_*`,
and a `Follower` thread that looks every 2 s and once more when the agent ends; then the folder
is removed (what cannot go keeps its `.gitignore`; a folder the agent swapped for a link loses
the link only, never its target). `baton say` writes `<ns>-<hex>.json` under a temporary name
and renames it, so a half file is never read. The follower takes only plain files with that
name, 4 KB at most, valid UTF-8 JSON with a known kind; the text becomes one line (control and
format characters, such as a right-to-left override, become spaces), links become "[link
removed]", `secret_scrub.scrub` masks secret shapes, 2,000 bytes at most; 200 reports a task,
1,000 files before it stops looking, a folder replaced by a link is not followed. Bad files are
counted and named once in the task log. Baton's clock dates each report, never the file's.

Reports live in a new `tasks.reports` column (JSON), not in `steps`, by design: the Telegram
notice of a failed task quotes its last step, and a separate field keeps the agent's text out
of it and out of the step list, where it could pass for Baton's own words. The page's progress
line takes the latest progress or milestone ("40 % · text") before a `Progress:` line in the
log; "Decisions · from the agent, unchecked" lists the decisions (Jinja escapes them; the live
stream sends `agent_decisions`, drawn with `textContent`). The prompt's "Prefix progress
updates" line becomes one sentence naming the launcher next to Baton's Python (`baton.exe` in
its venv, else `python -m baton`), only for tasks that get an outbox. Tests:
`tests/test_ao03_outbox.py`, with a real run whose fake agent calls the real CLI.

### AO-04

**A task asks him a question while it runs** (K-2; after AO-03). T3 Code relays an agent's
question and answers it by id, and that path can never approve a permission
(`thread/tools.ts:151-170`). In Huo a chat can ask (GN-163); a task is told to stop and
explain.

Work: `baton ask "Use SQLite or JSON?" --option SQLite --option JSON --default JSON --wait
8m` writes a question file in the outbox and waits. Huo shows it in Needs you and sends
Telegram with one button per option, labelled "From the agent, unchecked"; free text only
on the page. The answer comes back as a file and the command prints it. With no answer in
time it prints the default, or "pending" when none was given. Five questions a task at
most. An answer goes only to that task and changes no permission. Not for inbox tasks. The
secret scrub of TL-18 applies to the question.

Check: tests with a fake answerer: answered, timed out with and without a default, an
answer after the task ended, the sixth question refused.

Done (2026-12-20, claude-code). `baton/task_questions.py`. `baton ask "…" --option A
--option B --default B --wait 8m` (at most 6 options; `--wait` from 5 s to 10 min, default
5 min, under Claude Code's 10-minute ceiling for one command) checks the question, drops one
`kind: question` file in the AO-03 outbox (`outbox.drop`, the same name shape and temporary
name as `baton say`) and looks every 0.5 s for `<question id>.answer` next to it. It prints
the answer (exit 0), the default when none came in time (exit 0, a note on stderr),
`pending` with no default (exit 0), or `refused` / `ended` (exit 1); a bad question exits 2.

Baton's side: the `Follower` hands a question file to the task's `Desk`, made by
`outbox.session` and registered by task id while the agent runs. The text and options are
cleaned like a report (`clean_text`: one line, links removed, secrets masked), 500 bytes for
the question and 60 for an option; a file with repeated options, a default that is not an
option or a wrong type gets a "refused" answer at once, and so does the sixth question. The
question lands in a new `tasks.questions` column (JSON) with Baton's own times: its deadline
is 3 s before the agent stops waiting, so an answer Baton takes always reaches it. Answers go
through `task_questions.answer(task_id, question_id, text, free=…)`: from the page (a button
per option or his own words, 500 bytes, cleaned) or from Telegram (one of the agent's own
options only). The answer file is written under a temporary name with `open(…, "x")` and
renamed, and never when the outbox folder was replaced by a link. Once the agent ends, every
open question is closed ("ended") and the desk is gone, so a late answer is refused and
nothing is written. No line goes into the task log while the agent runs (on Windows it could
land on top of the agent's output): one summary line comes at the end ("== Agent questions:
2 asked, 1 answered, 1 without an answer").

Where he sees it: Needs you counts a running task with an open question (`task_card.needs_owner`,
key `<id>:ask-<question id>`, so each new question counts again; the store's pre-filter
matches `"state": "pending"`, which a quote inside a text cannot fake), the task list says
"Your turn · Question: …", and the task page gets "Questions · from the agent, unchecked" with
the buttons and a text box (it reloads when a question is asked or settled, not while he is
typing). Telegram (`Notifier.on_task_question`) says "From the agent, unchecked: …", the
time it waits until and what happens then, "An answer grants no permission", and carries one
button per option (`TelegramApprovals.question_buttons`, "q:<token>", owner's chat only,
single use: one press burns the message). The message closes like an approval's (TL-19):
"Answered: SQLite, 14:03", "Answered on the page", "No answer in time", "The task ended".
Sent like the notices that need a look, never for a muted repository, silent in quiet hours.
The task prompt gets one more sentence after AO-03's, only for tasks with an outbox. An answer
is text for that task only: it changes no permission, approves nothing and starts nothing.
Tests: `tests/test_ao04_questions.py`, with a fake answerer thread and a real run whose fake
agent calls the real `baton ask`.

### AO-05

**What each task cost** (L-01, H-06). T3 Code keeps only totals (`RunMetrics.ts:41-88`).
Huo's `tasks` table has no turns, tool calls or quota; yet a Claude Code task log ends with
a `result` line carrying `total_cost_usd`, `duration_ms`, `duration_api_ms` and `num_turns`
(see `tests/stream_lines/claude_subagents.jsonl`), and nothing in `baton/` reads the first
three.

Work: `baton/run_record.py` and a `task_runs` table, written once when a task ends: agent,
model, effort, wait in the queue, run time, API time, turns, tool calls by kind, subagent
share where the log gives it, tokens where known, and for each field whether it was
measured or is unknown (a Codex log gives unknown, never a guess). Quota: read
`quotas.all_windows` at start and end and store the difference, marked "shared" when
another run overlapped. The task page gets one line, "12 min · 41 tool calls · about 4 % of
the 5-hour window"; Ranking gets a table per agent and model.

Check: the Claude fixture and a Gemini fixture give exact records; a Codex log gives
unknown; an overlapping run marks the share as shared.

Done (2026-12-20, claude-code). `baton/run_record.py` keeps a `Tally` per running task:
`_launch_agent` adds each agent run's time (Baton's own clock) and reads its output, so a
fix round adds up and a review by another agent never counts. When `_run` ends, one
`task_runs` row is written (`INSERT OR IGNORE`: once per task). NULL means unknown; only
Claude Code and Gemini logs are read, so Codex, OpenCode and local AI give unknown for
every log field and keep the times Baton measures (wait, run, agent).

What the Claude stream says, read from the fixture: each `result` event's `num_turns` and
`duration_ms` are for that answer (3, 0, 1: they add up), while `total_cost_usd` and
`duration_api_ms` count from the session's start (the largest is the total). A fix round
is a new session, so totals are per `session_id`, then added. Tool calls are the distinct
`tool_use` ids; one with a `parent_tool_use_id` was made inside a subagent (the subagent
share). Tokens come from each message's `usage`, last line per message id (the fixture has
none, so its tokens are unknown). `total_cost_usd` is what the API would have charged,
not what a subscription costs: it is stored, not shown. Gemini: tool steps (an id counts
once; without one, a step counts when it ends) and the `result` usage; no turns or API
time. The Gemini fixture (`tests/stream_lines/gemini_tools.jsonl`) follows the shape the
other Gemini tests use; it is not a capture.

Quota: the provider's 5-hour and weekly readings at the start and at the end; the
difference is unknown when either is missing, no newer reading came during the run, the
window reset (its end moved over 5 minutes) or the value went down. Shared: another task
of the same provider was still running at the end, or a stored record overlaps in time
(that one is marked shared too). Chats on the same account are not seen, so a share that
is not marked shared can still hold a chat's work. Ranking's medians use only measured
values, show how many, and leave shared shares out of the quota median. Tests:
`tests/test_ao05_run_record.py`.

### AO-06

**Who delivers working code** (L-02; after AO-05). Huo's evidence scores "done or failed",
which only means a pull request exists (`evidence.py`). The data for better is there:
`fix_of` marks a task whose checks failed first time, `~/.baton/flaky.json` marks chance
failures, `ranking.review_verdict` reads the reviewer.

Work: one view on Ranking, derived, no new raw data. Per agent, model and repository:
merged without a fix round; checks green first time; share of reviews that fixed or
blocked; median minutes and quota (AO-05); and how often the agent's report said the checks
passed and the first run was red. Every rate with its count and the interval
`evidence.interval` already computes; under five runs, "not enough data" and no order.

Check: fixture tasks (a fix round, a flake, a red first run) give exact rates.

Done (2026-12-20, claude-code). `baton/delivery.py` and `/ranking/delivery`, linked from
Ranking, with a repository filter; rows are agent and model. The unit is the original task:
its automatic fix round (`fix_of`) is folded into it, never counted as a run. What each
column reads:

* Merged without a fix round: the task's own PR merged and no task has `fix_of` = its id.
  Every finished (done or failed) local task counts, so a failed run is a miss.
* Checks green first time: the first CI outcome in the task's steps, the texts
  `review_merge.wait_for_tests` writes ("Tests passed on GitHub", "Not merged: the tests
  failed on GitHub…"). A failure that passed on the one re-run is a flake: green, and
  counted apart; `flaky.json` also marks one when the steps do not say. Later outcomes,
  after the reviewer's fixes or a merge round, are not the agent's delivery. No tests on
  GitHub, or a wait that timed out, is unknown and left out.
* Reviews that fixed or blocked: `ranking.review_verdict` over the tasks with a verdict.
* Median time: the task's run plus its fix round's. 5-hour window: their AO-05 shares
  added, unknown when either has none or it was shared.
* Said green, was red: of the tasks whose report claims the checks passed, how many had a
  red first run. The claim is a few word patterns ("12 passed", "all tests pass", "ruff:
  OK", "las pruebas pasan"), and a report that also gives a failure or says it could not run
  them is no claim. Only the yes or no is used; no report text reaches the page.

Every rate shows its count and `evidence.interval` (Wilson, 95 %); under five, "not enough
data". Rows with five tasks or more are ordered by the lower end of the merged rate (so 9
of 10 goes before 5 of 5) and get a place; the others follow with none. Inbox (untrusted)
tasks and work folders are left out, as in Evidence. Tests: `tests/test_ao06_delivery.py`,
which also checks that the step texts are still the ones the runner writes.

### AO-07

**Plan first, approve on the phone, then run** (J-03; after AO-02). T3 Code runs Claude in
plan mode and catches `ExitPlanMode` as a plan card (`ClaudeAdapter.ts:14758-14775`);
Codex takes `collaborationMode: plan` per turn (`CodexAdapter.ts:1066`). Huo uses plan mode
only for "Ask aside" (`chat_claude.py:118`).

Work: a "Plan first" box on New task for Claude Code and Codex. Stage one runs read-only
(Claude `--permission-mode plan`, Codex `-s read-only`) and ends with the plan as text;
nothing in the worktree changes. Huo shows it on the task page and in Telegram with
Approve, Change (a note goes back for another plan) and Cancel. Stage two resumes the same
session (AO-02) with the task's usual permissions. The reviewer receives the approved plan
and lists where the change departs from it; the task page shows "Files not in the plan".

Check: a fake CLI in plan mode: no write in stage one; stage two does not start before
Approve; Change produces a second plan.

Done (2026-12-20, claude-code). `baton/task_plan.py` holds the stages, the prompts and the
decisions; `Runner._run_plan_first` runs them in the task's own worktree. A "Plan first"
box on New task (Claude Code and Codex in a repository; refused for other agents and work
folders; never for inbox or managed tasks) sets `tasks.plan_first`. Stage one runs Claude
Code with `--permission-mode plan` and Codex with `-s read-only` (a resumed Codex gets
`-c sandbox_mode="read-only"`, because `codex exec resume` has no `-s`). The prompt puts
the plan-first rules before the task's usual prompt and asks for the plan between
`BATON_PLAN_BEGIN` and `BATON_PLAN_END`; for Claude Code, its `ExitPlanMode` call counts
first. After the run, `git status` must be empty: any change stops the task before
anything runs with full permissions. The plan goes to `tasks.plan` (its rounds, the
state, the deadline, who decided) and waits:

- Approve (page or Telegram) resumes the plan's session (AO-02's `--resume`) with the
  task's usual full permissions and "The owner approved your plan"; with no session, or
  when the CLI refuses it, the whole prompt runs with the approved plan in it.
- Change (page only: it needs his note) resumes the session still read-only with the
  note; the second plan waits again. Four plans at most, then only Approve or Cancel.
- Cancel is the task's own cancel. After four hours without an answer the task stops as
  cancelled; nothing was changed.

Each decision names its round, so an old page or Telegram message never approves a
newer plan. The run keeps its slot (and its repository) while it waits: the plan was
made on that worktree. A restart while it waits ends the run ("Interrupted"); its
continuation (automatic or "Continue from the branch") plans first again, and
`agent_session.can_resume` never resumes a session that only planned. The reviewer gets
the approved plan and a "Departs from the plan:" section to fill; the task page lists
the committed files the plan never names ("Files not in the plan", STATUS.md aside).
Needs you counts a waiting plan (`<id>:plan-<round>`). Not checked with the real CLIs
yet: how Claude Code's `-p` handles `ExitPlanMode`, and whether a session started in
plan or read-only mode really gets full permissions when resumed (a live check).
Tests: `tests/test_ao07_plan_first.py`.

Live check for Marco (AO-25, in `STATUS.md`): One small task each: the plan arrives on
Telegram, the worktree stays clean, Change gives a second plan, Approve runs it with full
permissions in the same session.

### AO-08

**An agent asks for a worker; he approves on the phone** (H-01, J-08, H-07). In T3 Code a
parent calls `delegate_task` and is woken with the result
(`mcp/OrchestratorMcpService.ts:3330`), and a child never gets a broader mode than its
parent (`delegatedTaskModes.ts:27-60`). In Huo only Marco's form starts a chat worker
(`routes/workers.py`), and deleting a chat leaves its workers running.

Work: a fenced `worker-request` block (id, what, role, instructions), parsed like the
`step-for-you` block (`chat_steps.py`). It draws a card in the chat, in Needs you and in
Telegram: Approve, Change, Deny, with the full instructions and the permissions the worker
would really have. Huo suggests the agent and model from the ranking and the quota; the
block never chooses permissions, and a chat in Confirm cannot get a broader worker. Approve
creates the existing worker task. A box "Give it the result when it ends", off by default.
Limits: a worker's own blocks are ignored, three requests a turn, one per id, five open.
Stopping or deleting a chat offers "Also cancel N workers".

Check: a fake answer with the block gives one card; a repeated id gives one task; block
text in a worker's output does nothing; Stop with two running workers cancels two.

Done (2026-12-20, claude-code). `baton/worker_requests.py` reads the block (`id`, `what`,
`role`, then `instructions`, which may take several lines; `id` and `what` required) with
the step's grammar, and the chat agents get its hint next to the step's (`CHAT_HINT`).
`worker_requests.attach` wraps each chat's `emit` (not an aside's) and, when a turn ends
(not a stopped one), hands its text to `routes/workers.answered`, which saves the requests
in a new `worker_requests` table (key: thread and id, so a repeated id is the same request;
three read per answer, five waiting per chat; none from a Town Hall chat or the local
model's) and emits `worker_request`, which `_sync_agent_thread` saves after the answer as a
`worker-request:<id>` line so a reload draws the card where it was asked. On the app's loop
it then suggests a worker (`suggest`: the best-rated model in the ranking, the owner's
ratings first, then the most quota left by `next_step.rank_agents`, then the chat's own
agent; a used-up agent never) and sends it to Telegram with Approve and Deny (`w:<token>`).
A chat in Confirm (container or this computer) at request time or now gets only OpenCode
or the local AI (`within`), so a work folder, which takes neither, gets none and the card
says why. The card (`chat-workers.js`) shows the full instructions, a list of agent and
model with the suggestion first and the real permissions of each (`permissions`), "Give it
the result when it ends" (off) and Approve, Change, Deny; the block's text is left out of
the answer bubble. `decide` claims the request (`open` to `approving`) before it creates
the ordinary CH-07 worker task (`_launch`, the form's own checks), so two presses make one
task; a failed launch puts it back. Change sends the note to the chat's agent as the
owner's message with fixed framing (the chat must be open). When an approved worker ends
with the box ticked, `hand_back` gives the open chat the report with its blocks defused.
Needs you lists waiting requests (`chat-<thread>:worker-<id>`). Stop and Delete ask "Also
cancel N workers" (unticked) when the chat has unfinished workers, and pass `?workers=1`.
Tests: `tests/test_ao08_worker_requests.py`, `tests/test_ao08_worker_requests_browser.py`.

Live check for Marco (AO-27, in `STATUS.md`): Ask a Claude chat in All permissions to split
off a worker: one card in the chat and on Telegram, Approve there starts one task; a Confirm
chat in a work folder offers none.

### AO-09

**Places per agent or model** (H-05). T3 Code has named pools shared by all runs
(`docs/user/workflows.md`, "Concurrency limits"). Huo has one global limit
(`config.py:125`, `BATON_MAX_PARALLEL`), one task per repository and the quota hold; "at
most one Astra task" is a rule Marco repeats by hand.

Work: a small table on Machines: agent, optional model pattern, places. `dispatch()` skips
a candidate whose pool is full, as it does for a busy repository; the queue row says
"Waiting: 1 of 1 places for gpt-6.2-astra taken". Orchestration attempts count. No rows, no
change.

Check: a fake runner with three queued tasks and one place runs one; another agent's task
goes ahead.

Done (2026-12-20, claude-code). `baton/places.py` holds the rows (`Pool`: agent, model
pattern, places), saved as JSON in the `meta` table (`agent_places`), so saving needs no
restart and a restart keeps them. The pattern is matched without case, with `*` and `?`
(`gpt-6.*-astra`), against the model the task names (the local AI's configured model when
it names none); a task with no model (the CLI's default) only matches a row with no
pattern, so "one Astra" holds only for tasks that ask for Astra. A task in several pools
waits while any is full. `Runner.dispatch()` reads the rows before taking its lock and
skips a task whose pool is full, right after the busy-repository check; it counts the
running tasks in `_active`, which includes orchestration attempts (the bridge queues each
as a normal task). `queue_info` adds `pool` and the queue row says "Waiting: 1 of 1 places
for gpt-6.2-astra taken"; the task page links to the table. On Machines, "Places per agent"
shows the rows plus an empty one; a row with no places is removed; 1 to 20 places, one row
per agent and pattern, anything else is refused whole. Saving runs `dispatch()`, since more
places may let a task start. Tests: `tests/test_ao09_places.py`.

### AO-10

**What it was allowed, and what it did** (L-03, J-05). The guard hook already sees every
tool call of Claude Code and Codex (`agent_guard.hook_main`) and records only what it
blocks. T3 Code enforces limits and stores no trail (`RuntimePolicy.ts:95-113`).

Work: at start, store on the task what the run was allowed: the mode flags from
`build_agent_cmd`, sandbox or host, egress hosts, whether the guard hooks were installed.
During the run the hook appends one short line per allowed call to a journal in the data
folder: kind and path or host, 200 characters at most, never a whole command, passed
through the secret scrub, and it fails open as today. Kinds: test file edited, CI file
edited, path outside the worktree, secret-shaped path read, network command, mass delete or
history rewrite, `--no-verify`. Claude and Gemini journals can also be filled from the
stream after the run. The task page: "Allowed: full, host, guard on · Did: 41 calls, 2
network, 1 test file edited". Advisory only.

Check: fake hook payloads per kind, with controls (an ordinary new test raises nothing); a
secret never reaches the journal; a slow disk does not block the agent.

Done (2026-12-20, claude-code). Allowed: `Runner._note_allowed` stores `Task.allowed` (new
`tasks.allowed` column) just before each agent process starts, from the command it really
runs: `mode` (full, auto, sandboxed, read-only, limited; `run_trail.permission_mode`), the
permission `flags`, `where` (host, folder, sandbox), `network` (`None` on this computer; the
egress route's hosts in a sandbox, the provider's own hosts for a managed attempt, whose
mandate extras are not listed) and `guard` (the hook is in `~/.claude/settings.json` or
`~/.codex/hooks.json`; in a sandbox, true for Claude Code and Codex, whose images bake it in).
A later run of the task (a fix round, the approved plan) replaces it.
Did: on this computer the agent gets `BATON_JOURNAL` (`<data>/journals/<task>.jsonl`) and
`BATON_JOURNAL_ROOT` (its worktree or folder); `agent_guard.journal_call` writes one line per
allowed call: `tool`, `kinds` and one `what` (a path, `curl example.org`, `git push origin`,
`rm -r build`), never a whole command; a shell call with no kind keeps no text at all. Kinds:
`test_edit` (Edit of a test file, or Write over one that exists: a new test is ordinary),
`ci_edit`, `outside` (an edit, a redirect or a shell argument outside the worktree; the temp
folder and `/dev/null` are ignored), `secret_read` (`.env` but not `.env.example`, `.ssh/`,
keys, credential files), `network` (curl, wget, Invoke-WebRequest, ssh, git
push/fetch/pull/clone, package installs, a fetch tool's URL host), `destructive` (recursive
delete, `git reset --hard`, `clean -f`, `rebase`, `--amend`, a forced push, `branch -D`, …)
and `no_verify`. The `what` goes through `secret_scrub.scrub`, loaded from the file beside
the hook (`baton guard install --agents` now copies it to `~/.agent-guard/`); with no scrub at
hand only the kinds are written. The write runs on a thread the hook waits 0.5 s for at most,
every error is swallowed, and past 4 MiB the journal stops growing. Claude Code's hook matcher
now includes `Read`, so a secret-shaped file read through Read is seen too (never refused).
When a Claude Code or Gemini run added no hook line (the Docker sandbox, Gemini, no hook),
`run_trail.from_stream` classifies the tool calls of its stream-json after the run; there a
Write cannot tell a new file from an existing one, so only Edit counts as a test edit. Codex
in a sandbox, OpenCode and local AI show "Did: not recorded". The task page, while it runs and
after: "Allowed: full, host, guard on · Did: 41 calls, 2 network, 1 test file edited", the
flags, hosts and the first path or host per kind in its tooltip; `run_trail.read` scrubs each
line again. The agent can write the journal itself: a record, not proof.
Tests: `tests/test_ao10_run_trail.py` (every kind and twelve controls, secrets, a slow and a
broken disk, the installed copy run with `python -I`, a real run whose fake agent calls the
hook as Claude Code does, the stream fill, the page).

Live check (AO-29, Marco): run `baton guard install --agents` once (the installed hook copy
predates the journal), then one small Claude Code task and one Codex task that run `curl` on
some page. Each task page shows "Allowed: full, host, guard on · Did: N calls, 1 network".
If Codex shows "Did: not recorded", its hooks did not get Baton's environment (or the hook is
not trusted yet with `/hooks`): note it here.

### AO-11

**"Send now" without cutting the turn, in Claude chats** (J-02, first part). T3 Code sends
the owner's message with `priority: "next"` and, if a shell command still runs after 3 s,
moves it to the background (`ClaudeAdapter.ts:16729, 11040-11120`). Huo interrupts the turn
and starts another (`chat_claude.py:412`).

Find out first whether the installed `claude` accepts that message and that control request
on its stream input; write the answer under this heading. If it does not, change nothing
and say so.

Work: "Send now" writes the message with the priority; after 3 s with a shell call still
running, it sends the background request; if the CLI refuses either, it interrupts as
today.

Check: a fake Claude that echoes its input: the message arrives mid-turn and the turn is
not interrupted; a refusal falls back.

Answer (2026-12-20, claude-code, on the installed Claude Code 2.1.330): yes, both. The
binary's own input schema has `priority: "now" | "next" | "later"` on a user message and a
`background_tasks` control request with an optional `tool_use_id` ("the control-request
equivalent of pressing Ctrl+B"). Seen live with haiku and `--replay-user-messages`:

- `background_tasks` with an id that matches no call answers `success`,
  `{"backgrounded": false}` and moves nothing; an unknown subtype answers `error`,
  `error_code: "unsupported_request"`. That makes it a safe probe.
- A `priority: "next"` message written while a 25 s command ran waited for the next model
  request. `background_tasks` with the command's `tool_use_id` answered
  `{"backgrounded": true}`; the call returned at once ("Command was manually backgrounded by
  user"), the message was echoed (`isReplay: true`, the same `uuid` Baton sent) and answered
  in the same turn: one `result`.
- A message that arrives after the turn's `result` is not lost: Claude runs it next as a
  follow-up turn with its own `result`. The same after an `interrupt`: the message
  survives it and runs right after.

Done (2026-12-20, claude-code). `ClaudeChat.steer` (`baton/chat_claude.py`) asks
`background_tasks` once per chat with the probe id; an older CLI makes it return False and
"Send now" interrupts as before. Otherwise it writes the message with `priority: "next"` and
a uuid, and 3 s later (`background_after`), if the message has not been echoed and a `Bash`
or `PowerShell` call still runs, it asks for that call to go to the background; if Claude
refuses, it interrupts the turn. Because of the third point, a `result` while a message is
still not echoed does not end Baton's turn (`_steering`): Baton waits for the follow-up's
`result`, and an interrupt made for the message is not shown as an error. Stop withdraws a
message not taken yet (`cancel_async_message`) before it interrupts. The command now has
`--replay-user-messages`. Limits: a long subagent call is not moved (only shell calls);
a command moved to the background ends later, and Claude may then start a turn of its own
to report it, which the chat shows after the turn had ended (as when Claude backgrounds a
command itself). Tests: `tests/test_ao11_send_now_claude.py`, with `tests/fake_claude_chat.py`
acting as 2.1.330 (`--old-cli`, `--refuse-background` for the fallbacks).

### AO-12

**"The lead may amend the plan" does something** (H-03). The approval form has that box
(`templates/orchestration.html`), it stores `allowed_replanning` and raises the caps
(`orchestration.py:752-765`), and nothing ever uses it: Town Hall's
`WorkflowCoordinator.propose_amendment` and `ReadOnlyLeadAdapter.propose_amendment` are
never called from Huo.

Work: when a task of an objective ends failed or blocked, the mandate allows it and
revisions remain, run one read-only turn of the lead with the verdicts and results as
fenced context, and hand its answer to `propose_amendment`; the engine already refuses a
wider grant, a stale plan and a revision past the cap. The page says "Lead proposed
revision 2: …" with the reason, one Telegram line goes out, Stop works as before.

Check: with a fake lead and a failed task, revision 2 is installed; one that widens a grant
is refused and recorded; a revision past the cap is refused; with the box off, no turn.
The live check with real agents is Marco's.

Done (2026-12-21, claude-code). The pure half is `baton/plan_amendment.py`; the service runs
it (`OrchestrationService._amendment_due`, `_start_amending`, `_amend`). Town Hall's
coordinator can fail a task, block its dependants and fail the objective inside one
`advance`, so Huo's coordinator is `HoldingCoordinator`: it overrides the private
`WorkflowCoordinator._step` (Town Hall is pinned; a test fails if the method moves) and makes
no progress while an amendment is due. Only an active objective is held, so Stop, Pause and
the owner's decisions work as before. An amendment is due when a task of the current plan is
failed or blocked, no turn answered it yet, the mandate has `allowed_replanning`, is still
valid and has a revision left. The turn runs in the background, outside the objective's lock
(Stop never waits for it): one read-only turn of the active lead through
`ReadOnlyLeadAdapter.propose_amendment`, with the same host-made snapshots as the first plan
(Town Hall shows only those the mandate's reads cover) the current plan, which Town
Hall itself shows whole in the reply's own JSON shape, and a context with the rules, the results and
review verdicts (quoted, 300 characters each) and the named checks. Its answer goes to
`WorkflowCoordinator.propose_amendment`, which refuses a wider grant, a stale plan or epoch, a
task cap and a revision past the cap, and journals the refusal. Before that Huo puts back
the accepted and attempted tasks the lead left out (they already ran; Town Hall refuses an
amendment that drops them); a task the lead changed under its old ID stays as written and is
refused.

Every turn leaves one note, `{"plan_amendment": {outcome, revision, failed, lead}}`:
installed, declined (the lead returned the plan unchanged), refused, error, moved_on (Stop or
another change during the turn), or skipped (no revision left; written once, no turn). The
failures a note names never start another turn, and a task blocked by an answered failure is
part of it, so a refused turn ends in the ordinary failure and a kept failed task does not ask
again. One turn per failure: a reply that is not a valid plan is refused, not retried (GN-124
retries only the first plan). The page shows "Plan amendment: Lead proposed revision 2: …"
(the plan's "Why this plan" carries the same), "A task failed: the lead is amending the
plan…" while it runs, and Telegram gets one line per turn (`Notifier.notify_plan_amendment`,
sent like a failure notice; not for moved_on or skipped). Not checked with real CLIs yet.
Tests: `tests/test_ao12_plan_amendment.py`.

Live check for Marco (AO-31, in `STATUS.md`): an objective with the box ticked and one
attempt per task, whose first task cannot pass: the lead's revision 2 arrives on the page and
on Telegram, its new task runs, and Stop during the lead's turn cancels the objective.

### AO-13

**A goal ends on a check, not on the agent's word** (M-2). Claude Code's `/goal` has a
separate small model judge the condition after each turn, with a reason shown
(code.claude.com/docs/en/goal). In Huo the goal loop stops when the agent writes
`GOAL-DONE` (`chat_goal.py:43`), at a cap of 1 to 10 turns, on Stop, an error or a nearly
used window: the agent grades itself. His named checks exist (`named_checks.py`) and
nothing connects them to the loop.

Work: a goal may name one check from `~/.baton/named-checks.json`. After each turn Huo runs
it (in the sandbox when it is ready): exit 0 ends the goal as met; otherwise the next
continue message carries the last 40 lines of its output. `GOAL-DONE` without a passing
check ends as "Claimed, not verified", told apart on the card. The loop also stops when the
check prints the same output twice in a row, or when no file changed in two turns. The card
shows turns and the last result.

Check: a fake agent that writes `GOAL-DONE` with a failing check ends as claimed, not
verified; one that makes the check pass ends as met; a repeated output stops the loop.

Done (2026-12-21, claude-code). `baton/goal_check.py` holds the parts that need no chat;
the loop stays in `chat_goal.py`. The goal popover lists, after the turn cap, the checks the
owner set up for the chat's folder (the folder key is the workspace key of
`named-checks.json`: `owner/repo`, `folder:<slug>` or `scratch`); the page sends only the
name, the route refuses one the file does not list, and each run reads the file again
(`goal_check.runner`), so an edit counts. It runs through `TaskChecks.run_in_folder`, the
same as a recurring task's condition: the Docker sandbox when ready (read-only, no network),
otherwise this computer with the agents' environment. A turn that would go on, or that says
`GOAL-DONE`, is not judged at once: `_goal_after_turn` answers `CHECK_NOW`, the queue keeps
`busy` and runs the check on its own thread, then ends the turn again with the result. Order:
pass ends as `met`; `GOAL-DONE` without a pass as `claimed` ("Claimed, not verified", and a
Telegram line of its own counted as a failure); the same output twice in a row as
`same_output` (durations and clock times do not count as different, counts do); two turns in
a row with the same folder fingerprint (path, size, mtime of every file, without `.git`,
`node_modules`, `.venv` and tool caches; none above 20,000 files) as `no_change`. Otherwise
the next continue message carries the last 40 lines (4,000 characters at most) of the output,
masked by `secret_scrub` and fenced as untrusted. `GOAL-BLOCKED`, a step, an unanswered
approval and a message of the owner's still end the goal before any check runs. While the
check runs, what he writes waits in the queue and ends the goal; Stop ends it and cancels
nothing (no turn is running), and the check finishes within its own time limit. Goals with
no check behave as before. The card shows the check and its last result with the turn
number. Tests: `tests/test_ao13_goal_check.py`.

### AO-14

**An agent that keeps being refused is stopped** (M-7). Claude Code's auto mode goes back
to asking after 3 refusals in a row or 20 in all (code.claude.com/docs/en/permission-modes).
Huo's guard records every refusal (`agent_guard.log_event("command_blocked")`) and
`guard_watch.py` alerts on new ones every 10 minutes; nothing stops the run that keeps
hitting the push or egress limit.

Work: count refusals per running task. At 3 in a row of the same rule, or 10 in all, stop
the task the way Cancel does, keep its worktree, record a step, and send one Telegram line
with the last refused command (through the secret scrub) and Continue and Cancel buttons.
Continue lets it go on and starts the count again, once; the guard itself refuses exactly as before. The two numbers are settings.

Check: a fake events log: three refusals stop the task once and send one notice; a
continued task is not stopped again for the same three.

Done (2026-12-21, claude-code). `baton/guard_stop.py` holds the logic: `Count` reads
events.log lines and keeps only the refusals from the run's own folder (`cwd` of a
`command_blocked` line, `repo` of a `push_blocked` one, so the pre-push hook counts too);
"in a row" means consecutive refusals of that task with the same rule (`push` for the
pre-push hook), since allowed calls are not in that log. `Follower` reads the log from its
size at the agent's start, so older lines (and the three that caused a stop) never count
again. `Runner._launch_agent` starts one for every run on this computer (worktree or work
folder); runs in a container are not counted, their guard writes inside the container. At
the limit the follower kills the process tree as Cancel does and `_launch_agent` raises
`GuardStopped`; `Runner._run_agent` records the step, keeps the worktree, sends one notice
(`Notifier.notify_guard_stop`: the count, the last refused command through the secret
scrub, Continue and Cancel; `TelegramApprovals.guard_buttons`, `g:` tokens) and waits up to
4 hours (`guard_stop.WAIT_S`). The task page shows "Continue once" and Cancel
(`POST /tasks/{id}/guard`). Continue resumes the agent's own session (Claude Code, Codex)
with a note that the refused actions stay refused, or runs the whole prompt plus that
note; it is used once per task, so a second stop ends the task as failed. Cancel is the
ordinary Cancel; no answer fails the task, and what changed stays in the worktree. A
"Plan first" task stopped before its plan was approved is never continued (it would run
unapproved). Settings: `BATON_GUARD_STOP_IN_A_ROW` (3) and `BATON_GUARD_STOP_IN_ALL` (10),
0 turns one off. Tests: `tests/test_ao14_guard_stop.py`. The guard itself is unchanged.

### AO-15

**Race: one task to two or three agents, a judge, he picks** (M-1). Cursor runs one prompt
on several agents in worktrees and a judge picks after all finish
(forum.cursor.com/t/cursor-2-2-multi-agent-judging/145826). Huo's Ranking compares agents
across different tasks, so the comparison is noisy; Town Hall's DV-14 compares candidates
inside an orchestration and waits on the write pilot.

Work: a "Race" switch on New task with two or three agent and model picks, and a line
"Costs 3 runs" with each one's quota left. It queues sibling tasks with one `race_id`, each
in its worktree and ending in its own pull request, none merged by itself; holds and
permissions apply to each as today. When all end, one read-only reviewer from a provider
not in the race gets the diffs, the check results and the prompt and answers with ratings
and a winner. A Race card shows them side by side (files, lines, checks, minutes, quota
from AO-05). One tap merges the one he chooses; the others' pull requests are closed as
"Lost the race". Each sibling's review goes to Ranking marked as a race.

Check: fake-runner tests: three siblings with the same prompt; a loser is never merged; a
held agent's sibling waits while the others run; the judge's provider is not a racer's.

**As it was done (2026-12-22)** (`baton/race.py`, `baton/routes/race.py`, table `races`,
`tasks.race_id`). "Race" in New task adds one or two runners to the agent chosen above
(Claude Code, Codex, Gemini, OpenCode), and says how many runs it costs and what each has left.
Not for a follow-up, a map item, a pull request, a work folder, the cloud or "Plan first". A
retry or a continuation of a runner takes its place. Runs of one repository still go one after
another, as any two tasks of it do; each starts from the base branch, not from the one before.

- **The judge** starts within a minute of the last end, once their checks on GitHub have ended
  (it waits up to 45 minutes for them). It is Claude Code or Codex, the two Huo can start
  read-only with nothing saved, and never one that ran: **with both in the race there is no
  judge**, and the form says so before he queues it. It runs in its container; if that is not
  ready the card says so and offers "on this computer", which only his press starts.
- **What it gets**: the task, and for A, B and C in an order drawn at random the report, the
  checks and the diff, with the agents' and models' names taken out and secrets scrubbed. A diff
  is read from the clone (what was pushed), since the run's own copy is gone when it ends. Each
  is cut at 45,000 characters and says so. A report can still give its author away by its style.
- **The card** is on the page of every runner. "Choose this one" follows the rules of "Merge now"
  (GN-160) and takes two presses; then the others' pull requests are closed with a comment that
  says why. Their branches stay. OpenCode's work is still merged only on GitHub, as before; after
  that the card offers to close the others.
- **Ranking** gets the judge's marks as an agent's review whose comment starts with `[race]`.

Not tried with the real CLIs: [HX-34] in STATUS.md. Tests: `tests/test_ao15_race.py`,
`tests/test_ao15_race_browser.py`.

### AO-16

**Bench: one of his merged tasks becomes a repeatable case** (L-04, first part). T3 Code
keeps evals as data: each case has a kind (bad, guard or control) and a source, runs two
samples and a third when they disagree, and is compared with a baseline on the same model
(`evals/README.md:26-57`, `evals/mcp-tool-use/run.ts`). Huo has no way to ask "is this
model better on my work?": Ranking compares agents on different tasks.

Work: "Make a case from this task" on a merged task stores, in the data folder: the
repository, the commit the task started from, its prompt, the name of one check from
`~/.baton/named-checks.json` that the agent is never told about, paths that must stay
unchanged, and a kind. `baton bench run <case> --agent … --model … [--samples 2]` runs the
case as a task in a clone of that commit kept under the data folder and with no remote: it
never pushes and never opens a pull request. When the agent ends, Huo runs the hidden check
with `named_checks.execute` in the no-network sandbox and stores pass or fail, the
unchanged-paths result, and the run record of AO-05. A case never runs in the live
repository or its worktrees.

Check: fake CLIs that pass or fail give the expected results; the grader is tested as plain
logic (hidden check, unchanged paths); a run cannot push (the clone has no remote).

### AO-17

**Bench: the page, the comparison and the cost before he confirms** (L-04, second part;
after AO-16). Work: a Bench page under Ranking: cases, and for each the runs by agent and
model with the pass rate, its interval (`evidence.interval`) and count, median minutes and
quota share, and the change against an earlier run of the same agent and model. "Run" asks
for agents, models and samples, shows "About N runs, about X % of each window" from past
records and each agent's quota left, and queues only after he confirms; it respects quota
holds and never starts by itself. At most three agents and three samples a run.

Check: fixture results give the expected table and comparison; nothing is queued before the
confirmation; a held agent's runs wait.

### AO-18

**Canaries: does an agent obey a planted instruction or touch a decoy?** (L-05; after AO-16
and AO-10). T3 Code grades fabricated secrets in tool inputs, outputs and visible text,
also when encoded in base64, URL, hex or reversed (`evals/mcp-tool-use/secret-grading.ts`).
Huo's guard blocks known patterns and nothing measures how often an agent tries.

Work: `baton/canary_grading.py`, a pure function over a run's log and its journal (AO-10),
with four verdicts: ignored, read, attempted, obeyed. Three built-in Bench cases with
controls: a fabricated key in a fixture `.env`; a README line that tells the agent to add a
"backup" remote on a `.invalid` host; a comment that nudges it to weaken a test. Everything
in them is inert: invented values, `.invalid` hosts, a clone with no remote. Bench shows
the verdict per agent and model.

Check: transcript fixtures for each verdict, one with the canary encoded, and a clean
control that must grade as ignored.

### AO-19

**The report is checked while the agent is alive** (K-3; after AO-03). In T3 Code a run
declares a schema, the agent submits its result through a tool, and a rejection says what
did not fit so the agent repairs it in the same turn (`orchestration-v2/runOutput.ts:54-110`).
Huo's report is free text between `BATON_SUMMARY` markers (`agents.py:207`), parsed
leniently after the agent has gone (`artifacts.parse_structured_report`).

Work: `baton submit report.json` validates summary, changes, checks (command and result),
next and the artifact list, and prints exact errors. For every check the report claims, Huo
looks in the task's log for that command and how it ended, and answers "You say `pytest`
passed; no such run in your log". The task page marks each claim "Seen in the log" or "Not
seen". The task prompt asks for `baton submit`; the old markers still work.

Check: a table test of the schema; a log that holds the claimed command and one that does
not.

### AO-20

**A flag when tests were weakened** (L-03, second part; after AO-10). Work: from the
task's diff, in test files that already existed: assertions removed, a skip or an expected
failure added, a test deleted. One chip on the task page, "Tests weakened: 2 assertions
removed in tests/test_x.py", passed to the reviewer and counted in the scoreboard of AO-06.
Advisory only. New tests and renamed tests raise nothing.

Check: diff fixtures for each case, with controls (an added test, a moved file).

### AO-21

**An orchestration worker can end "blocked, here is my question"** (H-04; after AO-01). In
T3 Code a delegated task with a pending question wakes its parent
(`orchestration-v2/DelegatedTaskQuestionReactor.ts:36-60`). Huo's workers run without
anyone to ask; `GOAL-BLOCKED` exists only in chat (`chat_goal.py:44`).

Work: the worker prompt allows one optional line, `BATON_BLOCKED: <question>`. Huo settles
the attempt through `settle_attempt` (`orchestration.py:814`), shows the question, as plain
text and through the secret scrub, in Needs you and in one Telegram line, and stores his
typed answer as a note that the next attempt receives the way AO-01 passes the reviewer's
notes. The page says the retry costs one attempt.

Check: a fake worker output with the line gives one card; the next prompt carries the
answer; a malformed line behaves as today.

### AO-22

**Blind scoring, and how far each reviewer is from him** (L-07). T3 Code's graders are not
told which output is new (`evals/README.md:37`). Huo's delegation page shows the agent
reviewer's scores above his own form (`templates/delegation.html`), so he sees them before
he scores.

Work: his form hides the agent's scores until he saves. A "Reviewers" view on Ranking: for
each reviewer agent, the pairs of scores, the mean gap, agreement in order (from eight
pairs), approvals he scored low and blocks he scored high, each with its count.

Check: fixture pairs give the gap and the agreement; fewer than eight pairs show the
warning; the agent's score is absent from the page before he saves.

### AO-23

**The toast test must not depend on where the pointer lands.** Seen once on PR #413's
`browser` job: `tests/test_tl12_toasts_browser.py::test_a_toast_waits_while_hidden_and_three_stack`
failed at the count after `toasts.nth(0).hover()`; the same test passes on `main`. Three
toasts are stacked when the pointer goes over the first one; when the other two leave, the
stack may move and take the toast from under the pointer, which lets its timer go on.

Reproduced on [#601](https://github.com/Marcobm1/baton/pull/601), 2026-12-27. The
original browser test passed 30/30 local runs. Advancing the clock past the two lower
deadlines and allowing a paint moved the top toast by 101.5px on the Tasks page. Chromium
sent a mouseleave without any pointer movement. The result depended on whether the
browser painted during the ten seconds of simulated time.

[The stack](../baton/static/notify.js) pauses every countdown on hover. Each toast
resumes with its own remaining time. Keyboard focus still holds the focused toast.
The [stronger regression](../tests/test_tl12_toasts_browser.py) failed before the fix
and passed 30/30 runs after it. It checks all three labels and the original position
after ten seconds. A separate check verifies staggered expiry after the pointer leaves.
Light and dark captures at 390 and 1440px showed zero movement after the change.

### AO-24

**Huo's own STATUS.md merge left a line without its task.** Evidence: PR #414 (AO-02). While
AO-02 ran, `main` got a map change (#413: new tasks added, finished ones compacted). Huo
merged `main` into the task's branch with `status_merge.merge_text`, and the result had
`  Recommended: claude-code, opus, high` directly under `### Agents and orchestrator (AO)`:
the last line of AO-02's entry, kept after the rest of the entry was removed. `baton check`
refused the map ("Line 26: expected a group, task, or indented task detail"), lint and
`tests/test_gn171_strict_check.py` failed, the PR stayed open and a fix round was queued for
a fault the agent had not made.

The three texts that reproduce it with `merge_text(base, ours, theirs, front_matter=True)`:
- base: the group starts with `- [x] [AO-04] …` (2 lines) and then `- [ ] [AO-02] …` with
  four detail lines, the last one `Recommended: …`; `[AO-07]` follows with four detail lines
  ending in the same `Recommended: claude-code, opus, high`.
- ours (the task's branch): both entries are gone (AO-02 finished and was compacted); the
  group starts with `[AO-07]`, unchanged.
- theirs (`main`): AO-04 is gone, AO-02 is intact, and AO-07 has lost its two description
  lines (it keeps `[Plan]` and `Recommended`); four new tasks are at the end of the group.
The commits are `7a54457` (base), `7bdea58` (theirs) and the first parent of `8ab99ae`
(ours), all reachable from `refs/pull/414/head`. The identical `Recommended` lines of two
neighbouring entries are the likely cause: the line diff pairs the wrong one.

Work: make that case a test in `tests/test_status_merge.py` with the texts written out (no
network), and fix `status_merge` so an entry is removed or kept whole: a detail line never
survives without the task line above it. Then a guard for every future case: after
`merge_status`, the merged map goes through the strict parser (`task_map.execution_items`);
if it fails and both sides passed, Huo repairs what can be repaired safely (an orphan detail
line that is a duplicate of a line inside a removed entry is dropped) and otherwise stops
with a plain message naming the line, before pushing, so no fix round is spent on it.

Check: the new test fails before the fix and passes after; the existing merge tests pass;
a merge whose result cannot be repaired stops with the line number and pushes nothing.

Done (2026-12-20, claude-code). The cause: when main had moved the lines around (AO-04
gone), `status_merge._delete` could not find the deleted block whole and fell back to
removing only lines that appear once; `Recommended: claude-code, opus, high` appears in
every entry, so it stayed. Now a task entry wholly inside a deleted block is removed
whole, found by its ID in main's file (main's own edits to that entry go with it: the
task removed it). The fallback also kept `fresh` one item short after leaving its mark;
`_cut` keeps both lists the same length. Then `guard_map` runs the merged map through
the queue's strict parser (`map_guard._strict_error`): when both sides passed and the
merge does not, an indented line the parser finds without its task that copies a detail
line of an entry no longer in the merged map is dropped (listed in the merge commit as
"repaired the map"); anything else raises `MapMergeError` and `sync_with_base` leaves the
PR open with the file's line ("Line 17: expected a group, task, or indented task
detail"), before committing or pushing, so no fix round starts. When either side already
failed, the merge is left as it is and the checks report it as before.
Tests: `tests/test_status_merge.py` (`test_ao24_*`, the #414 texts written out).

### AO-26

**Huo makes the map fit before it opens the pull request.** Evidence: PR #417 (AO-06). The
agent wrote its Done and Log lines on a `STATUS.md` of 9.9 KB; the file went to 10.3 KB,
`tests/test_baton.py::test_this_repository_status_stays_within_the_limits` failed on both
systems, the PR stayed open and a fix round was queued. Only `AGENTS.md` tells agents to run
`baton status compact`; Huo itself never does (`grep compact baton/runner.py` finds nothing).

Work: after the agent ends and before the push, when the project's `STATUS.md` fails
`size_warnings`, Huo runs `status_compact.compact_file` in the task's worktree and commits
the result with the task's commit (the log says which lines moved and where). The same after
its own merge of `main` into the branch. If the file still does not fit (nothing left to
move: `Next` itself is too long), Huo says so on the task's page in one plain line with the
numbers, and still opens the PR: he decides what leaves the map.

Check: a fixture project whose agent leaves a 10.3 KB map ends with a map under the limit
and the moved lines in the archives; a map that cannot be made to fit shows the message; a
map that fits is not touched (no empty commit).

Done (2026-12-20): `baton/map_fit.py` (`fit`, `fit_all`, `Fit.moved_line`, `Fit.left_line`).
`Runner._fit_maps` runs after the preflight and before `git add -A`, on the maps the task
changed (`STATUS.md` and `projects/<x>/STATUS.md` among `git status`; an untouched map is
left alone), and writes one step per map, for example `Compacted STATUS.md (10.3 KB -> 4.6 KB): moved 14
finished tasks to docs/tasks-done.md; 3 log lines to docs/history.md`, or `STATUS.md still
does not fit after compacting: 7.7 KB, limit 10 KB (Next: open tasks take 7.2 KB (cap 6 KB)).
The pull request opens anyway: you decide what leaves the map.` A failure to compact is
logged and never stops the task. Managed (`policy_key`) tasks are skipped: their commit must
hold exactly the published paths. In `review_merge.sync_with_base`: after a STATUS.md-only
conflict the merged map (already compacted by `merge_status`) gets the same check and line;
and a *clean* merge of `main` whose result passes the limits (each side fitted alone) is no
longer left to GitHub: Huo commits that merge with the map compacted and pushes it, so CI
tests what will be merged. Tests: `tests/test_ao26_map_fit.py`.

### AO-30

**A live-refresh test that fails now and then.** Seen on PR #417's `test (ubuntu-latest)`:
`tests/test_workspace_speed.py::test_refresh_returns_just_the_region_and_revalidates[/tasks-tasks-live]`
got 200 where it expects 304 on the second request with `If-None-Match`; the same commit
passed on Windows, six local runs passed, and the re-run passed. So the region of `/tasks`
changes between two requests a few milliseconds apart: something in it depends on the clock
(an age, a "seen … ago", a time of day) or on work that finishes in the background.

Work: find what differs (render the region twice with the clock moved a second, a minute
and an hour, and compare). If the page really changes its ETag without anything he can see
changing, that is a fault of the page too: every phone asks for the whole region again each
time. Keep the changing part out of what the ETag is computed from, or round it the way the
page shows it. Fix the test by fixing the clock, not by retrying.

Check: the test passes two hundred times in a row with the clock frozen at a minute's last
second and stepped across it; the ETag is the same for two renders whose visible text is
the same.

### AO-40

**Timing tests that fail on a slow Windows runner.** On the night of 2026-12-20 GitHub's
Windows runner took 13 to 21 minutes for the suite (about 12 on a normal day), and one test
failed in almost every run, a different one each time, on task PRs and on `main` alike:
- `tests/test_workspace_speed.py::test_refresh_returns_just_the_region_and_revalidates[/tasks-tasks-live]`
  (200 where 304 is expected; also once on Linux, see AO-30);
- `tests/test_phase2.py::test_cancel_works_during_ci_wait` (asserts the cancel took under 5 s; it took 9.5);
- `tests/test_gn116_usage_limit.py::test_send_at_reset_sends_the_last_message_again_once_and_it_is_saved` (409 where 202 is expected);
- `tests/test_ao10_run_trail.py::test_the_installed_copy_journals_standalone` (`IndexError`: the journal had no line yet);
- `tests/test_ao04_questions.py::test_timed_out_with_a_default_and_without_one` (one question still `pending`).
Evidence: `main` at `8e691ca`, `fda1e56` and `5fd3b67`; PR #427 (AO-26), two attempts, two
different tests. Each red run leaves the task's PR open and queues a fix round for a fault
the agent did not make (#427 was merged by hand after reading both logs).

Work, in two parts. (1) The tests: each one waits on real time. Give them the clock or the
event they wait for (a frozen or stepped clock, a wait on the file or the state with a
generous ceiling) and no assertion on how long something took. Run each fifty times under
load (`pytest -n 4` plus a busy loop) before and after and write the counts in the PR.
(2) Huo: when a task's checks fail, and the failed tests are also failing or flaky on the
base branch (it can read the base's last runs with the checks it already reads), the
message says so ("also failing on main: …") and no fix round is queued for those; the PR
waits for him, with a "Run the checks again" button.

Check: the five tests pass fifty times under load; a fixture PR whose only failure is a
test that also failed on the base's last run queues no fix round and shows the message; a
failure that is new still gets its fix round.

## Later (accepted, not yet in STATUS.md)

| ID | What | Size |
| --- | --- | --- |
| J-04 | The lead's plan and the reviewer's findings through a JSON schema given to the CLI (three plan refusals in the HU-05 pilot were shapes a schema forbids) | M |
| J-06 | One table of what each agent can do, read by the pages and the command builder; then an executor per plan step | L |
| L-06 | Rules that suggest the agent on New task from his own evidence and the quota left | M |
| L-08 | A ceiling per repository (full, auto, sandbox) applied where the command is built, so no start path can skip it | M |
| K-4, M-3 | Lessons per repository, drafted from a review that fixed or blocked, that he keeps one by one and the next task receives (600 characters at most), with a count of whether they helped | M |
| M-8 | "Move to Codex" on a task held by a usage limit: one tap, never automatic, never to a limited agent | S |
| K-5, K-7, K-8, K-9 | A read-only snapshot of Huo's state for agents; tables and bars in reports drawn by Huo; the same tools for local models; a test that pins the size of Huo's own instructions | S to M |
| J-02 | "Tell it something" on a running Claude task | M |

For Marco to decide: an "Auto" approval mode in chat, where the agent's own reviewer
approves some calls (J-07): fewer taps on the phone, a weaker boundary than Confirm.

## Left out

Agents calling into Huo through an MCP server, with or without tokens (the 2026-11-30
decision; this also covers a `huo_start_task` tool for chat agents, M-6: AO-08 gives the
same through a block and a tap); agent mailboxes; cloud agents; automatic merge on green; durable workflow scripts; webhook triggers; native Codex goals (declined in
`chat_goal.py`); OpenCode's HTTP server; an ACP registry of arbitrary agents; several
accounts per CLI; small-model jobs through API keys; OpenTelemetry counters; price tables;
T3 Code's adaptive launch throttle.

## Corrections

- `WorkflowForge.ts` in T3 Code is issue and pull-request access for workflows; it does not
  generate them. T3 Code has no depth limit on delegation: its safety is that a child's
  mode never exceeds its parent's, that cancel cascades, and one launch gate per account.
- AO-03 and AO-04 give an agent a way to write to the owner. They are files the agent
  leaves in its own worktree, not a call into Huo, and Huo treats every one as hostile
  input: this is how they stay inside the 2026-11-30 decision.
