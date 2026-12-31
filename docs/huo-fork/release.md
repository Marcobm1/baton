# HF-42 | Reversible release rehearsal

**31 December 2026 · Temporary profile only.** Keep the original application
as the default. This check prepares an opt-in review. It does not publish an
installer, add a route to the running app or switch anyone to the new client.

[Plan](../huo-fork.md) · [Coverage and open defects](parity.md) · [Packaging](integration.md) · [Windows](windows.md) · [Android and PWA](mobile.md)

## Candidate and rollback target

[Client #39](https://github.com/Marcobm1/huo-client/pull/39) builds on
[#38](https://github.com/Marcobm1/huo-client/pull/38). This rehearsal uses
`c17cc782f9da36793b6705ce23a91119a8540c20` and `huo-pilot-v1`. The
[workflow](../../.github/workflows/hf04.yml) verifies the checkout and
builds the web client once. The [packager](../../tests/hf22_package.py)
pins the exact revision and contract. The digest of the package manifest
travels separately through job outputs. Use the digest from the same
trusted run. A local build may have different bytes.

| Stage | Expected result |
| --- | --- |
| Before activation | Record the original client, server build and entry. Jinja at `/chat` owns the saved conversation. Ordinary launch has no pilot routes. |
| Load the candidate | Verify the manifest and all nine payload files. Expose just the six web assets through the authenticated rehearsal. Keep an escape link in the entry before JavaScript starts. |
| Reject a missing, damaged or wrongly pinned package | Retire the separate entry. Preserve the session and profile. Redirect the validated thread ID to the original chat without fetching an older package. |
| Return manually | Call `preview.rollback()` in the test process. Reject stale reads and writes. Keep the existing application and job alive. The same candidate can be verified again. |
| Restart after work ends | Open a fresh application over the same temporary data, with a different simulated server revision. Start with Jinja even when the candidate is still on disk. Explicit activation is required again. |

The `huo-read-only-preview` artifact includes `hf42-release.json`
separate from the package. It reports the previous entry, pinned candidate
and restarted entry. Server revisions of repeated letters are synthetic.
It contains no session, folder name, draft or access material. The Windows
job downloads the Linux-built package, reads the independent digest, repeats
the release checks and exercises the existing Electron shell.

## What changes during recovery

- **Background draft.** In chat A, type text and attach a local file.
  Switch to B, retire the candidate, then reopen B in classic chat. In
  HF-41, returning to A displayed a failed load and hid the editor even
  though the data was still in memory. HF-42 leaves the local editor
  accessible without a transcript or send transport. Check the actual
  file contents. A shared item awaiting acceptance also counts as unsaved.
  Keep the original tab open until text and files are safe. Browser memory
  cannot survive a forced close.
- **File save.** An old tab may have the correct web package and an
  obsolete server build. The editor now sends both values. The temporary
  file handler checks each exactly once in the header list under the edit
  lock before writing. A stale request fails with 409 even if its file
  revision is current. Normal session, origin, CSRF and edit checks remain.
- **Installed web entry.** With the device offline, open the manifest
  start URL or a saved chat. Roll back before reconnecting. The existing
  worker can retry into classic chat. The rehearsal accepts the bounded
  share landing and preserves the single-use worker handoff. Classic may
  request a read mark. The harness blocks that POST. No conversation is
  cached and no message, job or command is resubmitted.
- **Mobile receipt.** An opt-in text draft may retry automatically only
  while the original receipt ledger and device session are valid. A
  session change, reactivation, restart or eviction invalidates the
  opaque marker. A stored retry with no matching marker is discarded.
  The text stays available for an explicit new send. The marker cannot
  authorize a request. The simulated endpoint receives only an example
  thread and receipt ID in the body. This exercise cannot establish live
  provider delivery guarantees.

## Server update and application startup

[The update scenarios](../../tests/test_hf42_update.py) exercise the
existing `SelfUpdate` state machine, admission checks and temporary task
store. The tests supply Git responses, validation and boot outcomes, and
a restart callback. They never invoke a real updater, shell or agent.

1. Refuse a failed candidate without disturbing the current preview or
   worker. A repeated check skips the same failed target.
2. Keep a proved update pending while the synthetic job is running.
   Reject a manual restart too. Return to classic and write another
   progress record for the same job. Verify the update still waits.
3. Finish the job. Reuse validation and check the new version. Exercise
   both a successful restart request and a failed boot that restores the
   previous revision and allows new work.

[The profile check](../../tests/test_hf42_contract.py) creates new FastAPI
instances in process with startup workers disabled. It drops the temporary
database initialization cache before reopening the profile. It compares
the schema, task result, authenticated conversation and saved file before
and after restart. A separate normal app opens the same data without pilot
routes or a client-specific migration. This is not a live process restart.

## Reproduce

After unpacking a trusted artifact into a fresh private directory, use
the same development environment as [HF-22](integration.md#reproduce-in-a-test-checkout).
Keep the digest outside the package. No client checkout or account is
needed for these focused checks.

```powershell
$env:HF22_PACKAGE = (Resolve-Path .\bundle).Path
$env:HF22_DIGEST = (Get-Content .\trusted-manifest.sha256 -Raw).Trim()
$env:HF04_OUTPUT = '.baton-artifacts/pilot'
$env:BATON_VISUAL_SMOKE = '1'
$env:BATON_REQUIRE_BROWSER = '1'
python -m pytest -n0 -q tests/test_hf42_update.py tests/test_hf42_contract.py tests/hf42_browser.py
```

Without package variables the general suite uses a miniature offline
package for the update and profile tests. Browser checks use the built
client. [The visual cases](../../tests/hf42_browser.py) cover details,
the child panel, history preview, model picker and background draft
at 390 and 1440 px in both modes. The offline cases use a real Chromium
worker on a temporary loopback origin. Old shell messages are fixtures.

## Remaining acceptance

Keep the [HF-41 defects](parity.md#open-defects-and-acceptance-gates)
open, including real service integration, composer quotas, durable history
changes and the [100% visual requirement](appearance.md#acceptance-decision).
[HF-43](owner.md) offers an opt-in review with explicit fallback. It keeps
normal links, data and automatic updates intact. Physical Android
acceptance remains with the owner in HF-45. Any default change and any
later removal of the classic client need separate decisions.
