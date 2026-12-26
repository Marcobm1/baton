# Page speed (GN-49, 2026-12-01)

Measured with `python scripts/bench_pages.py` on Marco's Windows PC: the app runs
in-process with a throwaway data folder (no `~/.baton`, no GitHub, no background
loops), so the numbers are server time only. Re-run it before and after any
change that touches a page.

## What was slow

| Cause | Where | Cost |
|---|---|---|
| `agents_available()` finds 5 CLIs with `shutil.which`: every `PATH` folder x every `PATHEXT` extension, ~2,000 file checks | `/tasks/new`, `/townhall`, project map chains, on every load, and on the event loop (it blocked every other request meanwhile) | ~100 ms |
| The model lists of `claude`, `codex` and `agy` expire after 10 minutes; the next visitor waited for the three CLIs | `/townhall`, `/tasks/new` | 1.5-2 s every 10 min |
| The GPU alert check built the whole local-models overview, which runs `nvidia-smi` again | `/machines` and its 5 s poll (`/api/machines`) | ~55 ms per poll |

## What changed

- `Runner.agents_available()` keeps its answer for 30 s (a newly installed CLI
  appears within that time); the routes (task form, Town Hall model choices and
  guest pool, map chains) call it in a worker thread.
- `task_models.catalog()` is *stale-while-revalidate*: an expired list is
  returned at once and a background thread reads a fresh one; a failed read
  keeps the last good list and retries in 30 s.
- `LocalModels.uses_gpu()` answers the alert check from the model rows only,
  without `nvidia-smi`, `psutil` or the display formatting.

## Before / after (median ms, 15 runs)

Measured again on 2026-12-01 after the power-loss retry: "before" is `main`
(`git archive HEAD baton` put first on `PYTHONPATH`), "after" is this branch,
same script, same PC.

| URL | Before | After |
|---|---:|---:|
| `/tasks/new` | 114.9 | 8.4 |
| `/townhall` | 118.4 | 9.3 |
| `/townhall`, model lists expired | 1618 | 12.7 |
| `/tasks/new`, model lists expired | 1599 | 12.7 |
| `/api/machines`, 5 s poll (GPU cache expired) | 137.3 | 79.0 |
| `/machines`, `/api/machines` back to back | 77 | 77 (the live `nvidia-smi` reading) |
| `/`, `/tasks`, `/quotas`, `/chat`, other pages | 6-12 | unchanged |
| `/api/*` other than machines | 2-10 | unchanged |

Static assets were already in good shape (gzip and versioned `immutable`
caching since the 2026-11-29 review): the 19 files the pages load weigh 318 KB,
94 KB on the wire, and are downloaded once per version.

## Left as is

- The very first `/townhall` after a restart still reads the three model lists
  (~1.7 s). Warming them at start-up would launch the real CLIs whenever the
  app starts, including in tests; not worth it for one visit per restart.
- `/machines` still runs `nvidia-smi` once per poll (~47 ms): that is the live
  GPU reading the page shows.
- `/` depends on GitHub (cached `BATON_CACHE_SECONDS`); not measurable offline.

---

# Full-app performance pass (2026-12-16)

End-to-end profiling and optimization pass across every slow section of Huo: Learn, SQLite/Tasks, Quotas/Usage, Machines/Docker/Chat, GitHub Hub, middleware/static assets, and browser live-reload.

## Main bottlenecks found

1. **Learn course loading & page rendering (`learning.py`, `learn_pages.py`, `learn_render.py`, `learn_review.py`, `routes/learn.py`)**
   - `yaml.SafeLoader` (pure Python) parsed ~90 YAML files and front matter on every cold course load, plus double file reads and quadratic line-number lookups; `Library.find()` did linear scans; `PartRenderer` re-rendered static Markdown/widgets/math on every request; `CourseCache._signature()` walked unrelated files (e.g. `STATUS.md`, `reviews/`).
   - `base.html` ran `needs_you_keys()` (SQLite query) and loaded `drafts.js` + `needs-you.js` even on Learn pages where the badge is hidden.
