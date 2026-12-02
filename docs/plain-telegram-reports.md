# Plain-language Telegram reports (GN-99, proposed 2026-12-02)

The task reports Huo sends to Telegram (GN-71) copy the agent's own summary.
It reads like an LLM wrote it for another LLM: file names, function names and
jargon, without saying plainly what changed for me and what I have to do. I
want a small model to rewrite each report before it is sent.

## What the rewrite does

When a task ends (merged, PR left open, failed, cancelled), Huo gives the
rewriting model only what it already sends today: the title, the result, the
agent's summary and checks, the PR state and the link. The model answers in my
language (Spanish), in short plain sentences:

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
