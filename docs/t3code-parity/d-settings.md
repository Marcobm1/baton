# Area D: usage, providers, appearance, secrets, diagnostics, storage, settings

T3 Code at 1e3b5b8d; Huo (Marcobm1/baton) main at 7deeb0d. Read-only study. Paths: `apps/web/src/components/` is omitted on T3 component rows, `docs/user/` is kept; Huo paths are under `baton/` unless they start with `docs/`. A `~` line number is approximate.

## Usage: limits and quota

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| See each provider's limit windows with % left, plan and reset time on one page | docs/user/usage.md; usage/UsageLimits.tsx:151-196 | YES | baton/quotas.py:47; templates/quotas.html:35-60 | - | high: already there |
| See whether you are spending faster or slower than the window allows (pace), and when it would run out | usage/UsageLimits.tsx:50-55 | YES | quotas.py:59-69 verdicts; quotas.html:60 runs-out forecast | - | high: already there |
| Countdown to the next reset and how old each reading is | usage/UsageLimitsPooled.tsx:213-252 | YES | quotas.html:37, 45; quotas.py:414 | - | high: already there |
| Limits from a provider's passive or official sources (Claude, Codex, OpenCode Go, Gemini/Antigravity) | docs/user/usage.md | PARTLY | quotas.py:194, 211, 270, 362: Claude, Codex, OpenCode Go (opt-in key), Gemini. No Grok/Kiro/others (Huo does not drive them) | S | low: covers the agents used |
| Quota chip beside the composer for the current agent/model, warning near the limit | chat/ThreadDetailsUsage.tsx:163 | YES | templates/chat.html:373; routes/chat.py:1438; chat_quota.py:20 | - | high: already there |
| Type /usage-limits in the composer to see the limits panel in place | docs/user/usage.md; chat/ComposerUsageLimits.tsx | PARTLY | Chip links to /quotas; no such command in static/composer-menu.js:1-30 | S | low: chip is one click |
| Several accounts of one provider shown separately, pooled and de-duplicated | docs/user/usage.md; usage/UsageLimitsPooled.tsx:76-206 | NO | One reading per provider (quotas.py:399); no notion of accounts. Telling accounts apart without reading credentials needs a per-CONFIG_DIR setup | M | low: one owner, usually one account each |
| Account e-mail shown hidden, click to reveal | settings/ProviderInstanceCard.tsx:243 | N/A | Huo never stores account data (chat_claude.py:620; chat_codex.py:457); it would mean reading provider account information | - | low: credential rule |
| Redeem a banked limit reset credit from the app | docs/user/usage.md; usage/UsageLimits.tsx:275-379 | N/A | Needs the provider account credentials | - | low: credential rule |
| Pool limits from other PCs, hubs (CLIProxyAPI) into one view | docs/user/usage.md; settings/UsageProviderSettings.tsx | N/A | One PC; a hub holds provider accounts and its key | - | low: single PC |
| Add a custom HTTP quota source (URL returning accounts and windows, optional token) | docs/user/usage.md; settings/UsageProviderSettings.tsx:50 | NO | No external source hook in quotas.py (a URL with its own non-provider token would be allowed) | M | low: no such service in use |
| Banner when a turn hits the limit: resume/send at reset, cancel, or switch agent | chat/UsageLimitRecoveryBanner.tsx:211 | YES | static/chat-common.js:3356-3440; chat_limit.py; chat_resend.py (survives restarts); docs/usage-limit.md | - | high: already there |
| Setting to resume automatically after limits without pressing anything | settings/SettingsPanels.tsx:~2215 | PARTLY | Tasks are held and retried (quota_hold.py); in chat you press the button on each card, no "always" switch | S | medium: saves a tap while away |
| Snooze a chat until its limit resets and wake it | chat/UsageLimitRecoveryBanner.tsx:224 | NO | Snooze exists only for Needs-you items (templates/base.html snooze menu); limit card has send-later instead | S | low: send-later covers it |
| Copy a request to send to an admin when a team limit blocks you | chat/UsageLimitRecoveryBanner.tsx:150 | N/A | No organisation or admin | - | low: none |
| Choose whether limits read as "used" or "left" | settings/SettingsPanels.tsx:~1233 | NO | Always "left" (quotas.html:52) | S | low: left is fine |
| Home-screen usage widget on the phone | docs/user/usage.md (mobile) | N/A | No native app; the PWA only has a Quotas shortcut (routes/api.py:101) | - | low: no native app |
| Allow or refuse, per agent, that the app reads its usage | usage/UsageAccessDialog.tsx:196-211 | NO | usage.py reads all local logs it finds; no switch | S | low: it is the owner's own PC |

