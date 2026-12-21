# Huo workspace roadmap — 12 December 2026

Keep the Paper and Night themes, FastAPI, Jinja and browser JavaScript. Work in small, testable changes.
STATUS.md tracks the current handoff. This document keeps the broader plan.
Existing owner decisions about publication, agent permissions and live tests stand.

## 1. Faster lists and reliable attention

- Page task history in SQLite. Preserve Unicode search, counts, filters, queue order,
  checkpoints and PR links. Benchmark 100, 1,000 and 5,000 synthetic tasks.
- Read only current work and relevant latest results on Projects.
- Count the complete attention list. Keep urgent requests accessible and show deadlines.
- Track response sizes, server latency, memory, scroll and input responsiveness separately.

## 2. Live updates and frontend

- Share authenticated change notifications across tabs where supported. Invalidate only
  affected regions. Reconcile after reconnect and retain polling as a fallback.
- Back off idle model and machine checks. Pause background work on hidden pages.
- Measure compressed assets, load expensive features on demand, batch Markdown updates
  and test long conversations before virtualizing. Keep focus, scroll and unsent drafts.
- Target 70% fewer idle requests and under two seconds for local event delivery.

## 3. Daily workspace

- Keyboard and mobile search for pages, projects, tasks and later conversations.
  Support task IDs, agent shortcuts, recent items, favourites and typo tolerance.
- Combine attention sources without double counting. Keep timed approvals first.
  Sync seen and deferred items across devices with a clear privacy policy.
- Since-last-visit digest, optional daily report, project focus, cross-project timeline.
- Detail drawer, adjustable density, shortcuts, breadcrumbs and mobile quick actions.
  Test offline behaviour, reduced motion and keyboard access. Cache private data only by opt-in.

## 4. Chat and task execution

- Search, pin and branch messages. Add a conversation outline, reading view,
  attachments, comparisons and optional draft sync.
- Reviewable agent handoff with goal, decisions, changed files, branch/SHA, checks,
  failures and remaining work. Redact secrets and never transfer permissions.
- Task templates with acceptance criteria. Preview queue dependencies, capacity,
  scheduling and possible overlapping edits. Offer cause-specific retries after checking
  what already ran. Never repeat an irreversible operation silently.

## 5. Agent recommendations

Compare outcomes by specialty, sample size, corrections, duration and repository.
Explain suggestions with evidence, ranges and alternatives. Respect permissions and
let the owner choose. Forecast quota only from official usage reports. Show unknown
when stale or insufficient. Separate observed results from estimates.

## 6. Activity, health and oversight

Build a chronological execution view using available provider events. Mark gaps,
human decisions, checks and discrepancies between reports and observed changes.
Add machine and service health, productivity trends and read-only anomaly alerts
for loops, stalls, resource spikes and scope drift. Evaluate false positives before
any intervention. Minimize retention and keep research exports separate and opt-in.

## Release checks

Use disposable data, run tests, lint and status checks. Compare equivalent work and
record real timings. Targets are under 20 ms for a common history query at 5,000 rows,
under 100 ms to open search, no missing attention rows and no functional regressions.
These are goals, not measured promises. Verify on desktop and phone before release.

## First implementation · WS-01 to WS-03

Open search with Ctrl/Cmd + K or the magnifier. Jump to pages, project names,
task titles, agents and checklist IDs. Search uses the signed-in session and
returns navigation metadata only. Task history remains available for full filters.
The attention count covers all non-deferred rows. Show all expands the first
eight. Timed requests remain visible, with a countdown based on server time.

Projects and Tasks now request just the live region. An unchanged response
returns 304 after the first applied fragment. This saves response bytes and
DOM work but still polls and renders the fragment on the server. Local chat
backs off from 4 to 20 seconds after stable model checks. Loading models retain
the faster interval. Machine checks cannot overlap.

### Reproduce the measurements

Run `python -m scripts.benchmark_workspace` from the repository root.
These are warm medians in milliseconds over seven runs on disposable SQLite
databases. Each task has 1,000 characters of details and 1,500 of summary.
Both paths use the same database. History compares the previous Python
filtering with the new paginated query and checks that results match.
Overview compares full retrieval with the smaller set needed for the cards.

