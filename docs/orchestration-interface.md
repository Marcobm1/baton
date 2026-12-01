# Orchestration interface in Town Hall (HU-03, 2026-12-01)

The **Orchestration** card on `/townhall` lets the owner give colleagues an
objective and follow it to the end on one page, `/townhall/orchestrations/{id}`.
It joins two existing pieces:

- the `ai-townhall` workflow journal and `WorkflowCoordinator` (append-only
  SQLite log in `<data_dir>/orchestration.sqlite3`; HU-02's
  `HostRunnerAdapter` + `HuoBridgeClient`), and
- Huo's `PolicyExecutionBridge` (HU-01), which runs each attempt as a normal
  queue task in the Docker sandbox and checks it against the host's own copy of
  the mandate.

Code: `baton/orchestration.py` (service), `baton/routes/orchestration.py`
(pages, API, SSE), `templates/orchestration*.html`, `static/orchestration.js`.

## Steps on the page

1. **Objective and workspace.** Goal, "done when" lines (the objective's
   criteria), optional constraints, and one workspace: a registered repository
   or a work folder from `BATON_WORK_FOLDERS`. The browser sends a key from
   Huo's own list, never a path.
2. **Lead recommendation and confirmation.** Huo recommends the first eligible
   colleague using only host signals (automation allowed, sandbox ready, quota
   left, cost unit). No model is called. Gemini is skipped while its automation
   is off (GN-66). If none is eligible, the page shows why and offers to try again.
   The owner confirms the recommended one or another eligible candidate.
3. **Plan.** The confirmed lead drafts plan revision 1 through
   `ReadOnlyLeadAdapter` (read-only CLI turn). A repository is read in a
   disposable worktree. A work folder is not a git repository, so the lead gets
   a bounded list of its file names instead. A failed draft is recorded in the
   journal and can be asked for again.
4. **Mandate approval.** The mandate grants exactly the capabilities the plan
   declares: no more, and no partial set. The owner picks the worker, who may
   lead later, limits (attempts, concurrency, turns, minutes, budget, validity)
   and whether each attempt needs their approval. Approval needs a ticked
   checkbox and the plan revision the page showed, so a stale approval is refused.
   Huo registers the mandate on the host first, then in the journal. If the
   journal refuses it, the host copy is revoked again.
5. **Live DAG and evidence.** Tasks are laid out by dependency depth, left to
   right on a wide screen and top to bottom on a phone, with arrows. Each task
   lists its capabilities and attempts: outcome, reason, usage, a link to the
   queue task, and the host's evidence (files with SHA-256, commit, PR).
6. **Handoffs, override, resume, Stop.** Agreed handoffs are listed with their
   epochs. The owner can override the lead (an eligible one from the mandate).
   The host's epoch fence moves with the journal after an override or an
   accepted handoff. **Stop** records the stop in the journal, revokes the host
   mandate (nothing new starts, queued jobs are cancelled), and then cancels
   what is still running.

Attempts are reconciled when a queue task ends (the runner's end-of-task hook),
after each owner decision, and once a minute from the background loop.

## Why these choices

- **Owner identity on the server.** Huo has one owner. Every decision is
  recorded as `owner` by the server behind the access key and CSRF check. The
  browser never says who is deciding.
- **One rendering path.** The live part is the same Jinja template, fetched
  again when the SSE stream reports a new journal event. The script swaps in
  server-escaped HTML and never builds markup from event text, so model output
  (plans, reasons) cannot become markup. When the available decisions change,
  the page reloads, unless the owner is typing; then it only says it changed.
- **SSE ids are journal sequences.** `Last-Event-ID` / `?after=` resume exactly.
  The stream sends `event: end` when the objective is closed, and a keepalive
  every 15 s.
- **Writes locked until HU-04.** Mandates whose plan writes, deletes, commits or
  opens a PR are refused until `BATON_ORCHESTRATION_WRITES=1`. Read-only
  objectives (reviews, research) work now, which is what the AI-03 pilot needs.
  Nothing is ever auto-merged (HU-01).
- **Acceptance uses the library's default reviewer** (accepts a succeeded
  attempt). Wiring AI-02's evidence-based reviewer is left for later.
- **Handoffs are started by colleagues.** The page shows them; it does not ask a
  lead to offer one. The owner's tool is override.

## Checks

`tests/test_orchestration.py` (hermetic: scripted lead, real policy bridge
with injected signals, the queue never starts an agent): full flow to
completion, auth, CSRF and origin on every POST, XSS in goal, criteria, plan,
task IDs and PR links, SSE ids, resume and end, writes lock, stale approvals,
per-attempt approval, override and Stop on the host, handoffs, work folders,
Spanish, and a phone/desktop browser test (Playwright; set
`PLAYWRIGHT_CHANNEL=msedge` if Chromium is not installed).

Auth, CSRF/origin and the phone/desktop browser test run for both a repository
and a work folder. A work folder also runs on its own from plan to Stop
(2026-12-01): its evidence is the files an attempt wrote (path and SHA-256),
never a branch, commit or pull request. A write outside the mandate (here, a
file named like an HTML tag) is refused by the host, the objective pauses for
the owner, the name shows as text, and the SSE stream ends once Stop closes it.
