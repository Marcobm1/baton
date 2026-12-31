# HF-22 | First signed-in chat rehearsal

On 2026-12-29 the [client change](https://github.com/Marcobm1/huo-client/pull/19)
uses `185a7941f4070c80a48b03fa2f33102fb69f3a05` on top of HF-21.
Baton starts from `6a7d513d`. Both sides use `codex/hf22-rehearsal`.
The [fork plan](../huo-fork.md) keeps production activation and visual approval separate.

## Where the boundary is

The [HF-43 review](owner.md) launches this rehearsal on demand.
Only [the test harness](../../tests/hf22_server.py) adds the preview routes.
It constructs a fresh Baton application with a temporary profile, an invented
access key, seeded history, loopback binding and no startup workers. The usual
app has no preview route, activation endpoint, download step or client dependency.
The test profile never opens the installed data directory. Leave automatic updates
and the desktop and phone wrappers alone.

Both clients use the same Baton login, session cookie, logout, CSRF checks and
history handlers. Only login and logout accept POST. The preview can read saved
conversations. Older pages, model and account examples, related tasks and file
excerpts come from bounded test projections under `/pilot/api/`. There are no
provider logins, billable calls, live sends, external sockets or file operations.
The separate offline and simulated turn tests still use their own adapters.

1. In the temporary profile, choose **Try the chat preview** in the chat menu
   or request `/pilot/?thread=pilot-a`. A validated ID survives login even though
   the server cannot see URL fragments. No editor content is part of the address.
2. Select another chat by keyboard, open **Details**, press Escape and return.
   The new client updates the location without a document navigation.
   **Classic chat** opens the same saved conversation at `/chat`. Browser Back
   restores the preview. The classic menu opens a new tab to protect its editor.
3. Disable the preview in the test process. New visits return to classic chat.
   An open client checks both the server build and the active package digest.
   A mismatch stops refresh and offers a deliberate reopen. A draft, quoted
   selection, conflict or local file in any editor keeps the tab open and the
   destination opens separately. No automatic resend, upload or conversion
   to persistent storage occurs. If scripts fail before mount, the initial
   HTML still has an ordinary link back to the saved chat.

## Release and rollback

[HF-42](release.md) exercises this boundary with a pinned candidate, a
busy worker, a reopened profile, stale tabs and an offline web app.

[CI](../../.github/workflows/hf04.yml) checks the full client commit, exports
the Huo catalogue and local assets, checks for drift and builds the isolated
web directory using its lockfile. The build verifies 126 upstream source files
against `d43d9ad183ea79ce10ec74cb86e14270cdf854f7` and lists 53 package notices.
[Packaging](../../tests/hf22_package.py) accepts only the pinned client and
`huo-pilot-v1`. The output contains six web files, the source report, licences,
lockfile and an outer manifest. The portable HTML is a separate example.
Keep the manifest SHA-256 from the trusted build output separately from the
archive. A digest supplied by the same untrusted directory cannot establish origin.
Separate builds can produce different bytes. Use the digest from the same run.

The loader requires exact names, hashes, sizes within the file limit and ordinary
files in a private staging directory. Never stage in a directory with concurrent
writers. The server verifies before activation, keeps the verified bytes in memory
and exposes only the web entries. It adds server and release markers to the
non-cacheable entry. Versioned resources use a private immutable cache. The diagram
frame loads only on demand. A session read must match the release and the server.
The digest identifies the package and grants no access on its own.

The previous client is the built-in Jinja chat. Before activation the harness
records its type, route and server build. A missing, altered or incompatible
package or an explicit rollback clears the preview in the same process.
The original session, database and chat remain in place. The tests also
check a fresh start with no preview, a failed replacement, reactivation,
rejection of a stale cookie and a tab still holding a local attachment.

## Reproduce in a test checkout

Use the workflow for a clean build. To replay a trusted, unpacked
`huo-signed-in-rehearsal` artifact, use a development environment with
Playwright Chromium already available. Set `HF22_DIGEST` from the run summary.
No client checkout, JavaScript build tool or upstream server is used at serve time.

```powershell
$env:HF22_PACKAGE = (Resolve-Path .\bundle).Path
$env:HF22_DIGEST = (Get-Content .\trusted-manifest.sha256 -Raw).Trim()
$env:BATON_VISUAL_SMOKE = '1'
$env:BATON_REQUIRE_BROWSER = '1'
$env:HF04_OUTPUT = '.baton-artifacts/pilot'
python -m pytest -n0 -q tests/test_hf22_package.py tests/test_hf22_session.py tests/hf22_browser.py -k "not test_measure_manually"
```

For a separate measurement, close competing test jobs and use the same environment.

```powershell
$env:HF22_MEASURE = '.baton-artifacts/hf22-perf.json'
python -m pytest -n0 -q tests/hf22_browser.py::test_measure_manually
```

## Matched local measurements

Windows, Python 3.13.15, Playwright 1.65.2 Chromium, 1440 × 900, light, reduced
motion, no service worker. [The probe](../../tests/hf22_measure.py) alternates
client order across three fresh contexts per client. Each opens the same seeded
Codex conversation with 1,248 messages, then reopens it in a new tab in the same
context. Each warm tab switches 30 times between that chat and a two-message
Claude conversation. Login, package validation and agent time are outside the
browser timings. The shared workload exercises reading and drafting only.

| Median per opening | Classic cold | Preview cold | Classic warm | Preview warm |
| --- | ---: | ---: | ---: | ---: |
| Hit-testable editor (ms) | 516.5 | 292.7 | 399.2 | 268.1 |
| Transferred bytes | 574,126 | 748,429 | 68,157 | 16,316 |
| Decoded bytes | 1,952,722 | 2,547,489 | 1,952,722 | 2,547,489 |
| Request starts including cache hits | 104 | 7 | 103 | 7 |
| Long tasks / total ms | 2 / 355 | 1 / 104 | 2 / 357 | 1 / 114 |
| Layout shift score | 0.0978 | 0.0019 | 0.0949 | 0.0019 |
| DOM elements | 50,086 | 486 | 50,086 | 486 |

| Conversation changes | Classic | Preview |
| --- | ---: | ---: |
| Per-run median (ms) | 320.8 / 308.05 / 332.95 | 49.55 / 50 / 49.4 |
| Per-run p95 (ms) | 472.9 / 437.3 / 437.3 | 59.6 / 53.2 / 53.2 |
| Pooled median / p95 over 90 clicks (ms) | 326.65 / 450.5 | 49.55 / 53.2 |
| New documents per 30 clicks | 30 | 0 |
| Request starts per 30 clicks | 3,165 | 45 |
| DOM elements after ten round trips | 50,086 | 486 |

Input requires the matching selection and an editable control at the hit point.
Click time includes navigation and local reads up to a frame after the expected
last answer becomes visible. The p95 is the nearest rank. Resource timings
cover completed responses through 500 ms after the matching paint. Decoded
size includes cached responses. Stable element counts alone cannot prove
absence of memory leaks. Timing is local evidence and stays out of CI gates.

**Open cost.** Cold transfer grew 30.4% and decoded size grew 30.5%, above
the plan's 10% investigation threshold. The build graph shows 1,995,852 bytes
of client JavaScript and 341,239 bytes of CSS. Base UI accounts for 270,035
JavaScript bytes and KaTeX for 269,111 even on a plain thread. The 2,665,354-byte
diagram frame is already deferred. Before deployment, evaluate splitting math
rendering and its fonts, then repeat with plain and formula-heavy histories.
Keep the offline sample self-contained and include any new chunks in the manifest.

The local unpacked package is 7,151,892 bytes, including 5,005,883 web bytes.
Five local trials gave median packaging of 19.5 ms, first verification immediately
after writing of 820.8 ms and repeat verification of an existing package of
5.3 ms. These observations exclude compilation, downloading and installation.
Verify once during staging and keep serving the snapshot. No production update
time or real device result is implied.

Next is HF-23, files and search. Full visual sign-off against the reference,
real devices, agent execution through this adapter and rollout remain open.