2. **SQLite full-table scans & redundant reads (`db.py`, `task_store.py`, `routes/tasks.py`, `routes/projects.py`, `runner.py`)**
   - Missing composite indexes on `tasks`, `chat_messages`, `learn_answers`, and `learn_review_log`.
   - `store.all()` loaded and JSON-decoded every task row on `/p/{pid}?tab=map`, `/tasks/new`, `/api/tasks`, and queue checks; `maybe_waiting_on_owner()` ran `SELECT *` twice per `/tasks/{id}` page; `GET /tasks/{id}` re-read and re-parsed multi-megabyte log files on every open.
   - `GET /api/workspace/marks` executed a write `DELETE` on every poll; `Ranking.record_task()` opened a write transaction even for already-indexed tasks.
3. **Log scanning, Docker probes & machine polling (`quotas.py`, `usage.py`, `sandbox.py`, `machines.py`, `models.py`, `worktree_cleanup.py`, `routes/chat.py`, `routes/machines.py`)**
   - `quotas.codex_windows()` read entire multi-megabyte session `.jsonl` files from start to end on every `/quotas` and `/api/quotas` hit instead of tail-reading from EOF.
   - `usage.collect()` decoded every non-matching line of ~60 MiB of Claude/Codex JSONL logs in Python on every run (causing GIL contention with concurrent requests).
   - `/chat?agent=claude-code` and `/chat?agent=opencode` spawned `docker` subprocesses and `LocalModels.overview()` (`nvidia-smi` + `psutil`) on every page load even when viewing a non-local agent.
   - `/machines` and `/api/machines` walked every old worktree on every 5 s poll and ran nested `db.connect()` calls inside `AlertEngine.evaluate()`.
4. **GitHub Hub, middleware & browser startup (`github.py`, `web.py`, `static/workspace-events.js`, `static/live.js`, `static/learn.js`)**
   - `Hub.load()` re-fetched `/contents/` and `STATUS.md` for every repo on TTL expiry even when GitHub's `pushed_at` and `default_branch` had not changed.
   - Two `@app.middleware("http")` (`BaseHTTPMiddleware`) layers wrapped every response; `GZipMiddleware` ran at default level 9; self-hosted fonts lacked `immutable` caching.
   - The browser SSE client fired an immediate refetch storm on initial `"connected"` right after SSR HTML had already rendered fresh data.

## Key changes & cache-invalidation rules

- **Learn:** switched to PyYAML `CSafeLoader` (with `SafeLoader` fallback), single-read YAML + O(1) lazy `Library._index`, block-only `MarkdownIt` in `_Reader`, regex `find_references()`, scoped `os.scandir` course signature, derived per-course caches (`Course._derived`) for rendered static part blocks/sections/citations/review-card metadata (keeping per-request CSRF and interactive check state dynamic), slim `Submissions.status_keys()`, single-topic `ProgressStore.topic_snapshot()`, parallel `asyncio.gather` DB reads, `ETag`/`304 Not Modified` on widgets, and skipping unused `needs_you` SQLite/JS on Learn pages.
- **SQLite & Tasks:** added 8 additive indexes in `_migrate_schema`; cached resolved DB path; replaced `store.all()` with targeted queries (`for_repo`, `for_project`, `active_local`, `recent`, `api_overview`); narrowed `maybe_waiting_on_owner()` to 9 non-JSON columns and memoized it per HTTP request via `request.state`; tail-read `log_tail()` from EOF in 64 KiB chunks; added a bounded (64-entry) `stat`-keyed log-view cache for `/tasks/{id}`; removed write-on-GET in `/api/workspace/marks` and added a read-only fast-path in `Ranking.record_task()`.
- **Quotas, Usage & System Probes (stdlib-only preserved in `quotas.py`, `statusline.py`, `usage.py`):** EOF expanding-chunk tail-reading + `(path, mtime_ns, size)` cache in `quotas.codex_windows()`; C-speed binary jump-scanning (`bytes.find` / bytes regex) + `(path, mtime_ns, size)` per-file cache in `usage.py`; non-blocking background SWR `refresh_go()`; TTL cache (20 s hit / 5 s miss, keyed by executable and `subprocess.run` identity for test isolation) in `sandbox.py`; 4 s TTL on local machine refresh; 60 s revision-keyed cache on `WorktreeCleanup.preview()`; direct `.git/config` origin parsing in `LocalRepos`; lightweight `LocalModels.has_configured()` / `active_families()` and hoisted single-scan TCP listener lookup; skipped `models.overview()` on non-local `/chat` tabs; reused caller's SQLite connection in `AlertEngine.evaluate()`.
- **Hub, Middleware & Frontend:** `Hub.load(force=False)` caches per-repo `(default_branch, pushed_at)` and skips `/contents/` + `STATUS.md` fetches for unchanged repos (`force=True` and `invalidate()` still refetch everything); parallelized `s.repos` and subproject listings; combined `X-Huo` + static `Cache-Control` (with `immutable` on `/static/fonts/`) into one pure-ASGI middleware and set `GZipMiddleware(compresslevel=5)`; fixed initial SSE `"connected"` vs reconnect `"ready"` so `/` and `/tasks` skip redundant startup refetches; pre-indexed DOM attributes and deduplicated `history.replaceState` calls in `learn.js`.

