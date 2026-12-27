# Whole-tree audit and dependency experiment

[Proposal](../huo-fork.md) · [Coverage](coverage.md) · [Code comparison](sources.md) · [Huo operations](routes.csv)

The full static pass extends the 326-file targeted source sample. It uses the [same commit](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7) throughout. The original implementation, tests, installation steps and package scripts were never executed. No personal data, screenshots or upstream source archive belongs in this project.

## Verified input

The archive contained all 41,599 tracked paths, with 40,174 distinct Git blob IDs. For each path the audit compared the Git blob digest of the bytes with the recursive tree entry. GitHub emitted CRLF for one Android Gradle batch file. Restoring LF matched its recorded object. All other paths matched directly. Read symlink target text as data. Never follow the link or extract runnable files.

The scan examined 41,116 UTF-8 text files (8,558,283 lines), classified 456 binary assets and checked 27 symbolic links. Eight TypeScript files in the embedded Alchemy snapshot contain null characters and are included as source after parsing. Binary checks cover identity and format by extension. They do not prove licensing, rendering or runtime behaviour. Text screening covers UI, motion, accessibility, input, layout measurement, storage, platform APIs, transport, tests and legal markers. No inference of safety or quality follows from a marker.

The audit used the TypeScript 6.0.3 compiler API in syntax-only mode for all tracked non-link JS, JSX, TS, TSX, MJS, CJS, MTS and CTS files. It supplied each file as text to `createSourceFile` with its original path and the latest target. No project loading, plugins, emit, module execution or package installation. All 33,718 syntax trees parsed without diagnostics. This says nothing about type checking, tests or a production build.

| Scope | Paths | Text | Binary | Links | Parsed | Literal refs | Computed | With JSX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Embedded Alchemy | 24965 | 24823 | 126 | 16 | 20816 | 143520 | 89 | 497 |
| Embedded Effect | 4539 | 4527 | 12 | 0 | 3241 | 22743 | 39 | 1 |
| Web | 2383 | 2348 | 35 | 0 | 2302 | 23738 | 3 | 963 |
| Desktop | 391 | 391 | 0 | 0 | 362 | 3315 | 0 | 0 |
| Mobile | 2116 | 1972 | 143 | 1 | 1634 | 15158 | 8 | 608 |
| Mobile Nitro | 1553 | 1535 | 9 | 9 | 632 | 8001 | 1 | 256 |
| Server | 2101 | 2101 | 0 | 0 | 1908 | 24575 | 6 | 0 |
| Other apps | 168 | 82 | 86 | 0 | 37 | 54 | 0 | 0 |
| Shared packages | 2000 | 1997 | 3 | 0 | 1904 | 14231 | 0 | 0 |
| Other paths | 1383 | 1340 | 42 | 1 | 882 | 5210 | 12 | 0 |
| **Total** | 41599 | 41116 | 456 | 27 | 33718 | 260545 | 158 | 2325 |

The two embedded trees are external development references. Keep them out of scope for UI adoption, but include them in the syntax census. Literal references count import occurrences, re-exports, import-equals, dynamic imports and require calls, including explicit type imports. Computed targets have no literal specifier. JSX counts files with a JSX opening or self-closing element. Repeated paths with identical content can resolve relative references differently.

## What to isolate first

A component with one utility import can still touch most of the application. This affects the order of the first prototype.

