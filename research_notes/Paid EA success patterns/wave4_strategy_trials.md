# Wave 4 — clean-room strategy trials (pre-registered grids and results)

Date: 2026-12-14. Scope: research only. **This document authorizes nothing.**
No family below earns a forward test, a `SIGNAL_READY` state, sizing, or
automation. The grids, gates, cost model and execution assumptions were frozen
from `wave2_ea31337_logic.md` (Ranks 1–3) before this run; nothing was re-tuned
after seeing results.

## 1. Pre-registration

### 1.1 Frozen grids (46 trials)

| Rank | Family | Instrument | Grid | Trials |
|---|---|---|---|---|
| 1 | L1 SuperTrend band flip | XAUUSD H1 | ATR period {10,14,20} × multiplier {2.5,3.0,3.5} × exit {band-flip only, band-flip + 2×ATR hard stop} | 18 |
| 2 | L5 ADX/DI-gated EMA cross | EURUSD H1, GBPUSD H1 | EMA {20,50} × ADX period 14, ADX-min {20,25,30} × arms {filter-on, filter-off} | 12 + 12 |
| 3 | L9 Bollinger snap-back | EURUSD H1 | period {20,24} × deviation {1.0,2.0} × ADX(14)<20 gate | 4 |

Total: 46 new trials. The filter-off arms are the pre-registered ablation
control for Rank 2; the ungated Bollinger pass is a **gate audit only** and is
never registered as a trial.

### 1.2 Execution and cost assumptions

- Signals are evaluated on **closed bars**; entries and scheduled exits fill at
  the **next bar's open**. No same-bar lookahead.
- Stops are checked inside the bar and are gap-aware (a gap through the stop
  fills at the open, not the stop).
- Risk sizing: **0.5% of equity per trade**, position size derived from the
  trade's stop distance. PnL, PF, expectancy and drawdown are therefore in R
  units and comparable across instruments.
- Costs: **measured median spread per symbol** from `bridge/spread_data`
  (2026-12-13/14), half charged on entry and half on exit; **slippage 0.0**
  (documented assumption). Measured medians: XAUUSD `0.19`, EURUSD `0.00003`,
  GBPUSD `0.00004`.
- Data: `research/h1_history/*.csv`, 2024-12-12/13 .. 2026-12-11. Zero-range
  bars (`high <= low`) are dropped as stale placeholders (XAUUSD's final row
  is exactly one). Bars used: XAUUSD 11,410; EURUSD 12,222; GBPUSD 12,215.

### 1.3 Indicator definitions (clean-room, public formulas)

- EMA: `alpha = 2/(period+1)`, seeded with the simple mean.
- ATR / ADX / DI: Wilder smoothing, `alpha = 1/period`, seeded with the simple
  mean of the first `period` values. `+DM`/`-DM` use the canonical larger-move
  rule and can never be negative; `+DI = 100·smoothed(+DM)/smoothed(TR)`,
  `-DI` mirror; `DX = 100·|+DI − -DI|/(+DI + -DI)`; `ADX` is Wilder-smoothed DX.
- SuperTrend: `hl2 ± mult·ATR` with the classic trailing/reset rules for the
  final bands; the trend flips when close crosses the active trailing band.
- Bollinger: population standard deviation of the last `period` closes;
  `mid ± dev·sd`.

No EA31337 or MetaQuotes source was copied; only the published formulas.

### 1.4 Pre-registered gates (all must pass)

1. CPCV path-median PF ≥ 1.20 (10 groups, 2 test groups, 24-bar embargo).
2. Bootstrap 95% CI of mean R excludes ≤ 0 (lower bound > 0).
3. DSR > 0.95 at `N = 146` (100 prior registry trials + 46 Wave 4), with the
   Wave 4 cross-trial Sharpe variance.
4. ≥ 150 trades.
5. ≥ 3 CPCV paths with positive total R.
6. Max equity drawdown ≤ 6% at 0.5% risk.
7. Rank 2 only: filter-on must beat its own filter-off ablation on paired CPCV
   expectancy.
8. Rank 3 only: ADX<20 admission ≥ 70% **and** the ungated-control expectancy
   margin has a bootstrap CI lower bound > 0.

## 2. Registry accounting

- Registry before: **100 records**.
- Wave 4 appended: **46 records** (`wave4_supertrend_flip` 18,
  `wave4_adx_gated_ema_cross` 24, `wave4_bollinger_snapback` 4).
- Registry after: **146 records**.
- DSR trial count: **146**. Sharpe variance across the 46 Wave 4 trials:
  **0.00324554**.
- One record per parameter set; `record_trial` deduplicates by content hash and
  never updates. Full results: `research/results/wave4_strategy_trials.json`.

## 3. Results

### 3.1 Headline

**0 of 46 trials pass all gates.** No family graduates.

| Gate | Trials passing |
|---|---|
| CPCV path-median PF ≥ 1.20 | 1 / 46 |
| Bootstrap CI lower > 0 | 0 / 46 |
| DSR > 0.95 | 0 / 46 |
| ≥ 150 trades | 40 / 46 |
| ≥ 3 CPCV paths positive | 46 / 46 |
| Max equity DD ≤ 6% | 4 / 46 |
| Rank 2 filter-on beats ablation | 1 / 12 |
| Rank 3 ADX admission ≥ 70% | 4 / 4 (true by construction) |
| Rank 3 ungated-margin CI lower > 0 | 0 / 4 |

