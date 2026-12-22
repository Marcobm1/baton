# Cold cache and quota left in the chat (TL-20, 2026-12-20)

Two chips in the agent chat's composer, so Marco sees what a message will cost
before he sends it. Plan: [t3code-review-4.md](t3code-review-4.md#tl-20).

## "May be cold · 240k tokens · Compact first / Keep"

Claude keeps the start of a conversation in its prompt cache for a while after
each request: 1 hour on a subscription (the usage block reports
`ephemeral_1h_input_tokens`), 5 minutes otherwise. After that, the next message
reads the whole conversation again at full price. Huo closes an idle agent after
30 minutes, so a chat he comes back to is usually cold.

- **Where the figures come from.** `chat_claude.py` passes each main-context
  request's `usage` to `ContextState.note_cache` (`chat_context.claude_cache_ttl`):
  a request that wrote to the cache says for how long; one that only read it keeps
  the lifetime seen before. At the end of a turn `cache_answered()` stamps the time
  and the `done` event carries `cache_used`, `cache_ttl` and `cache_at`. No event of
  its own: the existing tests read the exact sequence of event types, and `done` is
  the moment the cache was last refreshed anyway.
- **When the chip shows.** From `COLD_FROM` = 200,000 tokens (below it a cold
  cache costs little), once the lifetime has passed, while no turn runs.
- **A closed chat still knows.** `_sync_agent_thread` saves the last `done`'s
  figures in the new `chat_threads.cache` column (`{"used", "ttl", "at"}`), so
  `/api/chat-threads/{id}` (and the page it opens) can say "May be cold" for a chat
  whose agent was closed. The thread list does not carry it.
- **Two clocks.** The server sends `left_s` (seconds the cache should still be
  warm), never a time for the page to compare with its own clock: a phone whose
  clock is off would show the chip at the wrong moment. The page sets one timer
  from `left_s` and checks again when it becomes visible.
- **Never automatic** unless he turns that on ([chat-goes-on.md](chat-goes-on.md)). *Compact first* starts the agent again if the chat was
  closed, runs the agent's own compaction, then queues the draft so it goes right
  after (the same path as GN-166's "Compact first, then send"). *Keep* sends the
  draft exactly as written and does not ask the 80 % question on top. Plain Send
  still works and ignores the chip.
- **Only Claude Code.** Codex, Gemini and OpenCode do not report their cache's
  lifetime, so they get no chip rather than a guess (`ttl` 0).

## "62 % left · resets 14:00"

Beside the agent and model chips, for the chat's own quota
(`chat_quota.chip`, `GET /api/chat-quota?agent=&model=`):

- the readings the Quotas page uses (`quotas.all_windows`: what the CLIs report,
  never a provider credential);
- the window with the least left, because a fresh 5-hour window does not help
  while the week is used up, and that window's reset time, written by the page in
  the device's clock and language ("Wed 13:32" when it is not today);
- "read 3h 00m ago" when the newest reading is older than 30 minutes
  (`OLD_S`), the warning style from 90 % used, the bad style when exhausted;
- OpenCode counts only with an `opencode-go/` model (`chat_quota.provider`, also
  used by `web.chat_quota_left`); no reading, no chip.

It shows what is **left**, like the Quotas page and New task, so the three read
the same way. The page asks again on load, after each turn, on a model change and
when it becomes visible.

Tests: `tests/test_tl20_cold_cache.py` (fake clock, the fake Claude's `huge`
answer, a quota fixture, and the page in Chromium with Playwright's clock).
