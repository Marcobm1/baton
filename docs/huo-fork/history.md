# HF-08 | Conversation history and previews

[Plan](../huo-fork.md) · [Client PR #5](https://github.com/Marcobm1/huo-client/pull/5) · [Workspace frame](frame.md) · [Integration checks](../../tests/hf08_browser.py)

The [client revision](https://github.com/Marcobm1/huo-client/commit/94a46e25134542d954a183fa93fc12410a19f4ba) builds on client PR #4. The integration workflow pins this exact commit for review.

## Scope

The independent pilot uses the MIT-licensed web source at [d43d9ad1](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7). The running Huo app and its updater stay in place. The fork stack remains separate from the Baton integration. This is a read-only experiment.

- At the default scale the sidebar is 256px wide. The original height function gives a 78px three-line row or 36px compact row. The original token sizing helper splits the space between project, environment and branch. The current row, hover surface, sections and group headers use class strings from the original sidebar components.
- Project initials, pin, elapsed time, activity, branch or pull number and a provider mark accompany each conversation. The hover card includes the branch, model, last turn excerpt and up to three pull summaries. Missing branch data stays blank. The fixture knows one synthetic branch, as a running page normally learns about branches from a separate folder list. A production adapter still needs that join.
- The sidebar filter switches density, grouping, message count and multiple selection. Search filters loaded metadata immediately and looks for text in saved messages after 200 ms. Clearing or changing the query cancels the previous read. Settled and archived rows load on first use. A visible tab refreshes the list every 30 seconds. A failed refresh leaves the previous rows in place and shows a retry.
- Pin, settle, snooze for an hour, archive and restore are simulations. The most recent edit has Undo. Reloading discards edits, selection and drafts. Only compact mode adds a preference, a boolean in `huo-client:compact-rows:v1`. No new write endpoint, agent, account, or notification acknowledgement is involved.
- The server fixture registers the three production GET handlers for list, card and detail on loopback. A second database connection checks the data version throughout. Browser tests reject unexpected requests. The offline file uses fictional data and blocks all connections.

## Read-ahead budget

The original intent hook waits 150 ms. In Huo a mouse resting on a row reads only the card. The separate shared popup opens after 600 ms on a cold hover. Keyboard focus can open it immediately. Mobile uses the row menu. The trigger must actually move, so a stationary pointer during scrolling does not request the next row. Obsolete reads are cancelled and late responses cannot replace another preview.

Mouse button down starts a single transcript request. The click claims it within one second. A click without a preceding mouse press reads the same detail on selection. A hover never reads a transcript. Avoiding speculative full reads matters more than saving the entire round trip for a click that might never happen.

| Scripted Chromium case | Observed result |
| --- | --- |
| 40 rows, 50 ms each | Zero speculative requests and zero response bytes |
| Rest on one row | Card request at 150 ms, no popup at 599 ms, popup at 600 ms |
| Switch rows while an earlier response is held | First signal aborted, only the new result shown |
| Same two-message fixture, simulated 180 ms response and 80 ms press | One 1,009-byte transcript per case. First usable message 180 ms after activation without read-ahead, 100 ms after mouse release with read-ahead |

These are controlled clock measurements, not real network or device latency. The test compares byte counts for the same response and checks the first rendered message. It does not impose a speed threshold on CI hardware.

## Verification

Run the [pilot job](../../.github/workflows/hf04.yml) from the matching Baton branch. The client verifies 51 source inputs. TypeScript, the build graph, notices for 15 packages and ten Node tests passed locally. The integration suite checks list, detail, search, preview, offline behaviour and unchanged storage. The focused run passed 135 tests, including 65 Chromium cases. Of these, 22 exercise HF-08 in light and dark modes. A separate local comparison covers detailed rows, compact groups, previews and menus against the previous offline sample at 390 × 844, 1440 × 900 and 1920 × 1032.

The full local Windows suite with four workers passed 4,660 tests and skipped 703. The separate pilot run with browser checks required passed all 68 cases on the pinned build. Ruff and the status check passed. The Python runs reported dependency deprecation warnings.

The new adapter reuses the saved history format. The fork extracts the height and layout helpers, classes, intent hook, hover card and shared popup. It replaces the upstream subscription with a scoped read. The build keeps the original popup positioning and safe pointer corridor. A cold start cannot take the fast reopen path. Escape and window blur also cancel an opening that is still pending. Local path data supplies Codex, Claude Code, Gemini and OpenCode marks. The offline output includes the LobeHub licence.

## Next check

HF-09 covers commands and routes. Full visual sign-off requires matched reference captures at the same scale, theme and state. Native device testing, write support and migration remain outside this slice. No private captures or real conversation data are included.