### 3.2 Rank 1 — SuperTrend flip, XAUUSD H1

Mean R ranged **−0.0965 to +0.0816**; CPCV path-median PF **0.863 to 1.183**.
The best cell (ATR 10, mult 3.0, band-flip only) had 269 trades, mean R
`+0.0816`, full-sample PF `1.192`, path-median PF `1.183`, DSR `0.0515` and max
DD `6.17%`. It fails on PF (just below 1.20), drawdown (just above 6%), the
bootstrap CI and DSR.

The 2×ATR hard-stop arm did **not** help: its best cell (ATR 10, mult 2.5) had
mean R `+0.0702` but max DD `11.0%`. Every hard-stop cell drew down more than
its band-flip counterpart, because a stop re-entry is delayed to the next flip.

**Verdict: retire the L1 grid on this data.** It is the closest thing to a
trend edge in this round, but "close" is not a pass, and re-tuning the grid
after seeing results would be a new family and new trials.

### 3.3 Rank 2 — ADX/DI-gated EMA cross, EURUSD + GBPUSD H1

The gate **hurt** expectancy in 11 of 12 filter-on cells. Paired CPCV median
expectancy deltas were negative for EURUSD at every (EMA, ADX-min) cell, and for
GBPUSD EMA 20 at every ADX-min. The single positive cell — GBPUSD EMA 50,
ADX-min 30 — had only **54 trades** (below the 150-trade gate), mean R `+0.1176`,
path-median PF `1.400`, DSR `0.276`, DD `5.01%`, and a bootstrap CI of
`[−0.178, +0.469]`. A 54-trade cell with a CI spanning zero is not evidence.

For context, the filter-off controls were not profitable either: EURUSD EMA 20
mean R `+0.0251` (1,534 trades, PF `1.084`, DD `18.6%`), EURUSD EMA 50 `+0.0042`,
GBPUSD EMA 20 `−0.0331`, GBPUSD EMA 50 `−0.0063`.

**Verdict: retire the ADX/DI gate.** The pre-registered hypothesis was that the
filter itself was the edge over a naked cross; the ablation says it is not.
The one small-sample positive cell must not be rescued by lowering the trade
threshold.

### 3.4 Rank 3 — Bollinger snap-back, EURUSD H1

All four cells had **negative** mean R (`−0.0266` to `−0.1016`) and path-median
PF `0.773` to `0.922`. The ADX<20 gate made results **worse** than the ungated
control in all four cells:

| Period | Dev | Gated trades | Gated mean R | Ungated mean R | Margin (R) | Margin 95% CI |
|---|---|---|---|---|---|---|
| 20 | 1.0 | 387 | −0.0266 | +0.0044 | −0.0309 | [−0.130, +0.064] |
| 20 | 2.0 | 203 | −0.1016 | +0.0099 | −0.1114 | [−0.268, +0.056] |
| 24 | 1.0 | 370 | −0.0402 | −0.0132 | −0.0270 | [−0.123, +0.073] |
| 24 | 2.0 | 173 | −0.0983 | +0.0003 | −0.0986 | [−0.281, +0.076] |

The 70% admission audit is true by construction (every entry passes the gate),
but the gate does no positive work: the margin is negative in every cell and
every CI includes zero.

**Verdict: retire the L9 grid and the ADX<20 regime gate.**

## 4. What this changes

- **No family is eligible for forward testing or automation.** The Wave 2
  sequencing rule stands: research pass → forward test → only then any
  production consideration. Zero research passes means zero promotions.
- **Keep the human-confirm guardrail.** `ENABLE_LIVE_EXECUTION` stays `false`;
  the MT5 bridge stays read-only; every order remains a human action in MT5.
- **Registry N is now 146.** All future DSR calculations must use 146 (plus any
  later trials), not the old 100.
- **Retirement is a result.** L1, L5 and L9 remain in the registry with their
  full return series and failed gates. They may be revisited only as *new*
  pre-registered families with new trial budgets — never by re-tuning these
  cells against the same data.

## 5. Honest caveats

- Costs are a constant measured spread held across two years of history; real
  spreads widen around news and at rollover. A strategy that fails with this
  optimistic cost model is unlikely to pass with a harsher one, but the reverse
  is not guaranteed.
- The 0.5% risk sizing assumes broker fills at the risk-sized lot; it ignores
  margin/leverage caps and lot-step rounding.
- CPCV paths use trade entry bars and a 24-bar embargo; they describe the
  evidence, not a tradable path.
- The H1 history is a single broker/feed; cross-feed replication is still
  outstanding.
- No result here is a profit claim. A DSR of 0.05 is what a weak, heavily
  selected signal looks like after deflation, not a hidden edge.

## 6. Reproduce

```
python backend/scripts/run_wave4_strategy_trials.py
```

Writes `research/results/wave4_strategy_trials.json` and appends 46 records to
`research/results/trial_registry.jsonl` (idempotent by content hash).