| Finished tasks | History before | History after | Search before | Search after | Overview before | Overview after |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 4.82 | 3.30 | 5.23 | 3.71 | 4.68 | 3.44 |
| 1,000 | 23.98 | 8.31 | 32.15 | 9.09 | 23.53 | 6.94 |
| 5,000 | 113.54 | 19.59 | 155.08 | 37.14 | 110.89 | 20.41 |

Search used the literal query `task 42`. These numbers exclude browser layout,
network latency, rendering and external APIs. Measure those separately in WS-04.
Search still scans bounded summary prefixes. The overview still ranks historical
rows. Profile mixed workloads and index write costs before further tuning.

### Verification

Run the regular suite and enable BATON_VISUAL_SMOKE=1 for
tests/test_workspace_speed.py and tests/test_live_updates_browser.py.
Check phone and desktop layouts, keyboard navigation, stale responses, approvals,
deferred rows, reconnects and queue reordering. No real task or provider is needed.

## 12 December 2026 · WS-04 through WS-06

### 2. Live updates

Projects and Tasks use one authenticated event stream per visible browser origin
where Web Locks and BroadcastChannel are supported. Other browsers can use one
stream per visible tab or the previous polling fallback. The stream carries only
ready, pulse and change names. Task writes update a SQLite marker in the same
transaction. Approvals are checked in memory. The stream checks both every
650 ms and verifies the session again. A pulse every 12 seconds keeps the
connection alive. After 27 seconds without a pulse, tabs resume polling.
Remote repository changes still need a hub refresh. A healthy connection
reconciles idle lists every four minutes and busy queues every 45 seconds.
Hidden pages release the lock. Editing, dragging and scrolling still defer swaps.

- On Chromium at 360 and 1280 px, a new completed task appeared in the second
  tab in 234 and 342 ms in one local run. These are samples, not percentiles.
- The idle browser test advances a controlled clock 492 seconds after warm-up.
  With identical data it counted 24 fetches with fallback polling and 3 with
  simulated healthy heartbeats. This excludes the stream, heartbeats, initial
  page and server-side revision checks. Tests also exercise real streams,
  transfer of the leader role and offline recovery.
- Approximate gzip sizes at level 9 on LF files were 925 bytes for the event
  client, 2,755 for daily.js and 1,331 for daily.css. The 375-byte loader imports
  the 3,662-byte chat review module only on demand. GZip middleware already covers
  larger assets. Machine checks slow from 5 to 20 seconds after one idle minute.
- Main chat rendering already batches by animation frame. The side conversation
  now does too. The review test uses 120 messages. Keep the existing DOM so
  browser find, selection and anchors keep working. No virtual scrolling yet.

### 3. Daily workspace

On Projects, expand the activity summary. The first visit shows today. Later
visits use a per-browser server timestamp, with today, seven days and timeline
options. Counts cover finished tasks with a finish timestamp. The drawer lists
up to 80 recent results and links to the run or a new task. Focus lasts for the
tab and filters the repository cards and activity, never the attention section.
Timed approvals stay first. Checkpoints, owner items and recent outcomes remain
actionable. View offers compact rows and the optional daily report on arrival.

Search pages, projects, task titles, agent names and conversation titles from
Ctrl/Cmd K or the mobile magnifier. Try @codex or > followed by a page name.
Approximate matches cover navigation and project names. Use Alt+F or the star
to save the highlighted result. Favourites and templates are explicit local
saves. Recent result titles and links require opt-in and are cleared on opt-out.
There is no offline copy of the entire workspace. The last visible data can
remain on screen while the tab reconnects.

Enable alert sync on each trusted device under View (HTTPS or localhost).
Only the current installation is shared. The database holds hashed item keys,
timestamps and seen/deferred choices. Expired records are pruned on access
after 30 days. Disabling sync stops sharing on that browser. The browser
retains its own local state. Read-only integration tokens gain no endpoints.

### 4. Conversation and task tools

Open the conversation menu and choose Explore and hand off. Search the loaded
messages, pin within this tab, compare two messages or read without tool events.
Use the existing fork, attachment and Continue in actions as usual. Handoff
creates an editable summary from the first user request, selected messages,
branch if present and latest reply. Check the commit, files, evidence and
remaining work before copying. Pattern redaction is best effort. It cannot
identify all sensitive information. Nothing is sent to another agent.

