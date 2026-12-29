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
- A date that the app compares with now is worked out from now (`ago(30)` in `test_hx67_watch_pull.py`), never written. On 2026-12-23
  at 12:05 UTC two tests began to fail everywhere: the watch reads the last day, and their comments were of the 22nd.
- `.github/workflows/clock.yml` runs the suite on the 1st of each month with the clock 40 days ahead (`faketime`), to find such a date
  before it comes. `faketime` does not move the dates of files: one just written looks 40 days old, so a test about the age of a file
  sets it (`os.utime`). At +400 days fifteen tests of usage fail for that reason alone, since what is over a year old is not read: they do not expire.
- A loop interval in the app that a test must wait for belongs in a module
  constant the test can shorten (`web.THERMAL_CHECK_SECONDS`).

The slowest tests left run real tasks end to end (git worktrees, a bare
origin, child processes: `test_queue.py`, `test_auto_merge.py`,
`test_status_merge.py`, `test_worktree.py`) or a real browser
(`test_visual_smoke.py` waits 150 ms per page to catch late script errors).
They are slow on purpose; the workers run them side by side.

## Browser tests that hung the self-update (GN-212, 2026-12-13)

From 2026-12-12 Huo could not update: `pytest -q` on Marco's PC reached the
30-minute limit and rolled back (`518dd81`, `79b853c`), while CI stayed green.

**Cause.** Many browser tests serve the page from a FastAPI `TestClient`
through Playwright's request routing (`page.route("http://testserver/**", serve)`):
no server to start, no port. `TestClient.request()` returns only when the app
has *finished* the response. Commit `e35b998` (WS-04 to WS-06, live updates) made `/tasks` open
`/api/workspace/events`, a live stream (`text/event-stream`) that never ends,
so the route handler waited forever and the test with it
(`test_task_search.py::test_desktop_shows_the_chips_in_the_page_and_no_script_needs_no_button`,
the only one of those tests that did not hide `EventSource` from the page).
Confirmed by logging every proxied request: 17 finished, `GET /api/workspace/events` never did.

**Fix.** One route handler for all of these tests, `tests/browser_proxy.py`
(`serve_from(client)`). It leaves a request that asks for `text/event-stream`
pending and sends everything else to the `TestClient`. Pending is what a quiet
live server looks like to the page (the stream is "connecting"); answering
with an error or an empty reply would make the page show a broken connection.
A test that needs real live events starts uvicorn on port 0 instead
(`test_live_updates_browser.py`). Hiding `EventSource` with an init script
still works, but it is one more line each new test must remember.

