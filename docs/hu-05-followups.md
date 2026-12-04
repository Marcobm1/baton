# Follow-ups from the HU-05 write pilot (2026-12-04)

I mapped these tasks after the first write pilot ([Town Hall report](https://github.com/Marcobm1/townhall/blob/main/docs/hu-05-pilot-report.md)). STATUS.md keeps one line each; the detail lives here.

## GN-129: Run a plan's named checks on the host and give their output to the reviewer as evidence

HU-05 objective A could not finish: the worker reported "python -m pytest -q passes" but `run_check` is never executed by Huo, so the reviewer (AI-02, host-resolved evidence only) rightly refused it ([report](https://github.com/Marcobm1/townhall/blob/main/docs/hu-05-pilot-report.md)). Design and build: a per-workspace mapping of check names to fixed commands chosen by the owner (never by the plan); run them in the attempt's sandbox copy after the worker, with no network and a time limit; record exit code and a bounded output tail as evidence for the reviewer. Unknown names refuse at the mandate. Doc first, then code and tests.

Done 2026-12-04: [named-checks.md](named-checks.md). Marco's step (GN-130): set up
`~/.baton/named-checks.json` for the pilot repository and re-run objective A.

## GN-124: When the lead's plan fails validation, give it the error and ask once more

HU-05 lost four rounds to shape slips ("read" for an operation, a bare-string artifact, a path as a check name, "plan must bind each objective criterion exactly once"), each needing a new objective or a manual "ask again". In `_draft_plan`, on a `LeadOutputError` retry the lead once with the refusal text fenced as data; never relax validation. Record both attempts in the journal. Tests with a fake lead that fails then succeeds, and one that fails twice.

Done 2026-12-04: [orchestration-bridge.md](orchestration-bridge.md#a-refused-plan-goes-back-to-the-lead-once-gn-124-2026-12-04),
tests in `tests/test_gn124_plan_retry.py`.

## GN-125: Let the owner ask for a new plan after a mandate is refused

HU-05 plan v1 asked for `run_check ./`, the mandate refused it, and the only way out was stopping and registering the objective again. Offer "Ask the lead for a new plan" on a plan with no mandate (journaled, owner only, same validation), and show the mandate refusal next to the plan.

Done 2026-12-04: [orchestration-bridge.md](orchestration-bridge.md#the-owner-can-ask-for-a-new-plan-before-the-mandate-gn-125-2026-12-04),
tests in `tests/test_gn125_new_plan.py`.

## GN-126: Say "stale" and offer "Refresh now" when a quota reading is too old

Admission said "unknown or below the floor of 25%" for a Claude reading 26 minutes old (HU-14 limit 15). Distinguish stale from low in the message, and add an owner button on the orchestration page that runs the same refresh as `baton ping claude|codex` for that provider (POST, CSRF, rate-limited), then retries admission.

Done 2026-12-04: [orchestration-bridge.md](orchestration-bridge.md#a-stale-reading-says-stale-and-can-be-refreshed-gn-126-2026-12-04),
tests in `tests/test_gn126_refresh_stale.py`.

## GN-127: Plan view: list each capability once, one per line

The plan card printed `read_artifact pilot/text.pyread_artifact tests/test_text.py…`: items glued together and every input read twice (from inputs and capabilities). Deduplicate with `task_capabilities` order kept and render a list; same in the JSON view.

Done 2026-12-04: `task_capability_lines` in `baton/orchestration.py` feeds both the page and
`/api/townhall/orchestrations/<id>`. `task_capabilities` itself adds a read for every input and a
write for every output, so the same line used to come twice; now `dict.fromkeys` keeps the first
occurrence and the order. The card already used one `<li>` per line (a plain-text copy of a list
runs the items together, which is what the pilot's report showed). Test: `tests/test_gn127_plan_caps.py`.

## GN-128: Propose how OpenCode can work in orchestration (docs only, Marco decides)

OpenCode is off in orchestration since #239: its sandbox has no credentials and no local-model provider. Compare (a) a dedicated OpenCode auth volume like Claude/Codex, (b) passing local `llama-server` models through the policy sandbox (provider config + egress to the host), (c) leaving it off. For each: what credential enters the container, egress hosts, quota admission (HU-12), and risks. No code.

Done 2026-12-04: [opencode-orchestration.md](opencode-orchestration.md). Recommendation: (a) now, starting
with OpenCode as a read-only reviewer; (b) later, because it opens the first path from a sandboxed turn to the
host. Marco decides in GN-131.
