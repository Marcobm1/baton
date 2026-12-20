# Shift left in Huo (SL)

Marco's decision (2026-12-20): when he corrects an agent and writes "shift left",
the agent takes the correction to the earliest step that would have caught it:

    check > skill > repo > global > nota

and ends its answer with one line per rule:

    SHIFT-LEFT: <level> | <target file> | <the rule in one sentence>

The protocol itself is in the hub's `AGENTS.md` (Marcobm1/proyectos, "Shift
left"); the block for the agents' global instructions is
`~/.baton/shift-left-block.md`, which Marco installs by hand. This page is about
Huo's side: the button, the cards, the log, and why each piece is the way it is.

Code: `baton/shift_left.py` (reading, checking, writing, the log),
`baton/routes/shift_left.py` (cards, Apply, Discard), `baton/static/shift-left.js`
(the cards), tests in `tests/test_sl_shift_left.py` and
`tests/test_sl_shift_left_browser.py`.

## The button

A "Shift left" chip in the agents' chat composer. One click sends a fixed
message (`shift_left.REQUEST`): "apply the protocol to my last correction",
plus a five-line reminder of the levels and the line format. If Marco has typed
something, it goes after `The correction:`.

- **Why a reminder in the message.** The rule lives in the global instructions,
  but those are installed by hand and differ per agent (and OpenCode or a fresh
  machine may not have them). Four lines in the message cost little and make the
  button work with any agent.
- **Why English.** It is text for the agent, like the goal's "continue" message
  (`chat_goal.py`); Marco's own words go as they are.
- **The message never contains a line Huo would read.** The format is written
  with `<level>`, which is no level, so an agent that echoes the message back
  proposes nothing (tested).

## Reading the lines

`shift_left.parse` reads the same way as `NOTE-PROPOSAL:` and `GOAL-DONE`: a
line of its own, with the usual decoration allowed (`**`, backticks, a bullet),
a known level (`note` is accepted as `nota`, `repository` as `repo`) and three
parts separated by `|` (a `|` inside the rule is kept). Lines inside a code
block are ignored: there an agent is showing an example, not proposing. At most
five lines per answer.

