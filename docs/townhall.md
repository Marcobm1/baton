# Town Hall in Huo (`/townhall`)

Huo mounts the standalone open-source [`ai-townhall`](https://github.com/Marcobm1/townhall) deliberation library at `/townhall` and `/townhall/{id}` so three core AI CLIs (**Gemini**, **Codex**, and **Claude Code**) can elect a 4th **OpenCode** guest by consensus, debate a topic or repository state, and produce a structured conclusion.

## How it works

1. **Dynamic 2–4 participants + live quota visibility + optional consensus guest:** Both the **New debate** form and the **Schedule a recurring review** form open with **2 empty participant slots** (minimum 2, up to 4 via **+ Add model**) and no pre-selected models. For each slot you pick a **family** (`Claude Code`, `Codex`, `Gemini`, `OpenCode`) — labeled with its current remaining quota windows from `baton/quotas.py` (e.g. `5h 82% · 7d 65%`) so you can skip a provider that is out of quota — and then pick a **model** from that family. The **Moderator** selector updates dynamically to the chosen participants. The **Consensus guest** (`OpenCode Go`, `All OpenCode`, or `None`) stays independently optional (even alongside 4 chosen models).
2. **Two modes:**
   - **Council (debate → conclusion):** optional consensus-guest vote → parallel opening positions → configurable critique rounds → structured **Conclusion**, **Summary**, **Agreements**, **Disagreements**, and **Action Plan** by the chosen moderator.
   - **Open floor (free chat):** round-robin dialogue bounded by max turns and wall-clock time budget.
3. **Live progress & durable storage:** Each session runs in a background worker thread backed by `<data_dir>/townhall.sqlite3` (SQLite WAL). The detail page subscribes to `GET /api/townhall/{id}/events` (SSE with `id:` sequence numbers, `?after=` / `Last-Event-ID` resume, and 10 s `: keepalive` heartbeats) while running: `townhall.js` auto-reconnects with exponential backoff, displays which participants are currently thinking with an elapsed timer, logs `guest_fallback` switches, and reloads cleanly once finished (even if the debate completed during a brief disconnect). `/townhall` no longer reloads itself while a debate runs, so a half-written form is never wiped; the list asks `/api/townhall` every 10 seconds and repaints only the status of running sessions.
4. **Resilience & guest exclusions:**
   - Already-selected core participant models and any comma-separated IDs in `BATON_TOWNHALL_GUEST_EXCLUDE` (e.g. region-restricted OpenCode Go models such as `opencode-go/deepseek-v4-pro`) are automatically removed from the consensus guest voting pool.
   - Inside `ai-townhall`, if the #1 consensus guest fails in Round 1 (for example due to a provider region restriction), the engine automatically falls back to the next Borda runner-up, sends each prompt on standard input so a long debate is not cut (see [Long debates](#long-debates-hx-146-2026-12-31)), isolates empty-workspace runs in a clean temporary directory, falls back to a healthy moderator if needed, and terminates the full subprocess tree promptly on Cancel.
5. **Huo bridges:**
   - **Convert to task →** (`/tasks/new?from_townhall={id}&repo=...`) turns a Town Hall conclusion and prioritized action plan into a prefilled task draft.
   - **Open in Chat** (`/chat?folder=...`) jumps straight to `/chat` in the same allowlisted workspace.
   - **Download .md** (`/townhall/{id}.md`) exports a portable Markdown report.
   - **Telegram / Webhook notices:** `Notifier.notify_townhall()` sends a summary when a council finishes or fails (including scheduled runs).
6. **Recurring schedules:** Weekly or interval-based debates (with custom 2–4 participant lineup, moderator, optional consensus guest, and `HH:MM-HH:MM` active window) are stored in `townhall.sqlite3` and checked every minute by Huo's background loop (`_quota_tick`). A due schedule starts the same way as **Run now** (see "Sessions in memory and scheduled runs" below).

## Picking models and reasoning (UX-03)

Open model search beside a participant in chat, the full form or a schedule. Filter by
provider, star a model and choose one of the reasoning levels offered for it. A participant
defaults to the provider's own setting. Huo never infers a level from the question. The
server checks each explicit level against that provider and model, and rejects duplicate
provider and model pairs even at different levels. A saved schedule keeps each choice.
Selecting a model leaves the start and schedule buttons under the user's control.

## Start a debate in chat (HX-143)

Choose **Debate** in an empty chat or use the conversation menu. Type `/debate` to open the
same editor. A question already in the composer is a starting point. Escape keeps the draft.
The command works in agent chats and in local chats. The examples below use illustrative
model labels. Each installation supplies its own catalogue.

| Message | Effect |
|---|---|
| `/debate How should we store a route?` | Fill the question and ask for participants. |
| `Quiero un debate entre tres modelos sobre recuperar una ruta` | Ask for three models and keep the topic. |
| `¿Puedes crear un debate entre Codex y Claude Sonnet sobre SQLite?` | Show the proposal for review, even if both names have a single match. |
| `Start a debate with Codex and Claude about the map at 21:00` | Flag the time and offer **Start now**. No scheduled job is created. |
| `Prepare a debate with Codex and Claude about offline maps` | Open the choices before starting. A provider with several models still needs a selection. |
| `/debate GPT-6.2 Sol, Claude Sonnet 4.6: How should we store a route?` | Start when both labels have a single available match and no warning needs attention. |
| `Create a debate for 5 turns with GPT-6.2 Sol and Claude Sonnet 4.6 about offline maps` | Use open floor and its turn count. |
| `Crea un debate de 2 rondas entre GPT-6.2 Sol y Claude Sonnet 4.6, modera Claude Sonnet 4.6 sobre rutas` | Use council with two rounds and the second participant as moderator. |

**Choices and scope**

- Huo matches explicit opening phrases in English and Spanish locally. It checks the owner's
  composer, never assistant output. A question about how debates work stays a normal message.
  Use **Send as a message** in the editor when a phrase matched unintentionally.
- Give a leading list of two to four distinct models, then a colon and space or a topic introduced
  by “about” or “sobre”. A provider name alone works if it offers one model. Missing or ambiguous
  choices, a trailing list, polite questions, requests to prepare, linked prompts and references to this conversation
  open the editor for review. The parser recognises a limited set of phrases. Check free-form
  instructions in the editable question and choose any other settings yourself.
- Chat starts debates immediately. When Huo recognises a time, delay or request for approval,
  it leaves the question in focus for review. The [time notice](screenshots/hx-143/time-390-dark.png)
  makes the effect of **Start now** explicit. Use the full form for recurring reviews.
- **Suggest team** can fill empty slots from distinct providers with recent readings above 5%
  remaining. It respects an explicitly named provider. The chat needs confirmation for an OpenCode
  model outside the Go plan. The default is one council round, the first model moderating, the
  usual time limits and no guest. Advanced options allow zero to three rounds or two to thirty
  open-floor turns. The full form also offers a guest, custom time limits and the demo.
- Only the edited question goes to the participants by default. **Add chat context** puts a draft
  into the question for inspection. Files stay attached to the chat. A project for read-only access
  must be selected separately. Work folders and chat copies are excluded. The debate uses the
  existing isolated workspace. Starting one leaves the chat's own pending copy for its first message.

**Progress and recovery**

The chat shows the last linked debate with its models, turn count, state and conclusion. When
the answer arrives the chat follows the card if the reader is at the end. Scrolling up keeps
their place and typing keeps focus. The card folds when the next user message arrives.
The tab remembers a folded card on reload, including
when rejoining the last live agent. Replayed messages leave the card alone. Earlier links
expand on request. **View summary** opens
the Work panel when available. **Open debate** goes to the transcript and **Back to chat** returns
to the conversation. The conclusion stays outside the agent's prompt.

The browser loads the debate script and stylesheet on demand. The form stays in an inert
template until the editor is first opened. Viewing a card alone leaves the template untouched.
Opening an empty editor reads
`GET /api/chat-debates/choices`. Typed text goes to `POST /api/chat-debates/prepare`, away from the
URL. Both that request and `POST /api/chat-debates` require the standard POST token. The server
checks the chat, catalogue, cost confirmation, workspace and update gate. An existing chat uses its
own identity. The first debate can create the chat without launching a chat agent. A tab keeps a
random receipt for retries, and the server reuses GN-238 to recognise an unchanged request after a
lost reply. An interrupted update can be retried. A vanished chat leaves a link to the created debate.

The page gets the IDs with the saved thread and reads the latest result through
`GET /api/work/debate/{id}`. It checks a running result every four seconds while visible and
stops on completion or a change of conversation. A failed read offers a retry. The full page
still uses its live event stream. See [the layout](design.md#debates-in-chat-hx-143-2026-12-26)
and [examples](screenshots/hx-143/).

## A debate reads as a conversation (TC-13, 2026-12-22)

The page of a debate, finished or still going, shows each turn as the chat shows an answer: who
speaks (with a tone of their own), model and seconds, and the text as Markdown, with code, tables
and lists drawn by the chat's renderer (`chat-common.js`) in the chat's styles (`answer.css`, taken
out of `chat.css` and `chat-frame.css`, so there is one set). A line opens each part: first
answers, each round of replies, open floor, synthesis.

- **Filter by speaker** and **Brief** (a few lines of each, one at a time read whole).
- **Copy** gives the turn as it was written.
- **While it goes on**, whoever is thinking is the last line, with the seconds since they began. The
  page never moves by itself: answers that arrive below what he sees are counted in a button.
- The engine's own events are in **Technical log**, closed.
- Without scripts all of it is there, as plain text, and nothing written by a model is ever HTML.

`static/debate.js`; tests in `tests/test_tc13_debate_browser.py`.

## Orchestration (HU-03)

The **Orchestration** card on `/townhall` turns an objective into work by colleagues on Huo's queue: lead confirmation, mandate approval, live DAG, evidence, handoffs, override and Stop. See [orchestration-interface.md](orchestration-interface.md).

## Security invariants

- **Read-only deliberation by default:** `townhall`'s CLI adapters invoke each provider with read-only / no-write flags and run `sanitize_env()` so Huo secrets (such as `BATON_ACCESS_KEY`, Telegram tokens, or `GITHUB_TOKEN`) are not leaked into agent subprocesses.
- **Disposable git worktree:** When a session targets a git repository (non-demo), `townhall` creates a detached temporary git worktree and deletes it afterwards, so a debate never dirties a working checkout.
- **Allowlisted workspaces only:** `/townhall` never accepts arbitrary filesystem paths from the browser; `_resolve_folder()` validates every folder key strictly against `ctx.chat_folders()`.
- **Auth & CSRF:** All `/townhall*` and `/api/townhall*` routes inherit Huo's `BATON_ACCESS_KEY` middleware, and every state-changing `POST` checks origin and CSRF token via `ctx.check_post()`.
- **Pinned dependency:** `pyproject.toml` pins `ai-townhall` to an exact commit SHA of `Marcobm1/townhall`.

## Page layout (RV-D, 2026-11-29)

The page used to show two long forms side by side, with the history below them.
Now the first screen holds what is used every time:

- **New session** (left): question, folder, participants and the start button.
  Mode, rounds, total and per-turn time limits, moderator, guest pool and turn
  cap are under **Advanced options**. A closed `<details>` still submits its
  fields, so the defaults apply when it is never opened.
- **Past sessions** (right): the six most recent; the rest fold under "N older".
- **Scheduled reviews** (below): the list, then the form to add one, folded.

On a phone the remove button of a participant sits beside its family select
instead of on a row of its own.

If a folded field holds a value the browser rejects, the section opens on submit
so the message can be seen (`townhall.js`).

## Sessions in memory and scheduled runs (GN-59, 2026-11-30)

From the [audit of 2026-11-28](townhall-audit-2026-11-28.md#2-town-hall-session-lifecycle--scheduled-sse-parity-gn-59).

**Scheduled runs are live sessions.** `tick_schedules()` used to hand due schedules
to the library's `TownHallScheduler`, which ran them one after another *inside*
the minute tick. A run could take up to its `max_duration_seconds`, so it also
held up the rest of the tick. While it ran, it had no live events on its page,
no **Stop**, and the running count said 0. Now Huo asks the library only *when*
a schedule is due (`is_schedule_due`: enabled, inside its hours, interval
elapsed). It starts each due schedule through `start_session()`, the same path
as **Run now**, and the tick returns at once. The run is then like any other
session: live progress, **Stop**, counted as running, a report when it ends
(none when it is stopped). Two rules keep it from repeating:

- the schedule is marked as run when it **starts** (the library marked it at the
  end; with a run that no longer blocks, the next minute would start it again);
- a schedule whose previous run is still going (from **Run now**, or a long one)
  waits for it to finish.

**Finished sessions leave memory.** Every session kept its full list of events in
`TownHallService._active` for as long as Huo ran. Now a finished session stays
there for at most 15 minutes, and at most the 20 most recent ones, so a page that
is following it gets the end. A running session is never dropped. A page opened
later falls back to the saved record (the events route already did this). A page
still reading a dropped session keeps working, because it holds its own reference.

## Updates and restarts wait for sessions (GN-91, 2026-12-02)

From the [Orca and T3 Code review](orca-t3code-review.md) (#11): a self-update
restarted Baton two minutes into a debate (`b185da689e40`), and the session
still said "running" afterwards. Two causes:

- `Runner.reserve_update()`, the step that closes the queue before an update or a
  **Restart**, counted only queue tasks. A debate runs in its own thread, outside
  the queue, so the updater never saw it.
- The thread died with the process, so nothing ever saved an outcome.

**Waiting.** At start-up the app calls `TownHallService.bind_updates(runner)`. It
registers a check with `Runner.add_update_guard()`: while a session runs,
`reserve_update()` says no, so the update shows "Waiting for running and queued
tasks and Town Hall sessions" and **Restart** answers busy. A session now starts
only through `runner.queue_admission()`, the gate the task queue already uses,
and is counted as running before the gate opens again. So no session can start
between the update's check and the restart. While an update is reserved, a new
session or **Run now** gets HTTP 503 ("Updating… retry"). A due schedule is
skipped without being marked as run, so it starts on the first tick after the
update. When a session ends, a waiting update is woken at once, as after a task.

Why a generic guard rather than teaching the runner about Town Hall: the runner
stays unaware of Town Hall, and other work outside the queue (chats, for
example) can be added the same way. What we lose: a long debate can delay an
update until it ends. Its page says by when. That is the same rule as for
tasks, and it is better than losing the debate.

**After a restart anyway** (a crash, Stop in the Task Scheduler, a manual
restart from outside Baton), `TownHallService.recover_interrupted()` runs once
at start-up, next to `runner.recover()`. Every session saved as `running` that
is not running in this process becomes `interrupted`, with the error "Baton
stopped while this session was running." and an end time. Its turns stay. The
page shows **Interrupted** and a note instead of the live log and **Cancel**.
`interrupted` is a Baton status: the library's `SessionStatus` lists only the
other four, but it stores the status as text and shows it as it is.

## Long debates (HX-146, 2026-12-31)

Marco asked that long debates are not cut. In the five debates saved on Marco's PC, 13 of 72
calls were stopped by the time limit of a turn, 10 of them at the default 120 s, and a stopped
answer is lost whole. One debate lost 8 of its 17 turns that way.

- **Each answer has up to 10 minutes** by default (up to 30 in the form). The cost is that a
  provider that hangs holds its round that long. **Cancel** ends it at once.
- **No limit for the whole debate** unless Marco writes one (**Debate limit**). Every planned
  round runs. The number of calls is known before the start and each has its own limit, so a
  debate always ends. The page of a running debate says by when.
- **A limit stops new rounds.** The round under way keeps its whole time and the moderator then
  writes the synthesis. Before, the last round got only the seconds left, which spent the
  calls and lost the answers.
- **Prompts are no longer cut at 22,000 characters.** Town Hall sends them on standard input
  instead of as an argument, so Windows' limit of 32,767 characters for a command does not
  apply. Claude Code, Codex and OpenCode take 200,000 characters and Gemini 95,000. The same
  holds for orchestration colleagues in the Docker sandbox. OpenCode 2.4.1, the version in the
  image, received 147,000 characters whole from a local fake model (no quota used).
- A schedule whose hours could never match (`9 to 21` instead of `09:00-21:00`) is refused when
  it is saved.

More in Town Hall's [architecture](https://github.com/Marcobm1/townhall/blob/main/docs/architecture.md#long-debates).

### HX-147 live check

On 2026-12-31, Huo at `3bce8150` ran a two-round council through the form route with
isolated storage. Codex (`gpt-6-luna`) and OpenCode (`opencode-go/qwen4-max`) completed
all seven turns in 158.45 seconds. Both openings, all four critiques and the synthesis
quoted markers from the start, middle and end of a 37,071-character synthetic question.
The running page showed a 10:46 deadline. The final page, API, saved record and Markdown
export agreed.

The longest live turn took 46.14 seconds. To test the former 120-second cutoff separately,
the OpenCode adapter ran a simulated process that stayed silent for 128 seconds.
Huo was still waiting at 121 seconds and saved the reply at 128.08 seconds.

## Per-turn time limit (GN-92, 2026-12-02)

The defaults and the behaviour near the limit changed on 2026-12-31: see [Long debates](#long-debates-hx-146-2026-12-31).


From the [Orca and T3 Code review](orca-t3code-review.md) (#12): `SessionConfig`
and `ScheduleSpec` in `ai-townhall` already had `turn_timeout_seconds`, but the
Huo forms never exposed it, so every session fell back to the fixed 120 s
default — too short for slower OpenCode models reading large repositories.

Both the **New debate** form (under **Advanced options**) and the **Schedule a
recurring review** form now include `turn_timeout_seconds` (**Turn limit (s)** /
**Límite por turno (seg.)**), defaulting to `120` s and clamped server-side to
`10–600` s (`clamp_turn_timeout()` in `baton/townhall_bridge.py`). Inside
`TownHallEngine`, each debate/open-floor turn receives
`min(turn_timeout_seconds, remaining_session_budget)` and the final synthesis
receives `turn_timeout_seconds` directly, so raising the turn limit does not
bypass the total session limit (`max_seconds`).
