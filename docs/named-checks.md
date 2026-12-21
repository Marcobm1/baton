# Named checks: the host runs a plan's `run_check` (GN-129, 2026-12-04)

## Why

In the HU-05 pilot, objective A could not finish. The verify task's worker wrote
"python -m pytest -q passes" in its report, but nothing on Huo ever ran that
command, so the reviewer (Town Hall AI-02, which accepts only evidence the host
resolved itself) rightly refused it
([report](https://github.com/Marcobm1/townhall/blob/main/docs/hu-05-pilot-report.md)).
A worker's word that tests pass is not evidence. A test run the host started,
on the files it is about to publish, is.

Town Hall already has the pieces: a plan may ask for `run_check <name>`
(the scope is a check *name* such as `unit-tests`, never a path or a command),
and its host adapter turns `{"kind": "check", ...}` evidence entries into
`EvidenceKind.CHECK` items with an observed outcome (`pass`, `fail`, `error`).
What was missing is the Huo side: which command a name means, running it, and
recording the result.

## The owner's table: `named-checks.json`

The command behind a name is chosen by the owner, never by the plan or the
lead. It lives in Baton's data folder (`~/.baton/named-checks.json`, next to
`baton.sqlite3`), which no sandbox ever mounts:

```json
{
  "version": 1,
  "workspaces": {
    "Marcobm1/pilot-sandbox": {
      "unit-tests": {"command": ["python", "-m", "pytest", "-q"], "timeout_seconds": 300}
    },
    "folder:briefs": {
      "word-count": {"command": ["python", "tools/count_words.py"]}
    }
  }
}
```

- Keys under `workspaces` are what the orchestration page shows: `owner/repo`
  for a repository (compared without case, like GitHub), `folder:<slug>` for a
  work folder from `BATON_WORK_FOLDERS`.
- A check name uses Town Hall's rule: letters, digits, `-` or `_`, starting
  with a letter or digit.
- `command` is an argument list. It never goes through a shell (no `&&`,
  pipes or `$VAR`): to run several steps, put them in a script in the
  workspace and grant it to the task.
- `timeout_seconds` is optional (default 300, at most 3600).
- Huo reads the file each time it needs it, so an edit applies to the next
  mandate or attempt without a restart. A file that is not valid JSON or breaks
  these rules is refused as a whole (with the reason), and every `run_check`
  is then unknown: an error never quietly drops one check and keeps the rest.

**Alternatives considered.** An environment variable (`BATON_CHECKS`) would
need JSON inside `.env`, which is easy to break. A file inside the repository
(`.baton/checks.json`) would let a worker or a pull request change what "the
tests" mean. A settings page is nicer but is more work than the decision
needs; the file can get a page later without changing its format.

## Unknown names refuse at the mandate

- **Mandate.** `PolicyExecutionBridge.register_mandate` refuses a mandate that
  grants `run_check <name>` for a workspace where the owner has not set that
  name up (`Unknown named check 'unit-tests' for repository:…`). The page
  shows it as "Huo refused the mandate: …", and the mandate draft already lists
  each check with its command, or "not set up", before the owner approves.
- **Every attempt.** Check 3 (enqueue) and Check 4 (start) repeat the lookup,
  so removing a name from the file stops new attempts that need it.
- **The lead.** When it drafts the first plan, the lead's context lists the
  names set up for the workspace (with their commands) and says `run_check`
  may name only those; with none, it is told not to use `run_check`.

## Running the checks

After the worker ends and Check 6 accepts its changes, before anything is
published, the runner calls `PolicyExecutionBridge.run_named_checks` once per
`run_check` capability of the task, in plan order:

- **Where:** in the attempt's staging copy (HU-08), the exact files that will
  be published. The copy holds only the files the task's grants cover, so a
  check that needs `pyproject.toml` or `conftest.py` needs the plan to grant
  reading them.
- **How:** in a fresh Docker container from the agents sandbox image
  (`sandbox_check_docker_command`): `--network=none`, the staging copy mounted
  **read-only** (a check cannot change what is published), dropped Linux
  capabilities, `no-new-privileges`, PID and memory caps, no sign-in volume and
  no provider credentials, plus `PYTHONDONTWRITEBYTECODE=1` and
  `PYTEST_ADDOPTS=-p no:cacheprovider`.
- **Time limit:** the owner's `timeout_seconds`. When it passes, Huo stops the
  container and the outcome is `error`.
- **Cancel:** the check's container is the task's current container, so
  Cancel stops it like a worker.
- **Outcome:** exit code 0 is `pass`, any other exit code is `fail`; a timeout,
  a name that disappeared from the file or a container that could not start is
  `error`.

A failing check does not change the attempt's host outcome: the worker did its
run and Check 6 passed, so the changes are published as before. The check
result is evidence, and the reviewer decides (below).

## Evidence for the reviewer

For each check the host stores a small text record in
`attempt-checks/<hash of the attempt>/<hash of the name>.txt` under the data folder: name,
command, exit code, outcome, duration, output size and the **last 8 KB** of the
combined output. Its SHA-256 goes into the attempt's evidence:

```json
{"kind": "check", "check_name": "unit-tests", "locator": "check:unit-tests",
 "input_revision": "<commit SHA, or tree:<sha256> for a work folder>",
 "observed_outcome": "pass", "digest": "<sha256 of the record>",
 "exit_code": 0, "bytes": 412}
```

- `input_revision` says which content the check ran on. Huo first records a
  digest of the staging copy (`tree:<sha256>` over every path and file hash).
  For a repository, `attest_commit` then replaces it with the commit's SHA: the
  belt-and-braces step has just shown the commit holds exactly the published
  staging files. The reviewer's reader expects the recorded commit, so a check
  record that does not name it is **stale** and rejected.
- `HostEvidenceReview` (host stage, no model) resolves each check item from the
  stored record and verifies its digest. Town Hall's rules then apply: a
  `fail` or `error` outcome rejects the result before any model is asked, and a
  check the task declared with no host record is **missing evidence**.
- When every check passed, the AI-02 reviewer sees the records (with the
  output tail) as evidence it may cite, next to the files and the worker's
  report.

## Limits and what is left

- The check sees only the task's granted files and has no network: a check
  that installs packages or needs the whole repository will fail until the plan
  grants what it needs or the image already has it.
- One image for every check: the workers' `baton-agents-sandbox:latest`. It has `python` and pytest since the HU-05 fixes; other toolchains
  need a rebuilt image.
- Several checks of one task run one after another, not in parallel.
- Huo (like any local task with full permissions) can edit
  `named-checks.json`: it has the same trust level as `.env`.

## From the task page (TL-15, 2026-12-20)

The same table also gives the task page one button per check listed for the
task's repository ("Run unit-tests"), while the task is finished, its pull
request is still open and its worktree is still on this computer. It is
`baton/task_checks.py`; the plan is [t3code-review-4.md#tl-15](t3code-review-4.md#tl-15).

- **Only a name leaves the page.** `POST /tasks/<id>/checks` sends the form
  token and the check's name. The command and its time limit are read from
  `named-checks.json` at that moment; a name it does not list for that
  repository is refused (404) and nothing runs.
- **Where it runs.** In the check container (`sandbox_check_docker_command`:
  no network, the worktree mounted read-only) when Docker and the agents' image
  are ready; otherwise on this computer, in the worktree, as an argument list
  (never a shell) with the agents' environment (`ping.agent_env`: no Baton or
  GitHub secret). The section says which before the press and each result says
  where it ran. Running on this computer was approved with G7; it runs the
  branch's code with his user, so a check he lists should be one he would run
  himself.
- **The result stays with the task:** `task-checks/<task id>.json` in the data
  folder keeps the newest result of each check (outcome, exit code, seconds,
  output size and its last 8 KB). It is shown after the worktree is gone too.
- One check at a time per task. It runs in the background; while it runs the
  page reloads every 5 seconds and the buttons are disabled. A restart forgets a
  run in progress (no result is written).

## From a chat goal (AO-13, 2026-12-21)

A chat goal may end on one check listed for the chat's folder (its key is the
workspace key here: `owner/repo`, `folder:<slug>` or `scratch`). After each
turn it runs the same way as above (sandbox when ready, otherwise this
computer); exit code 0 ends the goal as met, and `GOAL-DONE` without a pass
ends it as "Claimed, not verified". Only the name leaves the page, and the file
is read again at each run. The result is shown on the goal card, not stored.
Details: [agents-plan.md#ao-13](agents-plan.md#ao-13).
