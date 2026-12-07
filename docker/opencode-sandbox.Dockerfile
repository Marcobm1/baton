# Isolated OpenCode ACP sandbox for Baton's Agents chat ("All permissions" mode).
# Build once on the host:
#   docker build -f docker/opencode-sandbox.Dockerfile -t baton-opencode-sandbox:latest .
#
# Baton mounts ONLY the selected conversation folder at /workspace and passes no
# host profile, Baton data, Docker socket, or provider credentials.
#
# Orchestration (GN-133): sign in OpenCode Go once inside its own Docker volume
# (`baton-sandbox-opencode-auth`, mounted at XDG_DATA_HOME=/home/agent/.local/share):
#   baton sandbox-login opencode
# The chat's All permissions mode does not mount that volume.
FROM node:22-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git python3 ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @opencode/cli@2.4.1 \
    && npm cache clean --force \
    && useradd -m -s /bin/bash agent \
    && mkdir -p /workspace /home/agent/.local/share \
    && chown agent:agent /workspace \
    && chown -R agent:agent /home/agent/.local

USER agent
WORKDIR /workspace

CMD ["opencode", "acp"]
