# Updating the running Baton checkout

Decision, 2026-11-24 (UI in `/settings#self-update` since 2026-12-22). The server owns one update worker. The timer, the
Machines page form and the task completion callback wake the same worker. The
checkout is identified from the loaded Baton package so starting the service
from another directory cannot update an unrelated repository.

The updater can fetch while an agent works. Its Git commands and task Git
writes share a thread lock keyed by the resolved clone path, including writes
from linked task worktrees. This prevents a newly dispatched task and the
updater from writing `origin/main` at the same time. Each command waits up
to 120 seconds for its clone. If Git reports a ref lock conflict or an
existing lock file, Baton retries after one second, up to three attempts in
total. The task log records each retry.

## Tested in a copy apart (HX-99, 2026-12-23)

Marco's decision. Until then the updater pulled the new version into the folder that runs and tested it there. For
the 15 to 60 minutes of the tests the files on disk were the new ones and the process the old one, a page could get a
new script with an old answer, and new tasks got a 503. Now:

1. **It is tested apart**, in `<data folder>/update-copy`: `repo`, a clone that knows only the running folder, and `env`,
   a virtual environment made from its `pyproject.toml`. Huo, its tasks and its chats go on meanwhile.
2. **The folder that runs moves only when it passed**: `git merge --ff-only <the commit tested>`, the dependencies if they
   changed, the boot check, the restart. Seconds, and the only step that needs that nothing is at work. If something is,
   the version waits, tested, and goes in when that ends without being tested again.
3. **One that fails never touches what runs.** There is nothing to roll back; only step 2 and the boot check after the
   restart can still need it.

Why a clone and not a linked worktree: a worktree shares the Git folder with the one that runs, so a test that writes a
reference or a setting would reach it. The clone has no remote, so nothing there can push or fetch from GitHub.

The environment is made again, from nothing, when `pyproject.toml` or Python change, when making it failed, and when
pytest could not even begin. That also proves that a version installs on its own. Before each run it is asked, from
outside the copy, which `baton` it would import: testing the old code and calling it the new would be the worst failure.
Programs left alive there by a run that was cut are ended first; only those whose program is in that environment.

A copy that cannot be made (no network for pip, less than 1 GB free) says nothing of the version: it is recorded as
`copy apart: …` and tried again two hours later, three times in all, as a run that was too slow. **Update now** tries at once.

Measured on Marco's PC: 33 s to make it the first time, 0.6 s after that, 261 MB (36 the files, 225 the environment).
Settings > Storage shows it. It can be deleted when no version is being tested: the next one makes it again.

What it costs: that disk, and that the tests share the PC with the tasks. Before, a task waited for them.

## Before the folder that runs moves