## Usage: history and cost

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| See tokens per agent across CLIs, including runs outside the app | docs/user/usage.md; usage/UsagePage.tsx | YES | baton/usage.py:204-380; templates/quotas.html:94 | - | high: already there |
| Split of fresh, cached and output tokens | usage/UsagePage.tsx:865-885 | YES | usage.py KINDS; quotas.html tokens cards | - | medium: already there |
| Breakdown by model | usage/UsagePage.tsx:927-1045 | YES | quotas.html:96 (by-model table per app) | - | medium: already there |
| Choose the period (24 h, 7, 30, 90 days) | usage/UsagePage.tsx:439-528 | NO | Fixed 7 days (routes/deps.py:257-266; usage.py:377 takes days but nothing passes others) | S | medium: month view is useful |
| Chart over time by hour or day, per provider, with tooltips | usage/UsagePage.tsx:836-840; usage/UsageProviderChart.tsx | PARTLY | Daily sparkline per app with title tooltip (quotas.html:94); no hourly, no combined stacked chart or share bar | S | low: sparkline is enough |
| Filter the usage view by provider or model | usage/UsagePage.tsx:1406 | NO | No filters on /quotas | S | low: few providers |
| API-equivalent cost per period, model and agent | docs/user/usage.md; usage/UsageModelDialog.tsx:67-151 | NO | No price table. total_cost_usd is stored per task (run_record.py:50) but not shown | M | high: shows what the subscriptions are worth |
| Cache savings and cache hit rate | usage/UsagePage.tsx:865-885 | NO | Cache tokens shown raw; no hit % or savings (hit % alone is S) | S | medium: explains cold-cache cost |
| Premium for Fast/Ultrafast shown apart | docs/user/usage.md; usage/UsagePage.tsx:897-910 | NO | No speed tiers or cost | S | low: Huo has no fast mode |
| Edit custom model prices and map unknown models to known ones | usage/UsagePriceOverrides.tsx:404-696 | NO | No prices at all (depends on cost estimate) | S | low: only after cost exists |
| Exclude chosen models from totals | docs/user/usage.md (usageModelFilter) | NO | None | S | low: rarely needed |
| Keep usage history beyond the CLIs' own log deletion (92 days, configurable) | docs/user/usage.md (usageHistoryRetentionDays) | NO | usage.py reads live logs only, no own store (run_record keeps tasks only) | M | medium: needed for month/quarter views |
| Read CLIs that use a custom data folder | docs/user/usage.md | YES | config.py:~216, ~255 (CODEX_HOME, CLAUDE_CONFIG_DIR, BATON_OPENCODE_DB) | - | low: already there |
| Terminal commands for limits, tokens and cost as JSON with date ranges | docs/user/usage.md (t3 usage ...) | PARTLY | `baton quotas` prints limits (__main__.py:~617); /api/quotas (routes/api.py:82); no tokens/cost command | S | low: page and API suffice |
| Usage page shortcuts (mod+U to open, C/T/L, period keys, Esc) | usage/usageShortcuts.ts:8-17 | PARTLY | Ctrl+K jumps to Quotas (static/workspace-jump.js); no page keys | S | low: little to switch |
| Refresh usage on demand | usage/UsagePage.tsx:471 | YES | Refresh link on the empty state; background refresh on reload (routes/deps.py:263); quota pings scheduled (quotas.html schedule line) | - | low: already there |
| Context window meter: used of maximum, with input/cached/output | chat/ThreadDetailsUsage.tsx:368-406 | PARTLY | Meter with Compact button (templates/chat.html:391-399; chat_context.py:124-132); no input/cached/output split | S | low: the meter answers the question |

