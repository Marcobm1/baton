"""Prompt-only colleague turns for Town Hall orchestration (HU-08).

Since HU-07, Town Hall only lets a colleague (the lead drafting a plan, or the
AI-02 reviewer judging a result) answer through a transport that gives the
model no files and no tools on the host: `require_prompt_only(adapter)`
refuses anything else. The CLIs Huo uses for debates run on the host, so they
are refused.

`ContainedColleagueAdapter` runs the same read-only CLI turn inside the
hardened policy sandbox (`sandbox_policy_docker_command`):

- `/workspace` is a fresh, empty folder mounted read-only, so the model has no
  workspace handle: everything it may read arrives in the prompt as host-made
  text snapshots or resolved evidence;
- the container has no host paths besides that empty folder and the agent's
  own sign-in volume, drops every Linux capability, and has PID and memory caps;
- the network is the provider's (`egress_mode="provider"`), but since HU-10 only
  through the turn's own egress route (`baton.egress`): an internal Docker
  network whose allowlist proxy reaches the provider's API hosts and nothing else;
- the CLI stops after `COLLEAGUE_MAX_TURNS` agentic turns (`claude --max-turns`,
  OpenCode agent `steps`). `codex exec` has no such option, so since GN-101
  Codex turns do not go through Town Hall's adapter: Baton runs `codex exec
  --json` itself, counts the items while they arrive (`baton.codex_turns`),
  stops the container at the cap and answers with the last agent message.
  Providers without any cap (Gemini) are refused by `admit`.

A turn is refused, without starting anything, when Huo's admission for that
provider says no (automation allowed, sandbox ready, enforceable turn cap, and
quota above the floor after every worker reservation and colleague turn that
already holds some). An admitted turn holds its quota until it ends. Town
Hall's CLI adapters build the command and parse the answer; the only change is
the command prefix, which becomes `docker run … <cli>`.
"""

from __future__ import annotations

import json
import tempfile
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from townhall.adapter import ParticipantAdapter, prompt_limit
from townhall.cli_adapters import (
    ClaudeCLIAdapter,
    CodexCLIAdapter,
    GeminiCLIAdapter,
    OpenCodeCLIAdapter,
    opencode_readonly_config,
    sanitize_env,
)
from townhall.models import TurnRequest, TurnResult

from .codex_turns import CodexTurnCounter, run_counted
from .egress import EgressError, EgressGateway
from .sandbox import (
    DEFAULT_AGENTS_SANDBOX_IMAGE,
    DEFAULT_SANDBOX_IMAGE,
    opencode_policy_config,
    safe_container_name,
    sandbox_policy_docker_command,
    stop_container,
)


# The CLI each provider runs inside the container, and Town Hall's adapter for it.
_CLIS: dict[str, tuple[str, type]] = {
    "claude-code": ("claude", ClaudeCLIAdapter),
    "codex": ("codex", CodexCLIAdapter),
    "gemini": ("agy", GeminiCLIAdapter),
    "opencode": ("opencode", OpenCodeCLIAdapter),
}
COLLEAGUE_PROVIDERS = tuple(_CLIS)
# Providers whose turns Baton counts itself instead of the CLI (GN-101).
HOST_COUNTED = frozenset({"codex"})
# Equal to `workflow_bridge.COLLEAGUE_MAX_TURNS`, which sizes the turn's quota hold
# (a test checks they match).
COLLEAGUE_MAX_TURNS = 3

# `admit(provider, model) -> (denial or None, release)`: `PolicyExecutionBridge.admit_colleague`.
Admit = Callable[[str, str], tuple[str | None, Callable[[], None]]]


def _cli_prefix(provider: str, cli: str, max_turns: int) -> list[str]:
    """The CLI plus the option that caps its turns, before the adapter's own options."""
    if provider == "claude-code":
        return [cli, "--max-turns", str(max_turns)]
    return [cli]


def _opencode_config(max_turns: int) -> str:
    """Town Hall's read-only OpenCode agent, with its agent loop capped (`steps`),
    and only the OpenCode Go provider loaded (GN-135)."""
    agents = opencode_readonly_config().get("agents", {})
    for agent in agents.values():
        agent["steps"] = max_turns
    return json.dumps(opencode_policy_config(agents))


def _refused(request: TurnRequest, error: str, duration: float = 0.0) -> TurnResult:
    return TurnResult(
        participant_id=request.participant.id,
        participant_name=request.participant.name,
        model=request.participant.model,
        phase=request.phase,
        round_num=request.round_num,
        content="",
        duration_seconds=duration,
        error=error,
        created_at=time.time(),
    )


def _codex_args(request: TurnRequest) -> list[str]:
    """Town Hall's read-only `codex exec` options, plus `--json` so turns can be counted."""
    args = ["exec", "--json", "-s", "read-only", "--color", "never", "--skip-git-repo-check"]
    if request.participant.model:
        args.extend(["-m", request.participant.model])
    if request.participant.effort:
        args.extend(["-c", f"model_reasoning_effort={json.dumps(request.participant.effort)}"])
    args.append("-")                       # the prompt arrives on stdin
    return args


