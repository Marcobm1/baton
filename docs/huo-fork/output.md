# HF-12 | Work log and rich output

[Plan](../huo-fork.md) · [Client PR #9](https://github.com/Marcobm1/huo-client/pull/9) · [Timeline](timeline.md) · [Activity tests](../../tests/hf12_browser.py) · [Output tests](../../tests/hf12_output_browser.py)

The [pinned client](https://github.com/Marcobm1/huo-client/commit/0554fa01c7b043b2bdfe7544db49520c1302efc1) builds on client PR #8. Both entry points use fictional Atlas conversations. The installed client, account sessions, update feed and production routes stay in place.

## Try it offline

1. Open `Huo.html#chat` or choose Atlas → Layout and keyboard navigation. Expand the 160 reads. Open the guide, then press Escape to return. Home and End inside the group reach the first and last files.
2. Open the command. The circular arrow replays the simulated reads, index check and 162 lines of command output. Scroll up inside the output to pause following. The replay has no shell or agent connection.
3. Open Release notes. Scroll up to the table and formula. Select the guide link to see line 2. Try copying the TypeScript fence, wrapping long lines, reading the diff and switching between a diagram and its source. Tap an image or diagram to enlarge it.
4. Use the eye button on the HTML fence. The preview keeps basic formatting. Scripts, attributes, links and forms stay inert. Press the code button to see the exact source.

## What runs

The [pilot workflow](../../.github/workflows/hf04.yml) verifies 90 inputs from the [MIT source](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7). The [work log adapter](https://github.com/Marcobm1/huo-client/blob/0554fa01c7b043b2bdfe7544db49520c1302efc1/huo/workLog.mjs) keeps the row components, list dimensions and command follow behaviour. The [rich output adapter](https://github.com/Marcobm1/huo-client/blob/0554fa01c7b043b2bdfe7544db49520c1302efc1/huo/rich.mjs) keeps the Markdown frame, fence title parsing, line keys, spacing, table rules, file chip and diagram styles.

- **Activity.** The [test host](../../tests/hf04_server.py) attaches synthetic Huo tool snapshots to the last answer. The adapter deduplicates calls by ID, preserves order and groups consecutive reads. Expanded groups use a second virtual list. Command outputs mount on expansion. A saved command without an exit code never gets an invented one. The 160-read stress case models events before saving. The real [80-tool storage limit](../../baton/chat_history.py) is unchanged.
- **Formatting.** Marked supplies tokens. React renders the supported structures and escapes text. KaTeX emits MathML with trust disabled. Syntax colouring covers common tokens and unified diff signs. Search shows matching source text. File buttons resolve only fixed Atlas samples and optional line numbers. The viewer never opens a host path. Remote links and images are inactive.
- **Isolation.** HTML gets an empty sandbox, a restrictive content policy and a small set of bare formatting tags. Diagrams use a separate opaque sandbox. Only the pinned Huo drawing script runs there. It receives text by message, and the calling frame verifies the sender and shows the result as an image. The offline file decompresses the drawing engine on demand. The loopback job serves it from a fixed asset path. The source digests and licence are checked during the build.

## Reproduce the checks

Use the paired [client instructions](https://github.com/Marcobm1/huo-client/blob/0554fa01c7b043b2bdfe7544db49520c1302efc1/README.md#try-the-offline-sample). Stage the assets with `python tests/hf04_export.py PATH_TO_CLIENT/huo` before building. Set `HF04_DIST` to the absolute client `huo/dist` directory and set `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. Run the following in the Baton development environment.

```sh
python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf12_browser.py tests/hf12_output_browser.py
```

Local checks covered TypeScript, bundle participation, 18 package notices and 42 Node tests. The general Windows suite passed 4,665 tests with 703 skips. The browser-enabled run passed 192 focused checks, including 17 new Chromium cases. A mutation observer recorded intermediate read counts and command lengths without content changes to neighbouring messages. It also checked that the draft and adjacent rows stayed mounted. On touch, the virtual list may retain a focused file offscreen after closing its dialog. Unrelated rows still recycle.

The private comparison covers seven states at 390 × 844, 1440 × 900 and 1920 × 1032 in both themes. A separate 320 px XL test checks the offline preview and enlargement. These checks cover sample data and simulated playback. Live tool traffic, host files, real devices and matched visual approval remain open. HF-13 covers the composer and drafts.
