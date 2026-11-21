# Deployment

Status: **planned, not set up.** The tunnel is brought forward to the end of Phase 1 so the owner can test the MCP connector. The owner is asked before any Cloudflare change.

## Hostname and tunnel

| Item | Value |
|---|---|
| Domain | `zdime.in`. **Active on Cloudflare** (free plan); registration stays at Wix, nameservers point to Cloudflare |
| App hostname | `review.zdime.in` |
| Tunnel type | **Named** Cloudflare Tunnel, so the URL stays the same across restarts and survives the move from the Mac to the server |
| Ingress | `cloudflared` compose service: `review.zdime.in/mcp*` → `http://mcp:8000` (MCP Streamable HTTP), `review.zdime.in` → `http://web:80`, anything else → 404. No inbound ports and no port forwarding. Cloudflare terminates HTTPS on 443 |
| Auth | Web UI: the app's own password login, always on. `/mcp`: per-user bearer tokens. Both are rate-limited on failures. An optional Cloudflare Access (Zero Trust) email allow-list may cover the **web UI paths only**; it **must exclude `/mcp`**, because Claude's servers can't pass an email login |

## Rules

- Touch only the `review` record, which the tunnel creates. **Leave every other zdime.in record alone.**
- **Never touch zdime.com.**

## Setup (end of Phase 1)

1. Run `cloudflared tunnel login`, then `cloudflared tunnel create pcb-review`. This writes a credentials JSON into `./data/cloudflared/`, which is gitignored and never committed.
2. Run `cloudflared tunnel route dns pcb-review review.zdime.in`. This creates the CNAME to `<tunnel-id>.cfargotunnel.com`.
3. In `.env`, set `TUNNEL_ID` and `PUBLIC_HOSTNAME=review.zdime.in`, then start `docker compose up -d cloudflared`.
4. Optional (Phase 7): add a Cloudflare Access application covering the web UI paths of `review.zdime.in`, with a bypass for `/mcp`.

Moving to the Linux server: copy `./data/cloudflared/` along with the rest of `./data`. The tunnel ID and hostname stay the same, so the professor's URL doesn't change. The full steps will go in `docs/MIGRATION.md` (Phase 7).
