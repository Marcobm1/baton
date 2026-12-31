# Inventory and migration register

[Proposal](../huo-fork.md) · [Code comparison](sources.md) · [All Huo operations](routes.csv) · [HF-41 results and open defects](parity.md)

## Scope and method

This is a static study on 27 December 2026. A recursive, non-truncated Git tree at [d43d9ad1](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7) contains **41,599 blobs** and 6,018 directory entries. The counts include tests, media and 27 symbolic links. Every tracked path was inventoried. Two embedded reference trees account for 29,504 blobs. The other 12,095 include source, tests, manifests, vendors, documentation and assets. None of those counts is a count of features.

The [whole-tree audit](audit.md) verifies every path, scans all 41,116 text files and parses all 33,718 JavaScript and TypeScript sources. It separates the application's dependency graph from the two embedded references. The 456 binary assets and 27 symbolic links were checked without running or following them. See the [experiment](audit.md#what-to-isolate-first) before deciding that a component is independent.

For the first targeted pass the GitHub connector supplied **326 selected files**, including 249 under the web app. The selection includes every file under web routes, UI primitives and the sidebar subdirectory. File contents were scanned for dependencies and relevant implementation and test sections were inspected. The [sample register](sources.csv) counts lines and distinct literal module references, including type imports. The sample columns below refer to that first pass only. This study includes automated analysis of the entire repository and targeted reading, with no upstream execution, manual reading of every line or production build.

Of the 62 files in web UI primitives, 28 mention Base UI and only two reference the shared client runtime. In the 35 sidebar modules and tests, 15 reference it. This text scan includes types and comments. It motivates starting with primitives and testing the row adapter early. Of 49 web route files, 48 contain the file-route factory name and nine contain a before-load hook. Recheck session and feature gates when replacing the root.

