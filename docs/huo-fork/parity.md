# HF-41 | What the client can replace

**31 December 2026 · Keep the existing app as the default.** The two builds
reach all 20 pilot destinations. Several of them use sample data even after
sign-in. Live work, persistent state and visual acceptance still block a
switch. HF-42 can rehearse recovery on an isolated profile. Its success
alone cannot authorize HF-43.

[Plan](../huo-fork.md) · [Inventory](coverage.md) · [115 page mappings](hf41-web.csv) · [464 operations](routes.csv) · [Client checks](https://github.com/Marcobm1/huo-client/blob/c7fe11e6b3df5d6112960bfa0d83d455b951e755/huo/PARITY.md)

## Feature register

Start with the five original tables in the [historical comparison](../t3code-parity.md).
Each ID is a letter and a one-based row number within that original file.
The shorter follow-up recount used different numbers. Preserve overlapping
entries and original labels. These rows have different costs and cannot
measure percentage completion or visual fidelity.

| Original list | Working | Partial | Missing | Deliberately excluded | Superseded | Rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Composer](hf41-a.csv) | 19 | 116 | 5 | 14 | 0 | 154 |
| [Conversations](hf41-b.csv) | 14 | 85 | 4 | 10 | 0 | 113 |
| [Panels, Git and projects](hf41-c.csv) | 18 | 51 | 84 | 28 | 0 | 181 |
| [Usage, agents and settings](hf41-d.csv) | 13 | 34 | 47 | 37 | 0 | 131 |
| [Phone, remote and CLI](hf41-e.csv) | 11 | 46 | 8 | 16 | 2 | 83 |
| Total | 75 | 332 | 148 | 105 | 2 | 662 |

- **Working** means the named interaction works within its stated boundary.
  An operation owned by an unchanged host service can qualify there. For
  example e52 belongs to the host. A file save in c33 uses a disposable tree.
- **Partial** means a subset, related workflow or limited simulation exists.
  The reason names the missing part. **Missing** means the requested
  interaction has no pilot equivalent even if classic still provides it.
- **Deliberately excluded** records a scope or security decision for this
  pilot. It grants no new permission and does not remove existing tools.
  **Superseded** identifies an existing replacement described in the row.
