# Read-only pilot · HF-01 to HF-04

[Plan](../huo-fork.md) · [Baseline and visual differences](baseline.md) · [Source graph](audit.md) · [Four-PR fixture](../huo-fork.md#four-private-references-four-repeatable-checks)

The owner selected the first four slices on 27 December 2026. This is branch work on top of Huo `75770ae8`. Nothing here switches users to the new client. No existing app listens on a new port. The pilot has no installer, update feed, sign-in or send action. A test failure must never fall back to a real profile.

This records the original four slices. The [appearance follow-up](appearance.md) adds one pinned CSS input, a pre-paint script, a local font and optional visual preference storage. Use the latest workflow pin for a replay.

## HF-01 · Source boundary

This is an unofficial experiment derived from [pingdotgg/t3code](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7). It is independent of T3 Tools, Inc. and is neither endorsed nor maintained by them. Preserve the [MIT notice](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/LICENSE) and review the [branding terms](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/TRADEMARK.md) on any source update.

The owner chose the public fork [Marcobm1/huo-client](https://github.com/Marcobm1/huo-client). [Client PR #1](https://github.com/Marcobm1/huo-client/pull/1) targets its `huo` branch. The [pilot source](https://github.com/Marcobm1/huo-client/tree/c0a77b57a5ed033b4d0b82cab8df164c93aebb8e/huo) at `c0a77b57a5ed033b4d0b82cab8df164c93aebb8e` has the audited upstream revision as its direct parent. A filtered clone preserved all 24,067 ancestor commits. The parent check passed with `git merge-base --is-ancestor d43d9ad183ea79ce10ec74cb86e14270cdf854f7 HEAD`. The fork has GitHub Actions disabled, verified before pushing. Its inherited workflows never build the pilot.

Baton pins that client commit in [the pilot job](../../.github/workflows/hf04.yml). The [six inputs](https://github.com/Marcobm1/huo-client/blob/c0a77b57a5ed033b4d0b82cab8df164c93aebb8e/huo/upstream.json) are four source files and two notices at `d43d9ad183ea79ce10ec74cb86e14270cdf854f7`. Check the revision and the SHA-256 digest of each UTF-8 input after normalising CRLF to LF and trimming trailing whitespace. Huo's catalogue and icon snapshots are generated from Baton. The job checks both against the pinned client, then builds the web entry in isolation.

The upstream tree contains 31 workflows including deploy, release and signing jobs. The upstream pnpm workspace has its own prepare step, build allowlist, patches, hooks and lockfile. The sparse job checks out just the six inputs and the Huo directory. The pilot [workflow](../../.github/workflows/hf04.yml) grants only read access to contents, skips credential persistence, uses pinned GitHub actions and has no publishing or write step. A short-lived test artifact is separate from application releases. Build only the web experiment. Do not execute the upstream package manager, root scripts, CI, host bridge or desktop application.

The isolated npm lock lists 113 registry entries with integrity digests and six dependencies inside the optional WASM package. The installer skips lifecycle scripts including those of the file watcher and esbuild. Runtime dependencies declare MIT, ISC or Apache-2.0 licences. The bundle records actual dependencies, their notices, input graph and output hashes. The retained Huo icon is copied from this checkout. Only reviewed translation keys are exported. No upstream logo, branded theme selector or hosted login is included.

## HF-02 · Existing client

The [six baseline runs](baseline.md) cover 42 states with synthetic data. They are separate from the smaller pilot workload. Do not compare absolute timings across unlike conversations.

The draft's first browser run exposed a focus race on an existing 390px file link. After Escape, a delayed return to the first link could steal focus from a second link or its new sheet. The return now yields to new input, a new panel, a new conversation or another focused control. [The regression test](../../tests/test_hx55_named_files.py) moves to the second link within the same frame and checks both keyboard activation and ordinary restoration.

## HF-03 · Actual components

The preparation step selects upstream ComposerSurface, Button, the initial sidebar width and the class-merging helper. It keeps both helper imports and its extended Tailwind merge configuration. The two visual components use a local helper instead of loading the upstream draft store. The build rejects unexpected upstream packages or entry points, verifies both component inputs and emits a manifest. The test sample has no server and forbids network connections. Its fictional threads and draft text disappear on reload.

## HF-04 · Data and limits

[The fixture](../../tests/hf04_server.py) mounts Huo's production list and detail handlers on a temporary, loopback-only server. It seeds a new SQLite database with 48, two and zero plain messages. No startup hook, account probe, model, event stream, real inbox or production file is involved. Seed the initial inbox timestamp before observations. An independent connection checks that the SQLite data version stays unchanged. All POSTs are unavailable.

[The typed adapter](https://github.com/Marcobm1/huo-client/blob/c0a77b57a5ed033b4d0b82cab8df164c93aebb8e/huo/src/adapter.ts) uses only same-origin GET requests, rejects redirects, checks each ID, filters out session and tool metadata and refuses unsupported roles. A cancelled request cannot update the next conversation. The pilot owns no global draft database. It stores drafts, selection ranges and scroll offsets in a map scoped to this tab. The [browser checks](../../tests/hf04_browser.py) cover A → B → A, a fresh empty thread, a missing response, retry, keyboard and touch, theme, search, language, the original shell and the request allowlist. Production CI for the old client never requires a second checkout to run its ordinary tests.

The full sidebar row, timeline, editor, live tool events and approval actions remain outside the pilot. The prototype adapts sidebar data and the width function, not the entire upstream SidebarThreadRow. Do not enable sending or automatically promote this build. Review the artifacts and adaptation cost before HF-05. To roll back the experiment, close the preview and revert the client pin. No user data needs migration.

## Evidence on the isolated revision

[GitHub Actions run 52110406887](https://github.com/Marcobm1/baton/actions/runs/52110406887) built web code from `690cb88a`. Three TypeScript adapter tests passed. The Python run passed all nine cases, comprising two HTTP checks, the offline file and six browser configurations. The source manifest retained the original shell, button and sidebar width code as well as the class helper. The bundler inspected 1,718 inputs (including 1,681 icon modules) and retained contributions from 57 inputs. Nine packages supplied notices. No upstream store, account bootstrap or host bridge appears among those inputs. The script was 289,558 bytes before HTTP compression. This is a build result, not a latency comparison.

The local replay verified the archive digest before opening it, then exercised the standalone HTML without a network connection at 390 and 1440 in light and dark. Type in the first conversation, switch to another, then return. The selection, draft and position stay with the original thread. Reload clears this sample's state. The follow-up places the copy control beside each message. Its browser assertion checks that the control and message overlap vertically without colliding horizontally.

## Fork verification on c0a77b57

A clean install from the warmed cache succeeded with `--offline --workspaces=false --ignore-scripts`. Three Node tests, the TypeScript check, bundling and the standalone build passed. The two HTTP checks, all six loopback UI cases and the offline case also passed locally. The read-only fixture produced 18 screenshots across chat, history and details. A separate offline Chromium replay at 320, 390, 1440 and 1920 pixels in light and dark preserved the exact draft and scroll offset, made no secondary requests and showed no horizontal overflow.

The [preparation step](https://github.com/Marcobm1/huo-client/blob/c0a77b57a5ed033b4d0b82cab8df164c93aebb8e/huo/prepare.mjs) makes only the following adaptations to the pinned parent. The numbers are minified JavaScript contributions in the HTTP entry, before transfer compression.

| Input | Adaptation | Bytes |
| --- | --- | ---: |
| ComposerSurface.tsx | Remove named theme variants and resolve the local class helper | 3424 |
| button.tsx | Apply the same import and theme boundary | 8197 |
| threadSidebarWidth.ts | Use the initial width function without the application state | 51 |
| utils.ts | Keep the two helper imports, merge configuration and cn function | 174 |

All four expected modules contributed code. No unexpected upstream runtime entry was present. Of the 1,718 modules inspected, 1,661 did not contribute to the output. These were 1,657 unused icon modules and four unused library entry or logging modules. The [bundle checks](https://github.com/Marcobm1/huo-client/blob/c0a77b57a5ed033b4d0b82cab8df164c93aebb8e/huo/bundle.mjs) retain a manifest and collect nine package notices alongside the upstream and Huo notices.

**Recommendation.** Continue with the palette and type work after review. The typed read adapter and the isolated controls are small enough to maintain. Full sidebar and editor state still require separate adapters. Keep the existing app in place and defer sending, deployment and performance claims until comparable workloads exist.

## Local regression checks

The Windows suite reported 4,657 passed, 702 skipped and one timeout waiting for Chromium to clear its cache in the existing HX-70 web view. That case timed out again during concurrent testing and passed on its own with the same timeout. No HX-70 code or assertion changed. The 29 targeted pilot, width and recovery cases passed together. The original workspace baseline and file-link checks also passed. Use the latest Linux, Windows, browser, lint and pilot results on [Baton #598](https://github.com/Marcobm1/baton/pull/598) as the merge gate.

## Replay in a disposable build environment

1. Use the existing Huo development environment. The reference run is `BATON_VISUAL_SMOKE=1 python -m pytest -n0 -q tests/test_hf02_baseline.py`. The two independent server checks are `python -m pytest -q tests/test_hf04_contract.py`.
2. Use the pinned fork revision and the sparse paths in the workflow. Verify the parent, then refresh Huo's text and icon with `python tests/hf04_export.py PATH/huo` from Baton.
3. In that client directory, run `node prepare.mjs`, `npm ci --workspaces=false --ignore-scripts --no-audit --no-fund`, `npm test`, `npm run build` and `node sample.mjs`. For an offline rebuild, prime the locked package cache in CI first and add `--offline` to the clean install. Recheck the manifest and licence inventory before distributing any result.
4. Set `HF04_DIST` to that build's `dist` directory and `BATON_VISUAL_SMOKE=1`. Run `python -m pytest -n0 -q tests/hf04_browser.py` from Baton. Optional `HF04_OUTPUT` records synthetic screenshots. These tests run only when explicitly selected. Stop by closing the sample. The test harness closes its own listener. No running Huo process is changed.
