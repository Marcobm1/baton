# Policy-aware execution bridge on Huo's queue (HU-01)

Huo executes Town Hall orchestration tasks by reusing its existing single
queue (`TaskStore`), single `Runner`, CH-07 thread link (`chat_thread_id`),
hardened Docker sandbox (`baton/sandbox.py`), and folder-change observer
(`baton/folder_changes.py`), rather than building a second runner.

## Why one queue and one runner

Building a separate execution loop would duplicate per-repository locking,
concurrency limits, crash recovery, thermal stops, cancellation, and log
streaming. Instead, `PolicyExecutionBridge` (`baton/workflow_bridge.py`)
attaches to `Runner` and governs any queue `Task` carrying a non-empty
`policy_key` (`<objective_id>:<task_id>:<attempt_number>`).

Ordinary Baton tasks (`policy_key == ""`) keep their existing behavior
unchanged. Policy-governed tasks **never** use auto-merge (even when
`Runner.auto_merge=True`) and **never** fall back to unrestricted host CLI
execution: if `policy_bridge` is missing, `Runner` fails closed.

## Durable host state (`baton.sqlite3`)

Four additive tables live in the same WAL-mode SQLite database as `tasks`:

- `host_mandates` — the host's own authenticated copy of owner-approved
  mandates, plus live `active_epoch` and `revoked` fences. Enqueue and start
  checks always consult this host copy, never trusting caller claims alone.
- `host_attempts` — one row per DS-02 `AttemptKey`, storing the canonical
  request digest, `queue_task_id` (or `NULL` for a persisted no-job refusal),
  terminal `HostOutcome`, `observation_id`, `result_id`, usage (explicit `None`
  when unknown), and structured evidence (commit SHA, PR URL, artifact
  SHA-256 digests).
- `host_consumed_gates` — single-use `GateDecision` IDs so an owner approval
  cannot be replayed across attempts or mandate revisions.
- `host_managed_threads` — DS-01 "one owner per objective" fence: when a CH-07
  chat thread is bound to a managed objective, `/api/chat-threads/{id}/workers`
  refuses ad hoc launches with HTTP `409`.

## DS-03 host checks 3–6

| Check | Where | Enforcement in Huo |
| --- | --- | --- |
| **3. Enqueue** | `PolicyExecutionBridge.submit_attempt` | Atomic `AttemptKey` dedup (identical redelivery returns existing binding; modified payload raises `AttemptConflictError`). Checks host mandate copy (active, unrevoked, unexpired, matching revision and `active_epoch`), capability coverage (`townhall.workflow_policy`), single-use `GateDecision` for mandatory gates or CI paths, server-side repo/folder resolution, hardlink refusal, provider eligibility + live automation/sandbox/quota/cost-unit signals (all fail closed on `False`/`None`), and write-scope overlap against active attempts. Refusals persist `HostOutcome.REFUSED` with no queue job. |
| **4. Start** | `PolicyExecutionBridge.before_start` (called by `Runner._run` / `_run_in_folder`) | Re-runs Check 3 against the current host fence right before creating a worktree or touching a folder. A revoked/expired mandate or advanced epoch cancels the queued job (`HostOutcome.CANCELLED`) without creating a worktree or starting an agent. |
| **5. Running** | `PolicyExecutionBridge.build_sandbox_run` + `sandbox_policy_docker_command` | Builds a hardened `docker run` invocation: `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--pids-limit`, `--memory`, hardlink refusal, `,readonly` bind mount whenever no write/delete grant applies, `--network=none` by default (unless `NETWORK_FETCH` is granted), allowlisted env only (rejects `BATON_*`, `GITHUB_*`, `GH_*`, `*TOKEN*`, `*SECRET*`, `*KEY*`), dedicated single-agent auth volume, and per-attempt timeout/turn caps from the mandate. |
| **6. Completion** | `PolicyExecutionBridge.verify_completion` (called before commit/done) | Inspects observed changes (`git status --porcelain -z -uall` for repo worktrees; `folder_changes` snapshot diff for work folders) against the host's mandate copy. Any write outside `WRITE_ARTIFACT`, delete outside `DELETE_ARTIFACT`, or incomplete folder listing persists `HostOutcome.POLICY_VIOLATION`, discards the dirty worktree (zero commits/pushes/PRs), and fails the queue task. Opening a PR requires an explicit `OPEN_PR` grant; auto-merge is unconditionally disabled. |

## Verification

```bash
ruff check baton tests
pytest -q tests/test_workflow_bridge.py
pytest -q
```

All tests in `tests/test_workflow_bridge.py` are hermetic (no live Docker
daemon or signed-in CLIs required), verifying both repository worktree and
work-folder execution paths, grants, deduplication, cancellation, late-delivery
fencing, restart recovery, and the CH-07 single-owner fence.
