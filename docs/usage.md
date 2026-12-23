# Usage: the history of tokens and what it would cost (HX-73)

`/quotas#usage` says how many tokens each agent and model spent in the last 24 hours, 7, 30 or 90 days, or in everything kept, by hour, day or
week, and what the same would have cost by API. That money is an estimate: he pays a subscription.

## Where it comes from

`baton/usage.py` reads the agents' own logs every five minutes, never in a request. Of a file that is the same nothing is read; of one that grew,
only what is new, from where the last reading ended (`usage_files`: size, date, position, the 256 bytes before it, and what the reader knew). If
those bytes changed, the file is another one and it is read from the start.

`baton/usage_history.py` keeps it in SQLite: `usage_hours`, one row per hour, agent, model and size of the prompt. Nothing counts twice:

- Each answer has a key: Claude's message and request, Codex's file, moment and totals (or the name of the request, in newer versions), OpenCode's
  moment and model. The answers of the last 40 days are kept one by one (`usage_answers`), and one that comes again only adds what it grew.
- After the first complete reading, an answer more than 40 days older than the last reading is taken as counted. It can only be a copy: a
  conversation taken up again, a log that was moved.
- A Codex fork writes its parent's events again in an instant, with new dates. They are skipped until there is a gap of a second.

A log that shrank, moved or disappeared changes nothing. How long the history is kept is his: Computers, "Keep the history of tokens".

*Not taken:* one row per answer for ever (some 35 MB a year for one who works all day), or the logs read whole each time (as until now: hundreds of
MB, and only as far back as the CLIs keep them).

## Prices

`baton/usage_prices.py` is the only place with prices: dollars per million tokens, each with its maker's page and the day it was read. A model that
is not there has no price; the page lists it and he can write one (`usage_prices` table), which wins. A price that changes is added with `since`, so
the months before keep theirs. A long prompt that costs more (over 100k, 200k, 272k or 512k) is known because each row says the size.

What the estimate does not know: batch, fast and regional rates, the hour of the day (DeepSeek), the storage of a cache, and the size of each
prompt in a Gemini run. "Saved by the cache" compares with paying all of it as new input, and takes off what writing to the cache costs of more.

## How it is drawn (HX-104)

- **A line for each agent, all from zero** and not one on top of another: each says its own figure, and two that cross can be compared. The total is the big number.
  With one or two moments there is no line to draw, and it is stacked columns.
- The curve (`usage_page.smooth`) goes through every figure and never past them. An ordinary spline goes under zero after a peak, which says something false.
  The slope at each point is the harmonic mean of its two sides (Fritsch and Carlson), and zero at a peak.
- **Breakdown**: by model or by day (hour, week, month), kept on the device. Without scripts, both are there.
- **Limits**: how much is left, the bar with the mark of an even spend, an arrow (ahead of the clock, on it, behind) and when it resets.

## Elsewhere

- `baton usage [--days N] [--json]`: 1 is the last 24 hours, 0 everything.
- In a chat, `/usage` and `/usage-limits` open the page. "Left" or "Used" is kept on each device, and the chip of a chat follows it.
- Keys on the page: 1 to 5 the period (or Ctrl+Shift and the number), T tokens, C cost, L limits, Escape back.
