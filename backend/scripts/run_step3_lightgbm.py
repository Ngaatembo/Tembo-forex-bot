"""
Step 3: pre-registered LightGBM baseline under CPCV/DSR/PBO gates.

Pre-registration: research/pre_registration_step3.md (frozen 2026-12-13,
before this script ran). Features are causal (bar t uses closes ≤ t).
Label: sign of the next-6-bar return. Single frozen LightGBM config.
Baselines: zero signal, SMA(10,50), logistic regression (same features).
Validation: CPCV (10 groups, 2 test, purge=6, embargo=24), BASE costs,
DSR with the full trial-registry count. Every candidate is recorded in
the registry. Pass criteria are frozen in the pre-registration.
"""

from __future__ import annotations

import asyncio
import csv
import importlib.metadata
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.research.trial_registry import REPO_ROOT, bootstrap_historical_trials, record_trial, trial_count
from app.research.validation_maths import combinatorial_purged_splits, cscv_pbo, deflated_sharpe_ratio, sharpe
from app.technical_engine.indicators import calculate_rsi
from scripts.run_step1_validation_harness import COSTS, bar_returns, sma_position

INSTRUMENT_FILES = {"EUR/USD": "EURUSD.csv", "GBP/USD": "GBPUSD.csv", "XAU/USD": "XAUUSD.csv"}
HORIZON = 6
EMBARGO = 24


