# HF-17 | Review requests before sending

[Client PR #14](https://github.com/Marcobm1/huo-client/pull/14) builds on [live reads](live.md) in client PR #13. The [pilot workflow](../../.github/workflows/hf04.yml) pins [the client revision](https://github.com/Marcobm1/huo-client/commit/812c1c58a87ee315814e1ad71e6699937ab52ecb). This exercise changes disposable examples only. It cannot deliver a prompt, execute a command, change a real permission, start a worker or contact a provider.

## Try it locally

1. Open the portable HTML. Go to **Atlas → Release notes → Review sample requests**. In Spanish, choose **Revisar solicitudes de ejemplo**. Type a draft. The command appears above it. Use the chevron to collapse the card and the arrows to move among four requests.
2. Select both layouts on the question, inspect the plan, then return to the question. Your selection and the chat draft should still be there. Approve once or deny with a note. Remembering a command requires a separate, named offer. Worker result sharing starts unchecked.
3. Try the goal and permission buttons. Ending a goal leaves the reply running. Change execution mode only between turns. Inspect the warning before applying a change. The exercise stores no rules outside this tab.
4. In the first Atlas conversation, choose **Replay a disconnection** and stop while text is arriving. The fragment already received remains in the transcript. On a phone, open Details first. On desktop, open a linked worker and maximize its panel. The top strip identifies the parent conversation and lets you return or stop its reply. Reload to reset the examples.

## The shared surface

The [adapter](https://github.com/Marcobm1/huo-client/blob/812c1c58a87ee315814e1ad71e6699937ab52ecb/huo/prepareDecisions.mjs) extracts the upstream attached banner, approval actions, user input group, plan card, Stop button, badge and checkbox. The build verifies their source hashes and checks that all seven contribute to the bundle. Huo supplies the strings, visible offers and action handlers. The plan renders text without a workspace write menu. A question never submits when the user selects an option.

The [request tray](https://github.com/Marcobm1/huo-client/blob/812c1c58a87ee315814e1ad71e6699937ab52ecb/huo/src/DecisionTray.tsx) shares the composer surface. The timeline measures both together. An expanded request limits the draft height so a long draft leaves the last reply in view. Short screens scroll the request body separately. At narrow widths the request icon and disclosure control replace a clipped title. Long worker model names wrap. A covering panel keeps the parent's Stop control separate from a linked worker's example question.

## Authority and recovery

The [portable exercise](https://github.com/Marcobm1/huo-client/blob/812c1c58a87ee315814e1ad71e6699937ab52ecb/huo/src/sampleDecisions.ts) has no network transport. For integration tests the [disposable server](../../tests/hf04_server.py) needs an explicit [live replay](../../tests/hf16_fixture.py) and [decision replay](../../tests/hf17_fixture.py). The regular history and live profiles expose no decision endpoint. The thread list must advertise both `X-Huo-Pilot-Live` and `X-Huo-Pilot-Decisions`. Write access starts off. Only the Python test grants it.

The [test transport](https://github.com/Marcobm1/huo-client/blob/812c1c58a87ee315814e1ad71e6699937ab52ecb/huo/src/decisionApi.ts) reads and posts only to `/api/pilot-decisions/{thread}` on the same loopback origin. It sends no cookies and follows no redirects. A POST carries the token in `X-Baton-CSRF` and the chat, revision, request ID, kind and payload in JSON. The fixture checks [the POST guard](../../baton/routes/deps.py), origin and [device access](../../baton/devices.py). Under the replay lock it confirms write access, thread, current turn and offered action. A test cannot enable writes by changing the body or a query parameter.

These are the relevant production handlers. The fixture reuses validation code and simulates the final state changes. Production has no new route.

| Decision | Production reference | What the replay checks |
| --- | --- | --- |
| Permission and question | [Chat](../../baton/routes/chat.py) · `/api/agents/{chat_id}/permission` and `/question` | [Command offers](../../baton/chat_rules.py) must match. [Answers](../../baton/chat_questions.py) must fit the pending question. Skip is explicit. |
| Plan | [Tasks](../../baton/routes/tasks.py) · `/tasks/{task_id}/plan` | [Desk](../../baton/task_plan.py) decides one round. Change requires a note. Production submits a form. |
| Worker | [Workers](../../baton/routes/workers.py) · `/api/chat-threads/{thread_id}/worker-requests/{rid}` | The agent, model and effort must be among the [confined choices](../../baton/worker_requests.py). No task is created. |
| Mode and confirmation level | [Chat](../../baton/routes/chat.py) · `/mode` and `/asks` | Change mode between turns. Recompute the available [levels](../../baton/chat_rules.py) for the agent and environment. |
| Goal and Stop | [Chat](../../baton/routes/chat.py) · `/goal/{action}` and `/cancel` | Check [resume eligibility](../../baton/chat_goal.py). Stop ends only the current turn and saves the partial reply. |

The [shared session](https://github.com/Marcobm1/huo-client/blob/812c1c58a87ee315814e1ad71e6699937ab52ecb/huo/src/reviewSession.ts) allows one decision at a time. Stop can interrupt a pending decision. Its revision may predate another answer in that same turn. Restarting a turn invalidates the old Stop even if the chat ID is unchanged. Other decisions require the current revision. A late reply cannot replace another thread's state. An uncertain outcome triggers a fresh read without repeating the POST. If that read fails, keep the prompt visible, disable ordinary decisions and offer a read-only retry.

## Verification and limits

Use the paired build described in [the client README](https://github.com/Marcobm1/huo-client/blob/812c1c58a87ee315814e1ad71e6699937ab52ecb/README.md). Run `npm test` in its `huo` directory. Set `HF04_DIST` to that build's `dist` directory, `BATON_VISUAL_SMOKE=1` and `BATON_REQUIRE_BROWSER=1`. Run `python -m pytest -n0 -q tests/test_hf17_contract.py tests/hf17_browser.py` in Baton. Set `HF04_OUTPUT` to keep screenshots.

- The 81 client tests include interrupted and overlapping requests, late acknowledgements, mismatched snapshots and partial replies.
- Seven [server tests](../../tests/test_hf17_contract.py) cover forged actions, revoked devices, simultaneous answers and expired requests. Fourteen [browser cases](../../tests/hf17_browser.py) cover keyboard, touch, drafts, lost confirmations, Spanish sample text and Stop from a covering panel.
- Compare 390 and 1440 px in both themes and 320 px at XL size. The local offline comparison includes 1920 px, the Huo palette and an HF-16 baseline. Screenshots use invented data. Visual acceptance against matched reference states and physical device checks remain open.

HF-18 will cover sending, queuing and resuming with the existing APIs. Keep the fixture separate from the installed application, the self-update path and real provider sessions.
