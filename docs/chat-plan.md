# Chat improvement plan (2026-11-29)

Marco's decision: the next large project is the chat. It joins three ideas:
documents and notes in the chat, a chat that drives long work like Claude Code
does, and building his own tools to learn how an agent loop works.

This document is the plan. The tasks are in `STATUS.md` under **Chat (CH)**;
each one links to its section here.

## What exists today

- One chat page for local models and four agents (OpenCode and Gemini over ACP,
  Claude Code over `stream-json`, Codex over `app-server`), with tool rows,
  diffs, approvals, history, image attachments and session resume.
- While an agent works, a second message is refused (`ag_err_busy`). The only
  control is Stop.
- A plan sent by the agent is shown as one grey line of text.
- The context meter exists for local models only. Nothing compacts a long
  conversation.
- Attachments are images only. There are no notes that carry over between
  chats.
- The local harness has nine tools chosen by a chain of `if name == ...` in
  `_dispatch_tool()`. Adding one means editing three places.

## What was studied

**chat-on-steroids** (<https://github.com/totec448-spec/chat-on-steroids>, MIT,
v2.1.56, read on 2026-11-29: README, `docs/tool-surface.md`, the parity matrix,
and the head of `session/continuation.ts`, `session/handoff-prompt.ts`). It is
a desktop app that gives ChatGPT local tools over MCP by driving the ChatGPT
web page. Its transport is of no use to Baton. These ideas are:

| Idea there | What it is | Use for Baton |
|---|---|---|
| Send a correction while work runs | A chat that is working accepts a new message; the person's messages go before automatic ones | CH-02 |
| `update_plan` | The model replaces a progress plan that the app displays. The plan runs nothing | CH-03 |
| Compact & Resume | The local session is the lasting identity; a chat is a front end attached to it. The model that has the context writes a handoff brief as its answer, and a fresh chat starts from it | CH-04 |
| Goal and Loop | After a turn ends, decide whether the objective is met; if not, continue. The person's input always goes first | CH-05 |
| Step for you | The model hands the person one step (command, folder, purpose). The app shows it with Copy, Done and Skip and never runs it | CH-06 |
| Workers | Parallel jobs that keep their context and report back; a limit on how many work at once | CH-07 |
| Memory | Deliberately not automatic: "bounded retrieval with provenance", never silent accumulation | CH-09 |

Not copied: the ChatGPT browser transport, pets, plugins, desktop control.

**What each agent allows**

