#!/bin/sh
# Hostinger post-install script for the agent-stack server (template "Ubuntu 24.04 with Docker"). Runs once as root
# after the OS install; output goes to /post_install.log.
#
# __TS_AUTHKEY__ is replaced when the script is uploaded to Hostinger with a ONE-OFF, tagged Tailscale auth key that
# expires soon after. The key is never committed. Everything else here is public on purpose.
set -eu
exec 2>&1
echo "== $(date -u) agent-stack post-install"

# 1. updates, and keep getting security updates unattended
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get -y -q upgrade
apt-get -y -q install unattended-upgrades curl ca-certificates
dpkg-reconfigure -f noninteractive unattended-upgrades

# 2. Docker is already on this template; just confirm it
docker --version
docker compose version

# 3. Tailscale: join the tailnet as "agent-stack". No Tailscale SSH: the stack is reached only through its gate.
curl -fsSL https://tailscale.com/install.sh | sh
tailscale up --authkey="__TS_AUTHKEY__" --hostname=agent-stack --ssh=false
echo "tailnet address: $(tailscale ip -4)"

# 4. the stack's working folder (the .env with tokens is written at deploy time, mode 600)
install -d -m 700 /opt/agent-stack
echo "== done"
