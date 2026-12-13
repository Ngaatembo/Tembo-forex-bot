"""
Step 1 validation harness (research report install order #1).

Experiment: re-run Tembo's existing SMA-crossover neighbourhood through
Combinatorial Purged CV (purge + embargo) on real Deriv H1 candles, with:
- an intentionally LEAKY same-bar variant (signal at close t earns the
  return of bar t) that the harness must expose as inflated, and
- Deflated Sharpe using the TRUE trial count from the trial registry
  (bootstrapped from Tembo's historical artifacts), and
- CSCV Probability of Backtest Overfitting across all candidates.

Per-bar strategy returns (constant 1-unit exposure, spread+slippage charged
on position changes) are used for fold/PBO maths — a documented simplification
of the trade-level simulator, sufficient for leakage/selection diagnostics.
This script writes research/results/step1_validation_harness.json and appends
every candidate to the trial registry. It authorizes nothing.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings
from app.data_engine.market_data import get_market_data_provider
from app.data_engine.normalizer import normalize_candles
from app.research.trial_registry import REPO_ROOT, bootstrap_historical_trials, record_trial, trial_count
from app.research.validation_maths import (
    combinatorial_purged_splits,
    cscv_pbo,
    deflated_sharpe_ratio,
    sharpe,
    stationary_bootstrap_ci,
)
from app.technical_engine.indicators import calculate_sma

INSTRUMENTS = ("EUR/USD", "GBP/USD", "XAU/USD")
SMA_PARAMS = [(5, 20), (10, 50), (20, 100)]
COSTS = {  # BASE tier, price units — documented assumptions, not measured spreads
    "EUR/USD": {"spread": 0.00010, "slippage": 0.00005},
    "GBP/USD": {"spread": 0.00020, "slippage": 0.00005},
    "USD/JPY": {"spread": 0.002, "slippage": 0.001},
    "XAU/USD": {"spread": 0.35, "slippage": 0.05},
}
EMBARGO = 24  # ~1 trading day of H1 bars after each test block


def sma_position(closes: np.ndarray, fast: int, slow: int) -> np.ndarray:
    f = calculate_sma(list(closes), period=fast)
    s = calculate_sma(list(closes), period=slow)
    pos = np.zeros(len(closes))
    for i in range(len(closes)):
        if f[i] is None or s[i] is None:
            pos[i] = 0
        else:
            pos[i] = 1.0 if f[i] > s[i] else -1.0 if f[i] < s[i] else 0.0
    return pos


def bar_returns(closes: np.ndarray, position: np.ndarray, instrument: str, leaky: bool = False) -> np.ndarray:
    """Per-bar strategy returns. Honest: position from bar t-1 earns bar t.
    Leaky: position from bar t (same close) earns bar t — lookahead by design."""
    price_ret = np.zeros(len(closes))
    price_ret[1:] = np.diff(closes)
    if leaky:
        held = position
    else:
        held = np.zeros_like(position)
        held[1:] = position[:-1]
    rets = held * price_ret
    cost = COSTS[instrument]
    changes = np.abs(np.diff(np.concatenate([[0.0], held])))
    rets = rets - changes * (cost["spread"] / 2 + cost["slippage"])
    return rets


async def fetch_candles(instrument: str):
    provider = get_market_data_provider(get_settings().market_data_provider, instrument)
    candles = normalize_candles(await provider.get_candles(instrument, "h1", limit=5000))
    candles = sorted(candles, key=lambda c: c.timestamp)
    return candles


async def main() -> dict:
    bootstrap = bootstrap_historical_trials()
    print(f"registry bootstrap: {bootstrap}")

    splits_cache: dict[int, list] = {}
    report: dict = {"experiment": "step1_validation_harness", "registry_bootstrap": bootstrap,
                    "embargo_bars": EMBARGO, "instruments": {}}
    pooled_candidate_sharpes: list[float] = []
    per_candidate_returns: dict[str, np.ndarray] = {}
    per_candidate_full_sr: dict[str, float] = {}

    for instrument in INSTRUMENTS:
        candles = await fetch_candles(instrument)
        closes = np.array([c.close for c in candles], dtype=float)
        n = len(closes)
        print(f"{instrument}: {n} H1 candles {candles[0].timestamp} .. {candles[-1].timestamp}")
        if n < 500:
            report["instruments"][instrument] = {"error": f"insufficient candles: {n}"}
            continue
        splits = list(combinatorial_purged_splits(n, n_groups=10, n_test_groups=2, embargo=EMBARGO, label_horizon=1))
        splits_cache[n] = splits

        candidates: dict[str, np.ndarray] = {}
        for fast, slow in SMA_PARAMS:
            pos = sma_position(closes, fast, slow)
            candidates[f"sma_{fast}_{slow}"] = bar_returns(closes, pos, instrument)
        pos1050 = sma_position(closes, 10, 50)
        candidates["leaky_sma_10_50"] = bar_returns(closes, pos1050, instrument, leaky=True)
        candidates["buy_and_hold"] = bar_returns(closes, np.ones(n), instrument)

        mat_cols = []
        inst_report = {"candles": n, "candidates": {}}
        for label, rets in candidates.items():
            full_sr = sharpe(rets)
            pooled_candidate_sharpes.append(full_sr)
            per_candidate_full_sr[f"{instrument}:{label}"] = full_sr
            per_candidate_returns[f"{instrument}:{label}"] = rets
            mat_cols.append(rets)
            fold_srs = [sharpe(rets[test]) for _tr, test in splits]
            inst_report["candidates"][label] = {
                "full_sample_sharpe": round(full_sr, 4),
                "cpcv_fold_sharpe_mean": round(float(np.mean(fold_srs)), 4),
                "cpcv_fold_sharpe_median": round(float(np.median(fold_srs)), 4),
                "cpcv_fold_sharpe_min": round(float(np.min(fold_srs)), 4),
                "cpcv_positive_fold_fraction": round(float(np.mean(np.array(fold_srs) > 0)), 3),
                "mean_return_bar_ci95": stationary_bootstrap_ci(rets[1:]),
            }
            record_trial({
                "experiment": "step1_cpcv_harness", "instrument": instrument, "timeframe": "h1",
                "family": label, "params": {"cost_tier": "BASE"},
                "data_source": f"deriv_h1:{candles[0].timestamp}..{candles[-1].timestamp}",
                "full_sample_sharpe": round(full_sr, 4),
                "cpcv_fold_sharpe_mean": round(float(np.mean(fold_srs)), 4),
            })
        inst_report["pbo_cscv"] = cscv_pbo(np.column_stack(mat_cols), n_blocks=10)
        report["instruments"][instrument] = inst_report
        print(f"  PBO={inst_report['pbo_cscv']}")

    # Deflated Sharpe with the true (registry) trial count.
    n_trials = trial_count()
    sr_var = float(np.var(pooled_candidate_sharpes, ddof=1)) if len(pooled_candidate_sharpes) > 1 else 0.0
    report["trial_count_used_for_dsr"] = n_trials
    report["sr_variance_across_candidates"] = sr_var
    report["deflated_sharpe"] = {
        label: round(deflated_sharpe_ratio(rets, n_trials=n_trials, sr_variance_across_trials=sr_var), 4)
        for label, rets in per_candidate_returns.items()
    }

    # Pass/fail criteria from the report, evaluated honestly:
    verdicts = {}
    for instrument in INSTRUMENTS:
        inst = report["instruments"].get(instrument, {})
        cands = inst.get("candidates", {})
        honest = cands.get("sma_10_50", {}).get("full_sample_sharpe")
        leaky = cands.get("leaky_sma_10_50", {}).get("full_sample_sharpe")
        verdicts[instrument] = {
            "leaky_inflates_vs_honest": (leaky is not None and honest is not None and leaky > honest),
            "best_candidate_dsr": max(
                (v for k, v in report["deflated_sharpe"].items() if k.startswith(instrument)), default=None),
        }
    report["harness_checks"] = verdicts
    report["classification"] = (
        "HARNESS_OK_NO_EDGE" if all(v["leaky_inflates_vs_honest"] for v in verdicts.values())
        and all((v["best_candidate_dsr"] or 0) < 0.95 for v in verdicts.values())
        else "REVIEW"
    )
    report["note"] = (
        "HARNESS_OK_NO_EDGE = the harness works (it exposes the leaky variant) and no "
        "candidate survives selection-aware deflation. That is the expected, honest result "
        "for these families on this data — not a trading signal."
    )

    out = REPO_ROOT / "research" / "results" / "step1_validation_harness.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps({"classification": report["classification"], "trials": n_trials,
                      "checks": verdicts, "out": str(out)}, indent=2, default=str))
    return report


if __name__ == "__main__":
    asyncio.run(main())