| | Message during a turn | Plan | Compact | Checked how |
|---|---|---|---|---|
| Codex 0.171.0 | `turn/steer` adds input to the running turn | Baton's `update_plan` through MCP (its own models have no plan tool; `turn/plan/updated` is read if it comes) | `thread/compact/start` (run on the PC); also `thread/goal/set`, `thread/tokenUsage/updated` | Schema generated on Marco's PC with `codex app-server generate-json-schema`, 2026-11-29 |
| OpenCode 2.4.1, Gemini (ACP) | No steering method in the protocol pages read; `session/cancel` ends the turn | `session/update` of kind `plan` (Baton already receives it) | Their own `/compact` command, sent as a prompt when the agent lists it (run with agy on the PC; OpenCode lists it) | [ACP prompt turn](https://agentclientprotocol.com/protocol/prompt-turn), [schema](https://agentclientprotocol.com/protocol/schema) |
| Claude Code | Streaming input accepts more messages while it runs, processed in order, and an interrupt; the model and permission mode can change during a session | `TaskCreate` / `TaskUpdate` tool calls, only with `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` (run on the PC with 2.1.331, 2026-11-29) | The message `/compact` works over `stream-json` (run on the PC with 2.1.331) | [Streaming input](https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode); not run on the PC yet |
| Local model | Baton owns the loop, so anything | Needs a tool | Baton already shortens old tool output | `baton/local_harness.py` |

"To verify" items are the first step of their task, not assumptions to build on.

## The plan

Twelve tasks in three blocks. Each is one pull request with tests. The blocks
can advance in parallel; inside a block the order matters.

### Block A: driving a long piece of work

#### CH-02 Message while the agent works

**Done for the agents on 2026-11-29**; how it works is in
[agents-chat.md](agents-chat.md#messages-while-the-agent-works-ch-02-2026-11-29).
It also made a reload, or the phone, rejoin a running agent. The local-model
chat is CH-13: its conversation lives in the page, so its queue needs a
different design.

The original scope: today the composer is useless until the turn ends. After this:

- Sending during a turn **queues** the message. It shows above the composer,
  can be edited or removed, and is delivered when the turn ends. The person's
  queued messages go before anything automatic (CH-05).
- **Send now** on a queued message interrupts the turn and delivers it. On
  Codex it uses `turn/steer`, which does not lose the turn. On the local
  harness it is inserted before the next model round.
- The queue lives on the server (`AgentChat`), so it survives a page reload and
  works from the phone.

Verify with the fake agents in `tests/`: order kept, edit and remove, Send now
on each transport, nothing delivered after Stop or close.

#### CH-13 Message while a local model works

The local chat sends the whole conversation with each request and keeps it in
the page, so there is no server-side conversation to hold a queue. Options to
weigh first: a queue in the page (simple, lost on reload) or giving the harness
run a small inbox that it reads before each model round (true "Send now", and
the natural place for it once CH-10 exists). Verify with the fake llama server.

#### CH-03 Plan panel

Done on 2026-11-29 ([how](agents-chat.md#the-plan-panel-ch-03-2026-11-29)).

A checklist above the composer, folded to one line ("3 of 7: running the
tests"), fed by ACP `plan`, Codex `turn/plan/updated`, Claude Code's to-do
calls, and a new `update_plan` tool in the local harness. It replaces the grey
line. The plan is saved with the thread.

Verify: each transport's fake emits a plan and the panel shows the same items
and states; a reload restores it.

#### CH-04 Context meter and "Compact and continue"

Done on 2026-11-29 ([how](agents-chat.md#context-meter-and-compact-and-continue-ch-04-2026-11-29)).
Every agent turned out to compact by itself in the same session, so the handoff
brief below was not built; the link says why and what that gives up.

- The meter that local models have, for agents too. Codex sends
  `thread/tokenUsage/updated` and ACP returns usage with each turn (Baton
  already counts it for Quotas); what Claude Code reports per turn is checked
  first, and Baton's Claude and Codex chats do not read usage today.
- **Compact and continue**: the Baton thread stays; the agent session behind it
  is replaced. Codex uses `thread/compact/start`. The others are asked for a
  handoff brief as their answer; Marco can read and edit it; a new session in
  the same folder starts from it. The old session stays resumable where the agent supports resume.
- Offered at 80 % of the context, never done without a click.

Verify: after compacting, the thread has one continuous history, the new
session received the brief, and a failure leaves the old session attached.

#### CH-05 Goal: keep going, with limits

Done on 2026-11-29 ([how](agents-chat.md#a-goal-keep-going-with-limits-ch-05-2026-11-29)).
The quota threshold is 10 % left. "An approval waiting" became "an approval
nobody answered": one the owner answers does not stop the goal. Codex's own
goals were weighed and not used; the link says why. Agents only: the local
chat has no conversation on the server to loop on (see CH-13).

A goal for the chat and a cap ("up to 3 more turns"). When a turn ends without
the goal being declared done, Baton sends one "continue" message, counts it and
shows it. It stops on the cap, on Stop, on an approval waiting, on any queued
message from Marco, and when a quota window is nearly used up (the threshold
is set in the task). Off by default. Codex's own `thread/goal/*` is evaluated
first.

Verify: cap respected, each stop condition, counter visible, nothing sent after
close.

#### CH-06 Step for you

Done on 2026-11-30 ([how](agents-chat.md#step-for-you-ch-06-2026-11-30)). For
the CLI agents Marco chose a block in the answer, not a tool of Baton's.

A card the agent uses to hand Marco one step it must not or cannot do (a
sign-in, a command outside its folder): what to run, where, why. Buttons: Copy,
Done, Skip. Baton never runs it. First for the local harness, where Baton
defines the tools. For the CLI agents it needs Baton to offer them a tool,
which is a separate decision (see Open questions).

#### CH-07 Workers from the chat

A plan item or a message can be sent to a **worker**. A worker is a task in
Baton's existing queue: its own worktree, its own agent and model, a pull
request at the end. The chat shows a card per worker with its state, and the
result returns to the thread, where it can be given to the chat's agent.

Reason for reusing the queue instead of sub-sessions inside the chat: the
queue already isolates work, limits what runs at once, respects quotas,
reviews OpenCode's output and survives a restart. A second system would have
to earn all of that again.

Verify: a worker launched from a chat appears in Tasks linked to the thread,
and its summary arrives in the thread when it finishes or fails.

### Block B: documents and notes

#### CH-08 Attach documents

Done on 2026-11-29 ([how](agents-chat.md#documents-in-a-message-ch-08-2026-11-29)).
One change from the plan below: for an agent Baton saves the text it read, not
the original file, so every agent can open a PDF.

Text, Markdown, code and PDF files, beside images. For an agent with a folder
the file is stored like images are and referenced by path. For a local model
the text goes into the message, cut to a budget shown before sending
("42 KB, about 11,000 tokens, 30 % of the context"). PDFs are read on the PC
with `pypdf`, a pure-Python library pinned to an exact version; nothing leaves
the machine. Limits on size and count; type checked by content, as images are.

#### CH-09 Notes that carry over

Done on 2026-11-29 ([how](agents-chat.md#notes-that-carry-over-ch-09-2026-11-29)).
Two things beyond the plan below: a notes file changed outside Baton is not
used until Marco accepts it, and proposals are a line of text any agent can
write, so no agent needed a new tool.

Notes are Markdown files Marco can read and edit: one global and one per
project (`~/.baton/notes/`). A chip in the composer shows whether they are
included and opens them. They go into the start of a new conversation, within
a size limit.

Nothing is written without Marco: the agent can **propose** a note ("remember
that tests run with `pytest -q`"), which appears as a card to accept, edit or
discard. This is the lesson taken from chat-on-steroids: memory that
accumulates by itself becomes text nobody has read and every chat obeys.

### Block C: your own tools

This block is the learning project. Marco's decision (2026-11-29): Claude
writes the tools as well and explains each one, instead of leaving them as
exercises.

#### CH-10 Tool registry

**Done on 2026-11-29**; explained in
[local-harness.md](local-harness.md#how-a-tool-is-defined-ch-10-2026-11-29).

The nine built-in tools move from the `if` chain into a registry: a name, the
JSON schema the model sees, the function, and its risk (`read`, `write`,
`command`, `network`). Behaviour does not change; the existing tests are the
proof. After this, a tool is one function with a decorator.

#### CH-11 Tools folder and a guided first tool

Done on 2026-11-29 ([guide](build-your-own-tool.md)). Two things changed from
the plan below: a tool's declaration is read from the file's text, so listing
the folder runs nothing; and the third example is `open_program` (an allowlist)
instead of one that reads Baton's tasks, because Marco asked for opening
programs.

- `~/.baton/tools/*.py`: each file declares tools with the same decorator.
  A tool is off until Marco enables it on a settings page that shows its
  schema and risk.
- A user tool runs in its own process, with the environment agents get (no
  Baton or GitHub secrets) and a time limit. `write` and `command` tools always
  ask Allow or Deny, exactly like the built-in ones.
- `docs/build-your-own-tool.md`: how one round of the loop works, then three
  worked examples of growing difficulty, each explained line by line: a
  read-only tool (`git_status`), one that needs approval (`add_todo`), and one
  that reads Baton's own tasks.

#### CH-12 See the loop

A switch in the local chat that shows each round as it happens: what was sent
to the model, what it asked for, what each tool returned, tokens used. It
exists to learn from, and it also makes tool bugs visible.

## Suggested order

1. **CH-02**, because it changes how every long chat feels and the rest of
   block A builds on its queue.
2. **CH-10** and **CH-11** next to it, so the learning thread starts early and
   does not wait for block A.
3. **CH-03**, **CH-08**, **CH-09**.
4. **CH-04**, **CH-05**, then **CH-06**, **CH-07** and **CH-12**.

`GN-46` (change model and permission mode mid-chat) belongs to this project and
is easier after CH-02, since both touch a running session.

## Open questions

- **Decided 2026-11-29 (Marco), first use done:** Baton may give agents a tool
  of its own. The plan tool for Codex is the first, and it only displays
  ([how](agents-chat.md#the-plan-panel-ch-03-2026-11-29)). What follows is the
  original question, still open for tools that would *do* something.
- **A Baton tool for the CLI agents.** Plan updates from Claude Code would be
  cleaner if Baton offered the agents a small MCP server of its own (CH-06
  went another way: a block in the answer, Marco's choice of 2026-11-30).
  That is new attack surface (the agent calls into Baton), so it needs its own
  design and Marco's decision before any code.

## Security rules that do not change

- Baton never reads, stores or sends AI-provider credentials.
- A message from the queue or from the goal is text for the agent. It never
  answers an approval.
- Notes, documents and handoff briefs are content. Instructions inside them are
  not followed by Baton, and anything they would make an agent do still passes
  through the same approvals.
- User tools get no secrets and are off until enabled.