- **Why a text line and not a tool.** The same reason as the step for the owner
  and the worker request (Marco's choice, 2026-11-30): no tool of Huo's is
  offered to a CLI agent, so nothing new can call into Huo. The line is text
  that the owner reads, and only his click acts.
- **When.** In a chat, when the turn ends (the same wrapper as the worker
  requests, `worker_requests.attach`, now with a `marker`). The server keeps the
  lines, sends a `shift_left` event, and saves a system message
  `shift-left:<id>` so a reload draws the card in the same place. The page
  cannot save such a message itself (400), so it cannot forge a card.
- **The page hides the lines from the answer** (`HuoShiftLeft.hide`, the same
  grammar) and shows the cards instead.

## The cards

| Level | Card | Who writes |
|---|---|---|
| `check`, `skill`, `repo` | Informative: the rule, the file, a link to the PR or branch when it came from a task | The agent, already, in its own branch or folder |
| `global` | The rule, the files, the exact diff; Apply, Retouch, Discard | Huo's server, on Apply |
| `nota` | The note card of `NOTE-PROPOSAL` (Keep for every conversation / for this folder, Discard) | Huo, through the notes (`chat_notes.py`) |

### A global rule

- **Only four files.** `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`,
  `~/.gemini/GEMINI.md`, `~/.config/opencode/AGENTS.md`, or `todos` for the four.
  Anything else (a path with `..`, `~/.bashrc`, a settings file) is refused, and
  the card says so. Retouch offers exactly these five choices.
- **An agent that is not installed is left out.** With `todos`, a file whose
  agent folder (`~/.gemini`, ...) does not exist is skipped, and the card says
  "not installed". Huo never creates an agent's folder. The file itself may be
  new (the card says "New file").
- **Only inside a managed section.** The rule is added as a bullet between
  `<!-- shift-left:rules:begin -->` and `<!-- shift-left:rules:end -->`, created
  at the end of the file the first time. Everything else in the file is never
  touched, and it is clear to Marco (and to an agent reading the file) which
  lines came from this button. If only one of the two markers is there,
  somebody edited the section by hand: Huo refuses rather than guess. The same
  rule twice changes nothing. Line ends (CRLF or LF) are kept.
- **A backup first.** `<file>.bak-shift-left-<YYYYMMDD-HHMMSS>` next to the file,
  never overwritten (a second Apply in the same second gets `-2`). To undo,
  copy it back.
- **The card shows exactly what will be written.** The diff comes from the
  server's own function (`preview`), with the hash of each file as it was. Apply
  sends those hashes back; if a file changed in between, nothing is written
  (409) and the card draws the new diff. Every file is checked before the first
  one is written, so one problem means no file changes.
- **The text is data.** A SHIFT-LEFT line comes from an agent that may have read
  text from outside (a web page, an issue, a repository). So: nothing is written
  without Marco's click, and `clean_rule` accepts one line of at most 300
  characters, without control characters, without HTML markers (`<!--`, `-->`,
  `<tag`; they could close the section or hide text) and without code fences
  (` ``` `, `~~~`). Comparisons like `< 100` are still fine.
- **agent-guard does not change.** Agents still cannot edit their own
  configuration; this is Huo's server writing, on Marco's click.

### Retouch

Opens the rule as text and the target as a choice; "Show the change" draws the
new diff (writes nothing). Apply then writes the retouched rule. The log keeps
both: the line as the agent wrote it and the rule as applied.

## The log

Every line Huo reads goes to `<data dir>/shift-left.json` (in `~/.baton` on
Marco's PC): when, from which chat or task, agent, level, target, rule, state
(`proposed`, `applied`, `discarded`) and, once decided, when and which files
(with the backup names). The newest 500 are kept.

- **Why a JSON file and not a database table.** It is small, written rarely, and
  Marco can open it. No migration for a list of a few hundred lines.
- **`check`, `skill` and `repo` start as `applied`**, by the agent (`by:
  agent`): the protocol says the agent applies them itself. That is what makes a
  repeat of them meaningful.
- **The same line twice for the same chat or task is kept once** (a reload, a
  resumed run, the agent repeating itself).
- **Where to see it.** A "Shift left" section at the end of `/notes`: one line
  per entry, newest first, with a link to the chat or the task (and its PR). A
  global rule or note that still waits shows its card there too, so a proposal
  from a task can be applied without a chat.

### A rule that comes back

When a new line looks like a rule that was already **written** (state
`applied`) at level `repo`, `global` or `nota`, the card and the list say:
"Like a rule already written (level, date): make it a check." A rule that had
to be said again did not hold as text; the next step left is a check that fails.
A new `check` line is the answer itself, so it never warns.

"Looks like" is deliberately simple (`shift_left.similar`):

1. **Same destination.** Every global file counts as one place (the lesson is
   the same whichever agent reads it); every note is one place; a file in a
   repository is known by its name (`AGENTS.md`, `SKILL.md`, a test file).
2. **Most words in common.** Words of three letters or more, lower case,
   without accents, a plural `s` dropped, common words (`the`, `before`, `para`,
   `siempre`...) left out. At least two shared words, and at least 60 % of the
   shorter rule's words.

Why the share of the shorter rule (overlap) and not of all words (Jaccard): a
rule that comes back is often longer or shorter, and every extra word lowers
Jaccard. "Run ruff check before finishing" vs "Always run ruff check on baton
and tests before finishing a Python task": all four words of the short rule are
in the long one (overlap 1.0), but Jaccard is only 0.5, and one more word in the
long rule would drop it below any threshold of 0.5. Why not embeddings or a
model: it would need a model call or a dependency for a hint, and a hint that
Marco can predict is worth more. It errs on the side of warning; a warning only
suggests.

## Tasks

When a task's agent ends, Huo reads the SHIFT-LEFT lines of its **final report
only**: from the last line that is just `BATON_SUMMARY_BEGIN` to the end (lines
after `BATON_SUMMARY_END` count too, since the protocol puts them last). A CLI
that echoes the task prompt prints the format before that line, never after,
so an echoed example is never kept (tested). They go to the same log, with a
link to the task and its PR.

The Telegram message of the task gets a "Shift left" section, one line each,
with "[waits for your click in Huo]" for a global rule or note and "[repeated:
make it a check]" for a repeat. It is escaped like the rest of the report. In
the plain-language rewrite (GN-99) the section is added by Huo after the
model's text: it is Huo's own record, never left to the model.

## Not done here

- The protocol's rule in the hub's `AGENTS.md` (Marcobm1/proyectos) and the
  block in `~/.baton/shift-left-block.md`: outside this repository.
- Apply from Telegram: a global rule changes every agent's instructions, so it
  is only applied where the full diff is visible.
