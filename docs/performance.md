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
