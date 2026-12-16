# Trading freeze agreement — 2026-12-16

Owner and Tembo agree to freeze the rule-set below until the review
criteria are met. No rule changes mid-period; changes only through the
phased process (tests first, ask before deploy).

## The frozen rules

1. **Auto-trading only on validated setups**: USD/JPY session breakout and
   XAU/USD Donchian (Phase 1 gates in code). EUR/USD auto dropped
   (evidence: cumulative −$31.67, mostly the 14 Dec manual batch).
   GBP/USD stays manual/shadow only.
2. **$3 flat risk per order** (`DEMO_EXECUTION_RISK_USD=3`), owner-selected
   quantity of orders per signal (currently 2×), hard-capped at 1% total
   risk per direction by the proposal builder.
3. **Validated exits only**: Donchian — no TP, opposite 12-bar channel
   close exit + broker SL ratchet. Session — 3×ATR chandelier from best
   close, flatten at the 18:00-bar rule. No auto partial ladder, no
   manual Take-50% harvesting on bot trades during the measurement
   window (it changes the exit being measured). The TP1-partial variant
   was backtested 2026-12-16 and rejected (session PF 1.56 → 1.02).
4. **No late entries**: freshness expiry at 0.5×ATR chase from the signal
   close is enforced in code. If the countdown hits zero, the signal is
   gone — wait for the next candle.
5. **No manual MT5-terminal trades.** If Tembo didn't propose it, it
   doesn't get placed. Manual Bot-card confirms remain available but
   count against the same caps and audit trail.
6. **Risk guards stay on**: −1% realized/day and −3%/week entry halts,
   −2% equity daily flatten, −8% high-water-mark kill (manual restart),
   ≤3 bot positions, USD-bucket ≤1.5%, 3-loss/24h pause, news blackout
   incl. NFP first-Friday window, owner entry window (currently all-day).

## Baseline at freeze (2026-12-16, verified from live endpoints)

- Demo balance: **$2,968.38**, positions flat
- Auto signals to date: **6 signals / 11 orders** (all `AUTO` audit rows)
- Last 7 days all-sources net: −$31.62 (includes the pre-freeze manual
  EUR/USD batch −$26.64 — the freeze baseline is the balance above)

## Review criteria (judge only when met)

- ≥ **30 auto signals** under this freeze (expected: several weeks at
  H1 signal rates), or 2027-01-15, whichever is later for the sample
- Report: expectancy (R), PF(R), win rate, max drawdown, balance change
  from baseline, per-setup breakdown (Donchian XAU vs Session USD/JPY)
- Pivot rules: PF(R) < 0.9 over ≥30 signals → pause auto, revisit
  strategy (not sizing). Any HWM kill → manual restart decision only.
