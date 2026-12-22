# Future ideas (backlog)

Ideas captured during discussions with Marco, ordered roughly by current interest.
None of these are scheduled in `STATUS.md` yet — promote one to `STATUS.md` → `Next`
when ready to design and build it.

## 1. Approve agent permissions directly from Telegram — shipped as GN-139 (2026-12-07)
- Shipped: [telegram-approvals.md](telegram-approvals.md).
- Today Telegram sends a delayed alert (`Notifier.notify_permission`) when an
  agent chat approval has been waiting >30 s, asking you to open `/chat`.
- Next step: add Telegram inline keyboard buttons (**Allow once** / **Deny**)
  handled via outbound long polling (no inbound webhook port required).
- Security invariants to preserve:
  - Strictly verify `chat_id == BATON_TELEGRAM_CHAT_ID` and ignore all other
    senders/updates.
  - Bind each callback payload to a short-lived, single-use random token scoped
    to one pending `permission_id` (no arbitrary command text or replay).
  - Never allow "always allow" from Telegram; allow-once or deny only.

## 2. Voice in `/chat` (dictation & optional read-aloud)
- Speech-to-text (STT) mic button in the `/chat` composer, either via the
  browser Web Speech API as a zero-dependency first step or a local Whisper
  server on the PC so audio never leaves the LAN.
- Optional text-to-speech (TTS) playback button on assistant messages.

## 3. Document uploads & persistent memory in `/chat` — scheduled (2026-11-29)
- Now CH-08 and CH-09 of the [chat plan](chat-plan.md).
- Allow attaching plain-text, Markdown, code files, and PDFs (extracted locally)
  in `/chat` alongside existing raster image attachments, with strict size and
  context-budget guards.
- Optional per-project or global lightweight notes/memory injected into the
  system prompt (explicit, user-editable, never hidden).

## 4. Interactive task map inside each project — shipped (2026-11-27)
- Shipped as the **Map** tab on `/p/{id}?tab=map` (`baton/task_map.py`,
  `baton/static/task-map.{css,js}`, [docs/project-detail.md](project-detail.md)).

## 5. A chat that feels like a real coding chat (ideas from chat-on-steroids)
- **Status:** scheduled on 2026-11-29 as block A of the [chat plan](chat-plan.md), after reading the repository.
- **Source:** <https://github.com/totec448-spec/chat-on-steroids> (MIT, desktop app in
  Electron and TypeScript that connects ChatGPT to local files, terminal and browser).
  Only its README has been read so far; the code and the real screens have not.
- **Why:** Marco wants `/chat` to behave more like Claude Code or similar chats.
  PR #76 and #84 covered how it looks; this is about how a long piece of work is
  driven from the chat.
- **Ideas worth studying, in the order they seem to fit Baton:**
  1. **Correct the agent while it works.** A message sent mid-turn is delivered to
     the running agent instead of waiting for the turn to end.
  2. **Compact and resume.** When a conversation gets long, carry a summary into a
     fresh one so the context does not fill up.
  3. **Task plan in the chat.** The agent's plan shown as a checklist that ticks
     off as it goes.
  4. **Goal and loop.** A stated goal the chat keeps open until it is met, and a
     bounded "keep going" mode. In Baton this must respect quotas and the
     permission mode.
  5. **Workers.** Split one job into parallel workers that keep their own context.
     Baton already has a task queue with worktrees, so the open question is
     whether chat workers should be queue tasks rather than a second system.
- **Not to copy:** its transport. It drives ChatGPT through MCP from a desktop app;
  Baton talks to agents over ACP and to local models through its own harness.
- **First step when this is picked up:** read the repository's code and UI, write
  down what each idea needs from ACP and from the local harness, and only then
  add tasks to `STATUS.md`.

## 6. Count external Gemini (`agy`) usage, and a counter of caught background errors
- The counter shipped as GN-141 (2026-12-07); external Gemini usage remains an idea.
- Raised in the [2026-11-28 Town Hall audit](townhall-audit-2026-11-28.md).
- If the Antigravity CLI ever writes local usage logs, count runs made outside
  Baton in `baton/usage.py` next to `~/.baton/gemini-usage.jsonl`. Numbers only,
  never conversation text.
