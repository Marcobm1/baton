# HF-43 | Opt-in owner review

**31 December 2026 · Awaiting owner feedback.** The review uses the
[pinned client](https://github.com/Marcobm1/huo-client/pull/39) at
`c17cc782f9da36793b6705ce23a91119a8540c20`. Both chat interfaces read the
same invented Atlas conversations through an authenticated Huo session.
The normal installation still starts in the original UI. No production
route or background job is added. No live profile has been opened.

[Plan](../huo-fork.md) · [Release rehearsal](release.md) · [Open issues](parity.md#open-defects-and-acceptance-gates) · [Visual acceptance](appearance.md#acceptance-decision)

## How to try it

1. Launch the review from a separate development checkout as described below.
   A private Chromium window opens the review panel in Spanish by default.
   The launcher seeds a temporary profile with sample conversations and
   signs in to that profile. It never needs a password from the person reviewing it.
2. Select a conversation and choose **Open classic chat** or **Try the new chat**.
   The first button for the new chat enables the candidate and opens it in
   another tab. The review tab stays open. Use the same selection in both
   clients. Sample text is in English. UI labels follow the selected language.
3. In the first conversation, open **Details**, then a previous agent.
   Check the history preview by keyboard or the row menu. Type a short draft,
   switch to Release notes and back, and check the draft. Open the empty
   conversation to inspect the model picker. Providers and usage are examples.
   Use only invented content. The demo cannot send a message or start a task.
4. Use **Classic chat** in the candidate to open the corresponding conversation.
   Back returns to the candidate. A local draft or attachment keeps the
   original tab open. The classic menu can open the same thread in the
   candidate while the trial is active.
5. In the review tab, expand **Turn off preview** and confirm. Existing pilot
   links now return to classic chat. Keep tabs with unsaved drafts or files
   open until their contents are safe. Reactivating rechecks the bundle.
6. Mark the checks you ran, choose a result and use **Copy feedback**.
   Paste the report only where you choose. It contains the short build ID,
   checklist, choice and notes. If clipboard access fails, copy the selected
   text instead. Notes stay in that tab and disappear on reload or close.
   The result is not an approval to change defaults.
7. Close every trial tab to stop the private server and discard its profile.
   Opening the launcher again starts a fresh trial with the preview off.

## Reproduce from a trusted build

Use a separate checkout with the pinned development dependencies and the
Playwright Chromium browser already present. The launcher installs nothing.
Use a private directory with no concurrent writers. Obtain the unpacked
`huo-signed-in-rehearsal` artifact and the manifest SHA-256 from the **same**
trusted build job. Store the latter outside the unpacked directory.
See [HF-22](integration.md#reproduce-in-a-test-checkout) for local packaging.
The separate portable HTML file has its own sample data. It cannot verify
a signed-in transition or serve as the package.

```powershell
$bundle = (Resolve-Path .\bundle).Path
$digest = (Get-Content .\trusted-manifest.sha256 -Raw).Trim()
python tests/hf43_run.py --package $bundle --digest $digest --language es
```

Use `--language en` for English or add `--smoke` to open the panel, select
the candidate, return to classic and shut down without a visible window.
The launcher binds only to a random IPv4 loopback port with proxy headers
and application lifespan disabled. It starts a fresh browser context so
host cookies cannot collide across ports. Browser requests are restricted
to that origin. WebSockets and service workers are blocked. The random
temporary key is exchanged through the normal login POST with its own
origin and CSRF checks. It is never a browser URL or command argument.

## Why this scope

- The real history handler can synchronize an active agent during a GET.
  The fork may prefetch a conversation. Connecting these two paths to an
  existing profile would break the read-only guarantee. The trial never
  takes a profile path and does not import history.
- Sample project files, accounts and model states must not appear next
  to private conversations. Classic features outside the restricted review
  routes can appear unavailable. Its read-mark request is deliberately
  refused. Only login, logout and activation controls accept POST.
- [The verifier](../../baton/pilot_package.py) checks the pinned revision,
  manifest, byte limits, fixed files, build graph metadata and notices.
  It rejects extra entries, duplicate JSON keys, links and changed files.
  Only verified web assets are served. A missing or invalid package keeps
  classic available. The [review controller](../../tests/hf43_owner.py)
  requires full authentication, a same-origin form, CSRF, a known thread
  and a current generation. A stale form cannot undo a later stop.
- Local triage persistence, long drafts, quota accuracy, delivery, real
  project tools and missing views remain in the [HF-41 register](parity.md).
  The isolated trial does not close these issues.

## Verification and decision record

[Browser coverage](../../tests/hf43_browser.py) compares the same message
in both interfaces, checks keyboard and touch, checks the four reference
states, retains an unsent draft and verifies local feedback and rollback
at 390 and 1440 px in both themes. [Contract tests](../../tests/test_hf43_contract.py)
cover authentication, view-only devices, logout, denied mutations, bad
origins, repeated fields, stale requests and unavailable packages.
The workflow exercises the launcher on Linux and reuses the same verified
candidate in the Windows contracts.

| Decision | Current status |
| --- | --- |
| Owner review and issue report | Pending, HF-46. Record only non-sensitive observations and source revision here. |
| Live data, real service and visual acceptance | Pending. Verify the open HF-41 issues and the four comparisons before proposing a default change. |
| Physical Android | Pending, HF-45. This browser trial is not a mobile release. |
| Change the default | Not authorized. A separate owner decision is required. |
| Remove classic | Not authorized. This requires a later independent decision and recovery plan. |

HF-44 can rehearse upstream maintenance independently on a disposable copy.
