# HF-11 | Conversation timeline

[Plan](../huo-fork.md) · [Client PR #8](https://github.com/Marcobm1/huo-client/pull/8) · [Details and child views](details.md) · [Browser tests](../../tests/hf11_browser.py)

The [pinned client](https://github.com/Marcobm1/huo-client/commit/4d890edc67e6d8ab9ed0f9470b94b714a771cf90) builds on client PR #7. The pilot uses fictional messages and read-only routes. The installed application, update feed and provider sessions stay in place.

## Try it offline

Open `Huo.html#chat` or choose Atlas → Layout and keyboard navigation.

1. Scroll up and choose **Load earlier messages**. The first message you were reading should stay in place. Try resizing, switching to another chat and returning. The floating button jumps to the latest message.
2. Use **Find in conversation** in the header or press Ctrl+F (Cmd+F on macOS) with the conversation focused. Search for `amber lighthouse` to reach the oldest message. Try `the coast remains clear` and cycle through 150 matching messages with Enter and Shift+Enter.
3. Choose **Select messages**. Enter the first and last message numbers or choose **All messages**. Press Enter in a number field to jump to that boundary. Copy the range or read it aloud. The browser must offer a local voice. Escape dismisses the controls and stops speech.

## How it works

The build verifies 79 inputs from the [MIT source](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7). The [timeline adapter](https://github.com/Marcobm1/huo-client/blob/4d890edc67e6d8ab9ed0f9470b94b714a771cf90/huo/timeline.mjs) retains the row styles, positioning, native selection pins, find navigation and jump button. The [web build](https://github.com/Marcobm1/huo-client/blob/4d890edc67e6d8ab9ed0f9470b94b714a771cf90/huo/webList.mjs) applies only the web ESM changes for LegendList 3.9.0 in memory. It checks the patch digest and both Git blob IDs. No inherited build scripts run.

- **Initial load.** The [loopback host](../../tests/hf04_server.py) opens at the latest 48 of 1,248 messages in a temporary SQLite database. The offline sample opens at the latest 16 of 1,216. Both provide the same 1,200 older messages. The list mounts only nearby rows and any native selection that must stay attached.
- **Earlier pages.** The test host accepts a same-origin GET at `/api/chat-threads/pilot-a/messages?before=1201`. Each page contains at most 100 messages preceding the given ID, in chronological order. It reads through the thread and ID index. The client checks the thread, cursor, order and count. Pages remain in memory for the tab.
- **Reading position.** The client remembers the first visible message ID and its offset after layout. Loading older messages, rewrapping lines or inserting an image above it should preserve that position. The jump control follows the original 40 px rule. Automatic following uses the exact bottom because a full viewport of tolerance could pull a short chat back down on the first upward wheel.
- **Whole conversation.** The first non-empty search or range request reads the remaining pages once. A failed operation offers Retry. Switching threads cancels the previous read. Search matches once per message. Range bounds are chronological positions, independent of gaps in IDs. Copy uses plain text. Speech queues one short utterance at a time and requires a voice marked local.

## Verification and limits

Follow the [client build instructions](https://github.com/Marcobm1/huo-client/blob/4d890edc67e6d8ab9ed0f9470b94b714a771cf90/README.md#try-the-offline-sample). Set `HF04_DIST` to the absolute client `huo/dist` directory and set `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. From the Baton development environment run

```sh
python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf04_browser.py tests/hf11_browser.py
```

Local checks covered TypeScript, bundle participation, 16 package notices and 33 Node tests. The general Windows suite passed 4,665 tests with 703 skips. A separate browser-enabled run passed 175 focused checks, including ten new Chromium cases. They exercise keyboard and touch, resizing, a late image, prepending pages, retry, cancellation, native text selection and simulated clipboard and speech. At 320 px with XL type the local-voice warning fits below the selected range.

The local offline comparison covers five states in both themes at 390 × 844, 1440 × 900 and 1920 × 1032. After finding the oldest of 1,216 messages the browser mounted 12, 18 and 20 message rows respectively in those captures. Counts depend on the viewport and row heights. The [pilot job](../../.github/workflows/hf04.yml) publishes only synthetic examples. Matched visual approval, real devices and installed voices remain open. HF-12 covers work logs and rich output.
