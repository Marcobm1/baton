# Team collaboration roadmap · Huo

Approved 2026-12-15. Track completion in [STATUS.md](../STATUS.md). The [companion roadmap](https://github.com/Marcobm1/townhall/blob/main/docs/team-roadmap.md) covers DV library tasks.

Town Hall owns read-only deliberation and workflow contracts. Huo owns presentation, authorization, the queue and execution. For cross-repository work verify the named DV dependency on main, pin its tested commit in Huo and check compatibility before enabling the feature. Never infer approval from a debate. Keep writes gated through HU-05 and HU-17. Use offline fixtures, preserve Stop and independent review, and do not launch live agents for these checks.

Record reproducible before/after timings. Initial targets on representative hardware are warm p95 under 300 ms for the module and 1,000-session list, 1 s for visible updates and 20 ms for idle checks. Require zero lost committed turns or duplicate effects on reconnect. Keep old data readable and allow rollback without erasing history.

## 0 · Reliability

### TC-01 · Reconcile active objectives beyond the history limit

Test 201 objectives with active work at both ends. Include paused and stopping states and isolate per-objective failures.

### TC-02 · Serialize live refreshes and keep the latest state

Delay overlapping responses and simulate end during refresh. Check monotonic sequence, retained edits and a final refresh.

### TC-03 · Show partial council results and retry synthesis

Integrate Town Hall DV-02 when available. Label fallback drafts, preserve dissent and test retry without replaying the debate.

### TC-04 · Restore checkpointed sessions after restart

Integrate DV-03, offer explicit recovery from the last safe round and prove no committed turn is lost or duplicated after restart.

### TC-05 · Publish terminal events only after saving

Hold terminal notifications until storage commits. Test delayed and failed saves, cancelled sessions and recovery without showing false success.

## 1 · Performance

### TC-06 · Measure load and paginate team histories

Measure warm p95 with 1,000 sessions. Query only the visible page and test reachability beyond eight objectives and thirty debates.

### TC-07 · Avoid full replay on idle streams

Integrate DV-05, share compatible updates and verify multiple tabs, last-event resume, terminal delivery and idle query counts.

### TC-08 · Append transcript updates incrementally

Render only new turns, preserve selection and scroll position, show unread counts and test long conversations with hidden tabs.

### TC-09 · Refresh lightweight status and model data

Skip schedules in status polling, cache provider availability with age and show errors. Test offline recovery and stale quota handling.

## 2 · User experience

### TC-10 · Separate Team, Town Hall and Orchestrator navigation

Add overview and deep links with redirects from previous anchors. Preserve drafts and verify keyboard navigation in both languages.

### TC-11 · Build the three-step council composer

Collect question, scoped context and desired output, then mode and team. Test manual setup, demo, back navigation and validation.

### TC-12 · Show provider cards and team selection reasons

Show eligibility, role, model, quota age, effort and observed timing. Verify unavailable models cannot be selected automatically.

### TC-13 · Render live debates as conversations

Show speaker, phase, round progress, Markdown and technical events separately. Check escaping, filters, copy and compact mode.

### TC-14 · Explain debate and synthesis time limits

Show reserved synthesis time, debate deadline and total bound for manual and scheduled runs. Verify with a fake clock.

### TC-15 · Add a live objective dashboard

Show active agents, budgets, progress, next decision and timeline from real events. Test paused, stopping and disconnected states.

### TC-16 · Make the dependency graph inspectable

Provide graph and list views with attempts, dependencies, blockers and evidence. Test narrow screens and long labels.

### TC-17 · Add searchable decision and execution history

Filter by project, agent, date and result. Test pagination, missing records and links from decisions to tasks.

### TC-18 · Verify mobile and accessible team flows

Test at 390 and 1440 px, keyboard, reduced motion, focus retention and ES/EN. Record timings and screenshots.

## 3 · Deliberation

### TC-19 · Offer eight modes and reusable teams

Integrate DV-06 and DV-07 alongside Council and Open floor. Save roles and templates. Test model substitutions and unavailable providers.

### TC-20 · Let owners contribute during debates

Connect DV-08 to directed questions, new context, removal, extra rounds and early synthesis. Test stale input and budget refusal.

### TC-21 · Trace conclusions to participant turns

Connect DV-09 to stance tables, evidence, dissent and stall warnings. Test missing votes, unsupported claims and superseded decisions.

### TC-22 · Turn selected actions into reviewed drafts

Preview task, batch, map, objective and decision drafts. Support linked follow-ups and Markdown, JSON and PDF exports. Test cancellation and deduplication.

## 4 · Orchestration

### TC-23 · Draft objectives from plain language

Prepare editable scope, constraints, deliverables and criteria. Retain manual entry. Test ambiguity and zero dispatch before confirmation.

### TC-24 · Check execution readiness before planning

Show workspace, sandbox, independent reviewer, provider eligibility, quota age, permissions and registered checks. Test blocked combinations.

### TC-25 · Present mandate profiles and scope

Explain read-only, supervised, controlled and custom limits. Test that presets cannot broaden host policy and always require valid consent.

### TC-26 · Edit and compare objective plans

Integrate DV-10. Edit tasks, owners and edges and compare scope, cost and retained work. Test cycle rejection and stale approvals.

### TC-27 · Explain failures and safe recovery options

Integrate DV-11. Show retry or escalation reason, bound loops and preserve uncertain results. Verify Stop preempts recovery.

### TC-28 · Generate criterion-level delivery reports

Link evidence, tests, files, reviewers, usage and unresolved risks to criteria and PRs. Verify missing evidence stays pending.

## 5 · Collaboration

### TC-29 · Connect council, simulation and candidate review

Integrate DV-12 to DV-15 after pilot gates. Test no-dispatch simulation, scoped referrals, separate workspaces, approval and independent final audit.

### TC-30 · Show team outcomes and opt-in learning notes

Integrate DV-16, show sample sizes and create editable Learn drafts explaining alternatives and exercises. Test privacy and explicit export.

## Session recovery

A completed session can contain a fallback or missing voices. The detail page and task draft flag partial output. Retrying calls only the original moderator with the existing transcript in an empty workspace. The form requires explicit approval and the current turn count. Huo rejects stale or overlapping submissions and keeps the original transcript until the new copy commits.

Each turn is checkpointed. Completion, cancellation and failure notifications follow the final database commit. If even the failure record cannot be saved, the live client shows a storage error. Repair storage before restarting. Startup marks the unfinished record interrupted and preserves committed turns. TC-04 offers manual continuation for sessions started with saved settings. The server checks the original directory against its current allowlist, preserves demo mode and holds the update gate while claiming the interrupted row. Only one submission for that interruption can win. Older sessions without settings remain readable.

Approval grants a fresh debate time window and synthesis timeout. Already committed turns, including guest votes and failures, are reused under the original ID. An in-flight call without a committed reply can be repeated. Remaining turns may see newer workspace contents. A saved synthesis needs no new call.

TC-08 streams committed debate replies, excluding votes and synthesis. The viewer de-duplicates against the initial HTML, draws each one as the chat would (TC-13), defers hidden-tab rendering and offers a result button when the reader is viewing earlier events or selecting text.

## History measurements

Local synthetic run on 2026-12-15 against Huo acc6bdd2 with Town Hall 035b2ee4 and the TC-06/07/09 branch with Town Hall 19402c31. Use the test app with local model stubs, no quota windows and a temporary SQLite store. Insert 1,000 running sessions (numeric IDs 0–999 in start order) and 30 registered objectives with 299 extra notes on one. Warm each operation five times, then time 40 sequential TestClient requests with perf_counter. The p95 is the 38th sorted sample. These exclude network and browser rendering.

| Operation | Median before → after (ms) | p95 before → after (ms) |
| --- | ---: | ---: |
| GET /townhall | 19.529 → 13.212 | 23.061 → 20.839 |
| Refresh two visible running sessions | 5.901 → 4.573 | 9.355 → 5.561 |

The UI now reads six sessions and eight objectives plus one lookahead each. The refresh comparison measures different payloads for the same UI need. The original full list with schedules returned 7,929 bytes. GET /api/townhall/status?ids=999,998 returned 46 bytes. The full API remains available. Results depend on local storage and scheduling.

For 300 events, median idle journal polling fell from 2.241 to 0.098 ms over 50 warm samples. Loading a one-event projection rose from 0.118 to 0.155 ms. Same-cursor tabs can share a read within 100 ms per process. Model discovery is cached for 30 seconds for display, while quota readings refresh independently.

## Team composer

Open /townhall#team for an overview, /townhall#council for the composer (also the default), or /townhall#orchestrator for objectives. Existing history, schedule and #orchestrations links still work. Switching views keeps the forms mounted. Text draft recovery uses the existing local draft policy. Desired output is appended to the question when submitted.

Suggestions run only on request, fill empty slots and never start a session. They use distinct installed providers with models and fresh remaining quota above 5%, sorted by remaining percentage. The first listed model is a starting point, not a quality ranking. Manual choices remain editable. Effort levels are catalog capabilities. Timing shows the latest successful positive duration by model ID among the most recent 100 turns. Historical turns may include demos.
