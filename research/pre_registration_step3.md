# Pre-registration — Step 3 LightGBM baseline (frozen before any Step-3 run)

Written 2026-12-13, before the Step-3 experiment was executed.

## Hypothesis
A causal feature set + gradient boosting can beat simple baselines
out-of-sample on H1 forex/gold after BASE costs, under purged CPCV.

## Data (frozen)
- Yahoo 2y H1 CSVs in research/h1_history/ (EURUSD=X, GBPUSD=X, GC=F as XAU/USD proxy)
- Features use only bars closed at or before bar t (causal, verified by construction)

## Features (frozen list, 18 — no additions after seeing results)
1-6. Lagged log returns at lags 1, 2, 3, 6, 12, 24
7. SMA10/SMA50 ratio − 1
8. SMA50/SMA200 ratio − 1
9. SMA50 slope (5-bar)
10. RSI14
11. ATR% (14)
12. Rolling vol: std of 1-bar returns, 24 bars
13. Rolling vol: std of 1-bar returns, 100 bars
14. Distance from 20-bar rolling high (close/high − 1)
15. Distance from 20-bar rolling low (close/low − 1)
16. Candle range % (high−low)/close
17. Candle position (close−low)/(high−low)
18. Hour-of-day sin/cos pair (counts as the 18th feature group: sin and cos)

## Label (frozen)
Direction of close-to-close return over the next 6 bars (horizon H=6).

## Model (frozen, single configuration — tuning would create new trials)
LightGBM classifier: n_estimators=300, learning_rate=0.05, num_leaves=31,
min_child_samples=50, subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0.
Decision rule (frozen): prob(up) ≥ 0.55 → long next bar; ≤ 0.45 → short; else flat.

## Baselines (frozen)
- Zero signal (always flat)
- SMA(10,50) crossover position (honest next-bar execution)
- Logistic regression on the same features (scaled per fold)

## Validation (frozen)
- CPCV: 10 groups, 2 test groups (45 folds), purge label_horizon=6, embargo=24
- Costs: Step-1 BASE assumptions per instrument
- Trial count for DSR: full trial registry count at run time (incl. this step)

## Pass / fail (frozen)
PASS only if ALL hold, per instrument:
- LightGBM CPCV mean fold Sharpe > every baseline's
- Deflated Sharpe (registry N) ≥ 0.95
- CSCV PBO < 0.20
FAIL otherwise → record NO_VALIDATED_EDGE for LightGBM on this feature set.
On fail, the feature search must NOT be expanded in Step 3's wake without a
new pre-registration counting every new variant as trials.
