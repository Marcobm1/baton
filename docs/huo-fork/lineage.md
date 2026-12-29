# HF-21 | Related agents and conversation versions

[Plan](../huo-fork.md) · [Client PR #18](https://github.com/Marcobm1/huo-client/pull/18) · [Adaptive details](details.md) · [Chat turns](turns.md)

The [pinned client](https://github.com/Marcobm1/huo-client/commit/cdaae2961277ef0ece9ae84628c6e653c47ded43) builds on client PR #17. These examples use synthetic data. The installed app, update feed and provider sessions stay in place.

## Try it in the portable file

1. Open **Atlas** → **Layout and keyboard navigation**. Type a draft, select a few letters and open **Details**. In **Lineage**, the panel icon opens the full list and the menu filters waiting agents or sorts by title. The compact card can give way to a sheet on small screens.
2. Open **Review visual snapshots**. The report says that larger text fits. The outstanding question asks for approval. The footer shows both **Report available** and **Waiting**. This question is read-only. The [decision rehearsal](decisions.md) has its own controls.
3. Press **+** and search for `Gemini`. Open **Restore keyboard focus** with Enter. Move between tabs with the arrow keys or Home and End. The index remembers the query. Collapse the panel and check the draft, selection and focus.
4. In **Beacon** → **Flight board**, enable **Try sending and queuing**. Choose **Helpers**, enter a request and send it. Open the request from the composer. Stopping this helper leaves other helpers and the main reply alone. The portable example can start and stop helpers. It never simulates a successful report on Stop.
5. With an idle chat and empty queue, use **Conversation actions** → **Hand off**. Review the note, create the version and give it a distinct draft. Switch to **Original**, open the handoff in **Details** and check the provider transition. The note stays hidden until **Open this version**. The selected version recovers its own draft.

## Mapping

The [lineage view](https://github.com/Marcobm1/huo-client/blob/cdaae2961277ef0ece9ae84628c6e653c47ded43/huo/src/Lineage.tsx) reuses the ported details section, controls, tab strip, child header, composer surface and sheet from [the pinned upstream revision](https://github.com/pingdotgg/t3code/tree/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components). The compact rows follow the previous-agent layout. Huo shows status where the reference shows elapsed time. The fixture has no reliable elapsed times for these rows. Search, decision summaries and version controls are specific to Huo.

| Source | What the panel may show |
| --- | --- |
| Task details | The original chat's request, actual reported summary, open question, PR and changes. The queued release notes brief is separate from a report. A report never settles a question or completes a task. |
| Helper snapshot | A helper request and any delivered result. No guessed provider or model. The same turn revision determines active helpers and allowed actions. Each version supports two simultaneous helpers and at most 60 in its history. |
| Handoff, fork or rewind | Provider transition when known. Only the selected version exposes the last 48 messages at most. A handoff starts from its reviewed note. Idle means no reply is running. It does not imply success. |

The [fixture](../../tests/hf21_fixture.py) projects the existing details and turn snapshots. The client still accepts older payloads. It validates IDs, version ownership, execution and active helpers, and discards unrecognised fields. Task and turn tabs use separate keys. A version switch clears the panel and suppresses original task reads. Opening a tab does not grant write access. Stop and Switch use the [existing guarded transport](../../tests/hf18_fixture.py). There are no new production endpoints.

## Verification

- All 373 local pilot and UI checks passed, including nine new browser cases. The separate Node suite passed 127 tests. The Python suite passed 4,710 with 703 skips.
- [Contract tests](../../tests/test_hf21_contract.py) cover decisions, completed and failed helpers with and without results, selection and history boundaries.
- [Browser tests](../../tests/hf21_browser.py) cover the portable and loopback builds, phone and desktop in both themes, tab navigation, draft selection, switching and an independent failure while the parent remains active.
- The delayed responses in the HF-18 and HF-20 tests now signal readiness through a DOM attribute. This avoids evaluating a predicate string repeatedly under the page's content security policy. The policy stays intact.
- Local comparison photos use the same synthetic chat in HF-20 and HF-21 at 390, 1440 and 1920 px, plus a 320 px XL check. Private reference images stay outside Git. Visual approval, real devices and the disposable integration rehearsal in HF-22 remain open.
