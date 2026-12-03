# Cancelling a running local task

Decided 2026-11-23.

## What happens

1. The task page shows **Cancel task** while the task runs on this computer.
   The button posts a form with the per-run CSRF token, checked exactly like
   the "New task" form (token + `Origin` check). Without it: `403`.
2. `Runner.cancel()` marks the task as cancelled and kills the agent's process
   tree. It then waits (up to 30 s) for the task's thread to finish, so the
   page you are redirected to already shows the result.
3. The task's own thread notices, skips commit/push, and cleans up:
   - `git ls-remote --exit-code --heads origin refs/heads/<branch>`:
     exit 2 means the branch is not on GitHub, so the worktree is removed
     (`git worktree remove --force`, retried for a few seconds because Windows
     can keep files of killed processes open) and the local branch deleted
     (`git branch -D`);
   - if the branch *is* on GitHub, or the check fails (no network), the
     local branch stays. The task's normal cleanup can still remove a clean
     worktree.
4. Status `cancelled`, `finished_at` = the time of the cancel.

## Why these choices

- **`Popen` instead of `subprocess.run`.** `run` waits until the process ends
  and gives no handle to it; to stop it from another thread (the web request)
  Baton needs the `Popen` object.
- **Killing the whole tree.** `proc.kill()` only stops the direct child.
  Claude Code, Codex and OpenCode start their own processes (node, shells,
  tools). Even `.venv\Scripts\python.exe` is a launcher that starts the real
  interpreter as a child. An orphaned child would keep working, and on Windows
  it also locks the worktree folder (a process's current directory can't be
  deleted). The test checks this with a fake agent whose child writes a
  heartbeat file: after the cancel the file must stop growing.
  - Windows: each agent process (in `runner.py` and `agent_chat.py`) is
    assigned to a **Windows Job Object** (`baton/proc.py` via `ctypes` +
    `kernel32.dll`) with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. When cancelling,
    `kill_tree()` calls `TerminateJobObject()`, waits until
    `QueryInformationJobObject` reports `ActiveProcesses == 0`, and closes the
    job handle—killing grandchildren even when an intermediate venv launcher or
    shim has already exited. If Job Object creation/assignment fails, Baton
    falls back to `System32\taskkill.exe /T /F /PID <pid>`. Per-process
    locking guarantees `kill_tree()` finishes before `_run()` calls `_discard()`,
    which also falls back to read-only-safe `shutil.rmtree` + `git worktree prune`
    if `git worktree remove --force` hits a transient Windows lock.
  - Linux/macOS: the agent starts with `start_new_session=True` (its own
    process group) and `os.killpg(pgid, SIGKILL)` stops the whole group.
- **One writer per task.** Only the task's thread saves the task; `cancel()`
  just sets a flag and kills the process. A lock makes "is it cancelled?" and
  "start the agent" / "start committing" a single step, so a cancel can't slip
  in between. Once committing has started, `cancel()` returns `False`
  (`409` on the page): a half-made commit or push would be worse than letting
  it finish.
- **After a restart** Baton can't reach the processes of a previous run; those
  tasks are already marked `failed` at start-up, so there is no button for them.
- **Queued tasks** (see docs/task-queue.md) have the same button. They have no
  process, worktree or branch yet, so cancelling just takes them out of the
  queue, under the same lock the queue uses to start tasks: a task is either
  still queued (and is cancelled) or already started (and is cancelled as a
  running task), never half of each.

## Cleaning up leftover worktrees

Previously an agent error, timeout, temperature stop, or error after committing
could skip cleanup. The success and no-changes paths also cleared the saved
path even when Git failed to remove the worktree. Now the task thread checks
the worktree at the end, before it records completion and releases its queue
slot. It leaves local branches available after failures and preserves
uncommitted work, including any edits from an interrupted review. A failed
removal leaves the worktree path on the task and logs the cleanup failure.

Use the same `BATON_DATA_DIR` and clone settings (`BATON_LOCAL_ROOT` or
`BATON_LOCAL_PATHS`) as the service.

```text
baton prune-worktrees
baton prune-worktrees --apply
```

The first command lists candidates. The second checks them again and removes
eligible worktrees while keeping their branches. Baton matches a finished
local task to its expected path under `BATON_DATA_DIR/worktrees`, then asks the
configured clone to confirm the Git registration and task branch. This also
finds old worktrees whose task no longer has a saved path. Git checks tracked,
untracked and ignored files and removes the worktree without `--force`. Locked
worktrees, paths outside the task worktree directory, folders without a matching
task, and configured work folders stay in place. The task branch's checked-out
commit must be reachable from an `origin` remote-tracking ref in the local clone.
This keeps a worktree with local commits that Baton cannot confirm were
published and lets the scan run offline. Active tasks and branches used by
queued or running follow-ups also keep their worktrees.

A restart marks interrupted tasks failed. Run the CLI prune after any
processes from the previous server have stopped. The CLI has no minimum age
and can also check old records without a finish timestamp. The
[Machines card and daily cleanup](machines.md#disk-and-worktrees-gn-119)
always apply the saved retention period.

The regression tests use temporary Git repositories and fake agents. They
exercise clean and dirty endings, a failed Git removal, a restart, and a
worktree that becomes dirty between preview and apply.
