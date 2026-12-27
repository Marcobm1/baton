# HF-02 · Existing workspace baseline

[Migration plan](../huo-fork.md) · [Test and synthetic data](../../tests/test_hf02_baseline.py) · [Code comparison](sources.md)

Recorded on 2026-12-27 using the Huo interface after #597. This is the reference client. Measure the fork separately with matching fixtures before comparing performance.

## Replay

From a development checkout with Playwright Chromium already available, set `BATON_VISUAL_SMOKE=1` and run `python -m pytest -n0 -q -s tests/test_hf02_baseline.py`. The test uses a loopback server and a fresh temporary Huo data directory. No live Huo profile, repository checkout for the sample project, provider credentials or running agents are needed. In normal CI the test prints the samples. For local comparison set `HF02_OUTPUT` to an empty directory outside the checkout. The six cases write 42 screenshots and six JSON reports there. Keep them outside version control.

Spanish UI, default font size, UTC, reduced motion and system theme per context. Use Chromium with 390 × 844 touch, 1440 × 900 desktop and 1920 × 1032 desktop viewports in light and dark. Browser and fixture dates are fixed. The fixture uses the public course example, synthetic marks, model lists and quotas. A short fixture label replaces the temporary folder path. Only loopback requests are allowed. The normal client may mark viewed items in its temporary workspace. All other writes, account checks and agent launches are blocked. The read-only fork pilot must not write even a mark.

## What to compare

| State | Existing behaviour and difference to preserve or review |
| --- | --- |
| Frame | Forty threads. The selected chat has 40 user messages, 40 answers and four earlier worker results. At 1440px the 52px icon rail and 272px history occupy 324px together. The 736px transcript and composer start at x=392, with Details at x=1144 and 280px wide. The reference has a single 256px sidebar. Huo keeps a separate quota row and accessible mode control. This saved chat has no live Stop button. |
| History | Hover the worker conversation, then the active one. The second preview replaces the first and shows three of four linked PRs. The fourth remains visible on the row. The reference includes four links and host data. A touch device opens history as a drawer. No simulated hover. Escape dismisses both forms. |
| Model | Open the picker with an unsent draft and 5% remaining. The full Spanish reset time fits. The desktop provider rail, search and effort column are present. Huo displays four Gemini choices and the effort levels from its data. It has no reference speed footer. Touch uses a horizontal provider strip above the models and puts effort below. Focus lands on a button to keep the keyboard closed, and on the search field on desktop. Escape restores the chip and preserves the draft. |
| Workers | One completed worker, one running task and one pending approval. Huo shows cards inside the conversation and links to tasks. The reference can open a child tab beside the parent. Test that future layout with the original approval still reachable. No worker actually runs. |
| Debate | Two recorded contributions and one conclusion. Keep the answer in chat and the optional link to the full debate. |
| Queue | Thirteen queued tasks and one running task. Preserve row order, drag handles, full-pane table and mobile filters. |
| Learn | Read the first list lesson from the example course. Preserve the prose width and independent navigation. |

## Local evidence

Six browser cases passed on Windows with Playwright 1.65.2 and Chromium build 1255. Each sample below is one observation. CPU is Chromium's renderer task duration with the thread-tick clock, in milliseconds. DOM counts document elements. Requests count CDP request starts. Bytes sum encoded lengths of completed responses by the checkpoint. Each document starts in a fresh tab, except History which measures only opening or hovering from Frame. The browser context retains its preferences. Routing disables HTTP cache. Service workers and server-sent events are disabled to isolate these views. The model measurement includes navigation, typing and opening the picker. It cannot measure provider switch latency in isolation.

The optional reports also include viewport, body font, focused element, layout rectangles in CSS pixels and a method/path request trace without headers, query strings or payloads. Metrics are diagnostic only. Changes in request completion, renderer scheduling and test hardware affect the observations. CI checks the visible states, keyboard and touch behaviour, scope, fit and draft preservation without timing assertions.

### Dark desktop at 1440 × 900

| State | CPU ms | DOM elements | Requests | Encoded bytes |
| --- | ---: | ---: | ---: | ---: |
| Frame | 364.6 | 5520 | 102 | 571354 |
| History | 313.7 | 5551 | 3 | 1482 |
| Model | 201.4 | 2297 | 92 | 566561 |
| Workers | 252.4 | 2396 | 101 | 571543 |
| Debate | 252.4 | 2321 | 103 | 581478 |
| Queue | 119.2 | 1987 | 39 | 254440 |
| Learn | 105.2 | 467 | 29 | 257365 |

### Frame by viewport and theme

| Width and theme | CPU ms | DOM elements | Requests | Encoded bytes |
| --- | ---: | ---: | ---: | ---: |
| 390 light | 236.5 | 5412 | 100 | 570741 |
| 390 dark | 262.9 | 5412 | 100 | 570735 |
| 1440 light | 335.0 | 5520 | 102 | 572025 |
| 1440 dark | 364.6 | 5520 | 102 | 571354 |
| 1920 light | 315.9 | 5520 | 102 | 572027 |
| 1920 dark | 358.4 | 5520 | 102 | 571343 |
