"""Setup shared by every test: keep the suite independent of this computer.

Huo runs the whole suite on the owner's PC before every self-update. Since
GN-46/GN-65 that PC has the agents' Docker image and signed-in volumes, so the
real ``sandbox_setup()`` said "ready" there and tests that expect All
permissions to be unavailable failed only on that PC, blocking updates (GN-70).
"""

import pytest

from baton import agent_chat


@pytest.fixture(autouse=True)
def _host_sandbox_not_ready(monkeypatch):
    # As on a computer with Docker but no sandbox image built. A test that needs
    # a ready sandbox injects ``sandbox_command`` / ``agent_sandbox_command`` or
    # patches this name again; tests of ``baton.sandbox`` itself are unaffected.
    monkeypatch.setattr(agent_chat, "sandbox_setup",
                        lambda agent, image: [{"step": "image", "command": ""}])
