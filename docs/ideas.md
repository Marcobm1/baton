# Future ideas (backlog)

Ideas captured during discussions with Marco, ordered roughly by current interest.
None of these are scheduled in `STATUS.md` yet — promote one to `STATUS.md` → `Next`
when ready to design and build it.

## 1. Approve agent permissions directly from Telegram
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
- Raised in the [2026-11-28 Town Hall audit](townhall-audit-2026-11-28.md).
- If the Antigravity CLI ever writes local usage logs, count runs made outside
  Baton in `baton/usage.py` next to `~/.baton/gemini-usage.jsonl`. Numbers only,
  never conversation text.
- A counter on `/machines` of background errors that were caught and logged,
  once `[GN-58]` is done.

