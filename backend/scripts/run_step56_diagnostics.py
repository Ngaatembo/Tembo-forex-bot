"""
Steps 5+6 diagnostics (research report): Markov-regime description,
Hansen SPA family test, and QuantStats tear-sheet metrics.

- Regimes: statsmodels MarkovRegression (2-state, switching variance) fit
  DESCRIPTIVELY on full-sample H1 log returns. Smoothed probabilities are
  look-ahead-contaminated by construction, so regime-conditional numbers
  here are reporting colour only — never a gate (see report §6). A causal
  filtered refit-per-fold version is future work, pre-registered separately.
- SPA: arch.bootstrap.SPA of the honest candidate family vs a zero
  benchmark — multiple-testing-correct p-values for "any candidate beats
  doing nothing".
- QuantStats (Apache-2.0, install-now per GitHub-gems research): basic
  tear-sheet metrics for the leading honest candidate per instrument.

All diagnostics are recorded in the trial registry. Nothing here trades.
"""

from __future__ import annotations

import asyncio
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.research.trial_registry import REPO_ROOT, bootstrap_historical_trials, record_trial
from app.research.validation_maths import sharpe
from scripts.run_step1_validation_harness import bar_returns, sma_position

INSTRUMENT_FILES = {"EUR/USD": "EURUSD.csv", "GBP/USD": "GBPUSD.csv", "XAU/USD": "XAUUSD.csv"}


def load(instrument_file: str):
    rows = list(csv.DictReader((REPO_ROOT / "research" / "h1_history" / instrument_file).open()))
    closes = np.array([float(r["close"]) for r in rows])
    ts = pd.to_datetime([r["timestamp"] for r in rows])
    return ts, closes


async def main() -> dict:
    from arch.bootstrap import SPA
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression
    import quantstats as qs

    bootstrap_historical_trials()
    data_dir = REPO_ROOT / "research" / "h1_history"
    report: dict = {"experiment": "step56_diagnostics", "instruments": {}}

    for instrument, fname in INSTRUMENT_FILES.items():
        rows = list(csv.DictReader((data_dir / fname).open()))
        closes = np.array([float(r["close"]) for r in rows])
        ts = pd.to_datetime([r["timestamp"] for r in rows])
        logret = np.log(pd.Series(closes)).diff().fillna(0).to_numpy()

        # --- Markov regime (descriptive) ---
        mr = MarkovRegression(logret, k_regimes=2, trend="c", switching_variance=True)
        res = mr.fit(disp=False, maxiter=300)
        probs = np.asarray(res.smoothed_marginal_probabilities)
        if probs.ndim == 1:
            probs = np.column_stack([1 - probs, probs])
        state = probs.argmax(axis=1)
        # volatile state = higher realised variance where that state dominates
        var_by_state = [float(logret[state == s].var()) if (state == s).sum() > 10 else 0.0 for s in (0, 1)]
        volatile_state = int(np.argmax(var_by_state))

        cand_rets = {
            f"sma_{f}_{s}": bar_returns(closes, sma_position(closes, f, s), instrument)
            for f, s in [(5, 20), (10, 50), (20, 100)]
        }
        cand_rets["buy_and_hold"] = bar_returns(closes, np.ones(len(closes)), instrument)

        per_regime = {}
        for label, rets in cand_rets.items():
            per_regime[label] = {}
            for sname, s in (("calm", 1 - volatile_state), ("volatile", volatile_state)):
                r = rets[state == s]
                per_regime[label][sname] = {
                    "bars": int(r.size),
                    "mean_bar_return": float(r.mean()) if r.size else None,
                    "sharpe": round(sharpe(r), 4) if r.size > 2 else None,
                }

        # --- Hansen SPA vs zero benchmark (percent returns; raw price diffs
        # overflow arch's cumulative sums on XAU-scale prices) ---
        models = pd.DataFrame({k: v / closes * 100.0 for k, v in cand_rets.items()})
        spa = SPA(np.zeros(len(closes)), models, reps=1000, seed=42)
        spa.compute()
        pv = spa.pvalues  # Series indexed lower/consistent/upper: bounds for the best-model p-value
        try:
            pvals = {str(i): float(pv.loc[i]) for i in pv.index}
        except Exception:
            pvals = {"raw": str(pv)[:500]}
        best_p = pvals.get("consistent")

        # --- QuantStats (basic metrics for the honest SMA 10/50) ---
        qs_metrics = {}
        try:
            from quantstats import stats as qs_stats

            # QuantStats expects DECIMAL returns (0.01 = 1%); feeding percents
            # broke CAGR/max-drawdown scaling in the previous run.
            sret = pd.Series(cand_rets["sma_10_50"] / closes, index=ts)
            qs_metrics = {
                "sharpe": float(qs_stats.sharpe(sret)),
                "max_drawdown_pct": float(qs_stats.max_drawdown(sret) * 100),
                "cagr_pct": float(qs_stats.cagr(sret) * 100),
                "win_rate_pct": float(qs_stats.win_rate(sret) * 100),
                "profit_factor": float(qs_stats.profit_factor(sret, prepare_returns=False)),
            }
        except Exception as exc:
            qs_metrics = {"error": f"{type(exc).__name__}: {exc}"}

        report["instruments"][instrument] = {
            "bars": int(len(closes)),
            "markov": {
                "volatile_state": volatile_state,
                "share_volatile": round(float((state == volatile_state).mean()), 3),
                "per_regime_strategy": per_regime,
                "note": "Descriptive only (full-sample smoothed probs). Never a trading gate without a causal refit.",
            },
            "spa_vs_zero": {"pvalues": pvals, "best_candidate_pvalue": best_p,
                            "interpretation": "p<0.05 only if best beats zero after multiple-testing correction"},
            "quantstats_sma_10_50": qs_metrics,
        }
        for fam in ("spa_family_test", "markov_regime_descriptive"):
            record_trial({
                "experiment": "step56_diagnostics", "instrument": instrument, "timeframe": "h1",
                "family": fam, "params": {"source": "yahoo_2y_h1"}, "data_source": "yahoo_h1:2024-12..2026-12",
            })
        print(instrument, "SPA best p:", best_p, "| volatile share:", report["instruments"][instrument]["markov"]["share_volatile"], flush=True)

    out = REPO_ROOT / "research" / "results" / "step56_diagnostics.json"
    out.write_text(json.dumps(report, indent=2, default=str))
    print("wrote", out)
    return report


if __name__ == "__main__":
    asyncio.run(main())
