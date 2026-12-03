# Agent browser: Chromium with a real (virtual) screen, driven over MCP by n8n or Claude, and viewable by a person
# through noVNC (for the one-time site logins and to watch it work). Playwright's own image is headless-only.
FROM node:22-bookworm-slim
LABEL org.opencontainers.image.source=https://github.com/KK4HFJ/agent-stack

ENV DEBIAN_FRONTEND=noninteractive PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb x11vnc novnc websockify fonts-dejavu-core fonts-liberation tini ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# pinned: the MCP server and the Chromium build its Playwright expects
RUN npm init -y >/dev/null \
    && npm install --omit=dev @playwright/mcp@0.0.86 \
    && npx playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* /root/.npm

COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh \
    && useradd -m -u 10002 agent \
    && mkdir -p /data/profile /data/output \
    && chown -R agent /data /app
USER agent
VOLUME /data
EXPOSE 8931 6080
ENTRYPOINT ["/usr/bin/tini", "--", "/app/start.sh"]
