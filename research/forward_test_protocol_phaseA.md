# Phase A forward-test protocol — Donchian XAU/USD H1 (frozen 2026-12-14)

Frozen before the first forward signal is recorded. Source blueprint:
reports/Paid EA success patterns.md (combination blueprint track).

- **Family (single, frozen):** Donchian breakout 24/12, EMA200 trend filter,
  ATR(14) stop 2.5×ATR, stop-and-reverse on opposite channel close.
  Clean-room logic in backend/app/bot_signals.py + scripts/run_mt5_logic_retest.py.
- **Instrument/timeframe:** XAU/USD H1 (Deriv feed, MT5 bridge preferred when configured).
- **Entry:** signal on completed-candle close → next bar open. No same-bar fills.
- **Exits:** intrabar ATR stop (pessimistic), opposite-channel close → next open.
- **Risk (guidance):** 0.5% of MT5 equity per trade; aggregate open risk cap 2%.
- **Breakers:** floating loss ≤ −1.5% of equity → NO_TRADE; 3 consecutive
  forward losses → pause new signals 24h (recorded, not hidden).
- **Interim checkpoint:** ≥100 closed trades and ≥3 months — no graduation,
  review only. **Graduation:** ≥200 trades, ≥6 months, ≥2 regimes,
  PF(R) ≥ 1.2, equity-DD/balance-DD < 1.5, DSR ≥ 0.95 at full registry count.
- **Reporting:** every signal/outcome in the trial registry; both balance and
  equity curves; deposits/open trades never hidden. Tembo stays advisory-only:
  the human places orders in MT5. Live-money graduation is a separate,
  explicit decision — never automatic.
