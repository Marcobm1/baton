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

Five additive tables live in the same WAL-mode SQLite database as `tasks`:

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
- `host_stops` records owner Stop intent in the same transaction that revokes host mandates.
- `host_managed_threads` — DS-01 "one owner per objective" fence: when a CH-07
  chat thread is bound to a managed objective, `/api/chat-threads/{id}/workers`
  refuses ad hoc launches with HTTP `409`.

## DS-03 host checks 3–6

| Check | Where | Enforcement in Huo |
| --- | --- | --- |
| **3. Enqueue** | `PolicyExecutionBridge.submit_attempt` | Atomic `AttemptKey` dedup (identical redelivery returns existing binding; modified payload raises `AttemptConflictError`). Checks host mandate copy (active, unrevoked, unexpired, matching revision and `active_epoch`), capability coverage (`townhall.workflow_policy`), single-use `GateDecision` for mandatory gates or CI paths, server-side repo/folder resolution, hardlink refusal, provider eligibility + live automation/sandbox/quota/cost-unit signals (all fail closed on `False`/`None`), and write-scope overlap against active attempts. Refusals persist `HostOutcome.REFUSED` with no queue job. |
| **4. Start** | `PolicyExecutionBridge.before_start` (called by `Runner._run` / `_run_in_folder`) | Re-runs Check 3 against the current host fence right before creating a worktree or touching a folder. A revoked/expired mandate or advanced epoch cancels the queued job (`HostOutcome.CANCELLED`) without creating a worktree or starting an agent. |
| **5. Running** | `PolicyExecutionBridge.build_sandbox_run` + `sandbox_policy_docker_command` | Builds a hardened `docker run` invocation: `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--pids-limit`, `--memory`, hardlink refusal, `,readonly` bind mount whenever no write/delete grant applies, `--network=none` by default (unless `NETWORK_FETCH` is granted), allowlisted env only (rejects `BATON_*`, `GITHUB_*`, `GH_*`, `*TOKEN*`, `*SECRET*`, `*KEY*`), dedicated single-agent auth volume, and per-attempt timeout/turn caps from the mandate. |
| **6. Completion** | `PolicyExecutionBridge.verify_completion` (called before commit/done) | Inspects observed changes (`git status --porcelain -z -uall` for repo worktrees; `folder_changes` snapshot diff for work folders) against the host's mandate copy. Any write outside `WRITE_ARTIFACT`, delete outside `DELETE_ARTIFACT`, or incomplete folder listing persists `HostOutcome.POLICY_VIOLATION`, discards the dirty worktree (zero commits/pushes/PRs), and fails the queue task. Managed Git commits, pushes and PRs are fenced as described below. |

## Approval, publication and restart (HU-06)

Admission writes the queue job, attempt binding and single-use approval in one
SQLite transaction. Dispatch runs after commit. Start checks the saved decision
against the host owner, objective, revision, request digest and current time,
so an approval that expires while the job waits in the queue cancels it.
A legacy queued attempt with a mandatory gate and no stored approval fails closed.

Process creation shares the host fence with revocation (`launch_fence`): with
the Runner's cancel lock held, it re-reads only the authority state — owner
Stop, revocation, mandate revision, lead epoch, mandate expiry and the stored
approval. The slow host probes (Docker, quota, hardlinks, workspace) ran in
`before_start` moments earlier and are not repeated under that lock, so a
Cancel or Stop never waits on a Docker call.

The pinned portable policy rejects branch capabilities (`commit`, `open_pr`),
so Huo now uses the same validator for mandates and tasks: Town Hall and Huo
admit the same repository operations. A file write grant covers workspace
content only. After the worker ends, the runner checks that the worktree is
still on its assigned branch at the starting HEAD, checks every changed path
against the grants, and commits on that local branch (`baton/<job>`) — the
commit SHA becomes evidence. A managed job never pushes, opens a PR or merges,
even from a queue row admitted before HU-06 with `open_pr` set. Publishing
needs the owner's current approval of the exact repository, source commit and
destination; an attempt approval cannot give that, so it is left to HU-08.
The pilot write lock stays on.

| Tried alternative | Why not |
| --- | --- |
| Refuse every managed commit (first HU-06 draft) | Every repository write job ended as `failed`, so the coordinator could retry it and spend quota for nothing, and the diff stayed only in a loose worktree. |
| Keep Huo's branch-aware `commit`/`open_pr` grants | Town Hall's portable policy never admits them, so the two policies disagreed about what can run; and an attempt approval is not an exact publication approval. |

