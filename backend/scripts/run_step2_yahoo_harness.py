"""
Step 2 harness: re-run Step-1 CPCV/PBO/DSR on deep FREE history.

Data: Yahoo 2y H1 (research/h1_history/*.csv, fetched by fetch_yahoo_h1.py) —
~12,300 bars/instrument vs Deriv's ~1,400. XAU/USD is GC=F futures proxy
(basis vs spot differs; flagged in the report). Same candidates, costs and
leaky-variant check as Step 1, so results are directly comparable.
Every candidate is recorded in the trial registry before DSR is computed.
"""

from __future__ import annotations

import asyncio
import csv
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.research.trial_registry import REPO_ROOT, bootstrap_historical_trials, record_trial, trial_count
from app.research.validation_maths import combinatorial_purged_splits, cscv_pbo, deflated_sharpe_ratio, sharpe
from scripts.run_step1_validation_harness import COSTS, bar_returns, sma_position

INSTRUMENT_FILES = {"EUR/USD": "EURUSD.csv", "GBP/USD": "GBPUSD.csv", "XAU/USD": "XAUUSD.csv"}
SMA_PARAMS = [(5, 20), (10, 50), (20, 100)]
EMBARGO = 24


def load_closes(path: Path):
    rows = list(csv.DictReader(path.open()))
    closes = np.array([float(r["close"]) for r in rows], dtype=float)
    return rows[0]["timestamp"], rows[-1]["timestamp"], closes


async def main() -> dict:
    bootstrap = bootstrap_historical_trials()
    data_dir = REPO_ROOT / "research" / "h1_history"
    report: dict = {"experiment": "step2_yahoo_harness", "registry_bootstrap": bootstrap, "instruments": {}}
    pooled_srs: list[float] = []
    candidate_rets: dict[str, np.ndarray] = {}

    for instrument, fname in INSTRUMENT_FILES.items():
        start, end, closes = load_closes(data_dir / fname)
        n = len(closes)
        splits = list(combinatorial_purged_splits(n, n_groups=10, n_test_groups=2, embargo=EMBARGO, label_horizon=1))
        candidates = {f"sma_{f}_{s}": bar_returns(closes, sma_position(closes, f, s), instrument) for f, s in SMA_PARAMS}
        candidates["leaky_sma_10_50"] = bar_returns(closes, sma_position(closes, 10, 50), instrument, leaky=True)
        candidates["buy_and_hold"] = bar_returns(closes, np.ones(n), instrument)

        inst = {"bars": n, "period": f"{start}..{end}", "pbo_cscv": cscv_pbo(np.column_stack(list(candidates.values())), n_blocks=10), "candidates": {}}
        for label, rets in candidates.items():
            fold_srs = [sharpe(rets[test]) for _tr, test in splits]
            full = sharpe(rets)
            pooled_srs.append(full)
            candidate_rets[f"{instrument}:{label}"] = rets
            inst["candidates"][label] = {
                "full_sample_sharpe": round(full, 4),
                "cpcv_fold_sharpe_mean": round(float(np.mean(fold_srs)), 4),
                "cpcv_positive_fold_fraction": round(float(np.mean(np.array(fold_srs) > 0)), 3),
            }
            record_trial({
                "experiment": "step2_yahoo_harness", "instrument": instrument, "timeframe": "h1",
                "family": label, "params": {"cost_tier": "BASE", "source": "yahoo_2y_h1"},
                "data_source": f"yahoo_h1:{start}..{end}",
                "full_sample_sharpe": round(full, 4),
                "cpcv_fold_sharpe_mean": round(float(np.mean(fold_srs)), 4),
            })
        report["instruments"][instrument] = inst
        print(instrument, "PBO", inst["pbo_cscv"])

    n_trials = trial_count()
    sr_var = float(np.var(pooled_srs, ddof=1)) if len(pooled_srs) > 1 else 0.0
    report["trial_count_used_for_dsr"] = n_trials
    report["deflated_sharpe"] = {k: round(deflated_sharpe_ratio(v, n_trials=n_trials, sr_variance_across_trials=sr_var), 4)
                                  for k, v in candidate_rets.items()}
    checks = {}
    for instrument in INSTRUMENT_FILES:
        c = report["instruments"][instrument]["candidates"]
        checks[instrument] = {
            "leaky_inflates_vs_honest": c["leaky_sma_10_50"]["full_sample_sharpe"] > c["sma_10_50"]["full_sample_sharpe"],
            "best_candidate_dsr": max(v for k, v in report["deflated_sharpe"].items() if k.startswith(instrument)),
        }
    report["harness_checks"] = checks
    report["classification"] = (
        "HARNESS_OK_NO_EDGE" if all(v["leaky_inflates_vs_honest"] for v in checks.values())
        and all(v["best_candidate_dsr"] < 0.95 for v in checks.values()) else "REVIEW")
    report["note"] = ("2y Yahoo H1 (XAU=GC=F futures proxy). DSR uses registry trial count incl. Step-1/2 "
                      "trials. No candidate passing selection-aware deflation = no validated edge.")
    out = REPO_ROOT / "research" / "results" / "step2_validation_harness.json"
    out.write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps({"classification": report["classification"], "trials": n_trials, "checks": checks}, indent=2, default=str))
    return report


if __name__ == "__main__":
    asyncio.run(main())
