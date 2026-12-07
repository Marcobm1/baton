# How OpenCode could work in orchestration (GN-128, proposal, 2026-12-04)

Status: **decided 2026-12-07: option (a), full parity** (see the end). Built in GN-133 to GN-135;
GN-136 and GN-137 are Marco's sign-in and live check.

## Where we are

Every orchestration turn (lead, colleague/reviewer, worker) runs in the policy
sandbox (`sandbox_policy_docker_command`): an internal Docker network whose only
way out is the allowlist proxy of HU-10 (`baton/egress.py`), which tunnels
`CONNECT host:443` to the provider's hosts and never to the host computer or a
private address.

- Claude Code and Codex get their **own Docker auth volume**
  (`AGENT_SANDBOX_PROFILES`, `baton sandbox-login <agent>`). Marco signs in
  *inside* a container; Baton never reads or copies the files, it only asks the
  CLI whether it is signed in (GN-67).
- OpenCode has **no profile**: the image `baton-opencode-sandbox` starts with no
  credentials, and the policy config (`baton-policy-ro`/`-rw`) has no
  `provider` block. Any model ended with "Model unavailable" in the HU-05 pilot,
  so #239 set `_default_automation_allowed("opencode")` to `False`.
- The chat's "All permissions" sandbox *does* reach local models: it runs on
  Docker's default network with `--add-host=host.docker.internal:host-gateway`
  and a `local-*` provider pointing at `http://host.docker.internal:<port>/v1`
  (`local_provider_config`, GN-46). The policy sandbox cannot do that on
  purpose: no route to the host, and `host.docker.internal` is on the
  proxy's `_NEVER` list.
- Quota admission (HU-12, HU-14, GN-126) already maps `opencode` to the
  OpenCode Go **5h** window and wants a reading at most 15 minutes old. That
  reading exists only if `BATON_OPENCODE_GO_KEY` is set in `.env` (the one
  documented exception in `quotas.py`). Admission uses only the agent name, not
  the model, so today a local model would be charged against Go.

Why it matters: OpenCode is the cheapest third provider. A reviewer must be a
different provider from the worker, so with only Claude Code and Codex, one low
quota stops every objective that needs a review.

## The three options

### (a) A dedicated OpenCode auth volume, like Claude Code and Codex

Add `AGENT_SANDBOX_PROFILES["opencode"]`: volume
`baton-sandbox-opencode-auth` mounted at OpenCode's data folder
(`XDG_DATA_HOME=/home/agent/.local/share`, so it works with the Linux
`--user`/`HOME=/tmp` override too), login command `opencode auth login`, and
a status command that exits non-zero without a sign-in (to check on
`@opencode/cli` 2.4.1; `opencode auth list` is the candidate).