Alternatives: run every browser test against uvicorn (slower to start, a port
per test, and the many `TestClient` tests would all change); or call the
`TestClient` in a thread with a timeout (the stuck call keeps its thread and the
app's event loop busy until the end of the run).

**The two accessibility failures** (`test_keyboard_walk_menus_dialogs_and_focus_return`,
both sizes) were the test, not the page: the same commit put "Explore and
hand off" first in the chat's ⋯ menu, and the menu still focuses its first
item, as the ARIA menu pattern asks. The test still expected "Convert to task"
first. It now walks the real order (and Home/End).

## The programs of the computer (HX-100, 2026-12-23)

The updates of the owner's PC took 25 minutes and a different test failed each night; on GitHub the same tests were quick
and green. A plug-in that wrote down each `subprocess.Popen` of the suite showed why: the PC has programs that GitHub does not.

| What the tests started | How often | What it cost |
|---|---|---|
| his `codex` and `agy`, to list their models | in every test that runs a task | 71 % of the time of those tests; the ones that wait for something ran out of time in turn |
| `nvidia-smi` | 1400 times, from 128 files | 0.1 s each |
| `gh auth token` | 15 times | his real GitHub token inside a test |
| `docker run` with the accounts of his agents | 3 times, in one test | three real containers |
| `tailscale status` | 6 times | an answer that depends on his network |

`tests/conftest.py` had a fixture for each program that somebody had noticed. Now there is a net under them,
`_host_programs_do_not_start`: a test that starts one of these programs *of this computer* gets `FileNotFoundError`, as on a
computer without it. A pretend program that a test makes starts as always. A new program with an account goes in `_HOST_PROGRAMS`.

Result: 26 tests that run tasks went from over two minutes to 16 seconds, and the whole suite, run on his PC as an update
runs it (`pytest -q`), from about 25 minutes to 9 min 51 s (4029 tests).

More that only his PC showed:

- An app that a test starts does its own work each minute, also in the middle of the test. A test that counts who asked
  turns that work off or lets it fall in one of several tries (`test_hx91_list.py`, `test_hx98_light.py`).
- An agent is closed as the page does it, `POST /api/agents/{id}/close`: that saves what it said first. `agent_chats.close`
  right after an answer leaves it to Huo's next look, and on a slow computer the conversation has nothing yet.
- What a browser test waits for has 20 s (`tests/conftest.py`; also where the test asks for less), not Playwright's 5: with eight tests
  at once, starting a program or copying a folder takes longer than that. A shorter one goes in the test that needs it.
- Run the suite from a plain PowerShell. `MSYS_NO_PATHCONV=1`, handy in Git Bash, breaks every `git push` to a folder of
  this computer: 74 tests failed for that alone.

## What each test begins with (HX-137, 2026-12-24)

Huo tests a new version on his PC before it goes in. That night, with the computer busy, the suite went over its hour twice. It was measured on GitHub's Windows
(a branch that was never merged): the time of each test, and a profile of three hundred small ones. The tests themselves were quick. What each one *began with* was not.

| What nearly every test did | What it does now | What is given up |
|---|---|---|
| Made a database with its hundred tables (99 ms) | Copies one made once for each process (3 ms) | Nothing: the first is made as Huo makes it, and `test_db.py` makes its own |
| Opened the database for each question | Uses its connections again, as [Huo does while it serves](performance.md#the-same-connection-again-hx-136-2026-12-24) | A folder with a database in it cannot be deleted by the test: `_NOT_HELD` |
| Waited for the disk after each write | `PRAGMA synchronous = OFF`, only in the tests | Only a power cut could tell |
| Made a thread, an event loop and its pool for each request | One of them for each test | A test with `with TestClient(app)` has its own, as before |
| Began the round of the minute with the app | `web.TICK_AT_START` is off; `test_gn141_background_errors.py` tries that it begins | A test that needs the round calls it |
| Read and compiled the templates again | Reads them once for each process | A test cannot change a template |
| Asked git which commit of Huo runs | Asks once | - |

| The suite on GitHub's Windows | Tests that passed | On the clock | All the tests added up |
|---|---|---|---|
| Before | 4277 | 27 min 55 s | 6525 s |
| With the copies, one loop, and no round | 4292 | 20 min 11 s | 4686 s |
| With all of it | 4294 | 10 min 23 s | 2380 s |
| The same, in the pull request | 4299 | 14 min 16 s | not measured |

The machines of GitHub are not all as quick, so it is between a third and a half. On his PC the update before took 620 s and the one after 362 s.

Tried and left: the garbage collector off (3 to 10 %, and it hides what is not closed).

What takes longest now is what starts real programs: git, and the pretend agents.

## Two traps of the pretend phone (HX-103, 2026-12-23)

- **`innerWidth` grows.** With `is_mobile`, a page of 437 px on a phone of 390 has `innerWidth` 437: the phone zooms out
  until everything fits. `scrollWidth <= innerWidth` is then always true, and 139 checks had it. `documentElement.clientWidth`
  stays at 390. A test refuses the first one.
- **`page.route()` on an open page is late.** It returns before Chromium has begun to hold the requests of that page, and one
  sent in the next few milliseconds goes past: 17 of 900 times on GitHub, with six tests at once. The page did its part and the
  test waited for a request that had gone. In a file that uses `.route(`, `tests/conftest.py` gives each page one from the start,
  for an address that nobody asks for; then a later one only adds to a list. It failed 0 of 250 times. Not in the other files:
  a page that is held has no cache, so "back" loads it again and is not what he sees.

How it was found: a branch whose only job repeated that test hundreds of times on GitHub and, on a failure, printed the text
of the box, the keys that arrived and each request as the page saw it and as Playwright did. The two lists did not match.

## Time limit per test

`pyproject.toml` sets two options that are built into pytest (its
`faulthandler` plugin; `faulthandler_exit_on_timeout` exists since pytest 9):

```toml
faulthandler_timeout = 180
faulthandler_exit_on_timeout = true
```

When one test (setup, call and teardown) passes 180 seconds, pytest prints
the stack of every thread, so the log names the line that is stuck, and that
worker process exits. With xdist the run goes on with a new worker and ends
red: `worker 'gw3' crashed while running 'tests/test_x.py::test_y'`. A hang
now costs 3 minutes, not the hour that an update may take. The slowest test took 26 s with 16 workers
on Marco's PC, so 180 s leaves room for a busy PC or CI runner.

Why not `pytest-timeout`: on Windows it can only use its `thread` method,
which does the same thing (dump the stacks, end the process), and it would be
one more pinned dependency to update. Its `signal` method, which fails only the
test and keeps the process, needs Unix signals. What we lose: the hung test
shows as a crashed worker, not as an ordinary failure with an assertion.

`pytest --pdb` cancels the timer when it stops in the debugger. To debug a test
that is slow on purpose, use `pytest -o faulthandler_timeout=0 ...`.
`tests/test_gn212_suite_safety.py` checks the setting and that a stuck test is
really stopped with its stack.

## Browser tests in CI

The job has 30 minutes for setup and the full four-worker suite. On
[29 December](https://github.com/Marcobm1/baton/actions/runs/52593146896/job/162739559792)
pytest had reported 94% progress when the previous 20-minute job limit
cut off the run. The separate 180-second limit on each test still records
the stack of a stuck worker. A successful job ends as soon as the suite finishes.

The `test` job installs no browser, so every Playwright test skips there; Huo's
update check was the only place they ran. The `browser` job in
`.github/workflows/ci.yml` (Ubuntu) runs `python -m playwright install
--with-deps chromium`, which downloads the Chromium build that the pinned
Playwright expects, and then every test file that mentions Playwright or
Chromium. It sets `BATON_REQUIRE_BROWSER=1`: `tests/conftest.py` then turns a
"no Playwright/Chromium" skip into a failure, so the job cannot go green
without running them. 

It sets `BATON_VISUAL_SMOKE=1` too since GN-237. GN-212 left those rendered checks (217) for whoever asked for
them, as they still are on Huo's own update check; nobody did, and nine of them no longer matched the page. Two rules they taught on the
way: a rendered check of the timer turns the event stream off (`window.EventSource = undefined`; with it the page asks
every 45 s), and one that types in a terminal gives it a short prompt (`HOME`). And two faults
they found in Huo itself: a drag of the queue left the page with the grabbing hand and no text to select, and a tab just
opened next to another took the first change it was told of for a "connected" and showed it up to 45 s later.

To run them like CI on your PC: `BATON_REQUIRE_BROWSER=1 pytest -q tests/test_task_search.py`.
Never run a bare `pytest -q` in the foreground of an agent's terminal while
investigating a hang; start it in the background with its output in a file.