## Providers: setup, status, instances

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Per-provider banner: not installed, not signed in, broken, unsupported version, with Refresh and Dismiss | chat/ProviderStatusBanner.tsx:226-315 | PARTLY | "CLI not found" reasons (agents.py:350) and sandbox/sign-in hint (routes/chat.py:~325-420); no version check, no banner with re-check | M | medium: clearer failures from the phone |
| A settings page listing providers with status, version and last checked time, plus Refresh | settings/ProviderSettingsPanel.tsx:1212-1247 | NO | No providers section on /machines; only public outage status (provider_status.py) and model list (task_models.py:220) | M | medium: one place to see what works |
| Public provider outage status shown where it matters | T3 banner shows local CLI state; closest: ProviderStatusBanner.tsx | YES | baton/provider_status.py; quotas.html:39; static/provider-status.js | - | medium: already there |
| Install a missing CLI from the app | docs/user/providers-claude.md; settings/ProviderSetupSection.tsx:311 | NO | No installer | M | low: done once |
| Sign in to a provider from the app (browser or paste-a-code flow) | docs/user/providers-claude.md, providers-codex.md | N/A | Huo must not handle provider credentials; it only tells the owner which command to run | - | low: credential rule |
| Notice that a CLI update exists and update it with one click (one or all), with progress | docs/user/updating.md; ProviderUpdatesAction.tsx; settings/ProviderInstanceCard.tsx:280 | NO | No CLI version check or update anywhere. docs/t3code-review-4.md records automatic CLI updates as declined; a manual button was not built | M | high: stale CLIs break new models |
| Automatic provider CLI updates and update-check switch | settings/ProviderSettingsPanel.tsx:~1190; d+updating.md | NO | None (earlier decision against automatic, t3code-review-4.md) | S | low: owner declined it |
| Copy the exact update command | settings/ProviderInstanceCard.tsx:1212 | NO | None | S | low: part of the update button |
| Enable or disable a provider | settings/ProviderInstanceCard.tsx:1315 | NO | Offered whenever the CLI is found (agents.py:350); no off switch (not confirmed for every picker) | S | low: few providers |
| Several instances/accounts of a provider, each with name, colour, home folder; add, delete, reset | docs/user/providers-claude.md, providers-codex.md; settings/ProviderInstanceCard.tsx:1346, 1444 | NO | One home per CLI from env (config.py:~216) | L | low: no second account known |
| Switch Codex account in the middle of a thread (shadow home) | docs/user/providers-codex.md | NO | No multi-account; building it must not copy auth files | L | low: single account |
| Per-provider environment variables, marked sensitive | settings/ProviderInstanceCard.tsx:524-667 | NO | Agents inherit the filtered process env (ping.py:56); no editor. Storing provider keys would be off limits, only non-secret variables | M | low: .env covers it |
| Extra launch arguments and a custom binary path per provider | docs/user/providers-claude.md, providers-opencode.md | NO | No per-agent args/path settings found (binaries are located on PATH) | S | low: rarely needed |
| Route Claude through OpenRouter or a local router | docs/user/providers-claude.md | PARTLY | Only by setting variables in the environment yourself; OpenCode and local llama cover other models. API keys for it are off limits | - | low: covered by OpenCode |
| Connect to an external OpenCode server with URL and password | docs/user/providers-opencode.md | NO | Huo runs the CLI itself; the password is a server secret | M | low: no external server |
| Add other agents through the ACP Registry or a local ACP command, with updates and sign-in | docs/user/providers-acp.md | NO | No ACP client (chat drivers: Claude, Codex, Gemini, OpenCode, local) | L | low: five backends already |
| Use Antigravity as a managed runtime (install, update, remove) | docs/user/providers-antigravity.md; settings/ProviderSetupSection.tsx:217-322 | PARTLY | Gemini is driven and its quota read; no managed install/remove | M | low: Gemini works today |
| Drive Grok, Cursor, Kiro, Muse, Pi or fx agents | docs/user/providers-grok.md, cursor.md, providers-kiro/muse/pi/fx.md | NO | Not supported | L | low: owner does not use them |
| Run a custom or local model backend | docs/user/providers-pi.md, text-generation.md | YES | Local llama-server: templates/models.html; docs/models.md (models.json edited by hand); OpenCode custom providers | - | medium: already there |

