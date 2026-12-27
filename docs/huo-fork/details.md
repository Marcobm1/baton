# HF-10 | Adaptive details and child views

[Plan](../huo-fork.md) · [Client PR #7](https://github.com/Marcobm1/huo-client/pull/7) · [History previews](history.md) · [Browser tests](../../tests/hf10_browser.py)

The [pinned client](https://github.com/Marcobm1/huo-client/commit/fa84852f7cb23ee10dfcdb0a7ccb28342b292014) builds on client PR #6. Both entry points are read-only. The installed application, automatic updater, desktop builds and account sessions are unchanged.

## Try the offline sample

Open `Huo.html#chat` or choose Atlas → Layout and keyboard navigation. Type a draft, select a few letters and scroll up. Open Details from the header.

1. Expand **Show 3 more**. Pull request #44 has a failed check and #45 is pending. Open #45 to find the worker responsible. Back returns to the list. The history preview still stops at three.
2. Open **Changes** to see additions and deletions by worker. The totals cover this conversation only. Open a row or use **Open in panel** beside Lineage.
3. Switch between **Align the workspace** and **Review visual snapshots**. The first has a merged pull request. The second has a question awaiting approval and no pull request. Nothing in the sample can answer it.
4. Use the arrow keys, Home and End inside the tabs. Delete closes a tab. Maximise on desktop and press Escape to restore the panel. Collapse to return to the draft, then reopen the panel. Switching parent conversations clears the previous tabs.

## Shared source and boundaries

The fork verifies 69 inputs from the [MIT source](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7). The [details adapter](https://github.com/Marcobm1/huo-client/blob/fa84852f7cb23ee10dfcdb0a7ccb28342b292014/huo/details.mjs) retains the card layout, measurement rules, sections, controls, sheet, sizing and worker header. The [tab adapter](https://github.com/Marcobm1/huo-client/blob/fa84852f7cb23ee10dfcdb0a7ccb28342b292014/huo/tabs.mjs) retains the tab styles, wheel handling, overflow logic and close control. Huo owns tab selection, keyboard navigation, labels and data.

| Surface | Behaviour |
| --- | --- |
| Card | At the default scale it is 280 px wide with a 12 px outer gap and 32 px clearance from the conversation. Measured height selects full, compact or essential content. Expanded lists can scroll without forcing a density change. |
| Child | A 540 px pane shares the workspace when space permits. A narrow workspace, including one narrowed by history, uses a sheet. The card can disappear while a child is open. Collapse restores it only if it can sit beside the parent. |
| Reading | The chat stays mounted. A binary search finds the first visible message. Resizing preserves its offset, or keeps the reader at the bottom. The draft and selection belong to the parent. |
| Data | The [test host](../../tests/hf04_server.py) serves a lazy, same-origin GET at `/api/pilot-details/{thread_id}`. It uses Huo's `TaskStore.for_thread` and pending-question logic on a temporary database. All tasks, questions and check results are invented. The offline sample carries matching fixtures. |
| Isolation | The client checks parent identity, unique workers, matching pulls and totals. Changing the parent aborts the old request and drops its tabs. A failed read offers Retry. There is no provider request, GitHub lookup, filesystem action or approval endpoint. |

## Verification and limits

The [pilot workflow](../../.github/workflows/hf04.yml) pins the matching client commit. For a local run build the [offline sample](https://github.com/Marcobm1/huo-client/blob/fa84852f7cb23ee10dfcdb0a7ccb28342b292014/README.md#try-the-offline-sample), set `HF04_DIST` to its absolute `huo/dist` directory and set `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. Run the following in the Baton development environment.

```sh
python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf10_browser.py
```

Local verification covered TypeScript, bundle participation, 15 dependency notices and 23 Node checks. The general Windows suite passed 4,664 tests and skipped 703. The separate browser-enabled run passed 164 focused checks. Nine new Chromium cases cover both themes, keyboard, touch, resizing, the fourth pull request, cross-parent responses and offline operation. The local comparison has five states at 390 × 844, 1440 × 900 and 1920 × 1032 in both themes. Private references stay outside the repository.

Three regressions have explicit checks. A keyboard-opened tab cannot cover Back with a tooltip. At 984 px of available width, collapsing an inline worker must return to the draft without opening a modal. At 320 px with XL type the selected tab stays inside the space left by the scroll controls.

Full visual acceptance and physical device checks remain open. The cards show summaries and counts. Child transcripts, live decisions, full diffs and desktop actions are separate work. HF-11 covers the virtual timeline. HF-21 covers worker history and handoffs.