- Shipped: `/machines` counts caught background step failures and lists the
  latest five ([details](machines.md#caught-background-errors-gn-141)).

## 7. Work in a folder that is not a repository (chat and tasks)
- **Status:** decided by Marco on 2026-11-29: the whole Desktop, for chat and
  for tasks (option 1 below), because he wants jobs on the PC such as opening a
  program or exporting something. Both are done: the chat
  ([agents-chat.md](agents-chat.md#work-folders-a-chat-outside-any-repository-2026-11-29))
  and tasks ([work-folders.md](work-folders.md)).
- **Today.** A chat works in one of Baton's local clones or in the one scratch
  folder (`BATON_CHAT_SCRATCH`). A task always works in a git worktree of a
  repository and ends in a pull request; `AGENTS.md` makes that a rule.
- **Chat: small.** Let `.env` name extra folders (for example the Desktop) that
  appear in the folder chip beside the repositories. The browser still sends
  only a key from Baton's list, never a path. Confirm mode as today: reads are
  free, every write and command asks. "All permissions" stays off for these
  folders at first, because it would mount the whole folder writable.
- **Tasks: a real decision.** Without a repository there is no branch, no diff,
  no pull request, no review and no undo, and Claude Code, Codex and Gemini
  tasks run unattended with full permissions. Options:
  1. Folder tasks with full permissions, limited to folders listed in `.env`,
     one at a time per folder; Baton records which files changed (names, sizes
     and dates before and after) and shows the agent's summary. No undo.
  2. The same, with a copy of the folder taken first. Only workable for small
     folders.
  3. No tasks outside repositories: that work happens in the chat, which will
     cover long jobs once the queue (done), goal and workers exist.
- **What to know before choosing the Desktop itself.** On Marco's PC the
  Desktop also holds the folder where every repository is cloned, with their
  `.env` files. An agent working on the Desktop can read all of it; in Confirm
  mode reads do not ask. Naming a narrower folder avoids that.

## 8. A Telegram reminder when Learn reviews are due (from LE-09, 2026-12-13)

- One message a day, after the quiet hours, when `/learn/review` has cards due ("5 to review today",
  a link): `learn_review.ReviewStore.queue` already gives the count in his time zone; it would need a
  daily job in the scheduler and an on/off switch with the other notification settings.

## 9. Learn: what other places to learn do well (from a review of about 50 sites, 2026-12-22)

Built or planned from it: today's session (LE-20), reading by sections (LE-21), code with hidden tests (LE-22), longer
boxes (LE-23). Not planned yet, in the order that seems to pay most:

1. **Sure or not sure** with each answer: a sure miss is the one worth reading about, and over time it shows how well he
   knows what he knows. One tap; it must stay optional.
2. **A related question after a miss**, instead of the same one tomorrow (the content would name siblings).
3. **Corrector with small yes or no criteria**, each with the words of his answer that support it; the program checks that
   the quote is really there and works out the mark.
4. **A five-minute oral exam** at the end of a topic: an agent asks why, he explains, no answers given.
5. **External labs as cards** (what it is, minutes, level, what he hands in), with "done" written by him. Links rot: a
   check of the addresses in `baton learn check --links`.
6. **Three things a week**, to read, watch or apply for, chosen from a list of sources in the content; what he does not
   open goes away by itself.
7. **Dates that matter** (a course closes, an event) next to what he needs to have learned by then.

Seen and left out: streaks, points and leagues; asking for a study plan (no more people finish: 269,169 students in 247 courses,
[Kizilcec et al. 2020](https://pmc.ncbi.nlm.nih.gov/articles/PMC7334459)); an open chat that solves the exercise (17 % worse without it
afterwards, [Bastani et al. 2025](https://doi.org/10.1073/pnas.2422633122)).
