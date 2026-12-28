# HF-18 | Send, queue and resume

[Client PR #15](https://github.com/Marcobm1/huo-client/pull/15) follows [the decision pilot](decisions.md) in [client PR #14](https://github.com/Marcobm1/huo-client/pull/14). The [workflow](../../.github/workflows/hf04.yml) checks out [the exact client commit](https://github.com/Marcobm1/huo-client/commit/f054bd4651056fc74f636cdbcd6ac7e4b4bb6331). The pilot has an offline exercise and an opt-in loopback test profile. Both use synthetic text. The installed client, production routes, permissions and updater are unchanged.

## Try it

1. Open the portable HTML and select **Beacon → Flight board → Try sending and queuing**. In Spanish, choose **Probar envío y cola**. Type a message and press Ctrl+Enter or use the arrow. The model button offers the conversation agent and a local model. Both are simulated.
2. While the reply runs, send another message. It appears in a dashed bubble. Finish the sample reply to advance one message. Remove a queued message to recover its text without replacing the draft. Steer targets the current Codex response. The robot directs the next message to a helper with its own Stop control.
3. Stop the reply with a message waiting. Resume the answer. The queue stays on hold until you choose **Send now**. This follows Huo's explicit stop rule. Check that the sidebar follows the active conversation.
4. When idle, open **Original**. Fork after the latest answer or rewind to just before the latest user prompt. Neither action restores files. Hand off only the note you review. Switch back to the original and check the draft. Reload resets the example. Optional saved drafts follow the existing [composer rules](composer.md).

## Source and boundaries

The fork's [build adapter](https://github.com/Marcobm1/huo-client/blob/f054bd4651056fc74f636cdbcd6ac7e4b4bb6331/huo/prepareTurns.mjs) extracts the primary action shape, icon states and queued message markup from [ComposerPrimaryActions](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/ComposerPrimaryActions.tsx) and [QueuedRunsControl](https://github.com/pingdotgg/t3code/blob/d43d9ad183ea79ce10ec74cb86e14270cdf854f7/apps/web/src/components/chat/QueuedRunsControl.tsx). The attached surface and Stop reuse HF-17. Huo supplies translations, explicit routing, queue semantics, access checks and draft recovery. The portable entry excludes API paths and blocks connections.

The [fixture](../../tests/hf18_fixture.py) mounts only in the [test app](../../tests/hf04_server.py) with a dedicated live replay. This keeps the normal profile read-only and the decision exercise independent. The client requires both live and turn capabilities. Only the test can grant write access. Every POST requires the application's token check, the matching origin, a supported thread and a strict action envelope. There is no folder, permission override, agent command or arbitrary model in the payload. The test substitutes delivery and completion. No worker, provider session, container or real model is started.

| Operation | Huo reference | What is exercised |
| --- | --- | --- |
| Send, steer, queue, remove or send now | [Prompt and queue routes](../../baton/routes/chat.py), [PromptQueue](../../baton/chat_queue.py) | The server owns queue order. Normal completion releases one item. Stop holds queued messages. Send now steers a compatible agent or interrupts before the next turn. |
| Stop and resume | Agent cancel and go-on, [live replay](../../tests/hf16_fixture.py) | Check the revision under the turn lock. Resume continues from the previous event cursor. Recheck device, host and worktree rules before delivery. |
| Local model and helpers | Local chat route, [Helpers](../../baton/chat_helpers.py) | A distinct local path rejects agent sends. Background helpers have separate IDs, limits and stop actions. |
| Fork, rewind, handoff | [Fork boundaries](../../baton/chat_fork.py), [continuation](../../baton/chat_continue.py), [reviewed notes](../../baton/chat_reviewed.py) | Use the production boundary and target checks. Each version has a private tail and draft. A handoff starts with just the reviewed note. Real continuation stamps and file changes are outside the exercise. |

The browser creates one random ID per intent and keeps pending requests per thread. The server serializes matching [message keys](../../baton/routes/once.py), saves the full accepted request in memory and rejects reuse with different content. A lost response triggers a receipt read. Without a matching receipt, retry is manual and reuses the exact body. A definite refusal preserves the draft. Confirmation clears only the submitted edit version. This guarantee covers the current disposable server and tab lifetime. Reload and process restart are outside that guarantee.

## Verification and remaining work

- TypeScript build, 123 pinned source inputs, 53 package notices and 89 Node tests.
- [13 contract checks](../../tests/test_hf18_contract.py) include concurrent intent reuse, stale Stop, worktree and host denial, revocation, launch failure and paged rewind.
- [Chromium checks](../../tests/hf18_browser.py) cover keyboard submission, queue order and recovery, steering, helpers, local delivery, navigation after a lost response, edits during delivery and version isolation. Review at 390 and 1440 px in both themes, plus 320 px with XL text. The local Spanish comparison also includes 1920 px. No private captures are committed.
- Matched visual approval is open. HF-19 covers files, voice and sharing. Exercise production session integration separately at HF-22. No production transport switch is part of this change.