## Models and per-turn options

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Pick model and reasoning effort in the composer, including mid-conversation | chat/ComposerModelEffort.tsx | YES | templates/chat.html:135-190; static/chat-common.js:~2100-2300; chat_settings.py | - | high: already there |
| Search the model list | chat/ModelPickerContent.tsx:1069 | YES | static/chat-common.js:2189 (search when >8 options) | - | medium: already there |
| Model list read from the CLI, so new models appear | docs/user/providers-*.md | YES | baton/task_models.py:220 | - | high: already there |
| Favourite models kept at the top | chat/ModelPickerSidebar.tsx:228; settings/ProviderModelsSection.tsx:450 | NO | None | S | medium: OpenCode list is long |
| Hide models, enable/disable all, reorder | settings/ProviderModelsSection.tsx:386, 643-725 | NO | None | S | medium: trims the long list |
| Add a custom model ID and edit its name and options | settings/ProviderModelsSection.tsx:426, 682; CustomModelEditor.tsx | NO | Only what the CLI lists (plus a built-in Go list, task_models.py) | S | low: CLI lists are current |
| "New model" badge | chat/ModelListRow.tsx:95 | NO | None | S | low: nice to know |
| Set the default model for new chats and tasks | settings/settingsSearch.ts:352 | PARTLY | Remembers/recommends the last choice (task_defaults.py:86); no explicit setting; review model via env | S | medium: predictable start |
| Fallback model when the provider is out of quota for new threads | settings/settingsSearch.ts:359 | PARTLY | next_step ranks agents by quota; limit card offers "Continue in X" (chat-common.js:~3400); no configured fallback | S | medium: helps unattended work |
| Fast / Ultrafast speed mode with indicator | chat/TraitsSpeed.tsx:63 | NO | No speed option in chat_claude.py or chat_codex.py | S | low: costs more quota |
| Persistent reasoning and similar Codex extras (image generation, cyber access option) | docs/user/providers-codex.md | NO | No such toggles (image generation inside Codex not verified) | M | low: niche |
| Personas/agent presets selector for a session | docs/user/providers-opencode.md, providers-grok.md | PARTLY | Permission modes, plan mode and local-chat presets (chat.html preset chip); OpenCode custom agents not selectable (not verified) | S | low: seldom used |
| Auto-compact threshold and background/idle compaction settings | docs/user/providers-claude.md; settings/SettingsPanels.tsx:~2052 | PARTLY | Compact button and a cold-cache offer for Claude only (chat_context.py; static/agents-chat.js:~1018-1045); nothing automatic or configurable | M | medium: saves quota on long chats |
| /compact, /plan, /goal, skills and agent slash commands | docs/user/providers-claude.md, providers-antigravity.md | YES | static/composer-menu.js:1-30; chat_commands.py; chat_goal.py | - | high: already there |
| Task lists, questions with options and approvals from the agent | docs/user/providers-claude.md, providers-codex.md | YES | chat_plan.py; chat_questions.py; chat_approvals.py | - | high: already there |
| Manage MCP servers' OAuth, Claude in Chrome and app access approvals | docs/user/providers-claude.md, providers-codex.md | N/A | OAuth tokens are credentials; Huo deliberately runs Claude with --strict-mcp-config (chat_claude.py:114) | - | low: credential rule |
| Send agent feedback/bug report to the vendor (/feedback) or to the app maker | docs/user/providers-codex.md, telemetry.md; settings/SettingsPanels.tsx:~2576 | N/A | No company behind Huo; vendor feedback uploads go through the CLI itself | - | low: none |