Startup reconciles legacy admissions missing a queue row as stable no-job
refusals. It restores Stop intent across the host registry and workflow journal
before normal dispatch, including older journal-first Stops. Duplicate delivery
returns the original observation. An interrupted legacy PR job or a launched
writer in a work folder can have external effects. Its host attempt stays
unresolved pending verification, without automatic settlement or republication. The owner settles it
from the objective page ([GN-96](#settling-an-interrupted-attempt-gn-96-2026-12-02)).

## Containment, evidence review and quota (HU-08)

Closes the [HU-04 findings](https://github.com/Marcobm1/townhall/blob/main/docs/hu-04-audit.md#hu-08--huo-containment-evidence-and-budget-integration)
for worker isolation, evidence and budget. The pilot write lock
(`BATON_ORCHESTRATION_WRITES`) stays off until HU-04 rechecks everything.

**A staging folder per attempt** (`baton/attempt_workspace.py`). A managed worker
never runs in the registered work folder or in the task worktree. The runner
copies only the files the task's own read, write or delete capabilities cover
into `<data>/attempts/attempt-*`, never `.git` and never a link, with a size
limit (20 000 files, 512 MiB). The Docker sandbox mounts that copy. When the
worker ends, every file is hashed against the copy's baseline; Check 6 judges
that list. Only then, under the same authority check as the launch
(`publication_fence`: Stop, revocation, epoch, expiry, approval), are the
changes copied to the folder or the worktree — and only if none of those paths
changed meanwhile. A failed, refused, cancelled or stopped attempt deletes the
copy and leaves the registered inputs exactly as they were. Startup removes
copies a crash left behind. In a repository the worktree is then committed on
its local branch as in HU-06, and the written files are re-hashed from the
commit's blobs (`attest_commit`), so the evidence matches what Git stored.

For example, a task granted `write_artifact drafts/` in a folder that also holds
`private.txt` runs on a copy with `drafts/` only; a stray `notes.txt` it writes
is a policy violation and never reaches the folder.

**Evidence review on the normal path** (`baton/orchestration_review.py`). The
coordinator no longer accepts a task because the host said "succeeded".
`HostEvidenceReview` first checks the host's own record without any model: the
settlement must match the attempt, and every item must resolve and match its
SHA-256 (files in the folder, blobs of the recorded commit, the worker's final
report that the host stored). An expected output with no verified file, a
missing or changed file, or no evidence at all rejects the result. Only then a
colleague other than the worker, from a different provider, reviews it with
Town Hall's AI-02 `EvidenceReviewer`; a pass must cite evidence, and errors
fail closed. Each verdict is a journal note, so after a restart the same result
gets the same verdict without asking again. The page shows it on each attempt.
Since 2026-12-31 (HX-146) a pass that cites evidence the reviewer did not see whole is
refused. A prompt takes about 200,000 characters in all, and the host marks what it cuts past
256 KB, so a very large diff or log has to be split into smaller tasks.

**Prompt-only colleagues** (`baton/colleague_transport.py`). Since HU-07 Town
Hall refuses a colleague turn (plan or review) unless the transport gives the
model no files or tools of the host. Huo now runs that turn's CLI inside the
policy sandbox on a fresh, empty, read-only `/workspace`, and only when Huo's
live signals for that provider (automation, sandbox ready, quota above the
floor) all say yes. The lead's first plan reads host-made text snapshots
(`planning_snapshots`: up to 40 small UTF-8 files, README/STATUS first, no
`.env`, keys, `.git` or provider folders), each covered by an exact read grant,
plus a listing of names.

**Quota reservations.** The unit is `quota_percent:<agent>` (% of the
provider's 5-hour window, as the Quotas page reads it). The host's quote is
`BATON_ORCHESTRATION_QUOTA_PER_TURN` (default 1 %) × the mandate's turn cap; a
request that reserves less is refused. An attempt is admitted and started only
if the quota left, minus every other queued, running or unresolved reservation,
stays above `BATON_ORCHESTRATION_QUOTA_FLOOR` (default 25 %). Unknown quota
refuses. Usage the CLI does not report stays unknown, so the journal charges
the whole reservation; it is a measured zero only when the host knows no
worker started (refused or fenced before launch).

| Alternative | Why not |
| --- | --- |
| Run the worker in the folder and roll back on failure | A cancelled or killed worker can leave half-written files, and a rollback can overwrite the owner's own edits made meanwhile. |
| Bind-mount only the granted paths of the worktree | One mount per grant, folder grants still expose their ungranted files, and writes would land in the real folder before Check 6; a copy holds only what is granted. |
| Keep the host CLIs as colleagues | Town Hall's HU-07 contract refuses them: they can read the whole computer. |
| Charge measured usage only | The CLIs do not report a price or quota share per call; unknown must not look like zero. |

The provider network, turn caps and the colleague side of the quota were left
open here; [HU-10](#provider-network-turn-caps-and-one-quota-admission-hu-10-2026-12-02)
closes them in code. External publication (push, PR) stays off for managed
jobs; the owner publishes a reviewed local branch by hand. The default floor and
per-turn quote are first estimates for Marco to confirm.

## Early work-folder hard-link check (GN-94, 2026-12-02)

`OrchestrationService.create_objective` runs `sandbox.find_hardlinks` on a
chosen work folder before creating the objective in SQLite or recommending a
lead. If any hard-linked file (`st_nlink > 1`) is present, it raises
`WorkspaceHardlinksError` naming up to three relative paths, and
`POST /townhall/orchestrations` returns HTTP `400` with the Town Hall page
re-rendered, the "New objective" form kept open with the owner's inputs, and a
localized alert (`or_hardlinks`) listing those files.

- **Why at objective creation instead of on `GET /townhall`:** scanning a large
  work folder (such as a whole Desktop) calls `os.lstat` per file on Windows
  and can take ~100 s, so running it when loading `/townhall` would stall the
  page. Checking when the objective is submitted still fails before a lead
  spends quota drafting a plan or an attempt is refused at Check 3.
- **Defense in depth kept:** Check 3 (`PolicyExecutionBridge._evaluate_policy`),
  Check 4 (`before_start`) and Check 5 (`build_sandbox_run` /
  `sandbox_policy_docker_command`) still check hard links before mounting, in
  case one is added after the objective was created. Repositories are not
  scanned at creation time because their attempts run from a fresh git worktree
  and staged copies.

## Settling an interrupted attempt (GN-96, 2026-12-02)

When a restart cuts a run that may already have had an effect outside Huo — a
legacy PR job that could have pushed, or a launched writer in a work folder —
`reconcile_task` marks the host attempt `unresolved`: no outcome, so Town Hall
still sees it in flight, and it keeps holding its quota reservation and its
write scope (Check 3 counts `unresolved` like `queued` and `running`). Only the
owner can look at the folder or at GitHub, so Huo never settles it on its own.

The objective page shows each such attempt in its own card, before the live
part, with what to check, built only from the host's records: the work folder
and the write grants of the task, or the repository, branch and a GitHub
pull-request search for a job that may have pushed, plus a link to the queue
task's log. The owner picks one outcome, may add a note, ticks "I checked" and
submits (`POST /townhall/orchestrations/{id}/settle`, CSRF-checked like every
decision):

| Outcome | What follows |
| --- | --- |
| succeeded | The task is accepted on the owner's word. `HostEvidenceReview` reads the owner's settlement from the host record and records a verdict by `owner` that cites the decision and says the host holds no evidence of its own; no colleague is asked. |
| failed | Nothing usable was left (or the owner removed it). The coordinator may retry within the mandate's attempt limit. |
| cancelled | The task ends with no retry. |

`PolicyExecutionBridge.settle_unresolved` writes the outcome in one SQLite
transaction, only if the row is still `unresolved` (a second answer is refused),
and stores who decided, when, the decision ID and the note in
`owner_settlement_json`. Usage stays unknown, so the journal charges the whole
reservation: the worker did start. The journal also gets a NOTE with the
decision, and the coordinator settles the attempt as usual on its next pass. A
Stop that was waiting for the attempt then finishes.

| Alternative | Why not |
| --- | --- |
| Run the normal evidence review on an owner "succeeded" | An interrupted run has no host evidence, so the review would always reject it and the coordinator would retry the very work the owner just kept. |
| Write the owner's verdict to the journal from the page | A crash between settling the host and writing the note would leave a success with no verdict; reading it from the durable host record gives the same verdict after a restart. |
| Settle automatically after a timeout | Huo cannot see GitHub or know whether half-written files are wanted; a guess either loses work or repeats a push. |

## All-or-nothing publication and deletion evidence (HU-09, 2026-12-02)

Closes findings 1 and 2 of the [HU-04 recheck](https://github.com/Marcobm1/townhall/blob/main/docs/hu-04-audit.md#findings-that-block-hu-05).
Finding 3 (provider network allowlist, turn caps, combined quota) is HU-10, below.

**The problem.** Publishing two files was two separate atomic replacements. An
I/O error on the second one left the first one published and the task
`failed`, so the coordinator could retry over a half-changed folder.

**A journal per publication** (`attempt_workspace.publish`). Before the first
change, the host writes `<data>/publications/pub-*/journal.json` (flushed to
disk) with every path and its SHA-256 before and after, plus a backup copy of
each file it will overwrite or delete. Then it changes the files one by one,
re-checking each one still holds what was staged. Then:

| What happens | Folder | Host attempt |
| --- | --- | --- |
| Every change lands | Published; the journal is deleted | Settled as the run ends (Check 6, review) |
| An I/O error part-way, undo works | Every path back to its earlier bytes | `failed`: a retry starts from the restored folder |
| An I/O error part-way, undo also fails | Some files may hold the new version | `unresolved`: no settlement, write scope blocked, journal kept |
| Baton stops mid-publication | Unknown until the restart | Startup undoes it from the journal, then `failed` (or `unresolved`) |

The undo restores a path only while it still holds exactly what the publication
wrote. For example, if the owner fixes `a.md` by hand after a cut publication,
the restart leaves their `a.md` alone, names it, and the attempt stays
`unresolved` (to settle by hand, GN-96). An unavailable folder restores nothing:
a missing file on an unplugged drive proves nothing. In a task worktree the
journal is just dropped, because the worktree is Baton's own and is discarded
without a commit.

**Deletion needs positive proof** (`HostEvidenceReader._absent`). A recorded
deletion used to pass whenever the file could not be read, including when the
whole folder was unavailable. Now the host must read the place first: for a
folder, list its root and walk the path without following links (`lstat`);
for a repository, find the recorded commit in the local clone and ask
`git ls-tree` for the path. Only "readable, and the path is not there" verifies
it. An unreadable folder, a missing commit, a link on the way or any read error
rejects the result as unresolvable evidence; a file that is still there is
contradictory evidence.

| Alternative | Why not |
| --- | --- |
| Roll forward after a restart (finish the publication) | The staging copy is gone, and the authority (Stop, revocation, expiry) may have changed since; undoing needs no authority. |
| Copy the whole folder aside and swap it in | Swapping a folder is not atomic on Windows either, and it would hide the owner's other files during the swap. |
| Keep the journal in SQLite | The backups are files anyway; one folder per publication keeps both together and the restart needs no schema change. |

## Provider network, turn caps and one quota admission (HU-10, 2026-12-02)

Closes finding 3 of the [HU-04 recheck](https://github.com/Marcobm1/townhall/blob/main/docs/hu-04-audit.md#findings-that-block-hu-05)
in code. The live part (a real Docker sandbox) is `baton egress-check`, which
Marco runs; the write lock stays on.

**An egress route per turn** (`baton/egress.py`, `baton/egress_proxy.py`).
Before, "provider" mode used Docker's default network (the whole internet) and
"none" (`--network=none`) left a remote CLI unable to reach its own API. Now
every worker attempt and every colleague turn gets:

1. its own Docker network created with `--internal`: no route out of the
   computer, not even to the host;
2. a proxy container on that network *and* on Docker's default bridge, started
   from the same sandbox image (`python3 -I -c <egress_proxy.py>`, read-only
   root, no capabilities). It only tunnels `CONNECT host:443`, and only to the
   allowlist; a listed name that resolves to a private address is refused too.
   Each decision is a JSON line in `docker logs`;
3. the turn's container on the internal network only, with `HTTPS_PROXY`
   pointing at the proxy.

A CLI that ignores `HTTPS_PROXY` cannot connect at all, so the limit does not
depend on the CLI. The allowlist is the provider's API hosts
(`PROVIDER_EGRESS_HOSTS`, or `BATON_EGRESS_HOSTS_<AGENT>` in `.env`) plus the
hosts the task's `network_fetch` capabilities name; the host itself and IP
literals are never allowed. No route, no launch: `provider` mode without a
route raises, and a route that fails to open fails the attempt before any
worker starts. The route is removed when the run ends; leftovers from a crash
(label `baton.egress=1`) are removed on the next use. Docker 26 or later is
needed so the internal network's DNS does not resolve outside names.

For example, a Claude Code worker whose task grants `network_fetch
docs.python.org` can open `api.anthropic.com` and `docs.python.org`;
`CONNECT example.com:443` gets `403`, and a direct connection to `1.1.1.1`
has no route.

**Turn caps that the CLI enforces.** Claude Code gets `--max-turns` (the
mandate's cap for workers, 3 for colleagues) and OpenCode gets its agent's
`steps`. Codex (`codex exec`) and Gemini (`agy -p`) have no turn limit, so
`TURN_CAP_ENFORCEMENT` refuses them as workers (Check 3/4) and as colleagues,
with a reason that says so. Since [GN-101](#host-counted-codex-turns-gn-101-2026-12-03)
Baton counts Codex's turns itself; Gemini is still refused.

**One quota admission.** A colleague turn now holds its quote
(`BATON_ORCHESTRATION_QUOTA_PER_TURN` × 3) from admission until it ends
(`PolicyExecutionBridge.admit_colleague`). Workers and colleagues use the same
rule: quota left − floor − every queued, running or unresolved worker
reservation − every colleague hold in flight must cover the new amount. With
29 % left, a 25 % floor and a worker holding 4 %, a colleague turn (3 %) is now
refused; before, it passed because 29 > 25. Holds live in memory: a restart
ends the turns that held them.

### Pilot profile (proposed, for Marco to confirm)

| Setting | Value |
| --- | --- |
| Providers | Claude Code, OpenCode and (since GN-101, host-counted) Codex, as workers and colleagues; a reviewer must be another one. Gemini refused (no turn cap; also GN-66). |
| Network | Allowlist route per turn; default hosts above, checked with `baton egress-check claude-code` and `baton egress-check opencode`. |
| Turn caps | Mandate cap for workers (form default 30, at most 200); 3 per colleague turn. |
| Time caps | Mandate `max_seconds_per_attempt`, never above the runner timeout. |
| Quota | Floor 25 %, 1 % per turn (first estimates); a 30-turn worker reserves 30 %, so with the default floor it needs 55 % left. |
| Writes | `BATON_ORCHESTRATION_WRITES=0` until the HU-04 recheck passes on the live sandbox. |

**Evidence.** `baton egress-check <agent>` opens a real route, runs a probe
container on it and saves `<data>/egress-checks/<agent>-<time>.json`: each
allowed host must answer `200` through the proxy, `example.com` must get
`403`, direct connections to `1.1.1.1:443` and `8.8.8.8:53` must fail, and the
outside DNS lookup must fail. It opens TCP tunnels only: no request, no
credentials. Hermetic tests cover the rest (`tests/test_hu10_limits.py`).

| Alternative | Why not |
| --- | --- |
| `iptables` rules inside the container | Needs `NET_ADMIN`, which the sandbox drops on purpose; a CLI with that capability could undo the rules. |
| Restrict DNS only (`--dns`, `--add-host`) | A CLI or a tool can connect to an IP address directly. |
| One shared proxy and network per provider | Two attempts on the same internal network could talk to each other; a route per turn keeps them apart. |
| Host-side turn counting for Codex now | Needs parsing `codex exec --json` for workers and a different colleague adapter; refusing is safe until then. (Done in GN-101.) |
| Keep `--network=none` for tasks without `network_fetch` | The remote CLI could not reach its own API, so no worker could answer. |

## OpenCode Go quota admission (HU-12, 2026-12-03)

The [HU-11 recheck](https://github.com/Marcobm1/townhall/blob/main/docs/hu-11-recheck.md#reproducing-the-remaining-blocker)
found that the app's quota callback skipped OpenCode even when the quota source
reported an eligible window. The callback now maps `opencode` to the OpenCode Go
provider in `quotas.all_windows` and uses its `5h` reading. The worker and
colleague admission checks keep using the same callback and reservation ledger.
A missing five-hour reading blocks admission even if the weekly reading exists.

`python -m pytest -q tests/test_hu12_app_admission.py` exercises the real
`create_app` quota wiring with synthetic quota windows and sandbox readiness.
It covers a known window, a missing window, quota below the floor, and quota
above the floor that is too small for the turn. At 31% left and a 25% floor,
either a 3% colleague hold or a 4% worker reservation fits by itself. Each
blocks the other while held. A read-only objective also admits a Claude Code
worker and accepts its report after review by an explicit OpenCode Go model
through the contained colleague adapter with a simulated reply.
All six cases passed on Windows. The full suite reported 800 passed, 37 skipped,
and two task-map keyboard focus failures. Both passed on a `pytest --lf` rerun.

The pilot keeps `BATON_ORCHESTRATION_WRITES=0`. The
[HU-13 recheck](https://github.com/Marcobm1/townhall/blob/main/STATUS.md#huo-execution-repo-and-non-repo-hu)
covers the intended host's live configuration and the evidence for its per-turn
quota estimate and floor.

## Five-hour reading freshness (HU-14, 2026-12-03)

Worker and colleague admission both require a five-hour reading at most 15
minutes old whose reported reset has not passed. After a reset, the Quotas
page displays 100% free, but only a new observation can tell admission how
much of the new window is available. The dashboard refreshes about every
five minutes. A 15-minute limit tolerates delayed refreshes while bounding how
long spending outside Baton can go unnoticed. A longer outage pauses admission
even when the provider might still have enough quota.

The two [HU-13 probes](https://github.com/Marcobm1/townhall/blob/main/docs/hu-13-recheck.md)
are covered by `tests/test_hu12_app_admission.py`. The app probe checks fresh,
missing, below-floor and underfunded windows. The file probe feeds the production
readers temporary Claude and Go snapshots. At 30% left, both roles qualify
with a fresh snapshot and are refused with a four-hour-old one. A reset also
blocks both roles even if the snapshot is only a minute old, as well as in
the original 179-hour case. These checks run with pilot writes locked.

## A stale reading says "stale" and can be refreshed (GN-126, 2026-12-04)

In the HU-05 pilot, admission refused a Claude reading 26 minutes old with
"unknown or below the floor of 25%", which sent the owner looking for a quota
problem that did not exist. The reading was only older than the HU-14 limit.

- **Four reasons, four messages** (`PolicyExecutionBridge.quota_denial_text`):
  *stale* ("26 min old, limit 15 min. Refresh it and try again"), *reset* (the
  reading predates its window's reset), *unknown* (no reading at all) and
  *below the floor* ("20% left"). Workers and colleagues use the same text.
  `web.py` supplies the probe (`quota_staleness`) from the same Quotas
  readings that `quota_left` uses, so both always agree.
- **Refresh now.** When Claude Code or Codex has a stale or reset reading, the
  objective page shows a card with one button per provider. It is a POST
  (`/townhall/orchestrations/{id}/quota-refresh`) that checks the CSRF token and
  origin and runs `ping.refresh()`, the function `baton ping claude|codex` also
  calls. It spends a little quota, so each provider can be refreshed once a
  minute and never twice at the same time (in memory; lost on restart).
- **Then admission is checked again** (`colleague_denial`) and the result is
  shown at the top of the page: "admission passes now, run the step again", or
  the reason it still refuses. Baton does not restart the step by itself: the
  owner decides.
- Gemini and OpenCode have no button: Baton cannot ask them for a reading
  (OpenCode Go refreshes itself).

Tests: `tests/test_gn126_refresh_stale.py` (fake refresh, no CLI runs).

## Host-counted Codex turns (GN-101, 2026-12-03)

`codex exec` has no `--max-turns`, so HU-10 refused Codex. Now Baton holds it
to the same cap from the outside (`baton/codex_turns.py`):

1. Codex runs with `--json`: one JSON event per line on stdout, for example
   `{"type":"item.started","item":{"id":"item_3","type":"command_execution",...}}`.
2. `CodexTurnCounter` counts one turn per tool item (`command_execution`,
   `file_change`, `mcp_tool_call`, `web_search`) and per `agent_message`, the
   first time each item id appears; `reasoning`, `todo_list`, `error` and
   lines that are not JSON do not count. Tools count when they *start*, so a
   command past the cap is stopped while it runs.
3. The run may use `cap` turns. The item that would be turn `cap + 1` stops
   the container (`docker rm -f`) and kills the docker client, as `claude
   --max-turns` refuses that turn. The attempt fails with "went past its turn
   cap"; its staged files are never published.
4. The report is the text of the last `agent_message`. In JSON mode the
   answer's line breaks are escaped, so the `BATON_SUMMARY_BEGIN`/`_END`
   markers are searched in the decoded text, not in the raw log.

**Workers.** `build_sandbox_run` adds `--json` and a counter to the
`SandboxRunSpec`. The runner keeps writing the output to the task log; a
`LogFollower` thread reads the log as it grows (every 0.1 s), feeds the
counter and stops the container at the cap. The log ends with
`== Turns counted by Baton: N of cap`.

**Colleagues.** Town Hall's `CodexCLIAdapter` waits for the process to end,
so a Codex colleague turn no longer goes through it: `ContainedColleagueAdapter`
runs the same read-only `codex exec` with `--json` in the same sandbox,
reads stdout line by line (`run_counted`), stops at `COLLEAGUE_MAX_TURNS` (3)
and answers with the last agent message. Cancel and timeout also stop the
container.

A turn counted this way is never lower than Claude's count for the same work
(one Claude reply can carry a message *and* a tool call; Codex reports them
as two items), so the cap is at least as strict and the quota quote
(per-turn quote × cap) still covers the run.

| Alternative | Why not |
| --- | --- |
| Count `turn.started` events | One `codex exec` is one turn in that sense, however many commands it runs. |
| Read stdout through a pipe for workers too | The runner's log, cancel and timeout handling all assume the output goes to the log file; following the file changes nothing else. |
| Parse the plain-text output | It has no stable item boundaries; JSON events have ids. |
| Keep refusing Codex | Safe, but Marco wants Codex to work and review in orchestration. |

Verified hermetically (`tests/test_gn101_codex_turns.py`): a fake process
prints a `codex exec --json` stream that stays under the cap (done, report
from the last message) or crosses it and then hangs for 60 s (stopped within
seconds, container stopped, nothing published), for workers and colleagues.
A live run with the real CLI is still to do (Docker was down on 2026-12-03).

## What the HU-05 pilot found in the sandbox (2026-12-04)

The first write pilot (objective A in `marcobm1/pilot-sandbox`) reached the worker
and stopped on three gaps, all fixed here or switched off:

- **OpenCode is off in orchestration.** Every orchestration turn (lead, reviewer
  and worker) runs in the Docker sandbox (HU-08). Claude Code and Codex have a
  sign-in volume there; the OpenCode image starts with no credentials and the
  policy sandbox gives it no local-model provider, so every model ended with
  "Model unavailable". `_default_automation_allowed("opencode")` is now `False`,
  so Huo no longer recommends or offers it. Turning it back on needs a decision
  on how a Go credential (or a local-model route) enters the sandbox: options
  compared in [opencode-orchestration.md](opencode-orchestration.md) (GN-128).
  **Turned back on in GN-135 (2026-12-07)** with its own sign-in volume and only
  OpenCode Go models: see [opencode-orchestration.md](opencode-orchestration.md#on-for-every-role-gn-135-2026-12-07).
- **No `.pyc` or pytest cache.** Running Python in a granted folder wrote
  `__pycache__/*.pyc`; the write-scope check reported it as a write outside the
  grant and paused the workflow (the control worked, the write was noise).
  Workers now run with `PYTHONDONTWRITEBYTECODE=1` and
  `PYTEST_ADDOPTS=-p no:cacheprovider` (`PYTHON_QUIET_ENV`). Claude Code did
  not pass that to its own commands, so the second pilot run paused the same
  way; since then the runner also calls `attempt_workspace.discard_python_caches`
  before the check. It deletes a new `__pycache__` folder only if every file in
  it is a `.pyc`, and a new `.pytest_cache` folder, never one with a link or a
  staged file, and logs how many files it removed. Anything else outside the
  grant still pauses the workflow.
- **`python -m pytest` inside the sandbox.** The agents image had neither a
  `python` command nor pytest, so a "unit-tests" check could not run.
  `docker/agents-sandbox.Dockerfile` adds `python-is-python3` and
  `python3-pytest`; rebuild the image on the host for it to take effect:
  `docker build -f docker/agents-sandbox.Dockerfile -t baton-agents-sandbox:latest .`

## A task that follows other tasks starts from their work (HU-05 pilot, 2026-12-04)

In a repository objective every managed task got its worktree from
`origin/<base>`. Managed tasks never push, so their commits live only on local
`baton/<job>` branches, and a task that depended on another never saw its work:
the pilot's "verify" task found no `is_palindrome`, and the reviewer rightly
rejected it. Now, when the bridge queues a repository task, it looks up the last
successful attempt of each prerequisite in `host_attempts` (a task stops
attempting once accepted, so that is the accepted one) and takes its commit; a
prerequisite that committed nothing passes on its own prerequisites' commits.
They travel in `start_from` as `commit:<sha>[,<sha>…]` (`task_store.prerequisite_start`).
The runner (`_prerequisite_ref`) checks each value is a full SHA that exists in
the clone and starts from the commit that contains all the others; if they went
separate ways it fails the attempt rather than drop one task's work (combining
parallel write tasks is not supported yet). Work folders need none of this:
accepted changes are published into the folder itself.

## Named checks run on the host (GN-129, 2026-12-04)

A plan's `run_check <name>` now runs on Huo. The owner maps names to fixed
argument lists per workspace in `~/.baton/named-checks.json`; a mandate or an
attempt naming a check the owner has not set up is refused. After the worker
and Check 6, `run_named_checks` runs each check in the staging copy inside a
container with `--network=none` and a read-only mount, within the owner's time
limit, and adds a `check` evidence entry (outcome, exit code, digest of the
stored record with the last 8 KB of output). `HostEvidenceReview` verifies the
record and rejects a failed, missing or stale check before any model is asked.
Design, format and limits: [named-checks.md](named-checks.md).

## A refused plan goes back to the lead once (GN-124, 2026-12-04)

Town Hall validates every plan the lead proposes and refuses a bad one with
`LeadOutputError` (HU-05 lost four rounds this way: `read` for an operation, a
bare-string artifact, a path as a check name, a criterion bound twice). Now
`_draft_plan` asks the lead once more, with the same objective, snapshots and
grants plus the refusal text. The refusal can echo the lead's own words, so it
travels as data: inside `<<<PLAN_REFUSAL>>>` markers it cannot close, at the top
of the context that Town Hall fences as untrusted, cut to 2000 characters.
Validation never relaxes; only the prompt changes. The journal records both
attempts: a note (`plan_refused`, `attempt: 1`) for the first refusal, then the
installed plan or a second note that is also a `plan_error`, which the page
shows next to "Ask the lead for a plan again" (a new round with its own single
retry). Huo does not retry a provider failure (CLI down, timeout: not the
plan's fault), nor once the objective moved on during the first turn (Stop, a
new lead, a plan already installed). One retry, not more: each one costs a lead
turn of quota, and a lead that repeats a slip after reading the refusal needs the
owner to look.

## The owner can ask for a new plan before the mandate (GN-125, 2026-12-04)

HU-05's plan v1 asked for `run_check ./`, Huo refused the mandate ("invalid named
check") and the only way out was stopping and registering the objective again.
Two changes:

- **The refusal stays.** When `register_mandate` (or the journal) refuses a
  mandate, `approve_mandate` writes a note (`mandate_refused`, with the plan
  revision) before raising. The page shows its text at the top of the "Approve the
  mandate" card, next to the grants it is about, until a new plan replaces it
  (the old flash message vanished on the next load). The JSON view has
  `mandate_refusal` and `actions.replan`.
- **"Ask the lead for a new plan"** (`POST .../new-plan`, owner only, CSRF and
  origin checked like every decision). Allowed only while the objective is
  `planning`, has a plan and has no mandate; otherwise it refuses. It runs the
  same read-only lead turn as the first plan, in the background, with the same
  single retry on a refusal (GN-124) and the same validation. The lead is told
  the owner did not approve the previous plan, which capabilities it asked for,
  and Huo's mandate refusal, quoted as data between `<<<MANDATE_REFUSAL>>>` markers.

**Why the journal sees an owner event.** Town Hall's coordinator installs only a
first plan, and its amendments need an active mandate. The journal itself accepts
an owner-authored `plan_installed` for the next revision before a mandate exists,
and still checks the lead, its epoch and `validate_plan`. So Huo appends that event
under the owner's name (the owner asked for it; `proposer_id` stays the lead) with
a reason that names both. The lead always answers "revision 1", so Huo rewrites it
as revision N+1 with parent N, and gives a fresh ID (`review-r2`) to every task whose
ID an earlier revision used: Town Hall refuses a changed task under an old ID, and
the lead cannot know which IDs are taken. A second plan can never replace one that
has a mandate: the button disappears, and the journal refuses it. While the lead
drafts, the approve card is hidden and `approve_mandate` refuses, so the owner can
not approve the plan that is about to be replaced.

Alternative not taken: let the lead propose through Town Hall's amendment path.
That needs an active mandate, which is exactly what is missing. Changing Town Hall
(a pinned dependency) would have been a bigger change for the same result.

## Verification

```bash
ruff check baton tests
pytest -q tests/test_workflow_bridge.py tests/test_orchestration.py tests/test_orchestration_settle.py tests/test_hu08_containment.py tests/test_hu09_publication.py tests/test_hu10_limits.py tests/test_gn101_codex_turns.py tests/test_gn129_named_checks.py tests/test_gn124_plan_retry.py tests/test_gn125_new_plan.py
pytest -q
```

All tests in `tests/test_workflow_bridge.py` are hermetic (no live Docker
daemon or signed-in CLIs required), verifying both repository worktree and
work-folder execution paths, grants, deduplication, cancellation, late-delivery
fencing, restart recovery, and the CH-07 single-owner fence.
