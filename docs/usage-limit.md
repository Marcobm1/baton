# Usage-limit card in the chat (GN-116, 2026-12-04)

When an agent chat turn stops because the provider's usage limit is reached, the conversation
used to show the CLI's error line and nothing more. Now it shows a card:

> **Claude Code hit its usage limit** — Resets at 14:00 (in 2h 10m)
> `[Send my last message at 14:00]` `[Switch to Codex]` `[Switch to OpenCode]`

Idea from T3 Code (`UsageLimitRecoveryCard.tsx`), see the
[review](orca-t3code-review-2.md#accepted-gn-107-to-gn-121). It builds on
[GN-114](chat-list.md) (a failed turn already turns the thread's dot red) and reuses the
ranking [GN-111](task-details.md#one-primary-next-step-gn-111-2026-12-03) wrote for a task that hit a limit (`next_step.rank_agents`).
Only the agent chats (Claude Code, Codex, Gemini, OpenCode) have it: a local model has no account limit.

## How a limit is recognised

`AgentChat._emit_error` marks an `error` event with `limit: true` when its text matches
`task_report.is_quota_error` (since GN-226 the patterns live in `baton/usage_limits.py`, shared
with the queue hold: [task-queue.md](task-queue.md#usage-limit-hold-gn-226)), the same pattern the task page uses ("usage limit", "hit your weekly
limit", "quota exceeded", "429 Too Many Requests"...). It is a guess from words, so a turn that
fails for another reason keeps its plain red line. **Not verified against every CLI's real wording**:
the pattern is shared with GN-111, so a wording fix there fixes both.

## Where the reset time comes from

`chat_limit.reset_time`, in this order. It never reads a provider credential: only what the CLIs
report themselves ([`quotas.py`](../baton/quotas.py)).

1. The CLI's own line when it carries the time (`Claude AI usage limit reached|1800003600`).
2. The window the line names: "weekly" → the 7-day window, "session" / "5 hour" → the 5-hour one.
3. The provider's next reset in those readings (`quotas.next_reset`: the soonest, or the last
   exhausted window).

A time that is in the past, or more than 8 days away, is not a reset time. With no time at all the
card says "does not know when it resets" and offers only *Switch*.

## The two actions

**Send my last message at 14:00.** `POST /api/agents/{id}/resend` schedules a `threading.Timer` on
the live conversation (`chat_limit.schedule`). The server works out the time again; the page
sends no time. At reset + 30 s it sends the owner's last message once (the same text the agent
got the first time, flagged `resent` so the page can tell it from something the owner typed),
and saves it in the history like any message of the owner's. It does **not** send if:

- the owner has written since (the card is over: the page retires it at once, the timer then
  finds the count of owner messages changed and says `skipped`);
- a turn is running or messages are queued, or the conversation was closed.

`POST /api/agents/{id}/resend/cancel` cancels it. A goal's messages and the answer to a step are
not offered (a plain message would not continue that flow).

**It survives a restart (GN-140, 2026-12-07).** The timer is still in memory on the open
conversation (the idle reaper, 30 minutes, leaves it open while it waits: `chat.resend_at`), but
the route also saves the send in SQLite (`chat_resends`: thread, reset time, the text, and how many
owner messages the thread had). `baton/chat_resend.py` `run_due` runs in the once-a-minute tick:

- a row is handled once its reset plus the 30 s margin has passed, and is deleted *before* anything
  is sent, so a message goes out at most once;
- a live conversation with its own timer is left to that timer; the timer forgets the row when it
  ends in any way (sent, skipped, cancelled, replaced);
- after a restart nothing is open, so: the owner wrote in the thread since (count of user messages
  changed) → skipped; Claude Code or Codex with a saved session, the folder still there and the
  mode allowed → `AgentChats.create(..., resume_id=session)` with the thread's own model, effort
  and mode, the thread re-attached, then the message is sent and saved like a typed one;
  anything else (OpenCode and Gemini sessions do not survive, session or folder gone, the agent
  will not start) → the row is dropped and the usage-limit card is still the last message of the
  thread. The page is not told: the owner sees the card again when opening the thread.

Not done: showing "waiting" on the card of a thread opened after the restart (the card asks about
live conversations only).

**Continue in X** (GN-166, replaces "Switch to X" in a chat with a saved thread). A new chat with X
in the same folder, linked to this one, whose first message carries the whole conversation
(`chat_handover.handoff()`); the last message waits there as its draft. See
[Continue in another agent](agents-chat.md#continue-in-another-agent-and-compact-first-gn-166-2026-12-08).
A work folder offers only the agents that may work there. Without a thread the card keeps the
older link:

**Switch to X.** A plain link to `/chat?agent=X`. Before the page changes, the last message is
left as the new chat's draft (`BatonDrafts.stash("chat:X:new", text)`, see [drafts](drafts.md)):
the new chat shows it with "Draft restored · Discard" and nothing is sent without a click. The
agents offered are the ones this computer has, most quota left first (`next_step.rank_agents`);
a local model is left out, like on the task page.

## What the page does

- Live: an `error` event with `limit` draws the card (`showLimit` in `agents-chat.js`, the card
  itself is `BatonChat.createLimitCard` in `chat-common.js`), then asks `GET /api/chat-limit`.
- After a reload or on the phone: `_sync_agent_thread` saves the limit line as a system message
  (`meta = "usage-limit"`). Only if it is the **last** message is the card drawn (and it can
  send again only if its conversation is still alive); an older one is a plain red line.
- The card redraws "in 2h 10m" every few seconds. While a send is due it asks `GET /api/agents/{id}`
  whether the turn started (the page may have slept or been on another device), then follows it.
- Events `resend` (`scheduled`, `cancelled`, `sent`, `skipped`, `failed`) keep a card on another
  device in step.

## Tests

`tests/test_gn116_usage_limit.py` (detection, reset time, ranking, the timer with a fake clock,
the routes against the fake ACP agent: `hit the limit <unix time>`), and the opt-in
`tests/test_usage_limit_browser.py` (`BATON_VISUAL_SMOKE=1`, desktop and 360 px phone).

## By itself (HX-76, 2026-12-22)

With "Go on by themselves after a usage limit" on in Machines, nobody has to press "Send at 14:00": see
[chat-goes-on.md](chat-goes-on.md).

## Tasks: quota on New task and "Run again at" (GN-161, 2026-12-08)

- **New task** reads `quotas.all_windows` and writes under each available agent
  (not local AI) "62 % left · resets in 2h 10m · read 5m ago" (`next_step.quota_lines`). Under
  15 % it is marked low; an exhausted agent gets a warning and a button "Use Codex instead"
  (the other agent with the most quota left; `task-form.js` picks its radio). No reading, no line.
- A task that **failed on quota** gets, next to "Run again with …", "Run again at 14:00" when the
  readings give a reset time (reset + 30 s, within 8 days). It opens the usual editable follow-up
  with `?at=<unix time>`; the form carries it as `start_after` and says so.
- `Task.start_after` (SQLite column, so a restart keeps it): `Runner.dispatch` skips a queued task
  whose time has not come and goes on with the rest, so it holds nobody back (it has no place in
  the line); the minute tick (`Runner.dispatch_due`) starts it once due. A bad, past or far
  time is ignored on both the form and the POST.
- Tests: `tests/test_gn161_quota_run_at.py`.

## Tasks: the queue waits for the reset (GN-226, 2026-12-14)

A local task stopped by its agent's usage limit is saved as *stopped by quota*, keeps its
worktree, and holds that agent's queued tasks until the reset (other agents go on). See
[task-queue.md](task-queue.md#usage-limit-hold-gn-226).