def _prompt(request: TurnRequest) -> str:
    """The system and user prompts as one text, as Town Hall's CLI adapters send them."""
    return "\n\n".join(p.strip() for p in (request.system_prompt, request.user_prompt) if p and p.strip())


class ContainedColleagueAdapter:
    """One provider's read-only turn, run in the policy sandbox on an empty folder."""

    # Town Hall's contract (HU-07): the model gets the prompt and nothing else of the host.
    prompt_only = True

    def __init__(
        self,
        provider: str,
        *,
        admit: Admit,
        scratch_dir: Path,
        image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
        opencode_image: str = DEFAULT_SANDBOX_IMAGE,
        command_builder: Callable[..., list[str]] = sandbox_policy_docker_command,
        stop_container_fn: Callable[[str], None] = stop_container,
        egress: EgressGateway | None = None,
        max_turns: int = COLLEAGUE_MAX_TURNS,
    ) -> None:
        if provider not in _CLIS:
            raise ValueError(f"No contained colleague transport for {provider!r}.")
        if max_turns < 1:
            raise ValueError("max_turns must be at least 1")
        self.provider = provider
        # The prompt travels on the container's stdin, so it can be as long as on the host (HX-146).
        self.max_prompt_chars = prompt_limit(_CLIS[provider][1])
        self._admit = admit
        self._scratch = Path(scratch_dir)
        self._image = opencode_image if provider == "opencode" else image
        self._build = command_builder
        self._stop = stop_container_fn
        self._egress = egress or EgressGateway()
        self._max_turns = max_turns

    def run_turn(self, request: TurnRequest) -> TurnResult:
        denial, release = self._admit(self.provider, request.participant.model or "")
        if denial:
            return _refused(request, denial)
        try:
            return self._run_admitted(request)
        finally:
            release()                          # the turn's quota hold ends with the turn

    def _run_admitted(self, request: TurnRequest) -> TurnResult:
        cli, adapter_cls = _CLIS[self.provider]
        self._scratch.mkdir(parents=True, exist_ok=True)
        name = safe_container_name(f"colleague-{uuid.uuid4().hex[:12]}")
        try:
            route = self._egress.open(self.provider, name, self._image)
        except EgressError as exc:
            return _refused(request, f"The colleague's network route could not be prepared: {exc}")
        try:
            with tempfile.TemporaryDirectory(prefix="colleague-", dir=self._scratch) as empty:
                try:
                    prefix = self._build(
                        self.provider, Path(empty), _cli_prefix(self.provider, cli, self._max_turns),
                        container_name=name, read_only=True, egress_mode="provider", egress_route=route,
                        image=self._image,
                        opencode_config_json=(_opencode_config(self._max_turns)
                                              if self.provider == "opencode" else ""),
                    )
                except ValueError as exc:
                    return _refused(request, f"The colleague sandbox could not be built: {exc}")
                if self.provider in HOST_COUNTED:
                    return self._run_counted(request, prefix, name, empty)
                # The prompt reaches the CLI on stdin, never through a shell; no workspace
                # path is passed on.
                result = adapter_cls(binary=prefix).run_turn(replace(request, workspace=""))
                if result.error:
                    # A timed-out or failed docker client may leave its container running
                    # (best effort: `stop_container` never raises).
                    self._stop(name)
                return result
        finally:
            self._egress.close(route)

    def _run_counted(self, request: TurnRequest, prefix: list[str], name: str, cwd: str) -> TurnResult:
        """A Codex turn: Baton counts its `--json` items and stops it at the cap (GN-101)."""
        counter = CodexTurnCounter(self._max_turns)
        run = run_counted(
            [*prefix, *_codex_args(request)], stdin_text=_prompt(request), counter=counter,
            timeout=request.timeout_seconds, env=sanitize_env(), cwd=cwd,
            stop=lambda: self._stop(name), cancel_event=request.cancel_event,
        )
        if run.error:
            return _refused(request, run.error, run.duration)
        if run.returncode != 0:
            self._stop(name)
            detail = counter.failure or run.stderr_tail.strip()
            return _refused(request, f"Codex exited {run.returncode}: {detail}"[:500], run.duration)
        answer = counter.last_message.strip()
        if not answer:
            return _refused(request, counter.failure or "Codex ended without an answer.", run.duration)
        return TurnResult(
            participant_id=request.participant.id,
            participant_name=request.participant.name,
            model=request.participant.model,
            phase=request.phase,
            round_num=request.round_num,
            content=answer,
            duration_seconds=run.duration,
            created_at=time.time(),
        )


def contained_adapters(
    admit: Admit,
    scratch_dir: Path,
    *,
    image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
    opencode_image: str = DEFAULT_SANDBOX_IMAGE,
    egress: EgressGateway | None = None,
) -> dict[str, ParticipantAdapter]:
    """One contained adapter per provider, keyed as Town Hall resolves participants."""
    return {
        provider: ContainedColleagueAdapter(
            provider, admit=admit, scratch_dir=scratch_dir, image=image, opencode_image=opencode_image,
            egress=egress,
        )
        for provider in COLLEAGUE_PROVIDERS
    }
