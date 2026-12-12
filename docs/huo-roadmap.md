# Huo workspace roadmap — 12 December 2026

Keep Grafito, FastAPI, Jinja and browser JavaScript. Work in small, testable changes.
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
