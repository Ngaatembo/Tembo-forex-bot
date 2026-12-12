# Deriv demo (fake money) — optional, 10 minutes, needs YOUR account

Tembo's code already supports Deriv demo trading and refuses anything else:
demo-only endpoint check, stake cap $10, multiplier cap, human approval step.
Real-money trading stays impossible in this setup. To enable demo forward-testing:

1. Create/login a free Deriv account at deriv.com and switch to the **Demo** account.
2. Deriv dashboard → Settings → API token: create a token (read + trade scopes for demo).
3. Deriv API app: create an application (deriv.com → Settings → API apps) to get an App ID.
4. Put these in `.env.selfhost` (never commit that file):
   - `DERIV_API_TOKEN=...`
   - `DERIV_APP_ID=...`
   - `DERIV_ACCOUNT_ID=...` (your demo account id, e.g. starts with VRTC)
   - `DERIV_TRADING_MODE=demo`   (must be exactly "demo" or Tembo refuses to start the client)
5. Restart: `.\start-tembo.ps1`
6. In the cockpit, check the Deriv status page/endpoint first (`/deriv/status`) — it must
   confirm a demo WebSocket URL was issued. Use "selftest" before any approve-buy.

Never paste a real-money token into this PC, and never switch mode to real here.
Live money is a separate, later, explicit project (see research report §4).
