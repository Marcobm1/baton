# HF-34 | Scheduled tasks, chat reminders and workflows

The [client change](https://github.com/Marcobm1/huo-client/pull/31) builds on
[HF-33](town-hall.md). The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) identify the exact fork
commit. The portable sample owns its data in memory until reload. In the
authenticated rehearsal, open tabs share one in-memory store until that
rehearsal ends. The production scheduler and updater are unchanged.

## Try it

1. Choose **Scheduled** from Tasks, the Huo menu or the command palette.
   Pick a task model. Enter a name, instructions, cadence, zone, date
   and time. The preview gives the first UTC instant before saving.
   Run now records a manual attempt and leaves the next slot alone.
2. Open **Chat reminders** from the demo chat's details or the Huo
   menu. The link opens that chat without inserting text. Reminders
   default to once. Enter a draft, switch views and return. Confirm
   cancellation on an active reminder and advance the clock. Its history
   remains available and there are no further deliveries.
3. In **Workflows**, inspect the failed webhook delivery. Retry once.
   The original failure and the new attempt remain separate. Expand
   the completed run to see its steps. Use J and K to move among runs
   when a row has focus. Try scheduling the change review or project
   checks with sample input.
4. To reproduce a missed slot, start a fresh sample and schedule a daily
   task for 28 March 2026 at 09:30 in Madrid. Advance one hour. The clock
   now reads 09:00 UTC. The new task is 30 minutes late and marked missed.
   Atlas ran at 10:00 local time. Its next slot is 10:00 Madrid time on
   29 March, now 08:00 UTC because daylight saving started.

The routes are `#recurring`, `#reminders` and `#workflows`. Each has a
separate draft, filter and history. [Town Hall](town-hall.md) and
[Helpers](helpers.md) retain their own entry points. HX-129 remains an
owner decision. A single test clock advances **all three** HF-34 views.

## What is shared

The fork extracts the original step indicator and header classes from
[WorkflowRunFeed](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/workflows/WorkflowRunFeed.tsx)
alongside the existing automation row, run step list, filter and form
controls. The extraction runs against pinned sources during the build.
At narrow widths the editor moves below the history. New schedule focuses
the name and saving returns focus to the list. Date and time have separate
controls so enlarged text does not hide part of the date.

A schedule keeps its first local date, time and IANA zone. The pilot offers
Madrid, New York and UTC. JS uses Intl and Python uses ZoneInfo. Both reject
a missing or repeated first wall time and skip such slots on later daily or
weekly recurrences. The first instant must be in the next 365 days. The
clock starts at 08:00 UTC on 28 March 2026 and moves by 1 or 24 elapsed
hours per action. Following [Scheduled](../recurring-tasks.md), only the
newest due slot is recorded. The grace period is ten minutes, extended to
24 hours for a one-off chat message. A previous manual run does not change
this calculation.

## Boundaries

- Only the opt-in [rehearsal](../../tests/hf22_server.py) with
  `automations=True` supplies the grant and endpoint. The ordinary pilot
  retains its model defaults. No provider session, real chat message,
  webhook URL, command, secret, project file or scheduler is used.
- The [fixture](../../tests/hf34_fixture.py) checks the authenticated
  session, origin, CSRF token, release and server build. A lock serializes
  writes. A stale revision cannot overwrite another tab. The client
  refreshes after a conflict and leaves the draft for explicit resubmission.
  Cross-tab notifications only invalidate cached data.
- The store holds at most 16 schedules and 128 history records, including
  examples. An operation that would exceed either bound leaves the entire
  previous state intact. Cancellation is terminal. A failed webhook has
  one simulated retry and cannot be retried after cancellation.
- The two built-in workflows are demonstrations. The [live workflow
  editor](../workflows.md), arbitrary steps, real delivery, external
  triggers, machine recovery, weekly limits and custom weekday or interval
  rules still belong to the existing app. Live cutover remains open.

## Verification

[21 contract tests](../../tests/test_hf34_contract.py) exercise the guarded
route, strict types and fields, concurrent edits, DST changes, missed
slots, retries, cancellation and rollback at the limits. Client tests
exercise the same fixed clock, request validation, aborts, changed
builds, malformed responses and cross-tab refreshes.

[9 browser cases](../../tests/hf34_browser.py) cover keyboard and touch,
model identifiers, the three views, local drafts, the shared clock, two
signed-in tabs and a stale save. The visual matrix includes 390 and
1440 px in both themes and 320, 820 and 1920 px with large text and
forced colors. The 53 local images include four shots of HF-33 for
comparison. Image decoding, zoom, navigation and the local pilot link
were checked at both phone and desktop widths.

The client build and 334 Node tests passed. The general Python run passed
4,921 cases with 703 skips. The separate pilot run passed all 649 cases with browser
checks enabled. Ruff and the status check passed. The next pilot slice is Learn and Readings (HF-35).
