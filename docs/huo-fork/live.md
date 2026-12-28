# HF-16 | Live reads and recovery

[Client PR #13](https://github.com/Marcobm1/huo-client/pull/13) builds on the [account panel](accounts.md) in client PR #12. The [pilot workflow](../../.github/workflows/hf04.yml) pins [the exact client](https://github.com/Marcobm1/huo-client/commit/6e8066b3bf379e92366c1bd014f04b7a538e58f9). This stage exercises reads with synthetic data. The installed client, production sessions, device scopes and automatic update process stay in place.

## Try a disconnection

1. Open the portable HTML, then Atlas → Layout and keyboard navigation. Leave a draft in the editor. Before sending a sample turn, choose **Replay a disconnection** just above the editor.
2. Watch the first part of the reply, the reconnecting indicator and the continuation. Check that the editor still holds the draft and the finished reply appears once. Switch conversations and return. Reload to reset the example.
3. In the [loopback checks](../../tests/hf16_browser.py), follow the first conversation from two tabs. Only the visible owner reads the partial reply. Other visible tabs show the handover state and fetch committed history themselves. Hide both and verify that the server releases both subscriptions. Wake one and compare the resumed text and cursor.

## How recovery works

[The upstream connection dot](https://github.com/Marcobm1/huo-client/blob/6e8066b3bf379e92366c1bd014f04b7a538e58f9/apps/web/src/components/ConnectionStatusDot.tsx) retains its phase mapping and uses the active theme's status tokens. Huo supplies the phase and translated labels. The existing virtual timeline keeps earlier paragraphs in view while the new answer grows. When the reader is at the end, the footer tracks its own height changes so the editor never covers the new text. The jump button remains available to readers further up.

[The workspace reader](https://github.com/Marcobm1/huo-client/blob/6e8066b3bf379e92366c1bd014f04b7a538e58f9/huo/src/useLive.ts) starts only when the thread list announces the pilot capability. The temporary server opts in with `X-Huo-Pilot-Live: 1`. The usual test profile retains its original saved-history behaviour. The [disposable fixture](../../tests/hf16_fixture.py) drives the same event formats as the [workspace](../../baton/routes/workspace.py) and [agent](../../baton/routes/chat.py) routes, with read-only GETs. Only Python tests can change its in-memory replay log. No production endpoint, synthetic write handler or separate service is added.

- Workspace events are invalidations. Group related changes, re-read the affected view, and let heartbeats pass without fetching data. Task changes refresh active resource views and open details. A new workspace connection reconciles the views after an outage.
- [Tab ownership](https://github.com/Marcobm1/huo-client/blob/6e8066b3bf379e92366c1bd014f04b7a538e58f9/huo/src/ownership.ts) uses a Web Lock per workspace and active chat, plus a BroadcastChannel for a fixed set of change names. Message contents never travel between tabs. Without both APIs each visible tab manages its own connection. A hidden tab releases its readers and pending lock requests. The production server uses an open chat stream to suppress notifications while someone is watching. The fixture checks the connection lifetime without contacting Telegram.
- [The event transport](https://github.com/Marcobm1/huo-client/blob/6e8066b3bf379e92366c1bd014f04b7a538e58f9/huo/src/networkFeed.ts) accepts same-origin loopback GETs without credentials or redirects. It decodes bounded UTF-8 frames and ignores incomplete trailing data. The first request starts at the saved thread's `live.after`. On resume, `after` is the next sequence and `Last-Event-ID` is the preceding one, including zero.
- [The turn reader](https://github.com/Marcobm1/huo-client/blob/6e8066b3bf379e92366c1bd014f04b7a538e58f9/huo/src/live.ts) ignores duplicates and resumes at the first missing sequence. Corrections count Unicode code points to match the server, including characters that occupy two UTF-16 units. A silent socket expires after 40 seconds. Reconnects back off to 30 seconds. Updates to a partial reply are batched by animation frame. A session change discards the old partial and binds a new cursor. A failed refresh keeps the last saved view and offers retry. An idle event closes the stream and reconciles the saved reply without resubmitting the draft.
- [History recovery](https://github.com/Marcobm1/huo-client/blob/6e8066b3bf379e92366c1bd014f04b7a538e58f9/huo/src/recovery.ts) uses exclusive message cursors, counts and overlapping rows. IDs can be nonconsecutive. A long sleep can bridge up to 1,000 missing messages automatically. Larger gaps return to on-demand paging. Older page completions prepend to the current tail so they cannot erase a newly committed answer.

## Verification

Stage the shared assets with `python tests/hf04_export.py PATH_TO_CLIENT/huo` and follow the [client instructions](https://github.com/Marcobm1/huo-client/blob/6e8066b3bf379e92366c1bd014f04b7a538e58f9/README.md#try-the-offline-sample). Set `HF04_DIST` to the absolute client `huo/dist` directory and enable `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. Run the following in a Baton development checkout.

```sh
python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf16_browser.py
```

Local checks included TypeScript, 115 pinned source files, 53 dependency notices and 73 Node tests. The 16 new Chromium cases include phone and desktop layouts in both themes. A separate local gallery checks seven states at 390, 1440 and 1920 pixels in light and dark mode, including the Huo palette with extra-large text. The browser suite covers gaps, corrections, retry, duplicate events, an idle agent starting again at a nonzero offset, switching away from a delayed read, sleep, handover, restart, long answers and older history. The portable example is also checked with networking disabled.

The combined local pilot and UI checks passed 273 tests. Initial coverage caught two layout problems. Keep the first status margin inside the measured footer and follow height changes only during a live turn. Otherwise a phone can jump to the end while a reader is navigating older rows. Measure overflow against the document client width, since a mobile layout can expand its own inner width.

The first full Windows run passed 4,667 tests and skipped 703. Two failed. The new width assertion was fixed. The unrelated queue limit failure did not reproduce in a rerun of the queue module and the width guard (12 passed). A separate plain-editor timeout in the first pilot run also passed in isolation and in the combined run. The task refresh test now waits for initial workspace reconciliation before checking a separate invalidation. Require all five checks on the final Baton revision.

The [first pilot run on #610](https://github.com/Marcobm1/baton/actions/runs/52357809049/job/161941709728) passed 205 tests and timed out in [the Quick switch keyboard check](../../tests/hf06_browser.py). The chat heading and messages could appear before the palette restored focus. With delayed frames, the new composer took focus between Playwright focusing the trigger and sending Enter. The test now checks the destination editor, the reopened search input and the original editor on return. The same delayed-frame replay passed three times. The client and CI timeouts are unchanged.

Live provider traffic, real notification delivery, physical devices and matched visual approval remain open. No account, agent launch, prompt submission, permission change or installation is required. HF-17 covers approvals and stop controls before sends.