The updater reserves
the local queue under the same lock used to submit and dispatch tasks. It
checks both persisted tasks and active workers, including cleanup after a
merge, running Town Hall sessions ([GN-91](townhall.md#updates-and-restarts-wait-for-sessions-gn-91-2026-12-02))
and agents at work in a chat ([HX-76](chat-goes-on.md)).
A local task or Town Hall session submitted in those seconds receives HTTP 503
and can be retried. Cloud tasks execute independently on GitHub.

Only a clean main branch whose HEAD still matches the server's startup commit
can advance. A fast-forward preserves its history. Baton
compares the two commits to decide whether to reinstall with the
service interpreter. The development extra includes pytest. A rollback uses
`git reset --keep` and reinstalls the previous requirements if necessary.
If the checkout has moved or rollback fails, the error on Machines explains
which step needs attention. Keep the installation checkout dedicated to
the service while it is updating.

If the folder changed while the version was tested (a file of his, another branch), the version is not blamed for it:
it goes in, without more tests, when the folder is as it was.

The updater records validation in `updates.jsonl` before requesting a graceful
Uvicorn shutdown. On Windows a hidden PowerShell process outside the server
job waits for that specific PID and for the scheduler to report the configured
task (`BATON_SCHEDULED_TASK`, default `Baton`) ready, then calls
`schtasks /Run /TN '<task>'`. A separate restart log in
the data directory captures helper errors if the server is already down.
On other native platforms the process replaces itself with the same serve
command. At startup the new process records its commit as running, so a
successful test run and a confirmed restart can be distinguished.

When an update fails validation, Baton remembers the failed
`origin/main` commit SHA (both in memory and when restoring `updates.jsonl`
after a restart). Automatic 5-minute checks skip that same SHA (`skipped`) so
a broken commit does not loop `pytest -q` every five minutes. Validation runs again automatically as soon as
`origin/main` advances to a new commit, or immediately when you click **Update
now** (`POST /self-update`).

One exception (HX-107): when the only thing against that commit is that its tests went past the time limit, they run again
two hours later, up to three times in all (HX-124). That happens when the PC is busy with something else, and says nothing of the version.

## Retrying failed tests once (GN-104, 2026-12-03)

A keyboard focus race in `test_accessibility.py` held back an update until
the fix in [#213](https://github.com/Marcobm1/baton/pull/213). Baton still runs
the full `pytest -q` suite first. On pytest exit code 1, it reads the failed
node IDs from a fresh cache created for that update. It passes those IDs to
one more pytest run, including the exact parametrized cases. Both runs use
the copy as the pytest root so the cached paths resolve there. The first run is parallel (`-n auto` from
`pyproject.toml`, GN-122); pytest-xdist still writes the failed IDs to that
cache. See [testing.md](testing.md) for how long the suite takes.

The second run goes one test at a time (`-n 0`, HX-141) when up to 60 failed. On 2026-12-24, with other heavy programs
on the PC, the same 17 tests failed in both parallel runs and passed one by one: a busy PC held back a good version.
With more than 60 the second run is parallel too: that many is no accident, and one by one would take too long.

If the retry succeeds, validation continues to restart. The `validated` and
`running` entries in `updates.jsonl` include `flaky_tests` with the test names
that passed on retry. The **Updates** section of `/settings` restores these
names after restart and shows them until the next update attempt. Test
parameters and captured output are omitted from both places.

A second failure records both pytest outcomes and the available test names, and
the version does not go in. A timeout, collection error, or missing
failure IDs also ends there when validation cannot complete.

`tests/test_self_update.py` uses a fake pytest and a disposable Git checkout to
verify the retry selection, successful restart handoff, rollback and restored
Machines card.

## What he sees of an update, and when it goes in (HX-95, 2026-12-23)

Marco asked for a notice each time something changes, as T3 Code gives. An update of Huo takes about
25 minutes, nearly all of it tests, so "there is a new version" is not enough: he wants to know that it
is coming, how far it is, and what it brought.

- **The round button** at the foot of the list and of every page (`static/update.js`) is there only when
  there is something to say: being tested (its ring fills with the time the last one took), ready to go in,
  failed, or in since he last looked. It opens one card: the version, what it brings (the titles of the merge
  commits) and one action. One who has read it does not see it again on that device.
- **One notice says it is in**, with what it brings (Settings > Updates > "Tell me"), and one that a
  version failed its tests. One for each version, restarts included (meta key `update_told`).
- **By itself or when he says** (`updates_when`, "auto" from the start). With "ask" the check still
  fetches and says which version waits; nothing is pulled until **Update now** (`POST /api/update`).
  The tests and the rollback are the same both ways: the choice is when, never whether it is checked.
- `update_view.py` turns what the updater knows into words for the page, the notice and
  [the apps](apps.md): `GET /api/update`. The updater keeps who asked, since when and how long it took,
  and `updates.jsonl` has the time (`took`) for the next one's ring.
- "Restart to update" is not shown in the seconds in which the new version goes in: the files are new and the
  process is not, which is what is expected then.

Not done: a version number for each change. The commit is the version, as it says exactly what runs.

## Code on disk newer than the running process

Templates are loaded once at start-up, like the Python code and the strings,
so a running Baton always serves one consistent version. When the checkout
moves without a restart (a manual `git pull`, an agent switching branches),
every page shows a **Restart to update** pill that links to this section of
`/settings`. Before 2026-11-29 templates were re-read on every request and
pages asked for strings the process did not have, which returned 500.

The server log (`baton.log` in the data folder, when Baton runs without a
console) has a date on every line. At start-up a log over 5 MB is renamed to
`baton.log.1`, replacing the previous one.

## Dependencies pinned to a git commit

`pip install -e ".[dev]"` keeps the installed copy of a dependency such as
`ai-townhall @ git+https://…@<commit>` when the pin moves to another commit and
the package version stays the same. `--upgrade` does not change that. Without a
fix, an update would run new Baton code against the old library.

After the normal install, `SelfUpdate.install()` compares each git pin in
`pyproject.toml` with the commit recorded for the installed package
(`direct_url.json`) and runs `pip install --force-reinstall --no-deps` for the
ones that differ (`stale_git_pins()` in `baton/self_update.py`). A rollback
goes through the same step, so the old commit comes back with the old code.

By hand, after a manual `git pull`:

```
python -m pip install --force-reinstall --no-deps "ai-townhall @ git+https://github.com/Marcobm1/townhall.git@<commit>"
```

## Restarting with pages open

Several pages keep an event stream open: the task map, a running task, a chat,
a Town Hall session. When the server is told to stop, uvicorn waits for open
connections to close, and a stream never does. On 2026-11-29 a tab left on a
project's map kept Baton down for three minutes after an update, until the tab
was closed. Since every project now opens on its map, that would have happened
on most updates.

So the server gives open connections `SHUTDOWN_GRACE` seconds (5) and then
closes them (`timeout_graceful_shutdown` in `baton/__main__.py`).

Since HX-131 (2026-12-24) the streams of the pages do not use those seconds.
`baton/closing.py` ends each one the moment the server is told to close, as an
answer ends, so a restart is five seconds shorter and the log has no
`CancelledError` of forty lines. The five seconds are for an answer that is being
written (a POST: a local model). The pages reconnect by themselves, as before,
once the new process is up.

## Tests that pass in CI but fail on the PC (GN-70, 2026-11-30)

The validation runs the whole suite on the PC that serves Huo, not on a clean
runner. On 2026-11-30 two chat tests failed only there:
`test_claude_chat_confirm_approvals_scrubbing_and_resume_across_restart` and
`test_codex_chat_app_server_approvals_scrubbing_and_resume_across_restart`.
They expect All permissions to be refused, and they asked the real Docker. Since
GN-65 the PC has the agents' sandbox image and signed-in volumes, so All
permissions was available, the request got 200 instead of 403, the update was
rolled back, and every click on **Update now** ran the same ten minutes of tests
to fail again.

`tests/conftest.py` now replaces `agent_chat.sandbox_setup` in every test with
"not ready" (as on a computer with Docker and no image). Tests that need a
ready sandbox already inject `sandbox_command` / `agent_sandbox_command`, and
tests of `baton.sandbox` itself are not affected. Rule in `AGENTS.md`: a test
must not depend on what this computer has installed or signed in.

### The owner's real Codex quota (GN-98, 2026-12-02)

`test_claude_code_and_codex_follow_the_same_loop[codex-gpt-6.2-sol]` failed on
the PC, also on clean main: the goal sent no automatic message (`[]`). The test
app is built with a default `Settings`, whose `codex_home` is `~/.codex`, so a
Codex chat goal read the owner's real Codex session logs. With under 10 % left
in his Codex window the goal stopped with "quota" before its first automatic
message. Claude Code passed because its quota comes from `data_dir`, which tests
point at `tmp_path`.

`tests/conftest.py` now hides the host's Codex home (the `Settings` default,
`~/.codex` and `CODEX_HOME`) from `quotas.codex_windows` in every test: it reads
no windows there, as on a computer where Codex never ran. A Codex home a test
writes under `tmp_path` is still read. Reproduce the old failure with a fake
home whose Codex logs say 95 % used (`USERPROFILE`/`HOME` pointing at it) and
`pytest --noconftest`; `test_the_owners_real_codex_quota_never_reaches_a_test`
guards it.


## Test time limit (2026-12-03)

The update runs `pytest -q` (and the GN-104 retry) with a limit of
`PYTEST_TIMEOUT` = 30 minutes. It was 15: on 2026-12-03 the whole suite took
about 14 minutes on Marco's PC, and after five merges in a day (drafts, task
cards, notification settings, Docker watch) the update to `cf73234` passed the
limit and rolled back ("pytest -q timed out"). The limit only stops a hung run;
GN-122 is the real fix (a faster suite).

**60 minutes since HX-124 (2026-12-23).** Five versions of that day were cut at 30 minutes, three of them in a row. The folders the tests leave
(one for each, with its time) said why: they were going on until the end. In one of them two browser tests did pass their own 180 seconds (they take 10 and 17 on their own), which
the retry of the failed ones is for; in the first and the last of the evening none did. The last one had begun 4070 of 4908 tests, at 600 every two minutes when the PC was free
and at 150 while it was not, with a game engine, a renderer and other agents at work. At that pace a run needs up to 46 minutes. It protects no less, because what hangs is cut by the limit of each test. The
cost: on a busy PC new tasks may wait up to an hour. A run that is cut is tried up to three times in all (`SLOW_TRIES`), two hours apart, so that one of them falls at night.

A hang no longer reaches this limit: each test has its own 180-second limit
(GN-212, [testing.md](testing.md#time-limit-per-test)), so a stuck test fails
the run in about 3 minutes with its stack in the output.

## Why new tasks get 503 during verification, and a proposal (GN-212, 2026-12-13)

**Since HX-99 this lasts seconds**, not the length of the tests, because they run in a copy apart. What follows is how it
was, and why the last step still reserves the queue. The proposal (GN-213) would now save him a retry in those seconds.

**What happens now.** `check()` calls `runner.reserve_update()`, which succeeds
only when no local task is running or queued and no Town Hall session or
managed worker is busy. From then until the restart (or the rollback) the
runner's `_updating` flag is set: `submit_batch()` raises `UpdateInProgress`,
and the routes for new tasks, project checklist runs, Town Hall sessions and
workers answer HTTP 503 with "Updating Huo. Retry when validation finishes." The dispatcher also
starts nothing while the flag is set. On 2026-12-12 and 13 a hung test kept
that flag up for the full 30 minutes, twice.

**Why it was built that way.** Three reasons, in order of weight:

1. *A validated update ends with a restart.* A task that started during the
   verification would be killed half way by the graceful shutdown. Reserving
   an empty queue first means no running work is ever interrupted.
2. *Code on disk is not the code running.* After `git pull` the checkout holds
   the new commit while the process still runs the old one (see "Code on disk
   newer than the running process"); a rollback moves it back. Work started
   then would mix the two.
3. *The checkout itself is moving.* A task on Baton's own repository shares the
   clone the updater pulls and may reset; the git lock keeps single commands
   safe, but not a whole task that spans the pull, the tests and a rollback.

**Could new tasks simply wait in the queue?** Yes, for local tasks. The
dispatcher already skips queued tasks while `_updating` is set, and the queue
is stored in SQLite and survives a restart (`test_web_restart_keeps_queued_tasks`).
All three reasons are about *starting* work, not about accepting it. Proposal:

- `submit_batch()` saves the tasks as `queued` during an update instead of
  raising, with a short note ("Starts after Huo's update"); the page and the
  API answer as for any queued task, not 503.
- After a rollback, `release_update()` calls `dispatch()` so the waiting tasks
  start at once; after a restart the new process starts them as it already
  does for any queued task (they then run on the new code, which is what the
  owner wanted when the update was validated).
- Town Hall sessions, managed workers and colleague turns start at once by
  design, so they keep the 503 (or get their own queue later).
- Nothing changes for `reserve_update()`: it still waits for an empty queue
  before the next update, so a busy queue still postpones updates ("busy").

Cost: a task submitted during a verification may start up to the length of the
run later (about 3 minutes now; at most 30 if something else is slow), and the
queue counter on the page must say why it waits. Not changed in GN-212: it
changes how Huo behaves and is the owner's decision (GN-213 in `STATUS.md`).

## Boot check and rollback after the restart (TL-10, 2026-12-20)

Passing the tests did not prove the new commit starts: an error at start-up
(a missing setting, a failed import outside the tests) left Huo down until
someone at the PC noticed. Two steps now guard that, after T3 Code's "an update
is not committed until the new server proves it started".

**Before the restart: the smoke step.** After `pytest`, in the copy, and again
once the files are in the folder that runs (HX-99), `SelfUpdate.smoke()`
runs a new Python process in the checkout (so it imports the new commit's code)
that builds the app with `create_app` on an empty temporary data folder, with
self-update, the Docker watch and the guard watch off, and exits at once
(`SMOKE_SCRIPT`, about 2 s). It fails as `boot check (exit N)`, never with the
process output. A failure goes down the same path as a failed test run: rolled
back, recorded, and that commit is skipped until `origin/main` moves or
**Update now** is pressed.

**After the restart: `baton watchdog`.** `apply()` calls
`restart(boot_check=(old, new))`; the serve command's restart helper then starts
`python -m baton watchdog --old … --new …` as its own process (outside the
server's job on Windows, its own session elsewhere), writing to
`update-restart.log`. A plain restart from Machines starts none. The watchdog
(`baton/watchdog.py`, standard library only and no other Baton module, so it
works when the new commit's dependencies are broken):

1. polls `/healthz` every 2 s for up to 120 s (`BOOT_TIMEOUT`: the old server's
   5 s shutdown, Task Scheduler's hand-off and the new start-up). Any answer is
   not enough, because the old server answers until it stops: the answer's
   `X-Huo-Build` (TL-03) must start with the new commit;
   When nobody at all has answered for 45 s it asks Task Scheduler to start Huo
   once more, on Windows only, and says so in `update-restart.log`. On
   2026-12-22 a good commit (`1cf06b5`) was rolled back because the task was
   started and no process ever came; the same code started in 9 s later. While
   an instance runs, a second `/Run` changes nothing. On 2026-12-23 it happened
   again (`164da26`) and the reason was seen: the old process had closed its
   server and lived on for over two minutes, because Python waits for the
   threads that still work. Its task counted as running, so Windows started no
   other. Since HX-117 the watchdog ends that process first, if its number is
   still a Python's, and the server leaves by itself 10 s after closing
   (`LEAVE_SECONDS`), writing to `baton.log` what each thread was doing;
2. if none comes, and only on `main` with a clean tree whose HEAD is still the
   new commit, runs `git reset --keep <old>` and reinstalls (`pip install -e
   .[dev]` plus moved git pins) when `pyproject.toml` changed;
3. writes `failed to start (rolled back)` to `updates.jsonl`, so the restarted
   old server shows it on Machines and its next check skips that commit (the
   same `failed_target` rule as a failed test run);
4. restarts Huo: on Windows `schtasks /End` (a hung new server still holds the
   task) then `/Run`; elsewhere it stops the old process ID and starts
   `baton serve` with the same host and port;
5. sends one Telegram line with `urllib` when the bot token and chat are set
   (in `BATON_LANG`); the token is never logged.

A changed checkout (dirty, another branch, HEAD moved) is left alone: the line
says `not rolled back: the checkout changed`, there is no restart, and the
notice still goes out. A rollback whose Git step fails is recorded the same way.

Limits: on Windows, if the scheduled action's launcher already exited and the
new server hangs holding the port, `/End` does not reach it and the old server
cannot bind; Machines then shows the rolled-back line and the restart log the
failure. Checked by `tests/test_tl10_boot_check.py` with a fake server and real
temporary Git checkouts; nothing depends on the PC.