## Before / after (reproducible local benchmark, median ms)

Measured in-process on the same machine against `main` (`788837f`) vs this branch with identical synthetic fixtures (74-part real Learn course, 30 MiB Codex + 30 MiB Claude JSONL logs, 5.5 MiB task log, 8 worktrees / 2,400 files, 120 ms simulated `nvidia-smi` / Docker CLI, 12 repos at 35 ms RTT):

| Benchmark | Before (ms) | After (ms) | Speedup | Change |
|---|---:|---:|---:|---:|
| `learn.load_course` (cold, 74 parts) | 4581.76 | 914.56 | 5.01× | −80.0% |
| `learn.CourseCache._signature` | 4.54 | 3.75 | 1.21× | −17.4% |
| `app.create_app` | 421.52 | 400.30 | 1.05× | −5.0% |
| `GET /learn` | 53.71 | 23.22 | 2.31× | −56.8% |
| `GET /learn/<subject>` | 49.16 | 23.97 | 2.05× | −51.2% |
| `GET /learn/<subject>/<topic>` | 15.73 | 10.09 | 1.56× | −35.9% |
| `GET /learn/<subject>/<topic>/<part>` | 34.78 | 17.86 | 1.95× | −48.6% |
| `GET /learn/library/papers` | 29.91 | 15.52 | 1.93× | −48.1% |
| `GET /learn/library/glossary` | 43.52 | 25.40 | 1.71× | −41.6% |
| `GET /learn/library/glossary/<term>` | 15.73 | 5.37 | 2.93× | −65.9% |
| `GET /learn/review` | 44.42 | 11.18 | 3.97× | −74.8% |
| `GET /learn/search.json` | 19.49 | 12.59 | 1.55× | −35.4% |
| `GET /learn/.../widget/cadena.html` (fresh 200; repeat now `304`) | 6.63 | 6.87 | 0.97× | +3.6% |
| `GET /` (projects) | 22.78 | 21.03 | 1.08× | −7.7% |
| `GET /p/Marcobm1/baton?tab=map` | 100.68 | 31.76 | 3.17× | −68.5% |
| `GET /tasks` | 24.82 | 23.24 | 1.07× | −6.4% |
| `GET /tasks/<id>` (5.5 MiB log) | 154.50 | 23.99 | 6.44× | −84.5% |
| `GET /ranking` | 31.89 | 29.46 | 1.08× | −7.6% |
| `GET /ranking/evidence` | 42.07 | 26.00 | 1.62× | −38.2% |
| `GET /quotas` (30 MiB codex logs) | 32.28 | 11.62 | 2.78× | −64.0% |
| `GET /api/quotas` (30 MiB codex logs) | 20.32 | 4.01 | 5.07× | −80.3% |
| `GET /tasks/new` | 58.42 | 22.67 | 2.58× | −61.2% |
| `GET /machines` (warm, 2,400 wt files + GPU) | 198.86 | 26.50 | 7.50× | −86.7% |
| `GET /api/machines` (5 s poll) | 135.47 | 12.86 | 10.53× | −90.5% |
| `GET /chat?agent=claude-code` (repeat) | 506.49 | 25.94 | 19.53× | −94.9% |
| `GET /chat?agent=opencode` (repeat) | 507.16 | 25.13 | 20.18× | −95.0% |
| `usage.collect` (60 MiB logs, repeat) | 238.71 | 0.65 | 367.25× | −99.7% |
| `workspace.revisions` ×20 ticks | 25.96 | 23.15 | 1.12× | −10.8% |
| `hub.load` (cold, 12 repos @ 35 ms RTT) | 282.11 | 262.45 | 1.07× | −7.0% (29→29 HTTP) |
| `hub.load` (TTL refresh, 10 unchanged / 2 changed) | 273.04 | 183.06 | 1.49× | −33.0% (29→7 HTTP) |

