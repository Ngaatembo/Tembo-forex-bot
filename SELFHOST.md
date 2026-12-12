# Tembo self-hosted on this PC (free forever, no expiring keys)

Revived 2026-12-12. Replaces the Render free backend (slept, free Postgres
expired -> `/health` was `database: unavailable, market_data: unavailable`).

## What runs where

| Piece | How | Why it won't run out |
|---|---|---|
| Backend | Docker `tembo-revival-backend` :8000 | Your PC, no free-tier clock |
| Database | Docker `postgres:16-alpine`, volume `tembo-db` | Local, persists across restarts |
| Frontend | Docker nginx :8080, proxies API to backend | Same-origin, works on phone via LAN IP |
| Market data | Deriv **public** WebSocket (`MARKET_DATA_PROVIDER=deriv`) | No API key, no credits to exhaust |
| News | `mock` (empty, honest) | No key; RSS provider is a later add-on |
| Calendar | `static_central_banks` (built-in) | No key |
| Live money | **OFF** (`ENABLE_LIVE_EXECUTION=false`, fail-closed by design) | Paper only until you say otherwise |

## Start / stop

```powershell
cd C:\Users\Kamuriwo\tembo-revival
.\start-tembo.ps1     # starts Docker Desktop if needed, then the stack
.\stop-tembo.ps1
```

Open the cockpit: http://localhost:8080  (phone on same Wi-Fi: http://192.168.1.129:8080)
Health check: http://localhost:8000/health

Containers use `restart: unless-stopped`, so once Docker Desktop is running
(or set to start on Windows login) Tembo comes back after a reboot by itself.
Keep this PC awake/plugged in — Tembo being off when the PC sleeps is the
only real "downtime" left. Verified 2026-12-12: paper cycle synced 139 Deriv
candles; weekend note — Deriv forex is closed Sat/Sun (`MarketIsClosed` until
Mon 00:00), so `/health` may show `market_data: unavailable` at weekends.
That is the feed being closed, not a bug.

## Secrets

`.env.selfhost` holds the local Postgres password + `SECRET_KEY`. It is
gitignored. **This GitHub repo is public — never commit `.env.selfhost`.**
The old TwelveData/Finnhub keys in `Tembo-forex-bot.env.txt` (Downloads) are
no longer needed by this setup; rotate them if you ever reuse them.

## Research direction (see reports/AI trading tools open source.md)

Install order the research supports: (1) purged-CPCV/DSR/PBO validation maths
+ trial registry, (2) causal feature set + LightGBM under those gates,
(3) Dukascopy free tick history as the research dataset (Deriv stays the
execution feed). LLM agents / foundation models: no cost-adjusted forex
evidence yet — side experiments only, never gatekeepers.

## Public link (free Cloudflare Quick Tunnel)

`.\start-tembo.ps1` starts the stack AND a tunnel, then prints the public URL (also saved to tunnel-url.txt). Quick-tunnel URLs change on each restart and need no account. For a permanent URL (e.g. tembo.yourdomain.com): run tools\cloudflared.exe tunnel login once, create a named tunnel + DNS route to localhost:8080, then run that tunnel instead of the quick one.

