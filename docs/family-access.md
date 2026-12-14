# Tembo family access — how relatives get in from anywhere

Tembo runs on this laptop (Docker stack + a free Cloudflare Quick Tunnel).
Family members do **not** need this laptop's Wi-Fi, a VPN, or an account:
they open the current public link in a browser and enter the family
password. The app then behaves exactly like it does on this PC (advisory
read-only until live automation is explicitly enabled — see
`docs/automation-roadmap.md`).

## What they need

1. **The current link** — printed by `start-tembo.ps1`, written to
   `tunnel-url.txt`, and mirrored to the Desktop shortcut
   `Tembo (public link).url`. Quick-tunnel links change when the tunnel
   restarts; the watchdog keeps the file/shortcut current.
2. **The family username and password** — stored in `.env.selfhost`
   (`TEMBO_FAMILY_USER`, `TEMBO_FAMILY_PASSWORD`). That file is gitignored;
   share the password privately, never commit it or paste it into a public
   place. The password is enforced by nginx (`auth_basic`) for both the
   dashboard and the API, so the link alone is useless without it.

## What is protected

- Every request through the front door (nginx :8080 and therefore the
  public tunnel) requires the family password. Wrong/missing credentials
  return `401`, never the app.
- The backend API (`:8000`) is bound to `127.0.0.1` on this PC only, so
  there is no second, unprotected way in from the network. The MT5 bridge
  on this PC still reaches it at `localhost:8000`.
- The password is hashed in the container (RFC 2307 `{SHA}`), and the
  container refuses to start if the credentials are missing.

## Keeping it online

- The laptop must stay awake/plugged in while family are using Tembo.
- `Tembo Autostart` (a Startup-folder shortcut) runs `start-tembo.ps1` at
  login, so the stack and a tunnel come back after a reboot.
- The scheduled task **Tembo Link Watchdog** runs every 5 minutes; if the
  current public link stops answering, it restarts the tunnel and updates
  the link files.
- Quick tunnels are free and ephemeral. For a **permanent** link
  (e.g. `tembo.yourdomain.com`) use a named Cloudflare Tunnel — see
  `SELFHOST.md` and `setup-named-tunnel.ps1`; that requires a domain on a
  Cloudflare account.

## Family safety notes

- This is a research/advisory cockpit, not a brokerage account. Live
  execution is off (`ENABLE_LIVE_EXECUTION=false`) and orders are only
  placed by a human in MT5. Do not promise family members profits.
- Treat the family password like a house key: rotate it by editing
  `.env.selfhost` and re-running
  `docker compose --env-file .env.selfhost -f docker-compose.yml up -d frontend`.
