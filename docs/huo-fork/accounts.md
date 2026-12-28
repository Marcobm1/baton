# HF-15 | Account readiness

[Client PR #12](https://github.com/Marcobm1/huo-client/pull/12) builds on the [model picker](models.md) in client PR #11. The [pilot workflow](../../.github/workflows/hf04.yml) pins [the client revision](https://github.com/Marcobm1/huo-client/commit/eeda00b75cacba3b725b9a24e03dd2461c8b3f7f). The account states and quotas are examples. They say nothing about the owner's accounts or subscriptions.

## What to try

1. Open Projects and choose **Connect accounts**. On a phone use the plug icon. One action checks the PC and the container for all three providers. The offline sample finishes immediately.
2. Select Codex, Claude Code and Gemini. Both Codex sessions are ready. Claude Code has 5% left on the PC with a reset in 35 minutes. Its container is signed out. The panel offers a manual command for the container. Copying it does not run it. An unknown Gemini session and an unavailable container stay distinct.
3. Go back, open Atlas → New conversation and select a Claude Code model. Type a draft and attach a file. Use the plug next to the chat controls. The panel starts on Claude Code. Choose **Back to chat** and verify the model, draft and file. Nothing was sent. At phone widths use **Draft options** to clear the draft. The control moves there to keep the send button and the plug reachable at 320 px with XL text.
4. Open Settings → Accounts through navigation or command search, or load `#settings/accounts` directly. These routes never start a check. Use the refresh button on one row to check only that provider, or **Check accounts** to check all three. Completed results last for the tab. Reload starts with no results.

## Source and data boundaries

[The build adapter](https://github.com/Marcobm1/huo-client/blob/eeda00b75cacba3b725b9a24e03dd2461c8b3f7f/huo/prepareAccounts.mjs) extracts the upstream settings section and group, provider panel, row, detail header, manual command, sign-in state, progress and quota bar from eight pinned MIT sources. [Huo's panel](https://github.com/Marcobm1/huo-client/blob/eeda00b75cacba3b725b9a24e03dd2461c8b3f7f/huo/src/AccountPanel.tsx) supplies the actions, icons and bilingual labels. The provider list scrolls horizontally on narrow screens. The detail view keeps the command selectable and uses a separate line for the reset time when needed.

[The controller](https://github.com/Marcobm1/huo-client/blob/eeda00b75cacba3b725b9a24e03dd2461c8b3f7f/huo/src/accountScan.ts) tracks each provider and target independently. A completed pair can be retried while another provider is still checking. A 15-second deadline ends each stalled read. Leaving the panel cancels unfinished reads. A late reply cannot replace a newer result. Missing software, a disabled provider, an unavailable target, an unknown session and a failed check each have a separate state.

The portable file uses in-memory examples with network access blocked. The [disposable server](../../tests/hf04_server.py) serves only the six fixed combinations of `GET /api/pilot-accounts?agent=…&target=…`. [The reader](https://github.com/Marcobm1/huo-client/blob/eeda00b75cacba3b725b9a24e03dd2461c8b3f7f/huo/src/accounts.ts) accepts same-origin loopback responses up to 4 KiB, checks both identifiers, rejects redirects and omits credentials. Only a ready PC can supply the optional numeric quota. Sign-in commands are fixed client strings. No response can supply an executable command.

The installed app's [account check](../../baton/routes/agent_tools.py) keeps its existing `POST /api/agent-accounts` and `ctx.check_post` guard. The pilot has no access to that route, AI credentials, installed tools or subscription details. Confirm always uses the container. A signed-in PC can never stand in for its missing session.

## Verification

From a Baton development checkout, stage the shared assets with `python tests/hf04_export.py PATH_TO_CLIENT/huo` and follow the [pinned build instructions](https://github.com/Marcobm1/huo-client/blob/eeda00b75cacba3b725b9a24e03dd2461c8b3f7f/README.md#try-the-offline-sample). Set `HF04_DIST` to the absolute client `huo/dist` directory and enable `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. Run the following in Baton.

```sh
python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf15_browser.py
```

Local checks covered TypeScript, 114 source inputs, 53 dependency notices and 63 Node tests. All 255 focused checks passed together after fixing an overflow in the chat toolbar at 320 px with XL text. The 18 new Chromium cases cover explicit requests, failure and retry, late replies after navigation, clipboard refusal, keyboard, touch, XL text and returning to a draft. The local gallery covers eight views in light and dark at 390, 1440 and 1920 px, including the Huo palette. Physical devices, production account checks and matched visual approval remain open. HF-16 covers live reads and recovery.
