# HF-14 | Models and reasoning

[Client PR #11](https://github.com/Marcobm1/huo-client/pull/11) builds on the [composer](composer.md). The [pilot workflow](../../.github/workflows/hf04.yml) pins [the exact revision](https://github.com/Marcobm1/huo-client/commit/3239478c07597c05d6187302ff350688549bb21d). Both the offline and loopback builds use fictional catalogues. The installed Huo application stays in place.

## What to try

1. Open Atlas → New conversation. Write a draft and attach a text file. Use the model button to try Codex, Claude Code, Gemini and OpenCode. Try a local example as well. Check the draft after every switch.
2. Use the star beside a model and open Favourites. Search covers all providers. In the search field, Alt+Up/Down changes the provider. Up/Down and Enter stage a model. Ctrl/Cmd+1 through 9 selects numbered rows. Escape leaves the applied model alone.
3. Clear the query. Right moves to reasoning when available. Type an initial to focus a level, then press Space. Left returns to search. Speed appears only on supported models. Apply the choice.
4. Add a turn in the offline example. Try a different model and cancel the confirmation. The draft stays intact. Confirm a change to use it on the next local turn. Opening the same model again needs no extra confirmation.
5. Choose different defaults at `#settings/models`. Visit `#tasks`, `#recurring` and `#townhall` to see the corresponding fields. The two participants and the moderator have independent settings. A chat that already has a draft keeps its own choice. Reload to reset the picker, defaults and favourites.

## Source and data boundaries

[The build adapter](https://github.com/Marcobm1/huo-client/blob/3239478c07597c05d6187302ff350688549bb21d/huo/prepareModels.mjs) extracts the upstream provider toolbar and indicator, search input, row contents, provider keys, panel, scroll lock, level navigation, speed segments and footer. It checks the seven original sources against the pinned MIT revision and the bundle checks retained code. Huo supplies its own provider bindings, translations and confirmation. Each row uses separate buttons for the model and its star. Phone widths stack the reasoning choices below the search results.

[The workspace](https://github.com/Marcobm1/huo-client/blob/3239478c07597c05d6187302ff350688549bb21d/huo/src/ModelWorkspace.tsx) loads each requested provider once per tab. Search and favourites request the remaining lists. A retry supersedes only that provider's read. A late reply can populate its own cache without replacing the open provider. The picker drops unsupported reasoning and speed values when a choice changes. It matches older display names only when the full provider catalogue has a unique match.

[The disposable server](../../tests/hf04_server.py) serves a fixed projection of `GET /api/agent-models?agent=…&composer=1`. Its disabled rows are a test extension. It never invokes the production discovery path, which can run tools or remember models. The reader limits response size, validates identifiers and groups, rejects redirects and omits credentials. Local examples need no request. The portable HTML has no network transport. Applying a choice never changes accounts, permissions, saved preferences or live conversations. The task, schedule and debate fields exercise model choices only.

## Verification

Stage the paired inputs and build the client using the [pinned instructions](https://github.com/Marcobm1/huo-client/blob/3239478c07597c05d6187302ff350688549bb21d/README.md#try-the-offline-sample). Set `HF04_DIST` to the absolute client `huo/dist` directory and enable `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. Run the following in a Baton development checkout.

```sh
python -m pytest -n0 -q tests/test_hf04_contract.py tests/hf14_browser.py tests/hf14_workspace_browser.py
```

Local checks covered TypeScript, 106 pinned sources, 53 package notices, 56 Node tests and 22 new Chromium cases. One test defers the Codex response, retries a failed Claude Code read, then releases Codex and verifies both the visible list and the exact request count. Other checks compare editor identity and attachment content, confirm independent defaults and cover keyboard, touch, empty results and short windows.

All 236 focused checks passed together, including both the global and model-specific empty search messages. A local gallery covers eight states in light and dark at 390, 1440 and 1920 px. Additional checks at 320, 390 and 1440 px used Huo colours, XL text and opaque backgrounds. Physical devices, production traffic and matched visual approval remain open. HF-15 covers account readiness.
