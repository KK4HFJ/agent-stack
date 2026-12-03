#!/bin/sh
# Virtual screen -> VNC (container-local only) -> noVNC web viewer on 6080 -> Playwright MCP (headed) on 8931.
# Neither port is published on the host: only the gate container reaches them, and the gate checks credentials.
set -eu
export DISPLAY=:99
Xvfb :99 -screen 0 1440x900x24 -nolisten tcp &
sleep 1
# -localhost: VNC only inside the container; websockify bridges it for the noVNC page
x11vnc -display :99 -localhost -nopw -forever -shared -quiet -bg -o /tmp/x11vnc.log
websockify --web /usr/share/novnc 6080 localhost:5900 >/tmp/websockify.log 2>&1 &

# Persistent profile: a site login made once through noVNC is kept in the /data volume.
exec npx --no-install @playwright/mcp \
    --browser chromium --no-sandbox \
    --user-data-dir /data/profile \
    --output-dir /data/output \
    --shared-browser-context \
    --viewport-size 1440x900 \
    --port 8931 --host 0.0.0.0 \
    --allowed-hosts "${MCP_ALLOWED_HOSTS:-browser:8931}"
