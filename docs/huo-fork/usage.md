# HF-37 | Usage, models and ranking

[Client #34](https://github.com/Marcobm1/huo-client/pull/34) builds on
[Settings and access](settings.md). The [pilot workflow](../../.github/workflows/hf04.yml)
and [package verifier](../../tests/hf22_package.py) pin the same revision.
The portable file and the signed-in rehearsal show a fixed set of example
reports for 18–31 December 2026. They never inspect a provider session,
a real usage log or a local model.

## Try it

1. Open Usage from the Huo menu or the command palette. The fragment
   `#usage` opens the same page as `#quotas`. Switch from seven to
   fourteen days, filter by provider and compare tokens with reported
   cost. Hover or tap the plot for the daily figures. Use Enter on Daily
   history to inspect the exact values with the keyboard.
2. Check the 5% remaining on the short Claude Code window in Spanish.
   Its weekly reset has passed and the next report is missing. The
   OpenCode example has an explicit new window. Gemini has no report.
   Reset dates use UTC. No countdown depends on the system clock.
3. In Models (`#models`), search for Ember. The sample inventory includes
   an available 7B model and an unloaded 32B model. Neither offers a
   provider price. The model defaults for new work remain in Settings.
4. Select seven days. Edit Astra's input and output prices to 10 USD per
   million tokens each. The 768,900 reported tokens give a 7.69 USD
   estimate. The reported cost stays at 3.11 USD. Remove the custom price
   to clear the estimate. A missing price stays distinct from a price of
   zero. The editor accepts a decimal comma or point and up to four
   decimal places.
5. In Ranking (`#ranking`), filter by delegation or task. Open a job,
   inspect the evidence and score fulfillment, correctness and readiness
   to use from 1 to 10. A high readiness score means little rework.
   Edit your comment and check that the agent's review stays unchanged.
   A job rated by one reviewer contributes only to that reviewer's mean.

## Display and calculations

The fork imports the upstream daily provider chart and share bar from
the pinned sources. The build checks their hashes and verifies the bundle
retains them, the existing quota bar and the table components. Huo supplies
the provider marks, theme tokens, translations, filters and reported series.
On narrow screens each model and its figures stay together, with labels
beside or above the values. The plot retains its screen reader table.

Costs are aggregated in integer cents. A provider with tokens but no
reported price, such as Orbit on OpenCode, contributes to the token
series only. The inventory calculates estimates separately for the selected
range. This pilot covers input and output rates only. Cache prices and
live billing are outside the sample. The quota pace marker remains undecided.

The [ranking rules](../ranking.md) apply to the scored sample jobs. Compute
each reviewer's mean of three criteria for each job, then the model mean.
For the combined column, average the two scores on each jointly rated job
before averaging those pairs. Sort by human score and then agent score.
The origin filter applies to both the table and the evidence list.
Missing reviews stay blank and do not produce inferred scores.

## Isolation and verification

The portable file holds edits in memory until reload. The signed-in
[rehearsal](../../tests/hf22_server.py) needs explicit `usage=True`.
The [fixture](../../tests/hf37_fixture.py) shares only the price and human
rating state between tabs. It checks full access, session, origin, POST
token, active release and server identity even for reads. It bounds JSON,
rejects duplicate keys and checks the revision under a lock. A second tab
must review new values before editing again. Refresh never resends a write.
The production routes, updater and key policies stay unchanged.

- The client build, source and notice checks and 381 Node tests passed.
- The general suite passed 4,987 tests with 703 skipped. Ruff and the
  project status check passed.
- All 729 pilot cases passed together, including 13 [contract cases](../../tests/test_hf37_contract.py) and
  12 [browser cases](../../tests/hf37_browser.py), including price resets,
  malformed inputs, concurrent edits, loss of access and disabled grants.
- Reviewed both themes at 390 and 1440 px, keyboard, touch and large text
  in forced colors at 320, 820 and 1920 px. The local gallery contains
  eight earlier views of Accounts and model defaults and 63 new images.
  These are comparisons between pilot versions. They do not establish
  pixel parity with every upstream screen.

HF-38 covers machines and tools. Keep real telemetry and deployment separate
from the rehearsal.
