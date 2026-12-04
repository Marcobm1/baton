# Test suite speed (GN-122, 2026-12-04)

Huo runs the whole suite before every self-update, so its length is how long an
update waits. It took about 14 minutes on Marco's PC and 13 on Windows CI.

## What was slow

Measured with `pytest -q --durations=50` on Marco's PC.

| Cause | Cost | Fix |
|---|---|---|
| Every `with TestClient(app)` starts the app's minute tick once, and closing the client waits for it. The tick asked the host's signed-in `agy` for its Gemini quota and read the host's Claude Code, Codex and OpenCode logs. | ~3.7 s per app on the PC (agy ~2.6 s, logs ~0.7 s) | `tests/conftest.py` hides both, like Docker and the Codex logs already were. It also keeps tests independent of the PC. |
| `create_app` compiled all ~20 page templates every time. | ~0.35 s per app | `baton/web.py` keeps the compiled code for the process (`_CompiledTemplates`), keyed by the source's checksum. A running Baton still reads every template at start and builds one app, so nothing changes for it. |
| The thermal guard test waited for the guard's real 5 s round. | 5 s | `web.THERMAL_CHECK_SECONDS`, shortened by the test. |
| One process ran ~1,000 tests one after another; most of them wait on git and child processes. | | `pytest-xdist` (pinned in `.[dev]`): `addopts = "-n auto"` in `pyproject.toml`. |

## Results on Marco's PC (8 cores, 16 threads)

| Run | Time |
|---|---|
| Before, one process | over 20 min (the PC was busy) |
| Fixes above, one process (`-n 0`) | 7 min 14 s |
| Fixes above, 4 workers (`-n 4`, like CI) | 2 min 28 s |
| Fixes above, `-n auto` (8 workers) | 1 min 54 s |
| Fixes above, 16 workers (`-n logical`) | 2 min 24 s, and one timing test failed |

More workers than cores is slower and makes timing tests flaky, so `-n auto`
(one worker per physical core) is the default. CI sets
`PYTEST_XDIST_AUTO_NUM_WORKERS=4` because GitHub's runners have 4 vCPUs.

## Running the tests

- `pytest -q`: in parallel, as CI and the self-update run it.
- `pytest -q -n 0 tests/test_x.py`: one process, for one file or for `pdb`
  (a few workers take a few seconds to start on Windows).
- `pytest -q --durations=30`: the slowest tests.

## Writing tests that stay fast and parallel

- Each worker is its own process, in any order: use `tmp_path`, no fixed ports
  (bind to port 0), no shared files in the repository or the home folder.
- No real CLIs, Docker or host logs: `conftest.py` hides them; a test that needs
  one injects a fake.
- Wait for a condition with a deadline (`while not done and time.monotonic() < deadline`),
  never a fixed `sleep` that hopes it is enough. Make deadlines generous (30 s):
  they cost nothing when the test passes and parallel workers slow things down.
- A loop interval in the app that a test must wait for belongs in a module
  constant the test can shorten (`web.THERMAL_CHECK_SECONDS`).

The slowest tests left run real tasks end to end (git worktrees, a bare
origin, child processes: `test_queue.py`, `test_auto_merge.py`,
`test_status_merge.py`, `test_worktree.py`) or a real browser
(`test_visual_smoke.py` waits 150 ms per page to catch late script errors).
They are slow on purpose; the workers run them side by side.