- Read source and test paths relative to Baton, except `huo/` in the
  [pinned fork](https://github.com/Marcobm1/huo-client/tree/c7fe11e6b3df5d6112960bfa0d83d455b951e755/huo).
  A test may exercise the nearest boundary, fallback or refusal. For
  example a passing usage report test cannot prove a quota chip exists.
  Some classifications require source inspection. No claim of 662
  successful end-to-end scenarios follows from these checks.

## Views and responsible services

The [page register](hf41-web.csv) maps all 49 upstream web routes and
66 Huo templates, including shared fragments. Ten work within scope,
86 are partial, nine are missing, nine stay outside and one is superseded.
A fragment names the closest landing place. `classic` requires the original
app. `outside` has no pilot page. These are mappings, not redirect rules.

| Destinations or entry | What to exercise | Where real work stays |
| --- | --- | --- |
| [Chat](integration.md) · `#chat/pilot-a` | Read seeded history, preview a row, compose, inspect output, open a worker or propose a debate. Test replay and Stop with simulated turns. | The original chat owns real providers, pending decisions and long messages. Use Classic chat for the same saved ID. |
| [Files](files.md) · `#files` and [Review](review.md) · `#changes` | Search, edit an eligible file, detect conflicts and compare sample task or turn changes. | Isolated files and review fixtures. Return to the original workspace for the actual checkout. |
| [Git](git.md) · `#git`, [Pulls and issues](pulls.md) · `#pulls`, `#issues` | Local Git in a temporary project, sample forge lists, reviews and confirmations. | No real remote operations. Live repositories and reviews remain in the original app or forge. |
| [Projects](projects.md) · `#projects`, [Inbox](inbox.md) · `#inbox`, [Tasks](tasks.md) · `#tasks` | Inspect examples, decisions and the queue. Try stale and conflicting actions. | Production records and queue mutations stay with Huo. Races and delivery reports need classic. |
| [Helpers](helpers.md) · `#helpers`, [Town Hall](town-hall.md) · `#townhall` | Edit example notes and inspect simulated teams, debates and transcripts. | Classic owns the notebook and live runs. |
| [Scheduling](schedules.md) · `#recurring`, `#reminders`, `#workflows` | Check due slots, reminders and retry examples. | The original scheduler, workflow editor and external delivery remain separate. |
| [Learn](learning.md) · `#learn` | Browse sample lessons, readings, notes and exercises. | Classic owns course progress, full logs, execution and live help. |
| [Settings](settings.md) · `#settings/appearance` | Test palettes, search and keyboard changes. Review simulated access and account choices. | Real authentication belongs to Huo. Existing official CLI sessions stay with their tools. |
| [Usage](usage.md) · `#quotas`, `#models`, `#ranking` | Filter fixed reports and inspect sample model prices and scores. | Live measurements, history, delivery and ratings stay with classic. |
| [Machines](machines.md) · `#machines` | Inspect sample diagnostics and cancel a destructive action. | Host processes, storage, tools and automatic updates remain under original control. |
| [Terminal](terminal.md) and [browser](browser.md) inside Chat | Exercise in-memory terminal I/O and restricted preview examples. | No shell launch or arbitrary server connection through the rehearsal. |
| [Windows](windows.md) and [mobile](mobile.md) | Check signed-in shell routes, menus, temporary pairing, keyboard layout, receipts and recovery. | Native Windows checks run on CI. Physical Android acceptance is HF-45. |

### Ownership at the HTTP boundary

[The contract](../../tests/test_hf41_contract.py) compares the registered
methods, paths, source modules and handler names with all 46 routers.
It checks the first matching route for one concrete URL per pattern. Line
numbers in the inventory are historical. The three checks per row stop at
the [rehearsal middleware](../../tests/hf22_server.py), before any real
handler. This proves routing policy for 1,392 cases. Authentication and
handler behavior need their own tests. Framework routes, static mounts and
test-only pilot endpoints are outside this count.

| Boundary | Rows | Behavior on the rehearsal origin |
| --- | ---: | --- |
| classic | 443 | Block GET with 404 and other methods with 405. Keep original links in the normal app. |
| external | 7 | Block even the opt-in outside API. It does not import sessions from other products. |
| entry | 6 | Pass login, logout, classic chat, manifest and health to existing checks. |
| history | 3 | Pass only thread list, detail and card reads. |
| mobile | 3 | Pass pairing and worker only on mobile. |
| shell | 1 | Pass the app feed on desktop and mobile. |
| landing | 1 | Redirect the mobile root. Deny it elsewhere. |

The only forwarded writes on these routes are login, logout and mobile
pairing. Isolated pilot actions live under a separate test prefix. A
failure can return to authenticated classic chat. Other classic pages
require the normal app. Never retry a failed pilot mutation against a
production URL. A missing fragment must show recovery and support Back.

## Upstream source and build boundary

The [static census](audit.md) covers 41,599 paths at
`d43d9ad183ea79ce10ec74cb86e14270cdf854f7`. This pass reconciles that
inventory with the actual retained code at `c7fe11e6b3df5d6112960bfa0d83d455b951e755`.
The [earlier feature list](../t3code-parity.md) used an older upstream
revision. Preserve both baselines. Do not equate imported files with
reachable behavior.

| [Web component groups](coverage.md#web-components) | Disposition |
| --- | --- |
| ui, top-level, sidebar, recentThreads, search | Shared controls and Huo routing. Retain the single history owner. Check focus, hover and narrow layouts again with matching content. |
| chat, media, promptLinks, permissions, onboarding | Adapted composer, decisions and example accounts. No remote sign-in, unrestricted deep link or active provider turn. |
| files, diffs, issue, pullRequest, terminal, preview | Rehearsal adapters with explicit boundaries above. No second workspace or arbitrary host access. |
| settings, usage, workflows, mcp | Huo preferences, example reports, schedules and tool inspection. No new server installation or credential flow. |
| desktop, device, auth | Huo shells and original authentication. The portable entry has no host bridge. |
| clerk, cloud, guest, wrapped | Omitted. No hosted identity, relay, guest session or upstream recap. |

The [shared packages](coverage.md#shared-packages) supply references for
contracts, client state, UI and protocols. Huo keeps its own server and
providers. The provider and effect adapters, forge services, Jira, Linear,
secret providers, SSH, Tailscale, native audio and Ghostty are not new
services to install. Both upstream mobile trees and desktop inform shell
behavior. The upstream server, development environments, automation,
publishing, marketing, reference trees, tests and tooling stay outside the
Huo runtime. Keep asset notices with the build. Review licensing and
provenance again before shipping new assets.

The fork checks the TypeScript destination union against
[20 probes](https://github.com/Marcobm1/huo-client/blob/c7fe11e6b3df5d6112960bfa0d83d455b951e755/huo/parity.json)
and examines emitted bytes for the required modules in both builds. A
removed module, crossed entry, known unwanted dependency or upstream
product name in executable text fails the build. Hidden licence notices
must remain. The dependency guards cover named paths and need review when
upstream changes. The signed package retains 198 recorded source hashes
and 53 dependency notices. Compared with HF-40 the six served files and
notices are byte-identical. Package metadata changes with the source pin.

## Open defects and acceptance gates

| Priority and evidence | What is exposed | Required check before switching |
| --- | --- | --- |
| Blocker · a1, b30, b45, b50 | A paste can reach 120,000 characters, a sample send accepts 8,000 and a handoff 2,000. Archive, snooze and settle can disappear on reload. | Exercise both sides of each length boundary, preserve the complete draft and offer recovery. Reload and reopen in a second tab after each triage operation, including Undo. |
| Blocker · a1, e4, e31 and the service table | A receipt, local edit or simulated success cannot stand in for delivery, a real task or a device notice. | Identify examples before acting. Keep one authorized writer. Verify reconnect exactly once, denial, timeout, cancellation, stale revision, original links and fallback with no duplicate job. |
| High · c12, c13, c56, c124, c142 | Uncommitted patches, base comparison, remote publishing, a real terminal and full preview search are incomplete. | Verify each through an authorized adapter or an explicit link to the original tool with the same project and revision. Preserve command and preview boundaries. |
| High · d4, d5 | Limits are examples. The active composer lacks a quota chip. | Use only official CLI reports. Check provider and model switches, missing data, a reset time and a 5% warning at 390 and 1440 px, both languages, both themes and large text. |
| High · [page register](hf41-web.csv) | Nine missing page mappings include race details, reading inputs and question history, delivery and evidence, About, browser, snapshot and source control settings. | Provide a working control or a verified compatibility route for each. Check Back, auth expiry and draft retention from each entry. |
| Release · e31, e43 and [HF-45](mobile.md#physical-android-acceptance) | A profile with simulated insets cannot verify an installed keyboard, pairing scan or background delivery. | After an opt-in build, obtain owner acceptance on a physical phone. Preserve the existing Windows installer and automatic updates. |

### Visual review remains open

[The 100% requirement](appearance.md#acceptance-decision) still applies.
The four supplied references are private. Three are crops. The local
comparison used neutral samples in both modes at 390, 1440 and 1919 px.
The measurements below are CSS pixels for a 1919 × 1032 workspace at
scale 1. Reference dimensions are estimates from the supplied images.

| State | Evidence and next comparison |
| --- | --- |
| Chat with details | Sidebar slot 256, header 40, row 78 and details width 280. The 736 × 112 input sits above an additional 37 px checkout footer. Its top is about 37 px higher than in the reference. Recheck the live Stop state and footer visibility. |
| Conversation preview | The card measures 288 px wide at x 260. The reference is about 320 px at x 251. Compare the offset, compact metadata and pull request rows with the same history. |
| Model picker | The pilot measures 552 × 393 against roughly 554 × 393. Compare column widths, badges, search focus, effort choices and footer. Only offer capabilities supported by the selected provider. |
| Worker beside parent | The worker occupies 540 px. Compare tab spacing, actions, activity and completion controls with the same worker status. |

Different text, scroll positions, fonts, activity and cropped references
prevent an exact image comparison. Reproduce each state with identical
content and viewport, then review keyboard, hover, loading and error
states. Compare the neutral palette first. Track optional Huo colors,
branding and additional actions separately. Keep personal captures off
GitHub. Check first usable paint against equal workloads before rollout.

## Verification

1. Build the [pinned fork](https://github.com/Marcobm1/huo-client/tree/c7fe11e6b3df5d6112960bfa0d83d455b951e755/huo)
   following the [pilot job](../../.github/workflows/hf04.yml). Run the
   Node tests, both builds and package verification. The local run passed
   417 Node cases.
2. Run `pytest -q tests/test_hf41_contract.py` in Baton. Compare original
   labels, owners, evidence references, totals, current routes and template
   files. The pilot job also verifies referenced files in the pinned fork.
3. Run [the browser checks](../../tests/hf41_browser.py) with the workflow
   environment. Each of eight sessions crosses all 20 views, tries a bad
   fragment and returns with Back. Check visible controls, page errors,
   requests, document count, overflow and product naming. The 160 screenshots
   use 390 and 1440 px in dark and light, portable and signed in. The
   24 additional local visual states exercise the four private comparisons.
4. Review the [original acceptance work](appearance.md) and open defects
   before any opt-in trial. Keep HF-42 isolated and the normal app unchanged.
