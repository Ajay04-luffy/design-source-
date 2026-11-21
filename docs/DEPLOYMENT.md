# Deployment

Status: **live since 22 Nov 2026 (end of Phase 1)** on the owner's Mac. Named tunnel `pcb-review` (ID `1cdadfa4-aca8-41d3-898e-049a6dc01e71`), with one DNS record: `review.zdime.in` CNAME → `<id>.cfargotunnel.com`. The owner is asked before any further Cloudflare change.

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

## How it is set up

- **Files in `./data/cloudflared/`** (gitignored):
  - `config.yml`: the ingress rules (template: `docker/cloudflared/config.example.yml`)
  - `<tunnel-id>.json`: the tunnel credentials (secret)
- **`cert.pem` was deleted** after `tunnel create` and `route dns`. The running tunnel only needs the credentials file.
  - To manage the tunnel again (create, route, delete), run `cloudflared tunnel login` again, then delete `cert.pem` afterwards.
- **Ingress:**
  - `^/mcp(/.)?$` → `mcp:8000`
  - everything else on the hostname → `web:80` (nginx serves the UI and proxies `/api` and `/health`; nginx itself only proxies exactly `/mcp`)
  - any other hostname → 404
- **Start or stop the tunnel:** `docker compose --profile tunnel up -d cloudflared` / `docker compose stop cloudflared`.
- **The tunnel container runs as the host user** (`CF_UID`/`CF_GID` in `.env`), because the credentials file is mode 600.
- **`PUBLIC_BASE_URL=https://review.zdime.in`** in `.env`. The session cookie is then HTTPS-only.
  - Chromium-based browsers still log in fine at `http://127.0.0.1:8080` and `http://localhost:8080`, because they treat localhost as secure (tested).
  - Safari isn't tested.
- **Public without login:** the login page (static app shell), `/health` and `/api/health`.
  - Every other `/api/*` path is 401 without a session, even paths that don't exist.
  - `/mcp` is 401 without a valid bearer token.
- **Failed logins and tokens are rate-limited per client IP.** The IP comes from `CF-Connecting-IP`, which Cloudflare sets.

## Re-creating it from scratch (e.g. a new account)

1. Run `cloudflared tunnel login`, then `cloudflared tunnel create pcb-review` (the credentials land in `./data/cloudflared/`).
2. Run `cloudflared tunnel route dns pcb-review review.zdime.in`. Don't use `--overwrite-dns`: fail if the record already exists.
3. Copy `docker/cloudflared/config.example.yml` to `data/cloudflared/config.yml`, set the tunnel ID, and delete `cert.pem`.
4. Set `PUBLIC_BASE_URL=https://review.zdime.in` and `CF_UID`/`CF_GID` in `.env`, then run `docker compose --profile tunnel up -d`.
5. Optional (Phase 7): a Cloudflare Access application on the web UI paths, with a bypass for `/mcp`.

Moving to the Linux server: copy `./data/cloudflared/` along with the rest of `./data`. The tunnel ID and hostname stay the same, so the professor's URL doesn't change. The full steps will go in `docs/MIGRATION.md` (Phase 7).
