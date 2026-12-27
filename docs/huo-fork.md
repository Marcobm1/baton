# Huo as a fork · proposal for review

**28 December 2026 · Composer and drafts pilot in review.** HF-01 through HF-04 cover the [independent fork](https://github.com/Marcobm1/huo-client), the existing UI and the read-only sample. See the [pilot record](huo-fork/pilot.md) and [existing UI baseline](huo-fork/baseline.md). [HF-05](huo-fork/appearance.md) adds neutral and Huo palettes. [HF-06](huo-fork/controls.md) adds the shared controls to the pilot. [HF-07](huo-fork/frame.md) adds Projects and one adjustable sidebar. [HF-08](huo-fork/history.md) adds history and previews. [HF-09](huo-fork/commands.md) adds command search, focus and routes. [HF-10](huo-fork/details.md) adds adaptive details and linked worker tabs. [HF-11](huo-fork/timeline.md) adds a virtual timeline and whole-conversation controls. [HF-12](huo-fork/output.md) adds grouped tool activity, commands and rich answers. [HF-13](huo-fork/composer.md) adds the rich composer and optional draft recovery. HF-14 through HF-44 remain open. No cutover is scheduled. Keep [STATUS](../STATUS.md) authoritative.

[Whole-tree audit](huo-fork/audit.md) · [Source comparison](huo-fork/sources.md) · [Coverage and exclusions](huo-fork/coverage.md) · [Huo method and path register](huo-fork/routes.csv) · [Original comparison](t3code-parity.md) · [Last shipped pass](huo-workspace.md#delivery-plan)

## Client and service boundary

**Huo now has a fork with upstream Git history.** The pilot starts at [pingdotgg/t3code, d43d9ad1](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7). Keep [Marcobm1/baton, 75770ae8](https://github.com/Marcobm1/baton/tree/75770ae8f1a808cf34a02c9c35f47d1c2ab30a99) as the service, data owner and distribution point for existing installations. The fork becomes the source of the new Huo interface. One service runs agents, owns permissions and records history.

This changes the earlier [reference-only approach](huo-2.md). Keep its interaction and safety rules. Use the actual React components, layouts, styles and tests, maintaining small, traceable changes on top. A second round of isolated CSS patches would leave Huo maintaining its own implementation of every interaction. Starting both complete servers would introduce two authorities for a thread, an approval and a working copy.

### What changed after following the imports

The [complete static pass](huo-fork/audit.md) verified all 41,599 paths and parsed 33,718 JavaScript and TypeScript files. The first prototype isolates the class helper used by the composer. Even a button imports the draft store indirectly. A source graph experiment reduces that coupling from 46 of 56 basic controls to 12 of 56. This is a feasibility clue. It cannot predict browser performance.

Three other findings affect the sequence. Start translation and state adapters before feature panels. Keep Huo's preview delay independent of preparing a conversation for a likely click. Test the four-PR reference against the current three-PR preview limit before promising a complete list.

### What the owner should see first

One window with the Huo mark, a single resizable history column, search and New at the top, project and thread in the title bar, a readable conversation, an aligned glass composer and optional Details. Opening a child thread or a change should preserve the original conversation, draft and position. A narrow window turns the inspector into a sheet. The same fixture must work with a mouse, by keyboard and on touch.

Use the supplied screenshots as private visual references. Recreate their four *states* with synthetic data. Compare frame, history preview, model menu, then a child beside its parent. The supplied images belong outside the public repository. Where the source revision differs from a screenshot, record the difference. Keep Huo's identity and visual signatures on every client.

| Decision | Recommended starting point | Cost or trade-off |
| --- | --- | --- |
| Source | Public `Marcobm1/huo-client`, branch `huo`, parent `d43d9ad1`. Its inherited automation is disabled. The Baton remotes stay unchanged. | Two repositories need a versioned release contract. |
| Backend | FastAPI remains the only live backend. Adapt the fork's components at the client boundary. | The largest uncertainty is reconciling thread state across transports. Prove this before porting every screen. |
| Visual default | Neutral light/dark with system mode for new profiles. Add **Huo** as a first-class palette with Paper and Night. Respect existing explicit choices, contrast, widths and text size. | Existing users keep their familiar appearance. Offer a one-action preview and restore. |
| Navigation | Keep Projects at `/` and existing deep links. Use one sidebar, an accessible workspace switcher and command search. Preserve a shortcut to Inbox and pending approvals. | Removing the permanent icon rail must not bury daily actions. Check discovery before switching defaults. |
| Delivery | Web first, then the current Electron window and Android WebView with the same build. | Native-only features stay outside the first cut. A separate native rewrite requires its own evidence. |

### Four private references, four repeatable checks

Use a synthetic project with a long title, one open PR, four prior PRs, four providers, a running worker and a completed worker. Keep the four personal screenshots out of public fixtures and test reports. For each check, save the two rendered states, viewport and font settings, measured rectangles, visible focus target and one trace of requests. Record deviations imposed by the platform or by Huo permissions.

| Reference | Preserve from the fork | Test with Huo data |
| --- | --- | --- |
| Full window | The breadcrumb, resizable history, aligned transcript and layered composer share one frame. Details uses the free space. | Open a long conversation at 1920px. Resize through 1440 to 390. Keep the last line, Stop, project and active thread reachable. No second permanent icon column. |
| History preview | A compact preview next to the active row, with the project, host, branch, model and linked work in order. | Move quickly across two rows with different PRs. Verify the second preview never picks up the first response. Open with focus or tap, close with Escape or Back and retain the same list position. |
| Model and reasoning | Provider rail, search, favourite, model list and effort column within one surface. Align the selected state with its actual capabilities. | Change provider with an unsent draft and 5% quota left. Keep the full Spanish reset date, mode and focus. Reject a late result. No launch, list reload or silent permission change. |
| Parent and child | Related agent rows open a separate tab or panel. Keep the parent transcript visible when space allows. | Open a completed worker and then a waiting one. See the approval on the right thread. Close and return to the same parent draft, caret and scroll anchor. Repeat on the phone as a full sheet. |

## Ownership and the first technical test

1. **Fork source.** Keep a clean upstream baseline. First review the [MIT notice](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/LICENSE), [branding policy](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/TRADEMARK.md), patches, assets, fonts, bundled licences and build scripts. Preserve notices in code and distribution. Publish the unofficial origin in documentation and legal notices. Use Huo names, icons, app IDs, package names, installers, endpoints and release feeds. Exclude upstream logos, domains, branded assets and hosted flows from the product.
2. **Web entry.** A Huo entry inside the fork mounts the original UI and its layout logic. Keep reusable presentation and pure selectors close to upstream. Put environment-specific reads, commands and subscriptions behind small typed interfaces. Replace account, cloud, telemetry, secrets and update integrations at the import boundary. Verify the shipped dependency graph and network traffic. Never run upstream workflows, install hooks or desktop preload code by inheritance.
3. **Transport.** The client converts Huo responses to the view data each component needs. Keep Huo's session, origin checks, POST tokens, device scopes, cancellation and reconnection semantics. No broad RPC proxy, second agent process or extra listening port. Add a narrow versioned read endpoint in Baton only where existing routes cannot supply a screen. A missing capability stays unavailable with a reason.
4. **Delivery.** Build static web assets in isolated CI from a pinned, reviewed source revision and lockfile. Record source, build, compatibility range, licence inventory and hashes. A separate Baton integration PR pins one verified bundle and its manifest for a milestone. Serve it from the same origin. Do not fetch code at runtime. Reject missing, incompatible or tampered files before activation. Keep Node, pnpm and desktop compilation off the running PC. Measure bundle size and update time before choosing final packaging.
5. **Compatibility.** Keep the current Jinja client available through an explicit fallback. Start with a separate opt-in UI entry. No simultaneous legacy and React handlers on one page. No schema conversion for the pilot. Transitions to legacy pages use their normal URLs and a saved return location. Preserve authentication, shared files, PWA links and `X-Huo-Build`. Serve one compatible build to a tab for the life of a turn. A version mismatch offers a safe reload after draft protection.

**Feasibility gate.** With the actual fork and a fake Huo adapter, render one saved conversation, select another and come back. Then repeat using a temporary Huo server and read-only routes. Verify there is no upstream backend, hosted login, telemetry or paid request. Collect a dependency report showing precisely which original components run. If a view still needs the entire upstream runtime, extract its view and keep the original visual logic. Document the patch cost. Stop for review if this requires emulating the complete orchestration protocol.

### Contract examples to prove before any real send

| Client operation | Existing Huo boundary | Test obligation |
| --- | --- | --- |
| Sidebar, search, preview | `GET /api/chat-threads`, `GET /api/workspace-search`, `GET /api/chat-threads/{thread_id}/card` | Handle snoozed, archived, pinned, done and active separately. Show known metadata immediately. Cancel a late card for A when hovering B. |
| Thread view | `GET /api/chat-threads/{thread_id}` and `/document` | Keep saved thread ID, live chat ID, provider session, project and worktree distinct. Map history and attachments without inventing timestamps or machine names. Measure payloads before adding pagination. |
| Workspace updates | `GET /api/workspace/events` | These are invalidations. Keep one subscription owner across visible tabs, then request the affected resource. Preserve the existing read-only device boundary. |
| Live agent turn | `GET /api/agents/{chat_id}/events` | Per-chat sequence and Last-Event-ID. Test duplicates, missing events, sleep, idle and close. A reconnect cannot resend a prompt. Keep watching and Telegram suppression semantics. |
| Model and accounts | `GET /api/agent-models?agent=…&composer=1`, explicit `POST /api/agent-accounts` | Preserve provider-specific capability, disabled state, model, speed and effort. Reuse CLI-reported sessions. Retry one provider. A host login never establishes a container session. |
| Replies and decisions | `POST /api/agents`, then prompt, permission, asks, question, cancel and queue routes under the live chat | Respect each route's token and payload shape. Hold repeated submits, reconcile an uncertain result before retry and never infer approval. Preserve local model chat separately. |
| Debate | `/api/chat-debates/prepare`, `/choices`, `POST /api/chat-debates` and the session events under `/api/townhall` | Complete missing choices, create once, show progress and result in chat, open the transcript optionally. Same history after reload. |
| Tasks and projects | `GET /api/tasks`, `GET /api/projects`, project map stream, task events and existing forms | The task overview is bounded. Verify filters, history paging, queue positions and detail completeness before replacing the HTML view. Preserve once-only form handling. |
| Shell | `GET /api/app/feed`, the existing HuoShell and Android bridge, deep links, updates | One notice per event, correct link on wake, no privileged bridge on untrusted pages. Check an older shell against the new web build. |

The [register](huo-fork/routes.csv) lists every declared method/path pair in the 46 Huo routers. It includes forms, external hooks, app endpoints and infrastructure. The server remains responsible for authorization. Each client operation needs a separate scope review and fixtures for denied, stale and partial responses. The UI never exposes all routes automatically.

## Delivery sequence

The 44 slices below describe dependencies. They carry no calendar estimate. Numbers in After refer to HF identifiers. Each slice has a lead repository. **F** means the future fork, **B** means Baton. Split a cross-repository change into a backwards-compatible provider PR followed by its consumer. Every PR remains reversible. Batch tested client changes at integration milestones to limit automatic updates on the PC. Never assume that independent changes have shipped together.

### 1. Prove the fork

| Slice | Lead | After | Change | Acceptance check |
| --- | --- | --- | --- | --- |
| **HF-01** · Provenance and isolation | F | – | Apply the [build input review](huo-fork/coverage.md#remaining-source-review) to the audited revision. Create the approved fork from the recorded parent, preserve history and check licences, branding, workflows, scripts and build inputs. | Show ancestry, a safe CI allowlist and an offline build plan. No inherited deployment, secrets or product names. |
| **HF-02** · Reference cases | B | – | Freeze synthetic fixtures for the four supplied views, a 40-thread history, long chat, active approval, a debate, a busy queue and Learn. | Capture Huo at the same sizes and name each visible delta. Store no personal data. Record CPU, DOM, requests and bytes. |
| **HF-03** · Isolated Huo entry | F | 01, 02 | Isolate the class helper and translation boundary. Mount the original composer surface and button in a Huo entry with synthetic data. Keep a source-to-component manifest. | Open a fixture offline with the Huo identity. Record imports and network requests. Verify that neither component starts the draft store. No upstream services or startup side effects. |
| **HF-04** · Read-only pilot | F | 03 | Map two saved Huo threads and sidebar rows through a typed adapter. Exercise switching, empty and missing threads in a temporary environment. | A → B → A restores selection, a local draft and scroll. No agent, write, real accounts or full-page reload. Report adaptation cost and decide whether to proceed. |

### 2. Frame and visual language

| Slice | Lead | After | Change | Acceptance check |
| --- | --- | --- | --- | --- |
| **HF-05** · Palettes and type | F | 04 | Adapt upstream semantic colour roles, sizing, fonts and density. Add Huo Paper and Night, Mono, Mist and Plum. Migrate device choices before first paint. | Fresh and existing profiles, system change, high contrast, no blur, XL and reload all keep readable values. No change to layout on palette switch. |
| **HF-06** · Shared controls | F | 05 | Bring over actual button, menu, tooltip, input, dialog, sheet, command, focus and loading primitives. Bind English and Spanish to Huo's catalogue. | Check keyboard, touch, RTL names, truncation, icon-only labels, reduced motion and nested Escape. No unexpected platform calls. |
| **HF-07** · One window layout | F | 06 | Use the original sidebar, breadcrumb and chat canvas layout. Put Huo destinations in the switcher with shortcuts. Preserve Projects at home. | At 1440 and 1920 one adjustable column replaces the rail plus history. Resize, hide, restore and test native window hit areas. Lists fill the pane. |
| **HF-08** · History and previews | F | 07 | Port thread rows, provider marks, time, branch, status, active and settled sections, previews, groups, archive, snooze, search and bulk triage. | A new status updates one stable row. Benchmark cancellable read-ahead separately from the preview delay. Preview follows keyboard and pointer and closes correctly. Keep existing compact mode. |
| **HF-09** · Commands and routes | F | 07 | Reuse the command palette and focus model for threads, projects, tasks, files and settings. Preserve F6, URL aliases and history. | Back and deep links restore the same view. A command in a text box or IME never fires twice. A restricted action cannot run from search. |
| **HF-10** · Details and child views | F | 08, 09 | Port the adaptive details card, tabs, open-in-panel, maximise and collapse. Show branch, PR, checks, changes and real worker relationships. | Use full, compact then essential content. Verify the fourth PR beyond the three-item preview. A narrow pane becomes a sheet. A child can open beside the parent without dropping a draft or retaining a stale PR. |

### 3. Conversation and input

| Slice | Lead | After | Change | Acceptance check |
| --- | --- | --- | --- | --- |
| **HF-11** · Timeline | F | 10 | Adapt the original virtual list, alignment, user turns, time, status and jump controls to Huo message IDs. Load old history only on demand. | Hold a mid-thread anchor across resizes, late images and prepends. Search, select, copy and read aloud beyond the mounted rows. |
| **HF-12** · Work log and rich output | F | 11 | Map tool events, commands, grouped reads, Markdown, code, diffs, diagrams, maths, images and isolated HTML to the shared timeline. | Stream 160 reads and a long command. Expand lazily. Preserve file links, escaping and sandbox boundaries. Changes never trigger a whole-list repaint. |
| **HF-13** · Composer and drafts | F | 10 | Use the original surface, controls and rich editor. Serialize plain prompts, references, paste, attachments and context into Huo's model. Preserve per-tab files. | Promote draft to saved chat without remounting. Verify multiline, IME, conflicting drafts, failed sends and app relaunch. Restore the legacy text form. |
| **HF-14** · Models and reasoning | F | 13 | Use the provider rail, search, favourites, rows and supported effort and speed options across chats, debates, schedules, tasks and settings. | Switch four providers with a draft. Test stale replies, local models, disabled options, keyboard, touch and explicit confirmation of changes during a session. |
| **HF-15** · Account readiness | F | 14 | Replace the original sign-in actions with Huo's explicit account scan, setup instructions, quota and session health. Keep host and container separate. | Show progress, unknown and retry for each provider. Preserve Confirm. No provider credential handling, hidden account scans, automatic installs or host fallback. |
| **HF-16** · Live read and recovery | F | 12, 13, 15 | Connect workspace invalidations, chat sequences, tab ownership, reconnects, idle state and older history. Keep foreground and notification state consistent. | Replay an interrupted turn, a server restart and an A → B switch with delayed A data. No cross-thread events, lost committed text or duplicate subscriptions. |

### 4. Execution with safeguards

| Slice | Lead | After | Change | Acceptance check |
| --- | --- | --- | --- | --- |
| **HF-17** · Approvals before sends | F | 16 | Port action cards for questions, plan review, permission choices, modes, goals, worker requests, Stop and read-only devices. Map to the authoritative server checks. | Simulated pending decisions stay visible on every supported size. Denied actions fail server-side. Stop still works during streaming and panel changes. |
| **HF-18** · Send, queue and resume | F | 17 | Adapt compose, queue, steer, cancel, resume, fork, rewind and handoff to existing Huo APIs. Include the separate local model path, helpers and recovery. | Test double submit, disconnect after acceptance, host and worktree rules, rejection and failed launch. A single user intent creates at most one turn. |
| **HF-19** · Files, voice and sharing | F | 18 | Wire attachment viewers, command mentions, voice, read-aloud, local capture, share targets and paste safeguards to Huo integrations. | Files reach only the intended thread. Unsent files stay local. No model download, automatic send or silent upload. Test device denial and a cancelled paste. |
| **HF-20** · Debate from chat | F | 18 | Use the fork's composer controls and panel for the Huo debate proposal, missing participants, progress, stop, result, retry synthesis and full transcript. | A complete request proceeds under the existing start rules. An incomplete one asks only for missing choices. Duplicate models are rejected. Closing the panel keeps the result. |
| **HF-21** · Workers and lineage | F | 18 | Map children, handoffs, history, agent status and helper conversations to related-thread tabs and details. Keep live execution and reporting separate. | Check a waiting child with a pending decision. Switching children preserves parent context. No invented provider data or false completion. |
| **HF-22** · First integration rehearsal | B | 19, 20, 21 | Package a reviewed fork revision with a manifest and fallback. Serve the opt-in chat in a disposable copy of Baton using the application session. | Verify compatibility, no extra runtime, browser navigation back to legacy pages, rollback, cold and warm budgets. Keep production off until approval. |

### 5. Workbench

| Slice | Lead | After | Change | Acceptance check |
| --- | --- | --- | --- | --- |
| **HF-23** · Files and search | F | 22 | Port lazy tree, project search, open-file navigation, preview and save. Retain Huo's path and file-type restrictions. | Bound large files, reject outside paths and preserve focus, scroll, unsaved edits and stale-save errors. |
| **HF-24** · Changes and review | F | 23 | Reuse the upstream review tree, lazy patch loading, annotations, previous and next changes. Keep Huo's turn and task comparison sources. | Open a 100-file change without every patch request. A changed revision invalidates stale lines. Match whitespace and accessibility preferences. |
| **HF-25** · Git and worktrees | F | 24 | Adapt branch picker, copies, setup, scripts and commit flows. Keep Git and cleanup policy in Huo. | Check a dirty branch, failed setup and a work folder without Git. Do not mix project keys or run repository scripts implicitly. |
| **HF-26** · Pull requests and issues | F | 24 | Use upstream list, detail, comments, checks and review tabs with Huo's GitHub endpoints, linked thread and watch state. | Test fake comments, conflicts, failed checks and a moved head. A merge applies to the intended head and honours existing permissions. |
| **HF-27** · Terminal | F | 23 | Port terminal drawers, splits, history and keyboard routing around the existing Huo terminal transport. Evaluate the renderer separately. | No shell without an authorised session. Resize, background, reconnect and close without duplicating a shell. Verify copy shortcuts. |
| **HF-28** · Browser and previews | F | 23 | Adapt the preview toolbar, selection, console and viewport controls. Keep the existing web view service and isolated render frames. | Untrusted content has no shell bridge or privileged commands. Test focus restoration, blocked URLs and closing previews. No new public access. |

### 6. Huo workspaces

| Slice | Lead | After | Change | Acceptance check |
| --- | --- | --- | --- | --- |
| **HF-29** · Projects and map | F | 22 | Rebuild Projects, project detail, map, repository defaults and per-project key controls with the fork's navigation, tables and inspector. | Only projects at home. Respect existing STATUS links and actions. Keys never appear in chat, client logs, screenshots or a different project. |
| **HF-30** · Inbox and notifications | F | 29 | Bring pending decisions, read state, snooze, helper proposals and notification links into one inbox. Keep existing Telegram and voice entry points. | Resolve in one tab and confirm another catches up. Simulate foreground and background. No duplicate alert or automatic privileged action. |
| **HF-31** · Tasks and queue | F | 29 | Use shared dense lists and a detail inspector for history, queue, filters, new tasks, retry, task output, artefacts and replay. | Check 381 synthetic records, 13 queued rows, Spanish labels, pagination and movable rows. Align headers and actions, preserve order and once-only actions. |
| **HF-32** · Helpers and notes | F | 30, 31 | Integrate helper homes, memory, skills, proposals, notifications, notes and Shift Left with the same panels and lists. | Helper scopes stay separate. A proposal remains optional. Check dismissal, undo and a narrow pane with XL text. |
| **HF-33** · Debate workspace and teams | F | 20, 31 | Rebuild debate history, detail, schedules and the existing team views using transcript and inspector components. | Preserve partial results and dissent. A recommendation carries no authority to execute. The TC roadmap remains independent. |
| **HF-34** · Schedules and workflows | F | 31 | Use shared schedule fields and the upstream run feed for recurring tasks, chat reminders, workflows and webhook status. | Retain separate entry points while HX-129 is undecided. Verify timezone, cancellation, missed runs and retries with a fixed clock. |
| **HF-35** · Learn and Readings | F | 29 | Port the library, subjects, lessons, review, exercises, reading log and helper with a reading-width layout and shared controls. | Retain progress, keyboard navigation, the isolated widget policy and Python checks with fakes. Keep project linking deferred. |

### 7. Preferences and delivery

| Slice | Lead | After | Change | Acceptance check |
| --- | --- | --- | --- | --- |
| **HF-36** · Settings and access | F | 22 | Port search, sections, keyboard configuration, device pairing, read-only access and shell preferences. Hide unsupported controls at the boundary. | A direct settings link still works. Test lost access, revoke and high contrast. No cloud enrolment, provider secrets or guest links. |
| **HF-37** · Usage, models and ranking | F | 36 | Use the original usage chart and tables with Huo quota windows, history, model inventory, overrides, delegation ratings and evidence. | Check unknown and reset states, local models and long translated percentages including 5% remaining. Use only reported data. Leave the even-pace decision open. |
| **HF-38** · Machines and tools | F | 36 | Move process inspection, diagnostic logs, tools, MCP, storage, cleaning and update status into shared panels. | Disable unavailable actions with reasons. Keep fresh consent for dangerous actions. Observe existing update and key policies. |
| **HF-39** · Windows integration | B | 22, 36 | Expose the approved web build through the existing Electron wrapper. Adapt title bar, shortcuts, native menu, notifications, pop-outs and update entry. | Build desktop only in GitHub Actions. Exercise previous and current bridge versions. Verify tray, address handling and safe pop-out origins. |
| **HF-40** · Android and PWA integration | B | 22, 36 | Apply the mobile stack and keyboard lessons to Huo's responsive web view. Keep pairing, Back, deep links, sharing, offline outbox, wake and notices. | Exercise compact and wide panes, keyboard and safe area using browser fixtures. Keep a separate physical Android acceptance item. No emulator. |
| **HF-41** · Parity audit | F | 25, 26, 27, 28, 32, 33, 34, 35, 37, 38 | Resolve every inventory group against the build. Recheck the historical comparison by feature, including the deliberate omissions. Produce a support table and open defects. | Each in-scope route has a working view or verified compatibility path. No unexplained loss, silent placeholder, brand leakage or double owner. |
| **HF-42** · Release candidate | B | 39, 40, 41 | Pin the reviewed web build. Rehearse self-update, signed-in fallback, old clients, stale tabs, unavailable bundle and offline rollback with a temporary profile. | All four Baton checks and fork build checks pass. No migrations on ordinary launch. Demonstrate fallback while a synthetic job continues. |
| **HF-43** · Owner pilot and cutover | B | 42 | Offer an opt-in pilot. After review, separate the default change from any later removal. Keep original deep links, data and recovery. | Record approval, live checks and issues. Revert the UI selection on regressions. Legacy removal requires separate acceptance. |
| **HF-44** · Keep the fork current | F | 43 | Rehearse a reviewed upstream update in isolation. Classify conflicts by component, protocol, dependencies, permissions, branding and release workflow. | Publish source revisions, patch inventory, test results and a rollback pointer. A new upstream release alone changes nothing on Huo machines. |

## What counts as an improvement

**Release requirement.** The owner requires 100% visual fidelity on shared surfaces. [Visual acceptance](huo-fork/appearance.md#acceptance-decision) tracks the four references and every later surface. Review the rendered result and its states against the original. Unexplained differences or missing comparisons keep a surface open. Huo branding, extra features and optional palettes stay explicit.

Evaluate the same temporary projects, locale, font scale, viewport, display scale, thread sizes and clock in current Huo and the candidate. Keep reference revision, build and test environment with each report. A captured reference is evidence of appearance only. Never infer speed or real account readiness from it.

| Measure | How to compare | Proposed gate |
| --- | --- | --- |
| Visual fidelity | Four reference states, empty, loading, offline, error, waiting and busy. Compare 390 and 1440px in both themes, then 320, 820, 960 with XL text, 1120 and 1920. | No clipped control, horizontal page overflow, covered last line, inaccessible approval or fake metadata. A long label wraps or has an accessible full value. Keep 44px touch targets and text contrast of at least 4.5 to 1. |
| Layout | Start at a 256px sidebar and 46rem reading column. Measure the actual free pane including scrollbar, resizing, Details, a second panel, attachments and software keyboard. | Preserve centre while there is room. Move the timeline and box together. Shrink the inspector to a sheet first. Never impose reading width on lists, maps or tables. |
| Initial load and navigation | Cold and warm loads separately. Record transfer and parsed bytes, requests, first usable input, click to paint, layout shifts, long tasks and retained DOM after ten round trips. | No extra full document reload on ordinary thread changes, no eagerly loaded terminal, preview or Learn bundle. Investigate any reproducible median or p95 regression above 10% against the matched baseline. |
| Interaction | Replay at least 30 switches in each of three independent runs per build on the same runner. Record medians and p95 of user-visible paints, separately from CLI and network time. | Treat timing as review evidence. Use deterministic CI checks for request counts, effect counts, event order and bounds. Record variation and workload. Never compare a cold request to a warm cache hit. |
| Long chats | Reuse [HX-107](../tests/test_hx107_use.py) with production-equivalent markup. Add a long replay with code, tools and late images. | Keep under 40 restyled elements per typed character and under 60 per streamed piece in the existing fixture. DOM growth follows the visible window. Verify screen reader navigation, selection, find and jump to end. |
| Model and history | Reuse [UX-06](../tests/test_ux06_budget.py) with a 40-row stable list, a delayed provider and stale responses. | One changed row for one rename, none for unchanged tab return. One catalogue read on first choice, zero on cached return. No list fetch, navigation or launch on model switch. Count independent health probes separately. |
| Stability | Measure memory, pending subscriptions, observers, event handlers, IPC channels, temporary files and idle requests before and after repeated visits. | No monotonic leaks, repeated notification, polling fan-out, cross-project data, lost turn or duplicate effect. Compare an idle tab and a background device. |

## Guardrails and rollback

- The fork can reuse view code. Server authority stays with Huo for the sandbox, worktrees, work folders, approvals, agent guard, queues, review, local models and project keys. Huo never reads, stores, forwards or requests AI-provider credentials. A session check cannot prove a subscription tier.
- Keep English and Spanish UI text in the Huo catalogue, with the current length limits, Lucide icons and accessible state text. Generate a reviewed key map at build time or serve keys per route. Never maintain two divergent translations. Restrict themes to approved roles and local assets. Preserve high contrast, reduced transparency and reduced motion.
- Production builds must omit hosted account, relay, guest, tracking, crash upload and remote update paths. No extra remote, public access, unattended downloads, code execution or upstream automation. Keep Linux and Windows CI, deterministic offline fixtures, browser tests with `BATON_VISUAL_SMOKE=1`, lint and status checks. Pin dependencies and review licence changes.
- Before a preview, record the previous client manifest. If startup or compatibility fails, serve the current Huo page at the original address. Disable only the new entry. Keep the same server and data. Never resubmit an interrupted command or discard an unsaved draft. An attachment that exists only in memory must be resolved before reloading. Rehearse on a copy.
- Retain the current automatic server update process and separately managed app releases. A fork merge cannot update the running PC directly. Batch verified UI releases through Baton. Changes in a fork never trigger automatic merges from upstream.
- Current exclusions remain explicit in [the parity review](t3code-parity.md#stays-out-and-why). Keep outside-session import deferred, guest links and Android emulation out, and Learn-to-project linking for later. Leave HX-129, GN-213, the even-pace marker and “Sessions” undecided. TC-15 remains independent.
- Acceptance requires a demonstration of the four supplied states with invented data and a working Huo-only flow, a refusal case, a cold restart and a return to the previous client. Live provider sign-ins, a physical phone, installation and product cutover remain owner decisions.

**Next review.** Try the offline sample. Start in Projects, open a conversation and check the [workspace frame](huo-fork/frame.md) with the sidebar expanded and folded. Check [history](huo-fork/history.md) with a mouse, keyboard and touch. Try the [command and focus checks](huo-fork/commands.md). Check [the fourth pull request and related workers](huo-fork/details.md) at desktop and phone widths. Search [the full conversation](huo-fork/timeline.md) and try a range beyond the visible messages. Try [the grouped reads, command replay and rich answer](huo-fork/output.md) in both Atlas chats. Try [the composer](huo-fork/composer.md) in New conversation, including file references, the first local turn and recovery. Continue with models and reasoning in HF-14. Keep the existing app in place.
