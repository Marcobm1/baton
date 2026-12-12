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


## Large task histories and chat (GN-225, 2026-12-12)

Measured against the Graphite branch at `aa1a906` on a Linux test host with
Python 3.12. Both runs use the same scripts from this PR. Use a separate
checkout of the baseline and point PYTHONPATH there to run the old code.
From the optimized checkout with the development dependencies installed:

```sh
git worktree add --detach ../huo-baseline aa1a906
PYTHONPATH=../huo-baseline python scripts/bench_history.py
PYTHONPATH=. python scripts/bench_history.py
PYTHONPATH=../huo-baseline python scripts/bench_chat.py
PYTHONPATH=. python scripts/bench_chat.py
```

The server test seeds a fresh SQLite database with 5,000 synthetic tasks,
including eight queued runs and 25 repository names. It times in-process
FastAPI requests after one warm-up per route. GitHub projects, providers,
quotas, machine readings and background workers are excluded. Queue measures
the runner's local read alone. The chat test requires Playwright Chromium.
It constructs ten 450-line file comparisons with one edit each and finishes
the turn summary in a detached DOM after three warm-ups. It checks the
insertions and deletions. The measurements exclude network latency, model
generation, initial database creation, browser layout and paint.

| Operation | Baseline median ms | Updated median ms | Time saved |
| --- | ---: | ---: | ---: |
| `/home` | 178.28 | 7.56 | 95.8% |
| `/inbox` | 158.34 | 6.39 | 96.0% |
| `/agents` | 196.87 | 6.36 | 96.8% |
| `/tasks/new` | 223.30 | 6.65 | 97.0% |
| `/tasks` | 183.32 | 34.05 | 81.4% |
| `/tasks?view=board` | 175.70 | 34.11 | 80.6% |
| `/tasks?q=needle` | 254.69 | 58.10 | 77.2% |
| `/api/tasks` | 156.71 | 5.19 | 96.7% |
| `/api/recent-tasks?repo=demo/repo1` | 157.76 | 4.31 | 97.3% |
| `/commands` | 183.87 | 18.92 | 89.7% |
| `/` | 162.95 | 18.19 | 88.8% |
| `queue` | 146.61 | 0.62 | 99.6% |
| `chat` | 59.20 | 7.30 | 87.7% |

Each median uses 15 samples. Compare locally before extrapolating to other
hardware or history sizes. The synthetic workload favours reads of older
completed work. Open PRs and failed runs still need attention and remain in
the inbox even outside the latest results.

### Trade-offs

- Five SQLite indexes speed up list, repository, map, PR and recent-result
  reads. Their first build takes time and they add storage and write cost.
  Existing databases create them during normal schema initialization.
- A single read transaction covers each multi-step snapshot. Hydrate only
  the visible history page, and keep the active queue and referenced parents
  complete. The filter pass still scans lightweight metadata and a search
  reads the existing summary prefix. No cross-request task cache is used.
- Approval state is read live. Review evidence is restricted to human scores
  on linked local runs in the configured time window. Startup recovery skips
  tasks already represented in the ranking.
- Reuse diff counts through weak keys. Skip unchanged Markdown during
  reasoning updates. A change to either side of a diff invalidates its counts.
