# agent-stack

Services for n8n (and Claude) on a private server, reachable only over Tailscale:

| Path on the gate | Service | Auth |
|---|---|---|
| `/fritzing/mcp` | [Fritzing MCP](https://github.com/KK4HFJ/fritzing-mcp): breadboard sketches, Fritzing renders, KiCad import | Bearer `FRITZING_MCP_TOKEN` |
| `/browser/mcp` | Agent browser: headed Chromium driven over MCP ([Playwright MCP](https://github.com/microsoft/playwright-mcp) 0.0.86) with a persistent profile | Bearer `BROWSER_MCP_TOKEN` (checked by the gate) |
| `/view/vnc.html?path=view/websockify` | Watch the agent browser, or log in to a site by hand once (noVNC) | Basic auth `VIEW_USER` / password |
| `/kicad/job`, `/kicad/health` | Headless KiCad 10 runner: DRC, ERC, Gerbers + drill, top/bottom renders, STEP, BOM, netlist | Bearer `KICAD_RUNNER_TOKEN` (job only) |

Only the gate is published, and only on the server's Tailscale address (`TAILNET_IP`), so none of this is reachable
from the internet. Tailnet traffic is already WireGuard-encrypted.

## Images

CI (`.github/workflows/images.yml`) builds `browser/`, `kicad/` and `gate/`, runs `ci/smoke.py` against them on one
Docker network, and only then publishes `ghcr.io/kk4hfj/agent-browser`, `kicad-runner` and `agent-gate`. The smoke
tests cover the gate (wrong or missing credentials refused), the KiCad runner (a real board through DRC, Gerbers
and renders) and the browser (an MCP client opens a real page). The Fritzing image is built in its own repo.

## Notes

- **Browser sandbox:** Chromium runs with `--no-sandbox`. Its sandbox can't start in a non-root container under
  Docker's default seccomp profile, so the isolation boundary is the container: a non-root user, no published
  ports, 2 GB / 1 CPU caps.
- **Logins:** sign in to a site once through the viewer; the session is kept in the `browser-data` volume. Payment
  details are never stored or typed by an agent; checkout stays with a person.
- **KiCad jobs** are a fixed list with fixed arguments; nothing from a request reaches a shell. Uploaded zips are
  checked for `../` paths and size before unpacking into a throwaway folder.

## Network

**Now:** Tailscale on both servers (this one and the n8n one); turn off key expiry for both in the Tailscale admin
console. If Tailscale is down, calls to the stack fail; nothing becomes public.

**Future upgrade (planned):** a plain WireGuard link between the two servers for n8n's traffic, so the automation
doesn't depend on a third party, keeping Tailscale only for viewing from a laptop or phone. The stack only knows
one address (`TAILNET_IP`), so the switch is a change of that value. Headscale is the other way out.

## Deploy (Hostinger VPS, Ubuntu 24.04)

1. Tailscale on this server and on the n8n server (n8n containers reach tailnet addresses through the host).
2. `.env` from `.env.example` (tokens: `openssl rand -hex 24`; keep the viewer hash in single quotes).
3. Deploy `docker-compose.yml` (Hostinger Docker Manager, or `docker compose up -d`).
4. In n8n: one Header Auth credential per token; MCP Client / HTTP Request nodes point at
   `http://<TAILNET_IP>:8080/...`.
5. Open the viewer once and log in to the sites the agent will use (e.g. OSH Park).
