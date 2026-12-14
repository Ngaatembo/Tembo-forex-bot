Tembo MT5 Demo Bridge
======================

This is the Windows/VPS component that connects Tembo's Render backend to a MetaTrader 5 terminal.

Architecture
------------
Tembo Render backend -> HTTPS -> this bridge -> MetaTrader 5 terminal -> DEMO account

Read endpoints:
- /health (degraded payload instead of crashing when MT5 is not open)
- /price
- /candles
- /account (balance/equity/margin/leverage/trade-mode DEMO|REAL badge)
- /positions (live open positions)
- /symbol (tick value, tick size, volume step/min/max, contract size)

Demo-only write endpoints (Stage 2 — demo-confirm):
- /order  — one market order with SL/TP attached
- /close  — close one position by ticket or symbol

Both write endpoints enforce, in this order: valid token, connected terminal,
`account_info().trade_mode == DEMO` on the live account object, symbol in
`MT5_ALLOWED_SYMBOLS`, volume <= `MT5_MAX_VOLUME`, and no existing position on
the symbol. A REAL/CONTEST account is refused with HTTP 403 even if the token
is valid. Real-money execution has no endpoint at all.

Requirements
------------
- Windows PC or Windows VPS
- MetaTrader 5 desktop terminal
- A broker MT5 demo account
- Python 3.11 or 3.12
- The bridge token configured on both sides

The official MT5 Python integration connects Python to the installed MT5 terminal and provides price/bar access through initialize, symbol_info_tick, symbol_select and copy_rates_from_pos. See https://www.mql5.com/en/docs/python_metatrader5

Demo-first setup
----------------
1. Install MetaTrader 5.
2. Log into the DEMO account in the terminal.
3. Make sure the symbols you want are visible in Market Watch.
4. Create a strong MT5_BRIDGE_TOKEN.
5. Copy .env.example to .env and fill the bridge token.
6. Install dependencies with: pip install -r requirements.txt
7. Start with: uvicorn mt5_bridge:app --host 0.0.0.0 --port 8787

Do not expose port 8787 directly to the public internet. Put the bridge behind HTTPS and an access-control layer, or use a private network/tunnel.

Broker symbol names
-------------------
Tembo internal names are EUR/USD, GBP/USD, USD/JPY and XAU/USD. The bridge currently expects MT5 names EURUSD, GBPUSD, USDJPY and XAUUSD. If a broker uses suffixes such as EURUSDm, adjust the mapping before switching Tembo to mt5_bridge.

Important
---------
Keep Tembo ENABLE_LIVE_EXECUTION=false. This bridge has no trading endpoint, so the first milestone is only real demo market data.
