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
- the network is the provider's (`egress_mode="provider"`): the CLI must reach
  its own API. There is no destination allowlist yet (see docs/orchestration-bridge.md).

A turn is refused, without starting anything, when Huo's own signals for that
provider are not all affirmative (automation allowed, sandbox ready, quota
available). Town Hall's CLI adapters build the command and parse the answer;
the only change is the command prefix, which becomes `docker run … <cli>`.
"""

from __future__ import annotations

import json
import tempfile
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from townhall.adapter import ParticipantAdapter
from townhall.cli_adapters import (
    ClaudeCLIAdapter,
    CodexCLIAdapter,
    GeminiCLIAdapter,
    OpenCodeCLIAdapter,
    opencode_readonly_config,
)
from townhall.models import TurnRequest, TurnResult

from .sandbox import (
    DEFAULT_AGENTS_SANDBOX_IMAGE,
    DEFAULT_SANDBOX_IMAGE,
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


def _refused(request: TurnRequest, error: str) -> TurnResult:
    return TurnResult(
        participant_id=request.participant.id,
        participant_name=request.participant.name,
        model=request.participant.model,
        phase=request.phase,
        round_num=request.round_num,
        content="",
        error=error,
        created_at=time.time(),
    )


class ContainedColleagueAdapter:
    """One provider's read-only turn, run in the policy sandbox on an empty folder."""

    # Town Hall's contract (HU-07): the model gets the prompt and nothing else of the host.
    prompt_only = True

    def __init__(
        self,
        provider: str,
        *,
        ready: Callable[[str], str | None],
        scratch_dir: Path,
        image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
        opencode_image: str = DEFAULT_SANDBOX_IMAGE,
        command_builder: Callable[..., list[str]] = sandbox_policy_docker_command,
        stop_container_fn: Callable[[str], None] = stop_container,
    ) -> None:
        if provider not in _CLIS:
            raise ValueError(f"No contained colleague transport for {provider!r}.")
        self.provider = provider
        self._ready = ready
        self._scratch = Path(scratch_dir)
        self._image = opencode_image if provider == "opencode" else image
        self._build = command_builder
        self._stop = stop_container_fn

    def run_turn(self, request: TurnRequest) -> TurnResult:
        denial = self._ready(self.provider)
        if denial:
            return _refused(request, denial)
        cli, adapter_cls = _CLIS[self.provider]
        self._scratch.mkdir(parents=True, exist_ok=True)
        name = safe_container_name(f"colleague-{uuid.uuid4().hex[:12]}")
        with tempfile.TemporaryDirectory(prefix="colleague-", dir=self._scratch) as empty:
            try:
                prefix = self._build(
                    self.provider, Path(empty), [cli], container_name=name, read_only=True,
                    egress_mode="provider", image=self._image,
                    opencode_config_json=(json.dumps(opencode_readonly_config())
                                          if self.provider == "opencode" else ""),
                )
            except ValueError as exc:
                return _refused(request, f"The colleague sandbox could not be built: {exc}")
            # The prompt reaches the CLI on stdin (or as one argument for agy and
            # OpenCode), never through a shell; no workspace path is passed on.
            result = adapter_cls(binary=prefix).run_turn(replace(request, workspace=""))
            if result.error:
                # A timed-out or failed docker client may leave its container running
                # (best effort: `stop_container` never raises).
                self._stop(name)
            return result


def contained_adapters(
    ready: Callable[[str], str | None],
    scratch_dir: Path,
    *,
    image: str = DEFAULT_AGENTS_SANDBOX_IMAGE,
    opencode_image: str = DEFAULT_SANDBOX_IMAGE,
) -> dict[str, ParticipantAdapter]:
    """One contained adapter per provider, keyed as Town Hall resolves participants."""
    return {
        provider: ContainedColleagueAdapter(
            provider, ready=ready, scratch_dir=scratch_dir, image=image, opencode_image=opencode_image,
        )
        for provider in COLLEAGUE_PROVIDERS
    }
