# Workflows (HX-80, 2026-12-22)

A chain of steps that goes on by itself, stops to ask him, and is still there after Huo restarts: diagnose, fix, run the tests, ask, open
the pull request. For one message or one task by itself, a [scheduled template](recurring-tasks.md) is enough.

**Where:** Tasks › Scheduled › Workflows (`/tasks/workflows`, or `Ctrl+K`), with three views: **Needs you**, **All runs** and **Workflows**.
In T3 Code one is a TypeScript file. Here it is a list of declared steps, made in a page or proposed by an agent as text: data, never a program.

## The steps

Up to 20, in order. Each has a name, and the others use it: `{{Diagnose}}` in a text is the result of that step.

| Step | What it does | Its result |
|---|---|---|
| **Message to an agent** | Opens a conversation (project, agent, model, effort, permissions; in the folder or in a copy of its own), or goes on in the one of an earlier step | The agent's last message |
| **Command** | One of the project's saved commands ([workbench](workbench.md)), in a terminal of the project or of a step's copy. He can see it and stop it | What it printed, the end; `{{Tests.exit}}` its exit code |
| **Ask me** | A question with 2 to 5 answers, a note if he allows it, and what happens if the time ends | The answer; `{{Ask me.note}}` the note |
| **Condition** | Looks at an answer, an exit code or whether a result has a text, and goes on, stops, goes to a later step, or repeats from an earlier one, 10 times at most | |
| **Wait** | Minutes, or until an hour of his | |
| **Stop** | Ends it, with a line that says why | |

- **What it begins with**: up to 10 values (`{{start.issue}}`), asked for when he starts it.
- **Runs at once**: 1 unless he says more; one that waits for him keeps its place and the others wait in the queue, 20 at most.
- A command that does not end with 0 pauses the run, unless a later condition looks at it.
- A copy made for a step does not run his commands for new copies (`npm install`): add them as a step, and its exit code counts.
- Results go in as text, once: nothing in them is read as a name or an order.

## A run

- **It keeps what it began with.** Changing or duplicating the workflow does not touch it.
- **After a restart** it goes on from the step it was on. A step that ended is never done again. A message that was being sent is looked for in the
  conversations, and sent again only if nobody has it (the step says so). A command that was cut pauses the run: nobody knows how far it got.
- **When something fails** it pauses, says why and tells him: *Try again* (in the same conversation), *Skip it* (with what the conversation says by
  now, so he can finish a step by hand) or *Stop the run*, which also ends what its agent is doing.
- **What passes alone is waited for**: no quota, two others at work, four conversations open, a container that starts (two hours at most).
- **His Stop** in one of its conversations pauses the run. *Try again* lifts it.
- **What waits for him** is in the same places as the rest: the number on Tasks, a line there, a toast on any page, Telegram and his devices.
- **Keys**: `J` and `K` go to another run, a number chooses an answer, `Enter` sends it. In the editor `Alt+↑` and `Alt+↓` move a step.
- The last 50 that ended are kept for each workflow, and those of the last 8 days.

## What begins one

By hand, with *Start*. By itself, with *Begin it by itself…*, which opens the form of Scheduled with it: at a time, every so often, once, when its
address is called, or **when an issue or a pull request is opened** in one of his repositories. It is the machinery of
[Scheduled](recurring-tasks.md), with its switch, its most per week, its history and its secret.

- Huo asks GitHub once a minute, and only while one of these is on. What was opened before it was on does not count; what was opened while Huo was
  off does, up to six days late. `body.who = ana` as a condition limits it to somebody.
- `{{body.title}}`, `{{body.text}}`, `{{body.url}}`, `{{body.number}}`, `{{body.who}}`, `{{body.labels}}` and `{{body.branch}}` go in the values.
- Each start has a key (a press, an hour, a delivery, an issue), so the same one never begins two.
- With a pull request of the same project, a step's "copy of its own" is on that pull request ([how](pull-requests.md#opening-one-in-a-copy-of-its-own-hx-67)).

## What holds it

- **No more than by hand.** A conversation asks him what its step says, always in its container; one that would work on this computer itself does not
  start. An approval is his to give. A conversation of a workflow starts no others through `baton mcp`.
- **A command is only one he saved**, by its name, and only where he could open a terminal (an access key, terminals on). An unknown name, or two
  with the same one, pauses the run.
- **What he did not write is marked** for the next agent: a frame it cannot leave and a line that says it is data.
- **When it began with somebody else's words** (a call, or an issue he did not open) a command does not run by itself: the run pauses and *Run it*
  lets that run's commands go on. From a **fork's** pull request they never run.
- Everything that begins by itself is off until he turns it on. What is imported is only read: saving begins nothing.

## As text, for an agent

*Copy what to tell an agent* gives the shape and the names there are here; its answer goes in *As text › Use this text*, which says all that is wrong
with it. *Copy as text* is the way out. The shape is `BRIEF` in `routes/flows.py`, and `flows.clean` is what reads it:

```json
{"name": "Tests, and tell me", "steps": [
  {"name": "Tests", "do": "command", "project": "owner/repo", "command": "Tests", "minutes": 30},
  {"name": "Passed", "do": "if", "of": "Tests", "is": "exit", "value": "0", "then": "stop", "else": "go"},
  {"name": "Look", "do": "agent", "project": "owner/repo", "copy": true, "asks": "edits", "text": "Find the cause and fix it: {{Tests}}"},
  {"name": "Ask me", "do": "ask", "text": "{{Look}}", "choices": ["Open the pull request", "Leave it"], "minutes": 720, "late": "Leave it"}]}
```

## Left out, on purpose

Code in a step, loops without an end, steps at the same time, a workflow inside another, typed results, pools shared by several workflows, a store
between runs, labels and filters, trying a failed step again by itself, `baton workflow` in the terminal (an agent that starts agents is what
[HX-78](outside-agents.md) limits), Linear and Jira.

## In the code

`flows.py` (what one may say, its text), `flow_runs.py` (the runs: tables `flow_runs` and `flow_steps`), `routes/flow_steps.py` (messages, commands,
GitHub), `routes/flows.py` (the page), `static/flows.js`, `flow-editor.js`, `flows.css`. In Scheduled: the kind `flow` and the timing `opened`.
Tests: `tests/test_hx80_flows.py`.
