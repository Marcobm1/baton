# HF-38 | Machines and tools

[Client #35](https://github.com/Marcobm1/huo-client/pull/35) builds on
[Usage](usage.md). The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) pin the same revision.
Studio is a simulation. All identifiers, metrics, events, versions, paths
and sizes are examples. No host process, log, device key, file, shell,
external server or live updater is connected.

## Try it

Open Machines from the Huo menu or use Quick switch. The arrow keys move
between sections. Enter opens the focused section. F6 changes focus areas.

1. In Processes (`#machines`), compare the last 15 minutes with the full
   hour. Expand View values for the same readings in a table. CPU uses
   the average for each interval, with the peak available in the table.
   The two disk series show MB read and written in each interval.
2. Collapse Huo and search for PID 614. Inspect Indexer. Press Escape at
   the confirmation, check that the process is still there, then stop it.
   Clear the filter. Inspect Huo to see why it cannot be stopped.
3. In Diagnostics (`#machines/logs`), filter by warning, then clear the
   filter and search for Indexer. Expand an entry to see its source.
4. In Tools (`#machines/tools` or `#tools`), switch off file search.
   Commands are unavailable and the sample file reader is required.
   In MCP (`#machines/mcp`), expand Permissions before enabling the
   local catalog. It starts disabled. The remote connection stays blocked.
5. In Storage (`#machines/storage`), review the folder and the 128 MB
   of previews. Confirm cleanup. Available space rises from 128 to
   256 MB. Projects, worktrees, sessions and keys remain untouched.
6. In Updates (`#machines/updates`), review the sample version, channel
   and check result. The host still controls automatic updates.

## Reuse and review

The fork reads five more files from the pinned upstream revision. It
compiles the diagnostics grid, table, process cells, tree traversal,
resource chart and scaling functions, tool layout, disabled control,
server label and cleanup details. The original host calls are excluded.
The same section controls used by Settings handle keyboard navigation.
The process table reflows inside the available pane. The chart has a
text alternative for touch, keyboard and forced colors.

The portable session resets on reload. The signed rehearsal requires
`machines=True` in [the fixture](../../tests/hf22_server.py). A missing
grant leaves Machines unavailable and sends no requests. The only route
is `POST /pilot/api/machines` in [the rehearsal](../../tests/hf38_fixture.py).
Every request, including reads, must pass the origin, CSRF, release,
build, session and full-access checks. The server validates exact fields
and applies changes under a lock. A request can name only one of six
operations. Paths, PIDs, addresses and commands are never accepted.

Preparation returns a random single-use ticket for the current session,
operation and revision. It expires after 60 seconds. A new preparation
replaces that session's earlier ticket. Cancel consumes it without
changing data. Confirmation changes one field and advances the revision.
Other tabs receive an invalidation and read again. Reads never return
tickets. Retry reads the latest state without repeating the action.

## Verification

- The build checked source hashes, retained components and dependency
  notices. All 395 Node tests passed.
- The general suite passed 5,001 tests with 703 skipped. Ruff and the
  project status check passed.
- The [14 contract cases](../../tests/test_hf38_contract.py) and
  [10 browser cases](../../tests/hf38_browser.py) passed, including
  conflicting confirmations, stale tabs, expiry, cancellation and access loss.
- The first parallel run caught a focus race in the earlier sidebar test.
  Closing Details restores the composer after the sheet disappears. The
  test now waits for that handoff before focusing the separator and pressing
  Home. All 49 frame, inspector and machine cases passed together. The
  full rerun passed all 753 pilot cases.
- Reviewed both themes at 390 and 1440 px, keyboard, touch and large
  text in forced colors at 320, 820 and 1920 px. Added regression checks
  for missing chart colors, collapsed storage bars and a wrapping column
  header. The local gallery compares eight earlier menu and Settings
  captures with 125 new views, including 44 with the optional Huo palette.
  Full visual parity remains unverified.

HF-39 covers the Windows wrapper. Desktop builds stay in GitHub Actions.
The existing app and its update policy stay in place.
