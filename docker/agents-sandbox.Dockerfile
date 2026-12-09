# Isolated Docker sandbox for Claude Code, Codex, and Gemini (agy) in /chat ("All permissions" mode).
#
# Build once on the host:
#   docker build -f docker/agents-sandbox.Dockerfile -t baton-agents-sandbox:latest .
#
# Then sign in once per CLI using its own isolated Docker named volume (Baton never
# reads, stores, or copies host credentials):
#   baton sandbox-login claude-code
#   baton sandbox-login codex
#   baton sandbox-login gemini
#
# At runtime Baton mounts ONLY the selected folder at /workspace and the single
# agent's own named auth volume, with --cap-drop=ALL, no-new-privileges, no host
# profile, no Baton data, no Docker socket, and no host secrets.
FROM node:22-slim

# python-is-python3 and python3-pytest: a worker's "python -m pytest -q" check must
# run inside the sandbox (HU-05 pilot, 2026-12-04: neither existed).

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ca-certificates curl git jq python3 python3-venv python3-pytest python-is-python3 ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @anthropic-ai/claude-code @openai/codex \
    && npm cache clean --force \
    && (id -u node >/dev/null 2>&1 && userdel -r node || true) \
    && useradd -m -u 1000 -s /bin/bash agent \
    && mkdir -p /workspace /home/agent/.claude /home/agent/.codex /home/agent/.gemini \
    && chown -R agent:agent /workspace /home/agent

# agent-guard inside the sandbox (GN-193, docs/agent-guard.md): the pre-push hook for
# every repository (/etc/gitconfig) with an allowlist that approves nothing, the
# PreToolUse hook and deny rules as Claude Code managed settings, and the hook as a
# managed Codex hook with its forbidden rules. All owned by root: the agent (uid 1000,
# no capabilities) can read them but not change them.
COPY baton/agent_guard.py /etc/agent-guard/agent_guard.py
COPY baton/git_hooks/pre-push /etc/agent-guard/hooks/pre-push
RUN python3 -I /etc/agent-guard/agent_guard.py image-setup

USER agent
ENV PATH="/home/agent/.local/bin:${PATH}"

# Install Google Antigravity CLI (agy) via the official Linux installer into /home/agent/.local/bin.
RUN curl -fsSL https://antigravity.google/cli/install.sh | bash

WORKDIR /workspace
