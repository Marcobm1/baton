# Read-only pilot · HF-01 to HF-04

[Plan](../huo-fork.md) · [Baseline and visual differences](baseline.md) · [Source graph](audit.md) · [Four-PR fixture](../huo-fork.md#four-private-references-four-repeatable-checks)

The owner selected the first four slices on 27 December 2026. This is branch work on top of Huo `75770ae8`. Nothing here switches users to the new client. No existing app listens on a new port. The pilot has no installer, update feed, sign-in or send action. A test failure must never fall back to a real profile.

## HF-01 · Source boundary

This is an unofficial experiment derived from [pingdotgg/t3code](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7). It is independent of T3 Tools, Inc. and is neither endorsed nor maintained by them. Preserve the [MIT notice](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/LICENSE) and review the [branding terms](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/TRADEMARK.md) on any source update.

The [pilot source](../../experiments/hf04) is staged here for a cross-repository trial pending the destination of the actual fork. The six [pinned inputs](../../experiments/hf04/upstream.json) are four source files and two notices at `d43d9ad183ea79ce10ec74cb86e14270cdf854f7`. Check the revision and the SHA-256 digest of each UTF-8 input after normalising CRLF to LF and trimming trailing whitespace. The small checkout for CI is not evidence that a persistent GitHub fork exists. The destination still requires a public name, preserved upstream ancestry and disabled inherited automation before pushing the client there. Prove ancestry with `git merge-base --is-ancestor d43d9ad183ea79ce10ec74cb86e14270cdf854f7 HEAD` in that fork.

The upstream tree contains 31 workflows including deploy, release and signing jobs. The upstream pnpm workspace has its own prepare step, build allowlist, patches, hooks and lockfile. None of these enter the six-file checkout. The pilot [workflow](../../.github/workflows/hf04.yml) grants only read access to contents, skips credential persistence, uses pinned GitHub actions and has no publishing or write step. A short-lived test artifact is separate from application releases. Build only the web experiment. Do not execute the upstream package manager, root scripts, CI, host bridge or desktop application.

The isolated npm lock lists 113 registry entries with integrity digests and six dependencies inside the optional WASM package. The installer skips lifecycle scripts including those of the file watcher and esbuild. Runtime dependencies declare MIT, ISC or Apache-2.0 licences. The bundle records actual dependencies, their notices, input graph and output hashes. The retained Huo icon is copied from this checkout. Only reviewed translation keys are exported. No upstream logo, branded theme selector or hosted login is included.

## HF-02 · Existing client

The [six baseline runs](baseline.md) cover 42 states with synthetic data. They are separate from the smaller pilot workload. Do not compare absolute timings across unlike conversations.

The draft's first browser run exposed a focus race on an existing 390px file link. After Escape, a delayed return to the first link could steal focus from a second link or its new sheet. The return now yields to new input, a new panel, a new conversation or another focused control. [The regression test](../../tests/test_hx55_named_files.py) moves to the second link within the same frame and checks both keyboard activation and ordinary restoration.

## HF-03 · Actual components

The preparation step selects upstream ComposerSurface, Button, the initial sidebar width and the class-merging helper. It keeps both helper imports and its extended Tailwind merge configuration. The two visual components use a local helper instead of loading the upstream draft store. The build rejects unexpected upstream packages or entry points, verifies both component inputs and emits a manifest. The test sample has no server and forbids network connections. Its fictional threads and draft text disappear on reload.

## HF-04 · Data and limits

[The fixture](../../tests/hf04_server.py) mounts Huo's production list and detail handlers on a temporary, loopback-only server. It seeds a new SQLite database with 48, two and zero plain messages. No startup hook, account probe, model, event stream, real inbox or production file is involved. Seed the initial inbox timestamp before observations. An independent connection checks that the SQLite data version stays unchanged. All POSTs are unavailable.

[The typed adapter](../../experiments/hf04/src/adapter.ts) uses only same-origin GET requests, rejects redirects, checks each ID, filters out session and tool metadata and refuses unsupported roles. A cancelled request cannot update the next conversation. The pilot owns no global draft database. It stores drafts, selection ranges and scroll offsets in a map scoped to this tab. The [browser checks](../../tests/hf04_browser.py) cover A → B → A, a fresh empty thread, a missing response, retry, keyboard and touch, theme, search, language, the original shell and the request allowlist. Production CI for the old client never requires a second checkout to run its ordinary tests.

The full sidebar row, timeline, editor, live tool events and approval actions remain outside the pilot. The prototype adapts sidebar data and the width function, not the entire upstream SidebarThreadRow. Do not enable sending or automatically promote this build. Before HF-05, review the actual artifacts, the remaining adaptation cost, the destination and the independent rollback strategy.

## Evidence on the isolated revision

[GitHub Actions run 52110406887](https://github.com/Marcobm1/baton/actions/runs/52110406887) built web code from `690cb88a`. Three TypeScript adapter tests passed. The Python run passed all nine cases, comprising two HTTP checks, the offline file and six browser configurations. The source manifest retained the original shell, button and sidebar width code as well as the class helper. The bundler inspected 1,718 inputs (including 1,681 icon modules) and retained contributions from 57 inputs. Nine packages supplied notices. No upstream store, account bootstrap or host bridge appears among those inputs. The script was 289,558 bytes before HTTP compression. This is a build result, not a latency comparison.

The local replay verified the archive digest before opening it, then exercised the standalone HTML without a network connection at 390 and 1440 in light and dark. Type in the first conversation, switch to another, then return. The selection, draft and position stay with the original thread. Reload clears this sample's state. The follow-up places the copy control beside each message. Its browser assertion checks that the control and message overlap vertically without colliding horizontally.

The pilot demonstrates that a narrow adapter is feasible. Carrying the whole sidebar or editor over would still pull in the upstream client runtime. Keep those integrations in later slices. Resolve the permanent fork destination, verify the ancestry and repeat the isolated build before any cutover. No automatic release is part of this trial.

## Replay in a disposable build environment

1. Use the existing Huo development environment. The reference run is `BATON_VISUAL_SMOKE=1 python -m pytest -n0 -q tests/test_hf02_baseline.py`. The two independent server checks are `python -m pytest -q tests/test_hf04_contract.py`.
2. In an isolated checkout of the pinned parent with just the six files, place the pilot directory at `huo/`. Export Huo's text and icon with `python tests/hf04_export.py PATH/huo` from Baton.
3. In that client directory, run `node prepare.mjs`, `npm ci --ignore-scripts --no-audit --no-fund`, `npm test`, `npm run build` and `node sample.mjs`. For an offline rebuild, prime the locked package cache in CI first and add `--offline` to the clean install. Recheck the manifest and licence inventory before distributing any result.
4. Set `HF04_DIST` to that build's `dist` directory and `BATON_VISUAL_SMOKE=1`. Run `python -m pytest -n0 -q tests/hf04_browser.py` from Baton. Optional `HF04_OUTPUT` records synthetic screenshots. These tests run only when explicitly selected. Stop by closing the sample. The test harness closes its own listener. No running Huo process is changed.