Draft transfer is explicit. Share from a saved conversation, then retrieve once
in the same thread on a second device. The current server process keeps plain
text in memory for up to ten minutes, with no attachments. Restarting clears it.
Use only trusted devices. Local composer draft storage still applies.

New task → Templates and queue preview appends acceptance criteria without
discarding existing instructions. Save custom text and optionally apply saved
agent, model and effort if available. Check the final choices before submitting.
The local queue preview shows occupied slots, existing order, scheduled starts,
predecessor IDs and possible overlaps by mentioned filename. It cannot predict
unmentioned edits or completion times. Existing quota, retry, conflict and
follow-up actions keep their normal confirmation paths. No automatic retries.

Run tests/test_workspace_daily.py with BATON_VISUAL_SMOKE=1 and Chromium for the
browser cases. Use a disposable profile for tests and never seed real drafts.

## WS-07 - Compare agents

Open Ranking or New task, then Compare agents. Choose the permission group,
repository and specialty. These filters never edit the task, run a provider,
change permissions or guarantee availability. Local repository tasks only.
Exclude inbox work, automatic fix rounds, incomplete times, cancellations,
cloud work and no-change runs. The outcome is done versus failed, not quality,
merge status or causation. The first matching title keyword group wins
(tests, docs, UI, fixes, other). A median rework rating uses only structured
review scores. Missing scores stay blank. Duration includes failed attempts.

Within each permission group freeze training immediately before the final
20% of starts, including ties in validation. Exclude overlapping work from
training. For each observed agent with prior data, compare its Laplace-smoothed
completion rate with a repository and specialty estimate shrunk toward that
rate with five prior observations. Brier is mean squared probability error.
This tests probability estimates, not the unobserved outcome of reassigning
work. The validation panel always covers the entire permission group.

A suggestion requires at least 20 scored cases, lower contextual error,
and at least two agents with five relevant observations each. The highest
lower Wilson bound must exceed the other eligible upper bounds (95%, rounded).
These are descriptive safeguards, not proof of superiority. The selected
sample determines the displayed rates. Review the alternatives manually.

Quota demand extrapolates mean use since window start to reset. Require
an official reading within 15 minutes, a known reset, positive use and
at least 10% elapsed in a five-hour or weekly window. Unknown otherwise.
No quota history is stored. Local models have no provider forecast.

## WS-08 - Execution health and task evidence

Machines > Execution health reads a snapshot of the existing machine, service
and alert state. Inspect Machines for resource alerts and background errors.
Compare two rolling seven-day windows by finish time. Durations use valid
start/end pairs among local done, failed and no-change runs. Counts measure
throughput, not quality. Active tasks use the last visible step or log update.
Missing times, over ten quiet minutes, or four consecutive identical steps
among the last 20 are reasons to inspect. Polling, long commands and quiet
providers can trigger these hints. No additional event log, export or action.

Open Timeline and evidence on a finished task. Step times have no date.
Preserve runner order across midnight. Show explicit attempt approvals and
owner resolutions only for matching policy key and queue ID. Never infer the
actor from merge status. No operator notes, decision IDs or additional raw
logs are copied. The review, structured checks and current PR checks are
separate. Missing CI is unknown. A zero-change claim alongside a recorded
nonempty Git diff calls for review, since a reviewer can add changes too.

To check scope, include a line such as 'Huo paths: src/, README.md' in the
task instructions. Use exact case-sensitive repository paths and trailing
slashes for directories, separated by commas. Multiple lines combine.
No globs. This is a review aid, never an access control. Git may abbreviate
renames or quote paths. The stored list can be truncated (normally 50 files).
Inspect the complete diff before drawing conclusions.

Smoke tests use BATON_VISUAL_SMOKE=1 with tests/test_evidence.py and
tests/test_oversight.py. Validate on a labelled sample before changing
thresholds or considering an intervention. No research export is enabled.

### WS-09 - Synthetic signal calibration

Run python -m scripts.benchmark_oversight. The 12 deliberately varied examples
gave 4 true positives, 4 true negatives, 2 false positives (normal polling and
a quiet compiler), and 2 misses (alternating steps and numbered retries).
This small fixture exercises limitations. It does not estimate field accuracy.
Keep the hints advisory. Do not treat a quiet run as a failure. WS-10 needs
independently labelled real examples before tuning or claiming accuracy.
