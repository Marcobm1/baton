# HF-05 · Appearance and visual acceptance

[Plan](../huo-fork.md) · [Initial pilot](pilot.md) · [Client PR #2](https://github.com/Marcobm1/huo-client/pull/2) · [Client code](https://github.com/Marcobm1/huo-client/tree/8463c924971d4d54f85c043401ecb8ba2aff8eeb/huo)

## Acceptance decision

On 27 December 2026 the owner made 100% visual fidelity a release requirement for shared views. The neutral appearance is the comparison target. The Huo name, mark, extra capabilities and explicitly chosen palette or accessibility settings remain intentional. Keep a separate list of those differences. They cannot excuse a change to the layout of shared controls.

Use the same viewport, device scale, zoom, mode, scroll position, platform fonts and synthetic content. Compare the rendered result as well as the original source. Check the resting, hover, keyboard focus, active, selected, disabled, busy and error states that exist for the control. Use the same input method for each pair. A view stays open until every unexplained visible difference is resolved. A successful build, a few matching samples or a similarity percentage cannot close this review. A missing reference is an open check. Keep personal screenshots and raw diffs local.

| Shared view | Evidence available | Still open |
| --- | --- | --- |
| Main frame and conversation | Neutral type, base colours, geometry and composer checks below | Full window layout, toolbar, timeline, editor, live actions and resize in HF-07 and the conversation slices |
| History and hover preview | Original sidebar width, insets and colour roles | Complete row content, status, controls, hover placement and all linked changes in HF-08 |
| Model menu | Original visual target and existing Huo baseline | Full rail, search, favourites, reasoning and access controls in HF-14 |
| Details and related threads | Panel width token and read-only placeholder data | Actual tabs, live changes and child navigation in HF-10 and HF-21 |

Repeat the comparison for each new surface. Keep the four views open as a set until a final matching run. The current sample cannot pass the full visual gate yet.

## Source and build

The [pinned stylesheet](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/index.css) is the seventh verified input. [The extractor](https://github.com/Marcobm1/huo-client/blob/8463c924971d4d54f85c043401ecb8ba2aff8eeb/huo/palette.mjs) selects the original semantic roles, type stacks, glass utility, composer padding, scrollbar and geometry declarations. A changed input or missing role fails the build. Applying the unprefixed backdrop declaration last matters because CSS minification had left Chromium with no blur.

The [exporter](../../tests/hf04_export.py) reads Huo's existing UI catalogue, icon, Latin Inter font and its OFL notice. It resolves all eight light/dark variants of the Huo, Mono, Mist and Plum palettes from [paper-night.css](../../baton/static/paper-night.css). The CI job checks for drift against the client commit. No font service or new package is involved. Both entries embed the font. The sample embeds notices and allows only the two scripts matching its content hashes.

The blocking appearance entry runs before CSS and React. On the same origin it reads the existing `baton-theme`, `baton-look`, `baton-look-dark` and relevant `baton-type` fields once when there is no new preference. An empty Huo palette means Paper or Night. A fresh device starts on Neutral and follows the system. The file sample cannot access a deployed site's profile. Only an explicit change writes validated visual choices to `huo-client:appearance:v1`. The old keys remain intact. Denied storage falls back to the current tab with a visible notice. No draft or conversation is stored. Code and diff-specific preferences remain with their original features until those renderers are ported.

## What was measured

On the private desktop reference the application area was 1919 × 1032 CSS pixels at scale 1, excluding the taskbar. Replaying a long synthetic chat in Chromium with the native scrollbar visible gave a 256px history, 40px header, 78px row and a 736 × 112px composer with 20px below it. The composer started at pixel (717, 900) in both images. The centre of the card and the top and bottom outlines matched at the sampled positions. The layout now measures the space occupied by the scrollbar, so a 6px scrollbar shifts the centred column by 3px while an overlay scrollbar reserves no space. This comparison covers only those anchors.

The browser checks verify the loaded Inter face, neutral surfaces, composer geometry, dark and light blur, keyboard focus, touch, palette changes without reflow, restoring the selected mode and extra-large sizes, and the behaviour with denied storage or forced colours. The early preference test blocks the React entry. A second Escape closes the mobile history after the appearance dialog has returned focus. Local replay also checked 320, 390, 820, 960, 1120, 1440 and 1920px at XL in both modes with extra contrast. No horizontal overflow or covered final message appeared. The six Node tests and 101 focused Python cases passed locally.

## Concurrent loading and storage notice

The first pilot run on [Baton #599](https://github.com/Marcobm1/baton/pull/599) found two status messages when the conversation was loading and storage was blocked. The page-wide locator was ambiguous. The [browser regression](../../tests/hf04_browser.py) now holds the detail request, checks the warning inside Appearance and closes the dialog before releasing the response. The selected palette must survive the response. The previous assertion failed under this controlled ordering and the revised pilot suite passed all 13 cases locally.

## Replay

Follow the [pilot build](pilot.md#replay-in-a-disposable-build-environment) with the revision pinned in [the workflow](../../.github/workflows/hf04.yml). Run `npm test`, `npm run build` and `node sample.mjs` inside the client’s `huo/` directory. From Baton, point `HF04_DIST` at that output, set `BATON_VISUAL_SMOKE=1` and run `python -m pytest -n0 -q tests/hf04_browser.py tests/test_hf04_contract.py`. Open the sample and use Appearance at the bottom of the sidebar. Switch the palette and mode independently. Reload to check the choice, then restore defaults. Closing the preview leaves the installed Huo application untouched.