---

# Opening a page on a slow phone (HX-98, 2026-12-23)

The other two passes measured the server with one page at a time and before the chat had its list, its settings and its
panels. `python -m scripts.bench_open` measures what he waits for: a real Chromium, its processor four times slower, the
network of a phone (40 ms, 20 Mbit/s), a list of 40 conversations and one of 60 messages with code and tables. "Cold" has
nothing kept (the first visit after an update of Huo), "warm" is any other.

## Where the time went

| Cause | Cost for each `/chat` |
|---|---:|
| `own_settings.everything()` asked for his 38 settings one by one, and each `meta_value` opens and closes the database | 89 ms |
| `shutil.which` for `docker` (four times), `llama-server` and `opencode`: some 2,000 questions to the disk each | 45 ms |
| The words of the page: `Words` was read as a `Mapping`, which asks for the language once for each of 5,800 words, some twenty times | 40 ms |
| Whoever closes the last connection has to copy SQLite's journal into the file, and between two requests every one was the last | 1 ms for each read, about 30 |
| Each icon was read from its text again, some hundreds in a chat | 45 ms with the slow processor |

And in Settings, `git log` for "What the last updates brought", 35 ms.

## What changed

- `db.meta_values()` reads several in one question; `own_settings.everything()` uses it.
- `programs.which()` remembers for 30 s where a program is, and looks each time that it is still there. Another PATH is another question.
- `Words` gives the dictionary of the language of who asks, once for each pass over it.
- `db.held_open()`: while Huo serves, one connection that asks nothing stays open, so no other is the last. Not a pool: a
  connection used again could keep reading an old state if something held a cursor of it, and that is a mistake that would not be seen.
  (That mistake can no longer happen, and since HX-136 [they are used again](#the-same-connection-again-hx-136-2026-12-24).)
- `diagnostics.brought()` remembers what a commit brought. `icons.js` reads each icon once and copies it.

## Before and after (medians of 3, milliseconds)

| | First paint | The answer is there | Page busy |
|---|---:|---:|---:|
| A chat, warm | 392 -> 180 | 735 -> 398 | 276 -> 134 |
| A chat, cold | 596 -> 332 | 1445 -> 1096 | 422 -> 293 |

The server alone: `/chat` 215 -> 60, `/settings` 175 -> 45, `/tasks` 19 -> 16, `/` 16 -> 12.
`tests/test_hx98_light.py` counts how often a page opens the database and looks for a program, so it does not depend on
how fast the computer is.

## Left as is

- **The 70 scripts of a chat stay apart.** Joined they would save some 300 ms of a cold visit over HTTP/1.1. His phone comes
  through Tailscale's https, which is HTTP/2 and asks for all at once, and on the computer there is no distance. It would
  need a build step or a server that joins them, and each has its strings in `document.currentScript`.
- **A new version changes the address of every file**, also of those that are the same: one visit with 500 KB after each
  update. An address for each file would need every module to know those of the ones it asks for.

# The first page after a start (HX-102, 2026-12-23)

Huo starts again with every update, and the first page he opened then waited for `claude`, `codex`, `opencode` and `agy`
to say which models they have: their lists lived in memory only. OpenCode's was also waited for again every ten minutes.
`model_lists.py` keeps the last good list of each in the data folder. A start begins with them, a page shows them at once
and they are read again behind it; a program that does not answer leaves the one before.

| First visit after a start, on his PC with his real programs | Before | After |
|---|---:|---:|
| New task | 8.3 s | 0.6 s |
| Scheduled | 8.8 s | 0.5 s |
| Town Hall | 8.0 s | 0.4 s |
| A chat with Claude Code | 8.2 s | 1.2 s |

One reading each, seven pages at a time before and one at a time after, so the first column is a little high: alone, New
task took 5.3 s. What is left in the chat is Docker being asked whether the sandbox is signed in.

# Using it, and leaving it alone (HX-107, 2026-12-23)

The passes above measured how a page opens. This one measures what comes after: writing, an answer that arrives, and Huo
with nobody in front. `python -m scripts.bench_use` does the first two in the same slow browser as `bench_open`.

## With each letter the browser looked at every message again

| Milliseconds the page is busy, processor four times slower, a chat of 60 messages | Before | After |
|---|---:|---:|
| Each letter he writes | 94 | 20 |
| Each piece of an answer that arrives | 64 | 28 |

Nearly all of it was working out styles: 730 elements for each letter and 380 for each piece, now 5 and 16.
The cause was a few rules with `:has()` on something large, such as `.chat:has(.thread-card:not([hidden])) .chat-dock`. When
anything inside `.chat` changes, the browser cannot know whether the rule still holds, and it looks again at **every element
that any rule with `:has()` in the sheet could reach**, not only at the ones of that rule. The buttons under each message had one.

- What a large element must know is now a class that a script puts: `is-blank`, `has-card`, `has-run-bar`.
- "The last answer" is `:nth-last-child(1 of .msg-assistant)`, not `:has(~ .msg-assistant)`.
- The Send button and the count of letters are not drawn again when they say the same.

**The rule to keep:** `:has()` on a row, a field or a box is fine. On `body`, `.chat`, `.chat-scroll` or a message, use a class.
`tests/test_hx107_use.py` counts the elements, so it fails on any computer, fast or slow. The other pages were looked at the
same way: none goes over 90 elements.

## Every ten minutes, one minute of processor

agent-guard looks at the remotes of each repository under his folders, and at what would make git run a program. With 292
folders (270 of them worktrees of finished tasks) that was 10 s of a whole core and some 1,500 `git`, 7 % of a core on average.

| Each check | Before | After |
|---|---:|---:|
| Finding the repositories | 9.8 s | 0.7 to 1.3 s |
| Programs started for the remotes | 584 | 42 |
| Programs started for what git would run | some 900 | 0 while the files say the same |

- `os.scandir` says what is a folder with the listing; `Path.is_dir()` asked the disk about each file.
- The worktrees of one repository read the same config, so git is asked once for all of them.
- `git_lines._written` is a digest of all that the answer depends on. One byte more, and git is asked again.
- Both ask git as before when a config includes another file: only git knows what that one says.

## Left as is

- `nvidia-smi` every 5 s is about 1 % of a core. It is what stops everything when the graphics card is too hot.
- A very long chat is drawn whole. His have 14 messages at most, and the browser already skips what is off screen (HX-16).

# The words of a page (HX-135, 2026-12-24)

A script gets its words as a group: all those whose name begins with `wb_`, or `ls_`. Each group was made by going over all the words
of Huo, some four thousand, and a page has a dozen: 36,000 comparisons for each page, and twice that in a chat. It was a third of what a small page took.

- `tongue.under(t, "wb_")` finds the group by halves, in the names put in order once, as one looks up a word in a dictionary. `tests/test_hx135_words.py`
  checks that it gives the same as before for each group in use, in both languages, and that no page goes over all the words again.
- The words of the list of conversations, on every page since HX-126, are the same in a language: they are picked once.
- The drawings of the agents, which the style sheets ask for with no version, are kept by the browser for a day. It asked about them on every page.

Every page was compared with the one before it, in both languages: the same words. The server: `/settings` 48 -> 42 ms, `/chat` 66 -> 55, `/` 18 -> 16.

# The same connection again (HX-136, 2026-12-24)

With one connection held open (HX-98), each question still opened the file and closed it. Measured on his PC, with the computer busy:

| Milliseconds | Opened each time | Used again |
|---|---:|---:|
| Read one value | 1.6 | 0.04 |
| Write one value | 8.4 | 0.4 |

A chat asks some thirty times. So while Huo serves (`db.held_open`), `db.connect` takes a connection from a shelf and gives it back: six wait there at most, and
two at once are two of them. Outside of that (the commands of `baton`, most tests) each one is opened and closed as always.

**What could go wrong, and what holds it.** HX-98 said no to this: a query read half-way holds the database as it was when it began, so whoever gets
that connection next would read the old state, and nobody would see it.

- A kept connection (`_Kept`) knows its cursors, and closes those that somebody still has when it is given back. Before, closing the connection did it.
- One that got a function of its own, a temporary table, another kind of rows or another way of committing, or that no longer looks at the foreign keys, is
  closed, not kept. So is one whose block ended with an error.
- If another file is there now with that name, the connections of the one before are not used.
- What a write waits for has not changed: it is on the disk before it goes on (`synchronous` stays `FULL`). `NORMAL` would be 0.07 ms, and a power cut could
  take the last messages with it.

`tests/test_hx136_kept.py` tries each of them; without the closing of the cursors it reads "old" where "new" is.

| The server, milliseconds | HX-134 | HX-135 | HX-136 |
|---|---:|---:|---:|
| A chat with Claude Code | 66 | 55 | 15 |
| The list of conversations | 32 | 31 | 5 |
| Inbox | 37 | 34 | 10 |
| Settings | 48 | 42 | 18 |
| Tasks | 21 | 18 | 7 |
| Town Hall | 32 | 29 | 16 |

Medians of 12, the better of two rounds, with nothing in the database.

# How a repository stands (HX-138, 2026-12-24)

The panel of a chat asks how its folder stands after each turn and each press, and Huo started 9 to 14 git programs to answer. On Windows starting one is what
costs, not what it does. Now one `rev-parse` says all the places at once, one `for-each-ref` all the branches with their commits, and one `config --list` the settings;
what is the same commit is not counted.

| One question, on his PC | Before | Now |
|---|---:|---:|
| A worktree with work of its own | 313 ms, 14 programs | 146-160 ms, 6 programs |
| A clone, in step with GitHub | 260 ms, 9 programs | 180-205 ms, 5 programs |

The old and the new code were asked the same about 47 repositories made for it (no commits, detached, a deleted branch, `origin/HEAD` to nowhere, names with accents,
SHA-256, settings in another file...): the same answers. The safe way to ask is as it was: the same variables, the same refusals (GN-234, GN-236).

## Conversation list (HX-142, 2026-12-26)

Measured against `0596e478` with invented data in Chromium. A chat with 73 conversations shows the first
60 and an older-count button. Advancing its clock by 65 seconds and asking for the same list separates
an age change from a change of content. Counts are more useful than a timing threshold on a busy machine.

| Work on the same page | Before | HX-142 |
|---|---:|---:|
| Extra list requests to learn the total at startup | 1 | 0 |
| Reads of the embedded chat JSON | 3 | 1 |
| Reads of the chat translations | 7 | 1 |
| Original rows still in the document after the clock change | 0 of 60 | 60 of 60 |

The chat starts with the same list payload as a refresh, including totals and snoozed conversations.
The server reads ongoing work and read marks once across the visible, snoozed and completed sections of
each response. Both JSON producers sort object keys, so a change of key order cannot trigger a redraw.
The browser only updates changed age labels. Dates use local calendar boundaries, including on days with
a clock change. A different day, a new message or a changed filter can still rebuild the groups.

Other pages still request their list. A saved project filter or expanded completed section needs its own
request. On wide screens the details card uses the working-tree count that the panel button already loads.
The count belongs to one folder and updates when a step changes it.

Run `BATON_VISUAL_SMOKE=1 pytest -q tests/test_hx142_workspace.py` in a POSIX shell, or set
`$env:BATON_VISUAL_SMOKE='1'` first in PowerShell. These tests use a throwaway database and a local
browser. They check requests, row identity, keyboard focus, a midnight rollover and stale responses.

## On-demand debates (HX-143, 2026-12-26)

A regular chat makes no debate request. With the same 73 invented conversations as HX-142, the
empty page added 12 active elements and about 2.2 kB of gzipped HTML. Keeping the dialog in a
`template` left 87 additional elements out of the active tree until the first request. The browser
still receives the template, so the first edit needs no extra trip for markup.

Opening the editor twice loaded its module and stylesheet once each and read the model choices
twice. Fresh quota readings matter when choosing a model. Reading an existing debate loads
the card without activating the form. Rejoining a live agent reads the linked IDs with its first
status request. Other liveness checks skip this lookup. The card checks progress every four
seconds while visible and stops on completion. Older links request titles only when expanded.

With `BATON_VISUAL_SMOKE=1`, run `pytest -q tests/test_hx143_chat_debate.py`. The assertions
cover lazy loading and stopping the progress timer. The element and byte counts above describe
one fixture, not a budget for future changes.
