# Deployment

Status: **planned, not set up.** The tunnel is built in Phase 7, or earlier only if the owner asks for early access for the professor.

## Hostname and tunnel

| Item | Value |
|---|---|
| Domain | `zdime.in`. Registered at Wix; DNS is moving to Cloudflare (free plan) |
| App hostname | `review.zdime.in` |
| Tunnel type | **Named** Cloudflare Tunnel, so the URL stays the same across restarts and survives the move from the Mac to the server |
| Ingress | `cloudflared` compose service → `http://web:<port>`. No inbound ports and no port forwarding. Cloudflare terminates HTTPS |
| Auth | The app's own password login, always on. An optional second layer is a Cloudflare Access (Zero Trust) email allow-list for the owner and the professor |

## Prerequisites (owner, before the tunnel step)

1. Add `zdime.in` to Cloudflare (free plan). Cloudflare imports the existing DNS records.
2. **Before switching nameservers**, check that the import copied every record Wix currently serves: the site's A/CNAME records, MX and the email TXT records (SPF/DKIM), and any verification TXT records. Anything missing stops working once the nameservers move.
3. At Wix (Domains → zdime.in → Advanced → Name servers), replace the Wix nameservers with the two that Cloudflare assigns. Wait until Cloudflare shows the zone as **Active**.

## Setup (Phase 7)

1. Run `cloudflared tunnel login`, then `cloudflared tunnel create pcb-review`. This writes a credentials JSON into `./data/cloudflared/`, which is gitignored and never committed.
2. Run `cloudflared tunnel route dns pcb-review review.zdime.in`. This creates the CNAME to `<tunnel-id>.cfargotunnel.com`.
3. In `.env`, set `TUNNEL_ID` and `PUBLIC_HOSTNAME=review.zdime.in`, then start `docker compose up -d cloudflared`.
4. Optional: add a Cloudflare Access application on `review.zdime.in` with an email allow-list.

Moving to the Linux server: copy `./data/cloudflared/` along with the rest of `./data`. The tunnel ID and hostname stay the same, so the professor's URL doesn't change. The full steps will go in `docs/MIGRATION.md` (Phase 7).