Huo is [75770ae8](https://github.com/Marcobm1/baton/tree/75770ae8f1a808cf34a02c9c35f47d1c2ab30a99). All 1,478 tracked files were checked against this tree including Git line-ending normalization. There are 66 files under `baton/templates`. Under `baton/static` there are 140 JavaScript files and 32 stylesheets, including vendors. The [source comparison](sources.md) focuses on the relevant code and the owner's four visual states. Existing screenshots use invented data. There is no inference about the running installation or the user's accounts.

## Whole-tree accounting

Each file belongs to one row here. Subdirectories in later tables are included in these counts.

| Area | Tracked files | Initial sample | First disposition |
| --- | ---: | ---: | --- |
| [apps/web](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web) | 2,383 | 249 | Primary client. Preserve upstream components and tests with an isolated Huo entry. |
| [apps/desktop](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/desktop) | 391 | 5 | Compare window and bridge semantics. Keep Huo shell and update contract. |
| [apps/mobile](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/mobile) | 2,116 | 6 | Shipping native app per upstream client parity notes. Extract behaviour and test cases. |
| [apps/mobile-nitro](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/mobile-nitro) | 1,553 | 6 | Successor per the same notes. Compare navigation, keyboard, thread and picker separately. |
| [apps/server](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/server) | 2,101 | 9 | Trace data ownership, permission, scheduling, persistence and reconnect expectations. Keep Huo execution. |
| [apps/docs](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/docs) | 9 | 1 | Documentation presentation only. |
| [apps/marketing](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/marketing) | 159 | 1 | Separate public site. Out of the product build. |
| [packages](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages) | 2,000 | 18 | Assess each shared package below. Separate pure functions from server or credential ownership. |
| [scripts](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/scripts) | 564 | 2 | Performance and build references. Review before execution. |
| [infra](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/infra) | 228 | 0 | Exclude relay, deployment and shared cache infrastructure from the local product. |
| [docs](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/docs) | 96 | 22 | Compare architecture, interaction, client parity and operational guidance against code. |
| [oxlint-plugin-t3code](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/oxlint-plugin-t3code) | 84 | 2 | Evaluate reusable accessibility, translation, style and performance checks. |
| [evals](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/evals) | 80 | 0 | Evaluation fixtures and harnesses. No accounts or external calls. |
| [.github](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.github) | 72 | 1 | Audit workflow scope and release triggers. No inherited jobs enabled by default. |
| [native](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/native) | 70 | 0 | Platform modules and binaries need an explicit use case and packaging review. |
| [patches](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/patches) | 58 | 0 | Check patch application, integrity and dependency provenance before building. |
| [assets](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/assets) | 43 | 0 | Review ownership and replace branding. Do not copy upstream icons. |
| [third-party-licenses](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/third-party-licenses) | 9 | 0 | Retain applicable notices alongside redistributed source and bundled assets. |
| [packaging](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packaging) | 5 | 0 | Review packaging assumptions and application IDs. |
| [.repos/alchemy](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.repos/alchemy) | 24,965 | 0 | Embedded project. Index separately. Outside the UI port. |
| [.repos/effect](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.repos/effect) | 4,539 | 0 | Embedded project. Trace actual pinned runtime dependencies via manifests. |
| [.agents](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.agents) | 32 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [.cargo](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.cargo) | 1 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [.claude](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.claude) | 1 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [.cursor](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.cursor) | 2 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [.devcontainer](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.devcontainer) | 3 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [.macroscope](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.macroscope) | 6 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [.vite-hooks](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.vite-hooks) | 1 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [.vscode](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/.vscode) | 3 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| [skills](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/skills) | 1 | 0 | Repository metadata and developer tooling. Exclude from the product. |
| Root files | 24 | 4 | Manifests, licensing, lockfile, workspace configuration and root documents. |
| **Total** | **41,599** | **326** | |

## Shared packages

The fork is a source baseline. Keep tree history, and make the shipped entry select only the tested dependencies it actually requires. Counts include tests and supporting files.

| Packages | Files | Review boundary |
| --- | ---: | --- |
| [client-runtime](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/client-runtime) | 723 | Thread projection, model ranking, layout and reconnect concepts. Isolate platform and transport owners. |
| [shared](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/shared) | 378 | Candidate parsing, search and presentation helpers. |
| [contracts](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/contracts) | 118 | Reference data shapes. Huo validates its own operations. |
| [provider-acp-registry](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-acp-registry), [provider-acp](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-acp), [provider-copilot](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-copilot), [provider-core](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-core), [provider-cursor](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-cursor), [provider-fx](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-fx), [provider-kiro](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-kiro), [provider-muse](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-muse), [provider-opencode](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-opencode), [provider-pi](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-pi), [provider-testing](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/provider-testing) | 375 | Provider-specific capabilities and tests. Retain Huo CLI boundaries. |
| [effect-acp](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/effect-acp), [effect-codex-app-server](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/effect-codex-app-server) | 43 | Protocol reference. Do not start a parallel provider service. |
| [source-control-azure-devops](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-azure-devops), [source-control-bitbucket-data-center](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-bitbucket-data-center), [source-control-bitbucket](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-bitbucket), [source-control-core](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-core), [source-control-cursor-origin](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-cursor-origin), [source-control-definitions](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-definitions), [source-control-forgejo](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-forgejo), [source-control-gitcafe](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-gitcafe), [source-control-github](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-github), [source-control-gitlab](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-gitlab), [source-control-tanstack-source](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-tanstack-source), [source-control-testing](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/source-control-testing) | 285 | Use GitHub affordances. Other hosts have no default integration. |
| [issue-tracker-jira](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/issue-tracker-jira), [issue-tracker-linear](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/issue-tracker-linear) | 22 | External account integrations stay out. |
| [secret-provider-core](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/secret-provider-core), [secret-provider-definitions](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/secret-provider-definitions), [secret-provider-onepassword](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/secret-provider-onepassword) | 17 | Keep credential and secret handling outside the client. |
| [terminal-ghostty](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/terminal-ghostty) | 15 | Compare selection, links, input and rendering before considering a renderer swap. |
| [ssh](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/ssh) | 13 | No new remote endpoint. |
| [tailscale](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/tailscale) | 6 | Keep the current pairing and network policy. |
| [audio-cpp](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/packages/audio-cpp) | 5 | Compare local voice behaviour. No new download. |

## Web components

[Desktop, mobile and mobile-nitro scope](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/docs/internals/18_client-parity.md). Each group below has a lead review slice. A name match never implies that the target feature already works. HF-41 records explicit exclusions and missing capabilities.

| Directory under web components | Files | Initial sample | Lead |
| --- | ---: | ---: | --- |
| [auth](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/auth) | 6 | 1 | HF-36 |
| [chat](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat) | 429 | 37 | HF-10 |
| [clerk](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/clerk) | 17 | 0 | HF-41 |
| [cloud](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/cloud) | 8 | 0 | HF-41 |
| [desktop](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/desktop) | 9 | 0 | HF-07 |
| [device](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/device) | 35 | 1 | HF-41 |
| [diffs](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/diffs) | 26 | 2 | HF-24 |
| [files](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/files) | 170 | 2 | HF-23 |
| [guest](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/guest) | 6 | 0 | HF-41 |
| [issue](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/issue) | 18 | 1 | HF-26 |
| [mcp](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/mcp) | 14 | 1 | HF-38 |
| [media](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/media) | 11 | 1 | HF-12 |
| [onboarding](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/onboarding) | 6 | 2 | HF-15 |
| [permissions](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/permissions) | 3 | 0 | HF-17 |
| [preview](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/preview) | 49 | 1 | HF-28 |
| [promptLinks](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/promptLinks) | 8 | 0 | HF-09 |
| [pullRequest](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/pullRequest) | 129 | 2 | HF-26 |
| [recentThreads](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/recentThreads) | 7 | 0 | HF-08 |
| [search](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/search) | 3 | 1 | HF-09 |
| [settings](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/settings) | 264 | 7 | HF-36 |
| [sidebar](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/sidebar) | 35 | 35 | HF-08 |
| [terminal](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/terminal) | 5 | 1 | HF-27 |
| [ui](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/ui) | 62 | 62 | HF-06 |
| [usage](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/usage) | 20 | 1 | HF-37 |
| [workflows](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/workflows) | 21 | 4 | HF-34 |
| [wrapped](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/wrapped) | 16 | 0 | HF-41 |
| Top-level component files | 206 | 24 | HF-07 through HF-28 |

## All web route files and Huo templates

The left and right columns are grouped by their primary review task. These are route files and template files, not counts of screens. Multiple routes can share one layout. Some integrations move to the exclusion review rather than into the shipped app.

| Review | 49 upstream route files | 66 Huo template files |
| --- | --- | --- |
| HF-05 | `_chat.settings.appearance.tsx` |  |
| HF-06 |  | `_macros.html`, `error.html` |
| HF-07 | `__root.tsx`, `_chat.$environmentId.$threadId.tsx`, `_chat.index.tsx`, `_chat.tsx`, `threads.$environmentId.$threadId.tsx` | `_rail.html`, `base.html`, `chat.html` |
| HF-08 | `_chat.settings.archived.tsx`, `_chat.settings.threads.tsx` | `_threads.html` |
| HF-09 | `_chat.settings.keybindings.tsx` |  |
| HF-12 |  | `diagram_frame.html`, `visual_frame.html` |
| HF-13 | `_chat.draft.$draftId.tsx`, `_chat.new.tsx` | `_agents.html` |
| HF-14 |  | `_model_picker.html` |
| HF-15 | `_chat.settings.providers.tsx`, `welcome.tsx` | `_agent_accounts.html` |
| HF-19 | `_chat.settings.voice.tsx` | `_voice.html` |
| HF-20 |  | `_chat_debate.html` |
| HF-24 | `_chat.settings.diffs.tsx` |  |
| HF-25 | `_chat.settings.projects.tsx`, `_chat.settings.worktrees.tsx` |  |
| HF-26 | `_chat.issues.tsx`, `_chat.pull-requests.tsx` | `_pr_files.html`, `_pr_patch.html`, `pulls.html` |
| HF-29 | `projects.$projectKey.tsx` | `project.html`, `projects.html` |
| HF-30 |  | `inbox.html` |
| HF-31 |  | `_execution.html`, `_failed_logs.html`, `_race.html`, `task.html`, `task_new.html`, `tasks.html` |
| HF-32 |  | `aides.html`, `notes.html` |
| HF-33 |  | `orchestration.html`, `orchestration_live.html`, `townhall.html`, `townhall_detail.html`, `townhall_history.html` |
| HF-34 | `_chat.settings.scheduled-tasks.tsx`, `_chat.workflows.tsx` | `_scheduled_tabs.html`, `flows.html`, `recurring.html` |
| HF-35 |  | `_learn.html`, `_learn_answer.html`, `_learn_help.html`, `_learn_log.html`, `_learn_log_asks.html`, `_learn_quiz.html`, `_learn_top.html`, `learn.html`, `learn_entry.html`, `learn_library.html`, `learn_part.html`, `learn_reading.html`, `learn_readings.html`, `learn_review.html`, `learn_session.html`, `learn_subject.html`, `learn_topic.html` |
| HF-36 | `_chat.settings.about.tsx`, `_chat.settings.access.tsx`, `_chat.settings.browser.tsx`, `_chat.settings.chat.tsx`, `_chat.settings.connections.tsx`, `_chat.settings.devices.tsx`, `_chat.settings.general.tsx`, `_chat.settings.integrations.tsx`, `_chat.settings.open-source-licenses.tsx`, `_chat.settings.snap-shot.tsx`, `_chat.settings.source-control.tsx`, `_chat.settings.tsx`, `pair.tsx` | `login.html`, `pair.html`, `settings.html` |
| HF-37 | `_chat.usage.tsx` | `_charts.html`, `_usage.html`, `delegation.html`, `delivery.html`, `evidence.html`, `models.html`, `quotas.html`, `ranking.html` |
| HF-38 | `_chat.settings.diagnostics.tsx`, `_chat.settings.maintenance.tsx`, `_chat.settings.storage.tsx`, `_chat.settings.tools.tsx` | `inspection.html`, `machines.html`, `tools.html` |
| HF-41 | `_chat.linked.$viaEnvironmentId.$linkedEnvironmentId.$linkedThreadId.tsx`, `_chat.settings.beta.tsx`, `_chat.settings.labs.tsx`, `_chat.settings.secrets.tsx`, `approve-agent.tsx`, `connect-agent.tsx`, `connect.tsx`, `guest.tsx`, `wrapped.tsx` |  |

## Huo server inventory

Read the registered `ROUTERS` and the metadata of the declared endpoints from the isolated Huo checkout, without creating an application, calling handlers or connecting to a provider. The [method and path register](routes.csv) has **464 distinct method/path pairs** in 46 routers. These include 196 GET, 260 POST, 7 DELETE and 1 PATCH. Counts exclude middleware, static mounts and framework-generated endpoints. Line references refer to Huo at the pinned revision. Review the endpoint, its dependencies and middleware before exposing each operation.

| Router source | GET | POST | Other | Review slices |
| --- | ---: | ---: | ---: | --- |
| [agent_tools.py](../../baton/routes/agent_tools.py) | 3 | 10 | 0 | HF-14, HF-15, HF-38 |
| [aide_cards.py](../../baton/routes/aide_cards.py) | 0 | 2 | 0 | HF-32 |
| [aide_changes.py](../../baton/routes/aide_changes.py) | 0 | 2 | 0 | HF-32 |
| [aides.py](../../baton/routes/aides.py) | 3 | 7 | 0 | HF-32 |
| [api.py](../../baton/routes/api.py) | 10 | 0 | 0 | HF-09, HF-12, HF-29, HF-31, HF-37, HF-40, HF-42 |
| [app.py](../../baton/routes/app.py) | 2 | 1 | 0 | HF-39, HF-42 |
| [auth.py](../../baton/routes/auth.py) | 1 | 2 | 0 | HF-36 |
| [chat.py](../../baton/routes/chat.py) | 19 | 41 | 3 | HF-04, HF-07, HF-08, HF-13, HF-14, HF-15, HF-16, HF-17, HF-18, HF-19, HF-21 |
| [chat_list.py](../../baton/routes/chat_list.py) | 3 | 4 | 0 | HF-08 |
| [chat_projects.py](../../baton/routes/chat_projects.py) | 7 | 10 | 0 | HF-29 |
| [cleaning.py](../../baton/routes/cleaning.py) | 2 | 3 | 0 | HF-38 |
| [compare.py](../../baton/routes/compare.py) | 2 | 3 | 0 | HF-24 |
| [copies.py](../../baton/routes/copies.py) | 2 | 5 | 0 | HF-25 |
| [devices.py](../../baton/routes/devices.py) | 3 | 4 | 2 | HF-36 |
| [flows.py](../../baton/routes/flows.py) | 6 | 5 | 0 | HF-34 |
| [hooks.py](../../baton/routes/hooks.py) | 0 | 1 | 0 | HF-34 |
| [inbox.py](../../baton/routes/inbox.py) | 1 | 0 | 0 | HF-30 |
| [learn.py](../../baton/routes/learn.py) | 14 | 17 | 0 | HF-35 |
| [learn_log.py](../../baton/routes/learn_log.py) | 4 | 8 | 0 | HF-35 |
| [learn_session.py](../../baton/routes/learn_session.py) | 1 | 2 | 0 | HF-35 |
| [machines.py](../../baton/routes/machines.py) | 4 | 22 | 0 | HF-30, HF-38 |
| [mcp.py](../../baton/routes/mcp.py) | 3 | 5 | 0 | HF-38 |
| [models.py](../../baton/routes/models.py) | 1 | 1 | 0 | HF-37 |
| [notes.py](../../baton/routes/notes.py) | 2 | 2 | 0 | HF-32 |
| [orchestration.py](../../baton/routes/orchestration.py) | 7 | 13 | 1 | HF-33 |
| [outside.py](../../baton/routes/outside.py) | 4 | 3 | 0 | HF-41 |
| [projects.py](../../baton/routes/projects.py) | 4 | 6 | 0 | HF-29 |
| [pull_watch.py](../../baton/routes/pull_watch.py) | 2 | 1 | 0 | HF-26 |
| [pulls.py](../../baton/routes/pulls.py) | 9 | 2 | 0 | HF-26 |
| [push.py](../../baton/routes/push.py) | 1 | 2 | 1 | HF-30 |
| [quotas.py](../../baton/routes/quotas.py) | 2 | 3 | 0 | HF-37 |
| [race.py](../../baton/routes/race.py) | 0 | 2 | 0 | HF-31 |
| [ranking.py](../../baton/routes/ranking.py) | 4 | 1 | 0 | HF-37 |
| [recurring.py](../../baton/routes/recurring.py) | 2 | 6 | 1 | HF-34 |
| [settings.py](../../baton/routes/settings.py) | 5 | 5 | 0 | HF-36 |
| [shift_left.py](../../baton/routes/shift_left.py) | 1 | 3 | 0 | HF-32 |
| [tasks.py](../../baton/routes/tasks.py) | 12 | 13 | 0 | HF-19, HF-31 |
| [terminals.py](../../baton/routes/terminals.py) | 4 | 8 | 0 | HF-27 |
| [tools.py](../../baton/routes/tools.py) | 1 | 2 | 0 | HF-38 |
| [townhall.py](../../baton/routes/townhall.py) | 9 | 10 | 0 | HF-20, HF-33, HF-34 |
| [voice.py](../../baton/routes/voice.py) | 1 | 3 | 0 | HF-19 |
| [web_view.py](../../baton/routes/web_view.py) | 3 | 8 | 0 | HF-28 |
| [work.py](../../baton/routes/work.py) | 5 | 1 | 0 | HF-31 |
| [workbench.py](../../baton/routes/workbench.py) | 20 | 6 | 0 | HF-23, HF-24, HF-25 |
| [workers.py](../../baton/routes/workers.py) | 5 | 2 | 0 | HF-21 |
| [workspace.py](../../baton/routes/workspace.py) | 2 | 3 | 0 | HF-13, HF-16, HF-30, HF-31 |

## Historical features to recheck

The [earlier audit](../t3code-parity.md) compared different versions. Its original 662 rows have been grouped by source section. They can overlap. Their old statuses are not today's status. The [HF-41 register](parity.md#feature-register) assigns each row one result, source, test and reason. Use **working**, **partial**, **missing**, **deliberately excluded** or **superseded**. Tracking a section here does not reopen owner decisions.

| Original section | Rows | First review |
| --- | ---: | --- |
| [Writing a message](../../docs/t3code-parity/a-composer.md) | 10 | HF-13 |
| [Attachments](../../docs/t3code-parity/a-composer.md) | 17 | HF-19 |
| [Sending, queue, steer](../../docs/t3code-parity/a-composer.md) | 10 | HF-18 |
| [Commands, mentions, context](../../docs/t3code-parity/a-composer.md) | 18 | HF-13 |
| [History, stash, links](../../docs/t3code-parity/a-composer.md) | 10 | HF-13 |
| [Reading the conversation](../../docs/t3code-parity/a-composer.md) | 27 | HF-11 |
| [Changing course](../../docs/t3code-parity/a-composer.md) | 7 | HF-18 |
| [Questions, approvals, plans, banners](../../docs/t3code-parity/a-composer.md) | 16 | HF-17 |
| [Permission modes](../../docs/t3code-parity/a-composer.md) | 6 | HF-17 |
| [Subagents](../../docs/t3code-parity/a-composer.md) | 5 | HF-21 |
| [Voice and read aloud](../../docs/t3code-parity/a-composer.md) | 9 | HF-19 |
| [Screen capture and visual answers](../../docs/t3code-parity/a-composer.md) | 4 | HF-12 |
| [Models, effort, generated text](../../docs/t3code-parity/a-composer.md) | 12 | HF-14 |
| [Other keys](../../docs/t3code-parity/a-composer.md) | 3 | HF-09 |
| [Sidebar and thread list](../../docs/t3code-parity/b-conversations.md) | 26 | HF-08 |
| [Thread actions](../../docs/t3code-parity/b-conversations.md) | 18 | HF-08 |
| [Snooze, settle and triage](../../docs/t3code-parity/b-conversations.md) | 9 | HF-30 |
| [Activity log and reading a thread](../../docs/t3code-parity/b-conversations.md) | 4 | HF-11 |
| [Search and command palette](../../docs/t3code-parity/b-conversations.md) | 13 | HF-09 |
| [Keyboard shortcuts and focus](../../docs/t3code-parity/b-conversations.md) | 12 | HF-09 |
| [Notifications](../../docs/t3code-parity/b-conversations.md) | 8 | HF-30 |
| [Workflows and scheduled tasks](../../docs/t3code-parity/b-conversations.md) | 10 | HF-34 |
| [Issues and pull request lists](../../docs/t3code-parity/b-conversations.md) | 5 | HF-26 |
| [Onboarding, migration, triage and help](../../docs/t3code-parity/b-conversations.md) | 8 | HF-15 |
| [Right panel](../../docs/t3code-parity/c-panel-git.md) | 11 | HF-10 |
| [Diffs and files](../../docs/t3code-parity/c-panel-git.md) | 34 | HF-23 |
| [Git actions and source control](../../docs/t3code-parity/c-panel-git.md) | 23 | HF-25 |
| [Pull requests and issues](../../docs/t3code-parity/c-panel-git.md) | 27 | HF-26 |
| [Worktrees, copies and multi-repo](../../docs/t3code-parity/c-panel-git.md) | 19 | HF-25 |
| [Scripts and t3.json](../../docs/t3code-parity/c-panel-git.md) | 9 | HF-25 |
| [Terminal](../../docs/t3code-parity/c-panel-git.md) | 13 | HF-27 |
| [Browser preview](../../docs/t3code-parity/c-panel-git.md) | 23 | HF-28 |
| [Tools and MCP](../../docs/t3code-parity/c-panel-git.md) | 7 | HF-38 |
| [Projects and project settings](../../docs/t3code-parity/c-panel-git.md) | 15 | HF-29 |
| [Usage: limits and quota](../../docs/t3code-parity/d-settings.md) | 18 | HF-37 |
| [Usage: history and cost](../../docs/t3code-parity/d-settings.md) | 17 | HF-37 |
| [Providers: setup, status, instances](../../docs/t3code-parity/d-settings.md) | 19 | HF-15 |
| [Models and per-turn options](../../docs/t3code-parity/d-settings.md) | 17 | HF-14 |
| [Load balancing and text generators](../../docs/t3code-parity/d-settings.md) | 4 | HF-41 |
| [Secrets](../../docs/t3code-parity/d-settings.md) | 3 | HF-41 |
| [Appearance and typography](../../docs/t3code-parity/d-settings.md) | 18 | HF-05 |
| [Settings and search](../../docs/t3code-parity/d-settings.md) | 3 | HF-36 |
| [Diagnostics and telemetry](../../docs/t3code-parity/d-settings.md) | 11 | HF-38 |
| [Background activity](../../docs/t3code-parity/d-settings.md) | 4 | HF-38 |
| [Storage](../../docs/t3code-parity/d-settings.md) | 5 | HF-38 |
| [Updates and service](../../docs/t3code-parity/d-settings.md) | 10 | HF-42 |
| [Policy and licences](../../docs/t3code-parity/d-settings.md) | 2 | HF-01 |
| [Installed app and phone basics](../../docs/t3code-parity/e-phone-remote.md) | 30 | HF-40 |
| [Notifications and glanceable state](../../docs/t3code-parity/e-phone-remote.md) | 9 | HF-30 |
| [Reaching the PC from elsewhere](../../docs/t3code-parity/e-phone-remote.md) | 17 | HF-36 |
| [Guests, outside agents](../../docs/t3code-parity/e-phone-remote.md) | 4 | HF-41 |
| [Devices (phone emulators beside a thread)](../../docs/t3code-parity/e-phone-remote.md) | 4 | HF-41 |
| [Command line, install, desktop app](../../docs/t3code-parity/e-phone-remote.md) | 15 | HF-39 |
| [First run and Labs](../../docs/t3code-parity/e-phone-remote.md) | 4 | HF-15 |

## Remaining source review

HF-01 uses the [completed static census](audit.md) as its baseline. The next review concerns what Huo will actually ship.

1. Recheck ancestry and any changed objects against the pinned source before adopting them. Keep references and generated work outside the client unless a dependency proves necessary.
2. Review notices, third-party terms, fonts, icons, binaries and generated assets in the selected build. Check provenance independently of file hashes.
3. Trace every web entry through package exports, aliases, providers, environment flags, dynamic imports, worker scripts, theme assets, platform bridges and CSS. Include the two mobile trees, desktop and server where they constrain UI behaviour. Compare reachable code with the supplied visual states and the historical parity rows.
4. Review side effects, network destinations, permissions, storage, updater and account paths before running a build. Preserve the upstream test cases that explain interactions. Assign a responsible HF item to every reachable surface. An unknown privileged import blocks the pilot.
5. Compare this static map with the actual isolated build in HF-03. Report missing, unexpected and unused modules separately. Record the original commit, adopted code and Huo patch for every component in the pilot.

## Limits of this study

The [pilot record](pilot.md) covers the selected build graph and fork. Open evidence for the full client includes first usable paint against an equivalent Huo baseline, genuine desktop and physical phone behaviour, the legal and licence review of any bundled third-party assets, and the cost of rebasing. Product approval and a release rehearsal come before rollout. The upstream account, guest, external-agent import, emulator, telemetry and hosted-service paths are not part of this proposal. Preserve the existing Huo integration API for authorized callers and retain deferred owner decisions.