1. [ComposerSurface.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ComposerSurface.tsx) and [button.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/ui/button.tsx) use the class-combining helper `cn`. The [utility module](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/lib/utils.ts#L1-L55) also imports the draft ID value from [composerDraftStore.ts](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/composerDraftStore.ts). The store leads to attachment, preview and client state. Prove the small component first, using a local module containing just the unmodified class helper and its two external libraries. Keep the upstream notice.
2. In an in-memory graph experiment, redirect only the 301 non-test web files with one import from that utility and exactly `{ cn }` as its sole binding. Leave all mixed imports alone. Among 56 non-test UI primitive files, **46** have a static path to the draft store before the change and **12** after it. The composer surface, work log and button each reach just two tracked or proposed local modules after the change. The hover card and chat still need separate adapters.
3. Keep the application bootstrap out of the pilot. The [normal startup](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/appInit.tsx#L286-L325) calls telemetry and client error reporting setup. This does not establish a network request. Take the [glass preference logic](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/appInit.tsx#L106-L122) separately. Instrument network, storage and shell calls in the isolated build. Block the first real send until every outbound path has an owner.
4. The web entry reaches two computed imports. Replace the [locale loader](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/i18n/initializeI18n.ts) with Huo's reviewed English and Spanish keys. Audit the [image decoder](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/lib/heicDecoder.ts) as a local optional asset. Require an offline test for each. Check generated mobile preview and device streams before adopting equivalent native behaviours.

| Entry | Static | With lazy imports | Client runtime | Contracts | External roots | Static after split |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [main.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/main.tsx) | 2186 | 2413 | 417 | 84 | 77 | 2187 |
| [AppRoot.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/AppRoot.tsx) | 693 | 693 | 234 | 79 | 23 | 694 |
| [ComposerSurface.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ComposerSurface.tsx) | 325 | 325 | 95 | 77 | 18 | 2 |
| [WorkLog.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/WorkLog.tsx) | 325 | 325 | 95 | 77 | 18 | 2 |
| [ThreadHoverCard.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/ThreadHoverCard.tsx) | 327 | 327 | 95 | 77 | 18 | 328 |
| [ModelPickerContent.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ModelPickerContent.tsx) | 548 | 548 | 201 | 78 | 23 | 549 |
| [SidebarThreadRow.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/sidebar/SidebarThreadRow.tsx) | 728 | 1106 | 291 | 79 | 46 | 729 |
| [MessagesTimeline.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/MessagesTimeline.tsx) | 1099 | 1311 | 307 | 81 | 51 | 1100 |
| [ChatComposer.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ChatComposer.tsx) | 1115 | 1410 | 327 | 79 | 66 | 1116 |
| [ChatView.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/ChatView.tsx) | 1524 | 1863 | 375 | 81 | 73 | 1525 |
| [Sidebar.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/Sidebar.tsx) | 837 | 1917 | 379 | 82 | 73 | 838 |
| [button.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/ui/button.tsx) | 324 | 324 | 95 | 77 | 18 | 2 |
| [dialog.tsx](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/ui/dialog.tsx) | 327 | 327 | 95 | 77 | 18 | 328 |

**How to read the experiment.** Count each reachable tracked file once per entry, including the entry. Static edges include value imports, re-exports and literal require calls. Add literal dynamic imports for the next column and the three breakdowns. Exclude declarations marked type-only. Resolve relative paths, the web source alias, extension substitution, directory index, workspace names and package exports. Stop at external package names, keeping scoped names intact. The final column repeats the static analysis with the isolated helper counted as one local module. Cycles count once.

There were no unresolved literal relative, web source alias or workspace imports from the non-test web source in this model. Seven mobile references need separate treatment. The older mobile tree references preview, device, text, third-party notices and native highlighting packages. Nitro references two generated stream files. Neither is a reason to require those native dependencies for Huo's web pilot.

This is a conservative source graph, **not shipped code size or a speed measurement**. A compiler can remove unused imports and tree-shake exports. Computed targets, build aliases, generated files, CSS, workers and external package internals can add edges. A reachable file need not run. Repeat with the actual bundler manifest and compare browser traces before accepting a performance claim.

## Screen inventory

The rows below count parsed source files by directory. Tests use filenames with `.test.`, `.spec.` or `.stories.` and test or fixture directories. The remaining columns omit those files. JSX counts syntax. Runtime and contracts count files with direct value references into those packages. Translation and Effect count direct imports from `gt-react` and `effect`. Key and A11y count text markers such as keyboard events, ARIA, role and accessibility properties. They can include comments, omit library behaviour and do not certify accessibility. Recheck with the keyboard and assistive technology.

The web source alone has 835 non-test files that reference the translation library and 712 that directly reference the client runtime. Introduce translation and state boundaries before porting feature areas. Start with the controls, then one real history row. Verify text length in both languages and the focus order before reproducing the remaining panels.

| Source | Parsed | Tests | JSX | Runtime | Contracts | Translation | Effect | Key | A11y |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| apps/web/src/ | 2287 | 602 | 763 | 712 | 357 | 835 | 352 | 191 | 598 |
| apps/desktop/src/ | 340 | 122 | 0 | 5 | 41 | 0 | 129 | 7 | 3 |
| apps/mobile/src/ | 1592 | 277 | 556 | 514 | 204 | 558 | 303 | 121 | 331 |
| apps/mobile-nitro/src/ | 584 | 62 | 256 | 312 | 131 | 0 | 184 | 19 | 10 |
| apps/server/src/ | 1608 | 548 | 0 | 0 | 405 | 0 | 884 | 0 | 3 |
| packages/client-runtime/src/ | 685 | 235 | 0 | 255 | 181 | 0 | 208 | 4 | 2 |
| packages/contracts/src/ | 115 | 25 | 0 | 0 | 83 | 0 | 89 | 0 | 1 |

### Web source by area

Direct children sit under the two root labels. The 45 rows below partition all 2,287 parsed files under the web source root.

| Source | Parsed | Tests | JSX | Runtime | Contracts | Translation | Effect | Key | A11y |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| (root) | 187 | 80 | 5 | 39 | 28 | 25 | 21 | 6 | 5 |
| assets | 5 | 1 | 0 | 3 | 1 | 2 | 2 | 0 | 0 |
| browser | 45 | 13 | 7 | 8 | 9 | 7 | 7 | 5 | 7 |
| cloud | 17 | 4 | 0 | 9 | 6 | 5 | 10 | 0 | 0 |
| components/(root) | 206 | 62 | 105 | 58 | 34 | 92 | 24 | 24 | 68 |
| components/auth | 6 | 2 | 3 | 3 | 3 | 3 | 2 | 0 | 1 |
| components/chat | 429 | 99 | 188 | 145 | 69 | 193 | 48 | 39 | 150 |
| components/clerk | 17 | 1 | 9 | 3 | 1 | 9 | 0 | 0 | 4 |
| components/cloud | 8 | 0 | 7 | 4 | 3 | 7 | 2 | 0 | 5 |
| components/desktop | 9 | 3 | 3 | 3 | 1 | 3 | 2 | 0 | 1 |
| components/device | 29 | 4 | 15 | 12 | 1 | 16 | 7 | 1 | 14 |
| components/diffs | 24 | 10 | 6 | 1 | 0 | 6 | 2 | 2 | 5 |
| components/files | 160 | 43 | 42 | 35 | 6 | 40 | 16 | 22 | 33 |
| components/guest | 6 | 2 | 2 | 3 | 4 | 3 | 3 | 1 | 1 |
| components/issue | 18 | 4 | 9 | 9 | 4 | 8 | 4 | 3 | 9 |
| components/mcp | 5 | 1 | 1 | 2 | 1 | 3 | 2 | 0 | 1 |
| components/media | 11 | 5 | 4 | 3 | 1 | 4 | 2 | 1 | 1 |
| components/onboarding | 6 | 2 | 4 | 3 | 1 | 4 | 3 | 1 | 3 |
| components/permissions | 3 | 1 | 1 | 0 | 0 | 2 | 0 | 0 | 1 |
| components/preview | 49 | 10 | 18 | 9 | 6 | 15 | 6 | 3 | 10 |
| components/promptLinks | 8 | 2 | 2 | 3 | 1 | 5 | 2 | 0 | 0 |
| components/pullRequest | 127 | 32 | 62 | 49 | 12 | 72 | 13 | 14 | 56 |
| components/recentThreads | 7 | 3 | 1 | 1 | 0 | 1 | 0 | 1 | 1 |
| components/search | 3 | 1 | 2 | 2 | 1 | 1 | 0 | 1 | 1 |
| components/settings | 263 | 61 | 154 | 116 | 86 | 170 | 55 | 36 | 133 |
| components/sidebar | 35 | 8 | 21 | 13 | 7 | 21 | 6 | 6 | 20 |
| components/terminal | 5 | 2 | 0 | 2 | 2 | 0 | 0 | 0 | 0 |
| components/ui | 62 | 6 | 47 | 1 | 0 | 9 | 1 | 3 | 33 |
| components/usage | 20 | 5 | 8 | 6 | 5 | 13 | 3 | 1 | 8 |
| components/workflows | 20 | 5 | 9 | 10 | 5 | 8 | 2 | 3 | 7 |
| components/wrapped | 16 | 0 | 7 | 2 | 1 | 6 | 0 | 2 | 7 |
| connection | 14 | 5 | 0 | 6 | 3 | 2 | 6 | 0 | 0 |
| environments | 8 | 2 | 0 | 4 | 2 | 2 | 4 | 0 | 0 |
| hooks | 95 | 24 | 1 | 42 | 12 | 20 | 18 | 4 | 1 |
| i18n | 6 | 1 | 1 | 1 | 0 | 3 | 0 | 0 | 0 |
| lib | 155 | 55 | 1 | 32 | 14 | 18 | 14 | 6 | 8 |
| markdown | 5 | 1 | 0 | 1 | 0 | 0 | 0 | 0 | 0 |
| observability | 4 | 1 | 0 | 1 | 0 | 0 | 3 | 0 | 0 |
| onboarding | 13 | 5 | 0 | 3 | 3 | 1 | 3 | 0 | 0 |
| routes | 49 | 0 | 17 | 3 | 4 | 5 | 4 | 0 | 1 |
| rpc | 1 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| shortcuts | 8 | 4 | 0 | 1 | 1 | 2 | 0 | 3 | 1 |
| speech | 29 | 8 | 1 | 6 | 2 | 7 | 6 | 3 | 2 |
| state | 88 | 19 | 0 | 55 | 17 | 21 | 48 | 0 | 0 |
| terminal | 6 | 5 | 0 | 0 | 0 | 1 | 0 | 0 | 0 |

## Visual and performance decisions

- **HF-05.** The 15 stylesheets in the web source have 3,748 lines. The 32 Huo static stylesheets have 9,557 lines, vendors included. The former also relies on generated utility CSS and inline classes, so line counts do not measure complexity or payload. Keep the upstream layout and overlay the semantic Huo colour roles. Check the [contrast](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/appearanceContrast.ts), [font](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/appearanceFonts.ts) and [default adoption](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/hooks/useDefaultTheme.ts) paths against [current local preferences](../../baton/static/theme.js). A device choice wins over any imported default. Use a single theme and locale bootstrap before the first paint.
- **HF-08.** The [history loading hook](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/sidebar/useThreadIntentPrefetch.ts) starts a read after 150 ms of mouse intent or on pointer down. It holds a subscription up to one second after leaving. Huo already [opens a glance](../../baton/static/thread-list.js) after 460 ms and cancels obsolete card requests. Showing a preview and preparing a conversation are different actions. Keep the visual delay independent. Compare the same fixtures with a fake clock and count requests, bytes and time until the first usable message. Permit one abortable, scoped read. Never acknowledge notifications, record a visit, start an agent or fetch other projects on hover. Count wasted bytes on a fast pass over 40 rows. Drop the optimisation if cost outweighs latency.
- **HF-10.** Huo's [card endpoint](../../baton/routes/chat.py) returns the last words and up to three PRs. The four-PR fixture exposes the limit. Keep the glance small and fetch the complete list only on expansion, reusing an existing authorized read where available. If a separate read is required, add it in Baton before consuming it. Never fabricate a count from a truncated array.
- **HF-11.** Huo's [current viewport logic](../../baton/static/chat-common.js) already distinguishes following output from keeping a new message in place. The [scroll model](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/timelineScrollAnchoring.ts) separates following the end, anchoring a new turn and reading older content. The [keyboard controller](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/pageScrollController.ts) handles navigation independently. Preserve these states across a sidebar resize, a late image and opening a child. Do not steal navigation keys from the editor, search box or IME.
- **HF-14.** The picker has a wider dependency surface than its visual shell. Keep existing Huo model discovery, remembered choices, reasoning validation and cached readiness. Exercise stale provider results while typing. A view change must not trigger login, pull a model or move an execution to the host.
- **HF-39 and HF-40.** The web and both mobile source trees have independent JSX surfaces. Preserve the existing Huo wrappers and test the shared responsive client with keyboard, safe areas, Back and sharing first. A native code transfer would require a separate build, app and permission review.

## Remaining evidence

Run the first build only after repository approval, licence and asset provenance checks, CI isolation and a restricted dependency review. Compare a synthetic profile against the existing Huo benchmark and save import, network, CPU, layout, memory and recovery evidence. Keep upstream revision, patch manifest and rollback alongside that report. Repeat the inventory when the parent changes. The counts here apply only to the pinned inputs.