| Question | Answer |
| --- | --- |
| Credential in the container | Marco's **OpenCode Go key**, typed by Marco into `opencode auth login` inside the container and kept in the volume. Baton never sees it. The same key also sits in `.env` as `BATON_OPENCODE_GO_KEY` for the quota reading: two copies, each read by only one program. |
| Egress hosts | Unchanged: `opencode.ai`, `models.dev` (`PROVIDER_EGRESS_HOSTS`, both PASS in GN-100's `baton egress-check opencode`). Other providers' API hosts stay closed, so a key for another provider in `auth.json` could not be used. |
| Quota admission (HU-12) | Already wired: Go 5h window, 15-minute freshness, floor and holds. Two gaps: (1) only `opencode-go/*` models should pass (other OpenCode models have no credential and no quota reading); (2) Go also has week and month windows, and admission reads only 5h, so a spent monthly allowance passes admission and fails mid-turn. Use the smallest "left" of the three. The 1 %-per-turn quote is a Claude estimate; a turn's cost in Go percent depends on the model, so measure it. |
| Risks | **Key exposure:** an agent can read the volume. Read-only turns cannot publish anything and egress only reaches opencode.ai. A write worker could copy the key into a granted file that gets published. Claude Code and Codex tokens already carry this risk; a staged-file scan for token-shaped strings would reduce it for all three. **History across turns:** OpenCode's data folder also keeps its session database, so a later turn could read earlier turns (another task, maybe another repository). Claude Code's `~/.claude` volume has the same property. Better: mount the volume read-only and keep the session database on a `--tmpfs` (to check: whether OpenCode can find `auth.json` apart from its database). **Terms:** running the unmodified official CLI headless is OpenCode's normal use, but Marco should read the Go terms on automated use, as GN-66 did for Gemini. |
| Work | Small. A profile, `sandbox-login opencode`, status check, model filter in admission, three-window quota, tests with a fake CLI. Then (Marco) sign in and do a live check like GN-106. |

### (b) Local `llama-server` models through the policy sandbox

Give the policy config the same `local-*` provider block as the chat, and add a
narrow route from the turn to the host's `llama-server`.

The CONNECT proxy cannot do this as it is: `llama-server` speaks plain HTTP on
`127.0.0.1:<port>`, an HTTP client sends `POST http://…` (not `CONNECT`) to a
proxy, and the host is never allowed. The smallest safe shape is a **model
relay**: a second listener in the turn's proxy container (already on Docker's
default bridge) that forwards only `POST /v1/chat/completions` and
`GET /v1/models` to a fixed `host.docker.internal:<port>`, with a size limit,
the `Host: localhost:<port>` header the chat already sends, and one JSON log
line per request. The turn's `baseURL` becomes `http://<proxy>:<relay port>/v1`
and that name goes in `NO_PROXY`. The ports come only from `models.json`
(Marco's file), never from a plan or a mandate.

| Question | Answer |
| --- | --- |
| Credential in the container | **None.** `llama-server` has no key; the config only holds a URL. |
| Egress hosts | One new kind of destination: the host's `llama-server` ports, only through the relay, only two paths. This **changes an HU-10 rule** ("the host itself is never allowed") for one fixed, owner-listed exception. To check: whether OpenCode 2.4.1 downloads `@ai-sdk/openai-compatible` from npm when it first sees the provider. If so, install it in the image; never allow `registry.npmjs.org`. `models.dev` may still be wanted; with `--standalone` maybe not (to check). |
| Quota admission (HU-12) | Percent quota does not fit: a local model uses no quota, but admission today maps every OpenCode turn to Go. Needs a **model-aware cost unit** (`local_slot:<model>` instead of `quota_percent:opencode`). Admit when the model is running (`models.py` health `ok`) and its slot is free, and hold the slot for the turn, like a colleague hold. `llama-server` usually serves one request at a time, and a 27B model is slow, so the time cap matters more than the turn cap. |
| Risks | **Host reach:** the relay is the first path from a sandboxed turn to this computer. A wrong rule could expose Baton itself (port 8787) or other `llama-server` endpoints (`/slots` can save files on the host when `--slot-save-path` is set). Fixed ports and paths keep it small, but it is new code to audit. **Abliterated models** (AGENTS.md: never full permissions): refuse them in orchestration for every role. As in `is_abliterated`, while any abliterated model is running, treat every `local-*` alias as abliterated. **Quality:** local models follow tool-use instructions less reliably, so expect more failed attempts and review rounds. **Load:** turns compete with Marco's chats and the 85 °C guard can stop the model mid-turn. **Gain:** code never leaves the PC, so local models could be the only workers allowed on `private` resources. |
| Work | Medium to large: relay, model-aware cost unit and slot holds, abliterated refusal, image change, `baton egress-check opencode-local` evidence, tests. |

### (c) Leave OpenCode off

| Question | Answer |
| --- | --- |
| Credential in the container | None. |
| Egress hosts | None (OpenCode never starts). |
| Quota admission (HU-12) | Not used: the automation check refuses OpenCode first. The HU-12/14 code and tests stay as they are, ready for (a). |
| Risks | No new risk. Cost: two providers only. When Claude Code or Codex is low or stale, objectives that need a different reviewer wait; the Go allowance is not used by orchestration. |
| Work | None. |

## Comparison

| | (a) Go auth volume | (b) local models | (c) off |
| --- | --- | --- | --- |
| Credential in container | Go key, entered by Marco | none | none |
| New egress | none | relay to host `llama-server` ports | none |
| Admission | ready; add model filter + 3 windows | new model-aware slot unit | n/a |
| Main risk | key readable by the turn (as Claude/Codex) | first sandbox path to the host | fewer providers |
| Size | small | medium-large | none |

## Recommendation

**(a) now, (b) later only if Marco wants private-repo or zero-quota workers.**
(a) copies a pattern Marco already accepted for Claude Code and Codex, its
egress is already checked, and admission needs two small fixes. (b) is the only
option that opens a path from a sandboxed turn to the host, so it deserves its
own decision once (a) has run in the pilot. Start (a) with OpenCode as a
**read-only colleague/reviewer** (nothing to publish, so the key-copy risk does
not apply), then allow it as a write worker after a live check.

## What Marco decides (GN-131)

1. Which option: (a), (b), (a) then (b), or (c).
2. For (a): reviewer-only first, or workers too? Mount the volume read-only with
   sessions on a tmpfs (safer, needs a check) or as Claude/Codex do today?
3. For (b): accept the one HU-10 exception (relay to the `llama-server` ports
   in `models.json`)? Should local models be required for `private` resources?
4. Read the OpenCode Go terms on automated use (as GN-66 did for Gemini).

Once decided, an agent maps the build tasks (profile + sign-in + admission
fixes for (a); relay + slot admission + abliterated refusal for (b)).

## Marco's decision (GN-131, 2026-12-07)

1. **Option (a).** OpenCode works like the other families: Claude Code and Codex
   already have their own auth volume, and OpenCode gets one too.
2. **Workers too**, not reviewer-only first: lead, colleague and worker. The
   volume is mounted as Claude Code's and Codex's are today (no read-only
   mount with a tmpfs). The key-copy risk is the one already accepted for their
   tokens; the live check (GN-137) comes before real use.
3. Option (b) is not chosen.
4. **Go terms**, checked 2026-12-07 in OpenCode's Go docs: Go is built for
   OpenCode and other coding agents that send similar requests, and traffic is
   watched for abuse. Huo runs the official OpenCode CLI, which identifies itself
   and sends a session per conversation, so its use fits. Nothing there limits
   unattended use; recheck if the docs change.

Build tasks: GN-133 (sign-in volume), GN-134 (Go-only models, week and month
windows), GN-135 (turn it on for every role), GN-136 and GN-137 (Marco: sign in,
live check).

## The sign-in volume (GN-133, 2026-12-07)

`AGENT_SANDBOX_PROFILES["opencode"]` in `baton/sandbox.py`:

| Part | Value |
| --- | --- |
| Volume | `baton-sandbox-opencode-auth`, mounted at `/home/agent/.local/share` |
| Environment | `XDG_DATA_HOME=/home/agent/.local/share`, so OpenCode keeps `opencode/` (credentials and session database) on the volume, even with Linux's `--user`/`HOME=/tmp` override |
| Image | `baton-opencode-sandbox` (`BATON_SANDBOX_IMAGE`), which now creates `/home/agent/.local/share` owned by `agent`: **rebuild it** before signing in |
| Sign in | `baton sandbox-login opencode` runs `opencode auth login --standalone` in a container with only that volume |
| Check | `opencode auth list --standalone --format json` in a throwaway container |

Why the check reads JSON instead of the exit code: `@opencode/cli` 2.4.1 exits
0 whether or not it is signed in (checked 2026-12-07 with an empty data folder:
`No authenticated integrations`, exit 0). With `--format json` it prints a list
of integrations, `[]` when signed out. Baton reads only each item's `id` and
whether its `connections` list is empty: signed in means an `opencode` or
`opencode-go` item with a connection. Labels and methods are ignored and nothing
is stored. Not JSON, not a list, or a non-zero exit is "could not ask"
(the `signin_check` step). `auth export` is the command that prints secrets;
Baton never runs it.

`--standalone` makes OpenCode run its server inside the command instead of
connecting to the background service (on the host that service already holds
its port; a throwaway container has none).

Where the sign-in counts: `sandbox_setup(agent, image, signin=...)`. The policy
sandbox (`PolicyExecutionBridge._default_sandbox_ready`) asks with
`signin=True`, so orchestration sees OpenCode as not ready until it is signed
in. The chat's All permissions mode keeps working without it: it runs local
models with no credentials and does not mount the volume. The policy sandbox
mounts the volume and still passes the inline config (`OPENCODE_CONFIG_CONTENT`).

To confirm in GN-136: which integration id `opencode auth login` writes for an
OpenCode Go key inside the container (`opencode` on the host today). If it is a
new one, add it to `OPENCODE_SIGNIN_IDS`.

## Admission: Go models only, all three Go windows (GN-134, 2026-12-07)

Before GN-134, admission for OpenCode looked only at the agent name and the Go
**5 h** window. Two gaps followed:

- **Any OpenCode model could run.** A model outside `opencode-go/*` (for
  example `opencode/...` Zen models) bills pay-as-you-go credits that no quota
  reading covers, so the floor meant nothing for it.
- **Week and month were ignored.** Go also caps a week and a month; with 80 %
  left in the 5 h window and 5 % left in the month, a turn was still admitted.

What admission does now:

- `PolicyExecutionBridge.model_denial(agent, model)` refuses an OpenCode model
  that is not `opencode-go/<name>` (an empty model too: OpenCode's default
  could be anything). The table is `ORCHESTRATION_MODEL_PREFIX` in
  `baton/workflow_bridge.py`; other agents have no rule. It runs at enqueue
  (`submit_attempt`), again before launch (`_start_denial`, from the queued
  task's model), and for every colleague turn (`admit_colleague(agent, model)`,
  which `ContainedColleagueAdapter` calls with the participant's model).
  `colleague_denial(agent)` with no model asks about the provider only (signals
  and quota): the "Refresh now" button uses it.
- `web.ADMISSION_WINDOWS` lists the windows each agent's admission reads:
  OpenCode `5h`, `week`, `month`; everyone else `5h` (unchanged). Each must be
  present, read in the last 15 minutes and not from before its reset (HU-12,
  HU-14), or the quota is unknown/stale and admission refuses. `quota_left` is
  the **lowest** of them, so the floor and the headroom rule (HU-10) apply to
  the tightest window, and refusals name it: "Quota for opencode is below the
  floor of 25% (20% left) in its week window."

Why the lowest window and not a separate check per window: every turn spends
from all three at once, so the one that runs out first is the real limit, and
the existing headroom arithmetic (left − floor − held ≥ quote) stays a single rule.
Tests: `tests/test_gn134_opencode_admission.py`.

## On for every role (GN-135, 2026-12-07)

What changed:

- **The switch.** `PolicyExecutionBridge._default_automation_allowed("opencode")`
  is `True` again (#239 had set it to `False`). The switch alone does not let a
  signed-out OpenCode run: the sandbox probe (`_default_sandbox_ready`) asks
  `sandbox_setup(..., signin=True)` (GN-133), so without a sign-in every role
  is refused before a container starts. Gemini stays off (GN-66).
- **The policy config loads only OpenCode Go.** Both inline configs, the
  worker's (`baton-policy-ro`/`-rw`, built in `build_sandbox_run`) and the
  colleague's (Town Hall's `townhall-ro`, in `colleague_transport._opencode_config`),
  now come from `sandbox.opencode_policy_config`, which sets
  `"enabled_providers": ["opencode-go"]` (`OPENCODE_POLICY_PROVIDERS`).
  GN-134's model rule (`opencode-go/*` only) uses the same constant.
- **Egress unchanged:** `opencode.ai` and `models.dev`. `baton egress-check
  opencode` passed on Marco's PC on 2026-12-07 after the change.
- **Signed out says so.** The probe keeps the steps it found missing
  (`sandbox_missing()`), so refusals read "opencode is not signed in inside its
  Docker sandbox. Sign in on this computer with `baton sandbox-login opencode`"
  instead of a bare "sandbox not ready" (and never reach the CLI's "Model
  unavailable"). The same text is used by worker admission (Check 3 and the
  start check) and by colleague admission (lead and reviewer turns). On the
  objective page, the "Confirm the lead" card lists who was left out and why,
  in the page's language; it reads the last probe and starts no Docker command.

Why `enabled_providers` and not a `provider` block: OpenCode Go is a built-in
provider (it comes from `models.dev`), so it needs no `provider` entry with a URL.
Checked on `@opencode/cli` 2.4.1 (2026-12-07): with
`OPENCODE_CONFIG_CONTENT='{"enabled_providers":["opencode-go"]}'`,
`opencode models --standalone` lists only the 29 `opencode-go/*` models (without
it: also `opencode/*` Zen and the `local-*` models). An empty
`"provider": {"opencode-go": {}}` is accepted but changes nothing. So even if
the volume held a key for another provider, that provider does not load, which
backs up GN-134's admission rule inside the container.

What the roles look like now:

| Role | How OpenCode runs | Model |
| --- | --- | --- |
| Lead (plan) | `ContainedColleagueAdapter`, read-only, empty folder, `townhall-ro`, 3 steps | the one typed when confirming the lead |
| Colleague (review) | same transport; reviews when it is the active lead and is not the worker | the lead's model |
| Worker | `build_sandbox_run`, `baton-policy-ro` or `-rw`, steps = mandate turn cap | the one typed when approving the mandate |

An OpenCode colleague still needs a model: only the active lead has one, so it
reviews only as the lead (unchanged from before).

Tests: `tests/test_gn135_opencode_roles.py`, with `tests/fake_opencode_cli.py`
as the CLI (signed in to OpenCode Go only, says "Model unavailable" for any
other provider). Next: Marco rebuilds the image and signs in (GN-136), then a
live check (GN-137).