def build_features(rows: list[dict]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns (X, y, valid_mask). Features at bar t use closes ≤ t only."""
    closes = np.array([float(r["close"]) for r in rows])
    highs = np.array([float(r["high"]) for r in rows])
    lows = np.array([float(r["low"]) for r in rows])
    import pandas as pd

    s = pd.Series(closes)
    logret = np.log(s / s.shift(1))
    sma10 = s.rolling(10).mean().to_numpy()
    sma50 = s.rolling(50).mean().to_numpy()
    sma200 = s.rolling(200).mean().to_numpy()
    sma50_slope = pd.Series(sma50).diff(5).to_numpy()
    rsi = np.array([np.nan if v is None else v for v in calculate_rsi(list(closes), period=14)], dtype=float)
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - np.roll(closes, 1)), np.abs(lows - np.roll(closes, 1))))
    atr = pd.Series(tr).rolling(14).mean().to_numpy() / closes
    vol24 = logret.rolling(24).std().to_numpy()
    vol100 = logret.rolling(100).std().to_numpy()
    high20 = pd.Series(highs).rolling(20).max().to_numpy()
    low20 = pd.Series(lows).rolling(20).min().to_numpy()
    hours = np.array([int(r["timestamp"][11:13]) for r in rows], dtype=float)

    feats = [
        logret.shift(1).to_numpy(), logret.shift(2).to_numpy(), logret.shift(3).to_numpy(),
        logret.shift(6).to_numpy(), logret.shift(12).to_numpy(), logret.shift(24).to_numpy(),
        sma10 / sma50 - 1, sma50 / sma200 - 1, sma50_slope / closes * 100,
        rsi, atr, vol24, vol100,
        closes / high20 - 1, closes / low20 - 1,
        (highs - lows) / closes,
        np.where(highs > lows, (closes - lows) / np.maximum(highs - lows, 1e-12), 0.5),
        np.sin(2 * np.pi * hours / 24), np.cos(2 * np.pi * hours / 24),
    ]
    X = np.column_stack(feats)
    y = np.zeros(len(closes), dtype=int)
    y[:-HORIZON] = (closes[HORIZON:] > closes[:-HORIZON]).astype(int)
    valid = ~np.isnan(X).any(axis=1)
    valid[-HORIZON:] = False
    return X, y, valid


def position_returns(closes: np.ndarray, position: np.ndarray, instrument: str) -> np.ndarray:
    """Position decided at close t (from features ≤ t) earns bar t+1 — honest timing."""
    return bar_returns(closes, position, instrument, leaky=False)


async def main() -> dict:
    import lightgbm as lgb
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    versions = {p: importlib.metadata.version(p) for p in ("lightgbm", "scikit-learn", "pandas")}
    bootstrap = bootstrap_historical_trials()
    record_trial({
        "experiment": "step3_preregistration", "instrument": "ALL", "timeframe": "h1",
        "family": "lightgbm_preregistered", "params": {"pre_registration": "research/pre_registration_step3.md"},
        "data_source": "yahoo_2y_h1",
    })

    data_dir = REPO_ROOT / "research" / "h1_history"
    report: dict = {"experiment": "step3_lightgbm", "versions": versions, "instruments": {}}
    pooled_srs, candidate_rets = [], {}

    for instrument, fname in INSTRUMENT_FILES.items():
        rows = list(csv.DictReader((data_dir / fname).open()))
        closes = np.array([float(r["close"]) for r in rows])
        X, y, valid = build_features(rows)
        idx = np.nonzero(valid)[0]
        # Map CPCV indices (full-series) -> valid-subset positions for X/y.
        pos_of = {int(v): i for i, v in enumerate(idx)}
        splits_full = list(combinatorial_purged_splits(len(closes), n_groups=10, n_test_groups=2,
                                                       embargo=EMBARGO, label_horizon=HORIZON))
        splits = []
        for tr_full, te_full in splits_full:
            tr = np.array([pos_of[int(i)] for i in tr_full if int(i) in pos_of])
            te = np.array([pos_of[int(i)] for i in te_full if int(i) in pos_of])
            if len(tr) > 100 and len(te) > 20:
                splits.append((tr, te))

        oof_pos = {"lightgbm": np.zeros(len(closes)), "logistic": np.zeros(len(closes))}
        fold_srs = {"lightgbm": [], "logistic": []}
        for tr, te in splits:
            test_bars_full = idx[te]
            clf = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=31,
                                     min_child_samples=50, subsample=0.8, colsample_bytree=0.8,
                                     reg_lambda=1.0, verbose=-1, n_jobs=4)
            clf.fit(X[idx[tr]], y[idx[tr]])
            p = clf.predict_proba(X[idx[te]])[:, 1]
            pos = np.where(p >= 0.55, 1.0, np.where(p <= 0.45, -1.0, 0.0))
            oof_pos["lightgbm"][test_bars_full] = pos
            lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, C=1.0))
            lr.fit(X[idx[tr]], y[idx[tr]])
            p2 = lr.predict_proba(X[idx[te]])[:, 1]
            oof_pos["logistic"][test_bars_full] = np.where(p2 >= 0.55, 1.0, np.where(p2 <= 0.45, -1.0, 0.0))

        rets_map = {
            "lightgbm": position_returns(closes, oof_pos["lightgbm"], instrument),
            "logistic": position_returns(closes, oof_pos["logistic"], instrument),
            "sma_10_50": position_returns(closes, sma_position(closes, 10, 50), instrument),
            "zero_signal": np.zeros(len(closes)),
        }
        inst = {"bars": len(closes), "folds_used": len(splits), "candidates": {}}
        for label, rets in rets_map.items():
            full = sharpe(rets[valid]) if label != "zero_signal" else 0.0
            pooled_srs.append(full)
            candidate_rets[f"{instrument}:{label}"] = rets[valid]
            fold_mean = None
            if label in ("lightgbm", "logistic"):
                # per-fold Sharpe from the OOF returns restricted to each test block
                fs = []
                for _tr, te in splits:
                    r = rets[idx[te]]
                    fs.append(sharpe(r))
                fold_mean = round(float(np.mean(fs)), 4)
                fold_srs[label] = fs
            inst["candidates"][label] = {"full_sample_sharpe_oof": round(full, 4), "cpcv_fold_sharpe_mean": fold_mean}
            record_trial({
                "experiment": "step3_lightgbm", "instrument": instrument, "timeframe": "h1",
                "family": label, "params": {"frozen": True, "horizon": HORIZON},
                "data_source": f"yahoo_h1:{rows[0]['timestamp']}..{rows[-1]['timestamp']}",
                "full_sample_sharpe": round(full, 4),
            })
        inst["pbo_cscv"] = cscv_pbo(np.column_stack([candidate_rets[f"{instrument}:{k}"] for k in rets_map]), n_blocks=10)
        report["instruments"][instrument] = inst
        print(instrument, "done, PBO", inst["pbo_cscv"], flush=True)

    n_trials = trial_count()
    sr_var = float(np.var(pooled_srs, ddof=1)) if len(pooled_srs) > 1 else 0.0
    report["trial_count_used_for_dsr"] = n_trials
    report["deflated_sharpe"] = {k: round(deflated_sharpe_ratio(v, n_trials=n_trials, sr_variance_across_trials=sr_var), 4)
                                  for k, v in candidate_rets.items() if k.endswith(":lightgbm")}
    verdicts = {}
    for instrument in INSTRUMENT_FILES:
        cands = report["instruments"][instrument]["candidates"]
        lgbm_fold = cands["lightgbm"]["cpcv_fold_sharpe_mean"] or -99
        baselines = [cands[k]["cpcv_fold_sharpe_mean"] for k in ("logistic",) if cands[k]["cpcv_fold_sharpe_mean"] is not None]
        sma_full = cands["sma_10_50"]["full_sample_sharpe_oof"]
        dsr = report["deflated_sharpe"][f"{instrument}:lightgbm"]
        pbo = report["instruments"][instrument]["pbo_cscv"]
        verdicts[instrument] = {
            "lightgbm_beats_logistic_cpcv": lgbm_fold > (baselines[0] if baselines else -99),
            "lightgbm_dsr": dsr, "pbo": pbo,
            "PASS": bool(lgbm_fold > (baselines[0] if baselines else -99) and dsr >= 0.95 and (pbo is not None and pbo < 0.20)),
        }
    report["verdicts"] = verdicts
    report["classification"] = "LIGHTGBM_CANDIDATE" if any(v["PASS"] for v in verdicts.values()) else "NO_VALIDATED_EDGE"
    report["note"] = "Frozen pre-registered config; no tuning. FAIL = feature search stays frozen per pre-registration."
    out = REPO_ROOT / "research" / "results" / "step3_lightgbm.json"
    out.write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps({"classification": report["classification"], "trials": n_trials, "verdicts": verdicts}, indent=2, default=str))
    return report


if __name__ == "__main__":
    asyncio.run(main())