## Load balancing and text generators

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Spread new threads across several machines or hubs | settings/LoadBalancingSettings.tsx:50-140 | N/A | One PC (T3 only shows it with two or more environments) | - | low: single PC |
| Choose which model writes commit messages and PR text, with fallback order | docs/user/text-generation.md; settings/SettingsPanels.tsx:~2351 | YES | commit_writer.py:75-104 uses the queue of plain_report.py:88-119, edited on /machines; quota floor respected | - | medium: already there |
| Same generator for thread titles and branch names | docs/user/text-generation.md | PARTLY | Titles are clipped from the text (chat_history.py:41), rename by hand (static/chat-common.js:687); no model-written titles | S | medium: better chat list |
| Dedicated API text generator with your own key or base URL, Test and Show models | docs/user/text-generation.md; settings/TextGeneratorsSettings.tsx:112-850 | N/A | Cloud ones need an AI provider key. A keyless local endpoint is already possible through the OpenCode local model (plain_report.py:88) | - | low: credential rule |

## Secrets

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Secret providers (1Password) as the source of a variable, with verify | docs/user/secrets.md, secrets-1password-*.md; settings/SecretsSettings.tsx:126-252 | N/A | Used to feed provider credentials; declined earlier (docs/t3code-review-4.md:~605) | - | low: credential rule |
| Agent asks for a secret through a private card that stays out of the transcript | docs/user/secrets.md (request_secret) | NO | None; declined earlier (t3code-review-4.md). For non-AI-provider secrets it would be allowed | L | low: rare, declined |
| Detect a pasted API key in the composer and warn or keep it out of the message | docs/user/secrets.md | NO | secret_scrub.py only masks outgoing Telegram/webhook text. A warn-only check, storing nothing, fits the rule | S | medium: stops keys landing in chat logs |

