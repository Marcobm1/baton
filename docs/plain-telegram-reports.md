# Plain-language Telegram reports (GN-99, proposed and built 2026-12-02)

The task reports Huo sends to Telegram (GN-71) copy the agent's own summary.
It reads like an LLM wrote it for another LLM: file names, function names and
jargon, without saying plainly what changed for me and what I have to do. I
want a small model to rewrite each report before it is sent.

## What the rewrite does

When a task ends (merged, PR left open, failed, cancelled), Huo gives the
rewriting model only what it already sends today: the title, the result, the
agent's summary and checks, the PR state and the link, plus the task's own
description (added on 2026-12-02, see below). The model answers in my
language (Spanish), in short plain sentences:

1. **What the task was for**, from its description, so I remember what I asked
   before reading what happened.
1. **What happened**, in one or two sentences anyone could follow.
2. **Why it matters** for me (what I can now do, or what broke).
3. **What I have to do**, if anything ("nothing", "review PR #123", "start Docker").

It explains a term the first time it needs one, and never invents results that
are not in the input. The link to the task and the PR stay as they are.

## Which model

Main model: **Claude Sonnet 5.5** through the Claude Code CLI Huo already uses
(cheap, uses little quota, understands what the tasks are about). When Sonnet
5.6 exists, it replaces 5.5.

If the main model is not available (CLI missing, not signed in, quota below the
floor, timeout or error), Huo tries the next one in an ordered **fallback
queue**, set on `/machines` and stored in Baton's settings. Proposed order:

1. Claude Sonnet 5.5 (Claude Code)
2. Claude Haiku 5.5 (Claude Code): cheaper still, same provider
3. GPT-6-Luna (Codex): another provider, for when Claude's quota is low
4. GLM 5.3 or Kimi K3.1 Pro (OpenCode Go): no Claude or Codex quota used
5. Qwen 3.8 27B on this PC (local AI): free and private, slower

If every model in the queue fails, Huo sends today's report unchanged, so a
report is never lost. Each message says in small print which model rewrote it.

## Rules

- One short call per finished task; reports of the same task are not rewritten twice.
- Only the report's own text goes to the model: never `.env`, tokens, logs or files.
- The same masking as today (`notify._mask`) runs before and after the rewrite.
- A rewrite that takes longer than ~60 s is dropped and the next model is tried.
- The setting "Plain reports: on/off" sits next to Short / Detailed on `/machines`.

## How it is built (2026-12-02)

- `baton/plain_report.py`: the queue (`PlainReports`), the input the model
  reads (`report_input`) and one runner per CLI (`run_model`). Settings live in
  the `meta` table: `plain_reports` (`on`/`off`, default on) and
  `plain_report_queue` (JSON list of `agent model` lines).
- `baton/notify_report.py`: `build_plain_html` keeps today's first lines
  (state, title, agent, duration) and last lines (PR, next task of the chain,
  task link), puts the model's four parts in between (escaped: the answer is
  data and can never add markup or links) and ends with
  `<i>Reescrito por <model> (<CLI>)</i>`.
- `baton/notify.py`: `notify_task` builds today's detailed report first, then
  the rewrite runs on the delivery thread (`send_async(telegram_html_fn=...)`),
  so a slow model never delays a task. Any failure sends today's report.
- Only **Detailed** Telegram reports are rewritten. Short reports and the
  webhook stay as they were. The test message on `/machines` is rewritten too,
  so it shows what a real report looks like.

Default queue (`agent model`, one per line on `/machines`):

```
claude-code claude-sonnet-5-5
claude-code claude-haiku-5-5
codex gpt-6-luna
opencode opencode-go/glm-5.3
opencode opencode-go/kimi-k3.1-pro
opencode local-qwen/qwen3.8-27b
```

Gemini is refused in the queue for now (see `docs/gemini-terms.md`).

How each model is called (always a list of arguments, never a shell; an empty
temporary folder as working directory; `agent_env()` without Baton or GitHub
secrets):

| CLI | Command | Report goes |
|---|---|---|
| Claude Code | `claude -p --model M --max-turns 1 --tools "" --strict-mcp-config --no-session-persistence --output-format text` | on stdin |
| Codex | `codex exec --skip-git-repo-check --ephemeral -s read-only -m M -c model_reasoning_effort="low" -o answer.txt -` | on stdin; answer read from `answer.txt` |
| OpenCode | `opencode run --agent baton-helper -m M --file report.txt <fixed prompt>` with a deny-everything agent | attached file; a `.cmd` wrapper is refused |

A model is skipped when its CLI is missing, when its provider's quota is known
and under 10 % (`QUOTA_FLOOR`, read like chat goals do; a local model has no
quota), when it fails, when it answers nothing or more than 4000 characters,
or after 60 s. `/machines` shows which model wrote the last report and why the
others were skipped. A task's rewrite is kept in memory (last 64), so a second
notice of the same task does not call a model again.

Tests: `tests/test_plain_report.py` (fake models only; `tests/conftest.py`
makes every real model "fail" so no test can start a CLI).

## What the task was for (2026-12-02)

Reading the first reports, I often didn't remember what a task was about: the
title alone (`[GN-84] Read-only patch view…`) isn't enough on a phone. The
rewrite now starts with **De qué iba la tarea**, one or two sentences from the
task's description, before **Qué ha pasado**.

- `plain_report.task_description()` gives the model the description on one
  line, without the "Recommended: agent, model, effort" line the map adds, and
  cut at 1500 characters (`DESCRIPTION_LIMIT`) so the agent's own report still
  fits in the 6000 characters the model reads.
- The description goes through the same masking as the rest of the input. It
  is text I wrote for the agent, so the rewriting model sees nothing a task
  agent doesn't already see; the fallback models (OpenCode Go, local Qwen) see
  it too.
- When no model can rewrite the report, today's detailed report is sent as
  before: it has the title, not the description.
