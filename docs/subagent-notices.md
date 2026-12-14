# Subagent notices (GN-228, 2026-12-14)

**Marco's decision (2026-12-14):** a task may open as many subagents as it needs, but
Huo tells him on Telegram when it does, because subagents spend quota fast. Measured
that day from `~/.claude/projects`: task RV-04 in `Marcobm1/aprendizaje` opened 7 Opus
subagents in parallel (16:14–16:35) and, with one more task, used up the whole 5-hour
Claude window in about 70 minutes (~626k output tokens and ~108M cache reads for that
task alone, against 80k–240k output for a normal single-agent task). RV-02 had opened 11.

It is a **notice only**: nothing blocks, pauses or cancels the task, and its agent and
model never change. A failing notice (Telegram down, a bad setting, the database busy)
is logged and the run goes on.

## What Marco gets

- **First notice**, once per task, when its agent opens its first subagent:
  > Huo · Subagentes en una tarea
  > «RV-04 …» (Marcobm1/aprendizaje) ha abierto 7 subagentes; 7 en marcha ahora
  > (7 × claude-opus-5). Cuota de Claude Code: 5 h 42 % usado, semana 18 % usado.
  > Es solo un aviso: la tarea sigue.
  > https://…/tasks/<id>

  It waits 5 seconds after the first subagent opens, so subagents opened together are
  counted together, and up to 15 seconds while a subagent's model is still unknown (its
  first message names it). A run that ends inside that wait still sends it.
- **At most one more**, when the number running at once grows **past** the threshold
  (more than 3 by default): "Más subagentes a la vez … tiene ahora 4 subagentes a la vez
  (más de 3)". If the first notice already counted more than the threshold (RV-04's 7 at
  once), it stands for both: one message.
- Never more than two per task, however many subagents follow. A fix round of the same
  task adds to the same count and sends nothing again.
- The quota is the last reading of the agent's 5-hour and weekly windows on the Quotas
  page (`quotas.all_windows`), with its age when it is over 30 minutes old, or "sin
  lectura" when there is none.

Delivery follows the other notices that need a look (flaky test, map guard, a queue
waiting on a PR): it goes through `notify.py`, is sent under "Failures only" too, never
for a muted repository or with task notices off, and arrives silently in quiet hours
(severity `warn`).

**Settings › Notifications** (Machines → Mobile notifications) has the threshold:
"Subagentes: un segundo aviso cuando una tarea tenga más de estos a la vez", a whole
number from 1 to 50 (`NotificationPreferences.subagent_threshold`, default 3).

The **task page** shows "Subagentes: abrió 7, como mucho 7 a la vez" in its header line
(and "N en marcha ahora" while it runs), from `Task.subagents`, kept after the task ends.

## How it is read: one place, `baton/subagents.py`

| Agent | What shows a subagent | Status |
|---|---|---|
| Claude Code | stream-json: a `tool_use` named `Agent` (older CLIs: `Task`), `system/task_started`, messages with `parent_tool_use_id`; it ends with its `tool_result` (foreground) or `system/task_updated` / `task_notification` with a final status (background) | read |
| Codex | `codex exec` prints plain text; nothing marks a subagent | TODO in `subagents.py` |
| Gemini (agy) | no subagent event in the real task logs on Marco's PC (`manage_task` is a background shell) | TODO in `subagents.py` |
| OpenCode | Baton's `baton` agent denies its `subagent` tool | none can open |
| Local AI | Codex with a local model | none |

`Tracker` counts from the lines; `Watch` follows one run of a task (fed by
`codex_turns.LogFollower`, once a second), keeps `Task.subagents`
(`{"opened", "running", "peak", "models", "running_models", "notified"}`) and decides the
notices; `Runner._subagent_notice` adds the quota readings and calls
`notify.Notifier.notify_subagents`. Managed policy runs (HU-01) build their own command
and are not followed.

### Why Claude Code task runs now print stream-json

Claude Code tasks used to run `claude -p` with plain text output: only the final answer
is printed, so nothing in the log shows a subagent. They now add
`--output-format stream-json --verbose` (`subagents.claude_stream_cmd`), as Gemini tasks
already do. Alternatives weighed:

- **Claude's own transcripts** (`~/.claude/projects/…/<session>.jsonl`): where RV-04 was
  measured, but it means reading conversation files outside the run and guessing the
  session; a sandboxed inbox run (GN-207) writes them inside its container.
- **A `PreToolUse` hook** for the `Agent` tool: no log change, but one more process per
  tool call and a hook command to keep working on Windows, in the sandbox and with
  agent-guard's hooks.

What the stream costs: the log is larger (tool results are in it) and is turned into
text where it is read. `task_report.format_claude_log` keeps the main agent's text, one
`[tool] …` line per tool call, one `[subagent] started: …` / `[subagent] completed: …`
line per subagent and the final `[result]`; it is used for the task page's log, the
summary (`BATON_SUMMARY`), the "failed on quota" reason and GN-226's usage-limit line.
Lines that are not Claude events (Baton's `==` lines, a review by another agent, an older
plain-text run) are kept as they are. Claude Code reviews still run in plain text.

### Real lines

`tests/stream_lines/claude_subagents.jsonl` holds real lines from Claude Code (captured
2026-12-14: one `claude -p --model haiku --output-format stream-json --verbose` run asked
to open two Haiku subagents in parallel; paths removed and long fields cut). They show
that today's subagents start in the background: their `tool_result` only says "Async
agent launched", and they end with `system/task_updated` (`status: completed`). The run
also printed a `result` before the subagents finished and a second turn after them, so
the summary is read from the last result.

`tests/test_gn228_subagents.py` covers the detection on those lines, the one-notice-per-task
rule, the threshold notice, the Spanish text, the setting, the task page, and a real run
whose notice hook fails and still ends normally.