## Appearance and typography

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Light, dark or follow the system | docs/user/appearance.md; settings/ThemeSettings.tsx:721-752 | YES | static/theme.js; templates/base.html data-theme-choice | - | high: already there |
| Choose among several themes, different ones for light and dark | docs/user/appearance.md | PARTLY | Paper/Night plus a mono look (base.html:234); no per-mode theme choice | M | low: two looks suffice |
| Create, edit, inspect, filter colours; import T3/VS Code themes; export JSON | settings/ThemeEditorPanel.tsx:1261-1302; d+appearance.md | NO | Fixed palettes (static/paper-night.css); declined earlier (t3code-review-4.md) | L | low: declined |
| Custom CSS and restyling by the agent | docs/user/appearance.md | NO | None (an agent can edit Huo's CSS as code) | M | low: he owns the code |
| Themes set from the environment or the command line and published to devices | docs/user/appearance.md (t3 theme) | N/A | One server, one owner; no theme distribution | - | low: no fleet |
| Background image | docs/user/appearance.md | NO | None | S | low: cosmetic |
| Keyboard shortcut to open the theme picker or cycle themes | docs/user/appearance.md (Ctrl+Alt+A) | PARTLY | Ctrl+K palette switches Paper/Night and look (static/workspace-jump.js:183-190); no direct shortcut | S | low: palette is enough |
| Material You colours on the phone | docs/user/appearance.md | N/A | No native app | - | low: none |
| Contrast and glass/translucency sliders | settings/AppearanceSettingsPanel.tsx:181, 229 | NO | None | S | low: cosmetic |
| Chat column, side panel and preview widths | settings/AppearanceSettingsPanel.tsx:275-329 | NO | Chat fixed at 760px (static/chat.css:152, 209) | S | low-medium: wide screen use |
| Interface, prompt, code and terminal font family and size; smoothing | settings/TypographySettings.tsx:80-311 | NO | Font tokens fixed in paper-night.css; only Learn reading size (base.html) | S | medium: phone readability |
| Wrap long code lines, remembered | settings/TypographySettings.tsx:268 | YES | static/chat-common.js:110-135, 320-335 | - | medium: already there |
| Diff colour choice (e.g. colour-blind friendly) | settings/SettingsPanels.tsx:~1789 | NO | None found | S | low: no need stated |
| Render maths (LaTeX) in answers | docs/user/appearance.md; settings/AppearanceSettingsPanel.tsx:404 | NO | No KaTeX/MathJax in static/ or templates | M | medium: he studies with it |
| Turn panel animations off | settings/AppearanceSettingsPanel.tsx:436 | PARTLY | Follows the OS reduced-motion setting (static/style.css:~335, 534); no own switch | S | low: OS setting works |
| Effort display style and composer context toggle | settings/AppearanceSettingsPanel.tsx:371, 529 | NO | Fixed layout | S | low: cosmetic |
| Timestamp format setting (12/24 h, locale) | settings/SettingsPanels.tsx:~1305 | NO | Fixed 24 h (web.py:511); JS uses the locale | S | low: 24 h is wanted |
| Change the app language in settings | settings/SettingsPanels.tsx:~1260 | PARTLY | English/Spanish through BATON_LANG only (config.py:228); no UI switch | S | medium: trivial switch |

## Settings and search

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| One settings area with sections | settings/SettingsPanels.tsx; SettingsSidebarNav.tsx | PARTLY | Settings grouped on /machines (templates/machines.html:168-373); many options only in .env | M | medium: nothing to edit by hand on the phone |
| Search all settings and jump to one | settings/settingsSearch.ts; SettingsSidebarNav.tsx:~360 | NO | Ctrl+K lists pages and data-palette actions; machines.html settings are not marked (base.html:371) | S | medium: cheap, finds switches |
| Choose notification preferences and quiet hours | settings/SettingsPanels.tsx:~890 | YES | templates/machines.html:324-373 | - | medium: already there |

## Diagnostics and telemetry

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| See recent background failures and what caused them | docs/user/diagnostics.md; settings/DiagnosticsSettings.tsx:1125 | PARTLY | Last 5 step errors, secrets masked, with "investigate" (background.py:73; machines.html:480-486); no full history | S | medium: already mostly useful |
| View live logs in the app and open the log folder | docs/user/diagnostics.md; settings/DiagnosticsSettings.tsx:1140 | NO | baton.log on disk only, rotated at 5 MB (__main__.py:~69, ~121) | S | high: debug from the phone |
| Trace spans, slowest operations, trace IDs, `trace summary` | docs/user/diagnostics.md; settings/DiagnosticsSettings.tsx:228, 1125 | NO | No tracing; per-task record has duration and tool calls only (run_record.py) | L | low: overkill here |
| Export telemetry to an OTLP collector with a Test button | docs/user/diagnostics.md | NO | None | M | low: no collector |
| CPU, memory, disk and GPU of the PC, now | settings/ResourceTelemetryDiagnostics.tsx:1123-1253 | YES | baton/machines.py; templates/machines.html cards (plus remote machines) | - | high: already there |
| History charts of CPU, memory and IO | settings/DiagnosticsSettings.tsx:1055 | NO | 24 h samples kept but only used by alerts (web.py:~660) | S | medium: data already stored |
| List the app's child processes with CPU/memory/PID and stop or kill one | docs/user/diagnostics.md; settings/DiagnosticsSettings.tsx:891, 993 | NO | Tasks and chats can be stopped, no process list; declined earlier (t3code-review-4.md). GPU apps are read (machines.py:81) and named in alerts | M | medium: finds runaway agents |
| Warnings when the PC is low on memory or disk or overloaded, with snooze | docs/user/background-service.md | YES | alerts.py:69-82 thresholds; routes/machines.py:500-549 ack/snooze | - | high: already there |
| The warning names the agents using most and lets you force-stop them; disk-IO warning | docs/user/background-service.md | PARTLY | Names GPU apps only (alerts.py:46, 112); no CPU/RAM culprits, no stop, no IO | M | medium: act from the alert |
| Product usage analytics, relay diagnostics and opt-outs | docs/user/telemetry.md | N/A | No vendor; Huo sends no telemetry | - | low: nothing to opt out of |
| Phone app crash log | docs/user/diagnostics.md | N/A | No native app | - | low: none |

## Background activity

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Activity profile (Balanced, Performance, Battery saver) and advanced intervals | docs/user/diagnostics.md; settings/BackgroundActivitySettings.tsx:166-474 | NO | Only env intervals (config.py:230-233 and others) | M | low: desktop PC |
| Pause background work when locked or on battery | docs/user/diagnostics.md | NO | None | S | low: desktop, wants it unattended |
| Keep the PC awake while agents work, including while watching PRs | settings/SettingsPanels.tsx:2678-2705 | PARTLY | Only while tasks run (web.py:462); chat turns and PR watching do not hold it (keep_awake.py) | S | high: a chat turn can sleep the PC |
| Continue interrupted threads after a restart | docs/user/diagnostics.md, updating.md | PARTLY | Tasks yes (restart_continue.py; machines.html:215); chats not continued (only scheduled resends) | M | high: self-update restarts often |

## Storage

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Choose where worktrees are created | settings/StorageSettings.tsx:77-94 | NO | No setting found | S | low: default is fine |
| Automatic worktree cleanup of old finished work, with preview and Clean now | settings/StorageSettings.tsx:568, 802 | YES | worktree_cleanup.py:81-143; machines.html:171-196 | - | medium: already there |
| Separate cleanup rules for deleted, merged, inactive and settled threads, with a last-run report | settings/StorageSettings.tsx:496-576, 748-802 | PARTLY | One rule (finished more than N days ago); no report by rule, chat copies not verified | S | low: one rule is enough |
| Delete old logs and browser artifacts now | settings/StorageSettings.tsx:~344 | NO | Only baton.log rotation; no storage view or button for logs/uploads | S | medium: disk grows silently |
| Reclaim database space, with notice | settings/DatabaseStorageNotice.tsx:82-193 | NO | No VACUUM anywhere | S | low: small SQLite files |

## Updates and service

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Update the app itself in one click, or automatically, waiting for running work | docs/user/updating.md; ServerUpdateAction.tsx | YES | baton/self_update.py; routes/quotas.py:53; docs/self-update.md (tests, rollback, watchdog.py) | - | high: already there |
| Notice that the page is older than the server, or the server older than the code, with a button | ServerUpdateAction.tsx:239 | YES | base.html:8 (New version, Reload) and :299 (restart pill); routes/machines.py:466 | - | high: already there |
| Confirmation listing which active threads will pause and resume | docs/user/updating.md | PARTLY | Restart refuses or waits while busy (machines.html restart messages); no list | S | low: it waits anyway |
| See what version is running and what changed | docs/user/updating.md (hover preview) | PARTLY | Commit SHA on /machines; no changelog or list of incoming commits | S | medium: know what self-update brought |
| Stable or Nightly channel switch | docs/user/updating.md | N/A | Single branch for one owner; no releases | - | low: none |
| Desktop installer and mobile store updates, version mismatch between clients and server | docs/user/updating.md | N/A | No desktop or native app; web page always matches after reload | - | low: none |
| Run as a background service that starts with the PC (install, status, uninstall) | docs/user/background-service.md | PARTLY | Watchdog process (baton/watchdog.py, `baton watchdog`); install/status commands not found in __main__.py | S | low: already running |
| A doctor command that checks the installation | docs/user/background-service.md (t3 doctor) | PARTLY | `baton check` and /healthz; no full environment diagnosis | S | medium: helps reinstall |
| Reach the server over LAN or Tailscale | docs/user/background-service.md | YES | Tailscale use; base.html:325 "Why can't I reach Huo?" | - | high: already there |
| Protect the service from the Linux memory killer | docs/user/background-service.md (service protect) | N/A | Windows PC | - | low: none |

## Policy and licences

| Feature | T3 Code | Huo | Evidence in Huo / what is missing | Size | Worth |
|---|---|---|---|---|---|
| Company-managed policy that locks settings and providers | docs/user/managed-policy.md | N/A | No organisation or administrator | - | low: none |
| Read third-party licences inside the app, with search and source links | docs/user/open-source-licenses.md; settings/OpenSourceLicenses.tsx:112-316 | NO | static/*-LICENSE.txt files only; no page | S | low: private use |

## Missing, in the order I would build them

1. Keep awake for chats: count running chat turns (and PR watching) in the KeepAwake predicate. T3: one "agents working" signal. web.py:462, keep_awake.py.
2. Log viewer: tail of baton.log, masked with secret_scrub, filter by level. T3: DiagnosticsSettings.tsx. routes/machines.py, machines.html.
3. CLI versions: read `--version`, compare with the latest release, button to update when no work runs. T3: ProviderUpdatesAction.tsx, per-install update command. New provider_versions.py, machines.py routes, machines.html.
4. Continue chats after a restart, behind the existing switch. T3: resumes turns cut by restart, stops after 3 crashes. restart_continue.py, chat_resend.py.
5. Usage periods (24 h/7/30/90 d) plus a small daily store so history survives log deletion. T3: UsagePage.tsx, usageHistoryRetentionDays. usage.py, routes/quotas.py, quotas.html.
6. Cost estimate and cache hit/savings per model from a local price table. T3: UsageModelDialog.tsx, UsagePriceOverrides.tsx. New prices.py, usage.py, quotas.html.
7. Favourite and hidden models in the picker. T3: ProviderModelsSection.tsx (lists kept in settings). chat-common.js popover, db meta.
8. Providers section: found, version, sign-in command to run, Recheck, on/off (never reading auth). T3: ProviderSettingsPanel.tsx. agents.py, machines.html.
9. Settings findable in Ctrl+K, and a language switch. T3: settingsSearch.ts. data-palette in machines.html; config.py, web.py.
10. Default and fallback model/agent setting. T3: settingsSearch.ts:352-359. task_defaults.py, machines.html.
11. Pasted-key warning in the composer (warn only, store nothing). T3: key detection with Secure chips. chat-common.js.
12. Font size (interface, chat, code) per device, chat width. T3: TypographySettings.tsx. theme.js, paper-night.css.
13. Maths rendering with a vendored KaTeX. T3: math setting. static/, the chat markdown renderer.
14. Alert names the top CPU/RAM processes and offers to stop Huo's own. T3: host health warning. machines.py, alerts.py, machines.html.
15. CPU/RAM 24 h chart from samples already stored; storage sizes with "delete old logs/uploads". T3: DiagnosticsSettings.tsx:1055, StorageSettings.tsx. machines.html, worktree_cleanup.py.
16. Model-written chat titles through the plain_report queue. T3: text generation. chat_history.py, commit_writer.py pattern.
17. Incoming-changes list beside the self-update button. self_update.py, machines.html.
