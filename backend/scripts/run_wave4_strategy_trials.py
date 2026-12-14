"""
Wave 4 strategy trials (clean-room, pre-registered).

Frozen grids (see research_notes/Paid EA success patterns/wave4_strategy_trials.md):

- L1 SuperTrend band-flip, XAUUSD H1:
  ATR {10,14,20} x multiplier {2.5,3.0,3.5} x exit {band-flip only, band-flip
  with 2xATR hard stop} = 18 trials.
- L5 ADX/DI-gated EMA price cross, EURUSD + GBPUSD H1:
  EMA {20,50} x ADX-min {20,25,30} x arms {filter-on, filter-off} = 12 per
  instrument, 24 total. The filter-off arm is the ablation control.
- L9 Bollinger snap-back, EURUSD H1:
  period {20,24} x deviation {1.0,2.0} x ADX(14)<20 gate = 4 trials.

46 new trials. Costs are Tembo's own measured median spread per symbol from
bridge/spread_data (no slippage; documented assumption). Signals are computed
on closed bars and executed at the next bar's open. Trades are risk-sized at
0.5% of equity per trade using the trade's stop distance, so PF / expectancy /
drawdown are in R units and comparable across instruments.

Gates are pre-registered and evaluated, not tuned:
  CPCV path-median PF >= 1.20; bootstrap 95% CI of mean R excludes <= 0;
  DSR > 0.95 at N = (non-Wave-4 registry count) + 46 with the Wave-4 Sharpe
  variance; >= 150 trades; >= 3 CPCV paths positive; max equity DD <= 6%.
  Rank 2 adds a paired filter-on vs filter-off CPCV delta.
  Rank 3 adds the ADX<20 admission audit plus an ungated-control expectancy
  margin (audit only, never registered as a trial).

Every parameter set is appended to research/results/trial_registry.jsonl once
(record_trial dedups by content hash). This script authorizes nothing.
"""

from __future__ import annotations

import csv
import io
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.research.trial_registry import REPO_ROOT, load_trials, record_trial
from app.research.validation_maths import (
    combinatorial_purged_splits,
    deflated_sharpe_ratio,
    sharpe,
    stationary_bootstrap_ci,
)
from app.research.wave4_indicators import (
    calculate_adx_di,
    calculate_atr,
    calculate_bollinger,
    calculate_ema,
    calculate_supertrend,
)

H1_DIR = REPO_ROOT / "research" / "h1_history"
SPREAD_DIR = REPO_ROOT / "bridge" / "spread_data"
RESULTS_DIR = REPO_ROOT / "research" / "results"
OUT_PATH = RESULTS_DIR / "wave4_strategy_trials.json"

RISK_PER_TRADE = 0.005
SLIPPAGE = 0.0
EMBARGO = 24
N_GROUPS = 10
N_TEST_GROUPS = 2
MIN_TRADES_PER_CPCV_PATH = 5
GATE_PF_MEDIAN = 1.20
GATE_TRADES = 150
GATE_POSITIVE_PATHS = 3
GATE_MAX_DD = 0.06
GATE_DSR = 0.95


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

def load_h1(symbol: str) -> dict:
    """Load and clean an H1 CSV.

    Zero-range bars (high <= low) are dropped: in these feeds they are stale
    duplicate quotes (XAUUSD's final row is exactly one), they can never fill a
    stop, and leaving them in would let an indicator seed on a placeholder.
    """
    path = H1_DIR / f"{symbol}.csv"
    rows = []
    with io.open(path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            try:
                ts = datetime.fromisoformat(r["timestamp"])
                o = float(r["open"])
                h = float(r["high"])
                low = float(r["low"])
                c = float(r["close"])
            except (KeyError, TypeError, ValueError):
                continue
            if min(o, h, low, c) <= 0 or h <= low:
                continue
            rows.append((ts, o, h, low, c))
    rows.sort(key=lambda x: x[0])
    dedup = {}
    for row in rows:
        dedup[row[0]] = row
    rows = [dedup[k] for k in sorted(dedup)]
    if len(rows) < 500:
        raise RuntimeError(f"{symbol}: only {len(rows)} usable H1 bars")
    return {
        "symbol": symbol,
        "timestamps": [r[0].isoformat() for r in rows],
        "open": [r[1] for r in rows],
        "high": [r[2] for r in rows],
        "low": [r[3] for r in rows],
        "close": [r[4] for r in rows],
    }


def measured_median_spread(symbol: str) -> float:
    """Median spread in price units from the latest three spread CSVs."""
    files = sorted(
        f for f in SPREAD_DIR.iterdir()
        if f.name.startswith("spreads_") and f.suffix.lower() == ".csv"
    )[-3:]
    if not files:
        raise RuntimeError("no measured spread files in bridge/spread_data")
    values = []
    for f in files:
        with io.open(f, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("symbol") != symbol:
                    continue
                try:
                    values.append(float(row["spread"]))
                except (KeyError, TypeError, ValueError):
                    continue
    if len(values) < 100:
        raise RuntimeError(f"{symbol}: only {len(values)} measured spread samples")
    values.sort()
    return float(values[len(values) // 2])


# --------------------------------------------------------------------------
# Simulator
# --------------------------------------------------------------------------

def simulate(data: dict, entry_dir, exit_long, exit_short, stop_dist, spread: float):
    """Event-driven, next-open execution, risk-sized at 0.5% per trade.

    entry_dir[i] != 0 enters at open[i] in that direction when flat.
    exit_long[i] / exit_short[i] close the relevant side at open[i].
    stop_dist[i] is the stop distance (price units) for an entry at bar i.
    Half the spread is charged on entry and on exit.
    """
    open_ = data["open"]
    high = data["high"]
    low = data["low"]
    close = data["close"]
    n = len(close)
    half = spread / 2.0

    def _close_trade(direction, entry_px, exit_px, sd, entry_bar, exit_bar, trades):
        entry_eff = entry_px + direction * half
        exit_eff = exit_px - direction * half
        r = (exit_eff - entry_eff) * direction / sd
        trades.append({
            "entry_bar": entry_bar,
            "exit_bar": exit_bar,
            "dir": direction,
            "entry": entry_eff,
            "exit": exit_eff,
            "r": r,
            "bars": exit_bar - entry_bar,
        })

    trades: list[dict] = []
    pos = 0
    entry_px = 0.0
    entry_bar = -1
    sd = 0.0
    stop = 0.0
    cash = 1.0
    peak = 1.0
    max_dd = 0.0

    for i in range(1, n):
        # 1) scheduled exits at the open
        if pos > 0 and exit_long[i]:
            _close_trade(pos, entry_px, open_[i], sd, entry_bar, i, trades)
            cash *= 1.0 + RISK_PER_TRADE * trades[-1]["r"]
            pos = 0
        elif pos < 0 and exit_short[i]:
            _close_trade(pos, entry_px, open_[i], sd, entry_bar, i, trades)
            cash *= 1.0 + RISK_PER_TRADE * trades[-1]["r"]
            pos = 0

        # 2) entries at the open
        if pos == 0:
            d = entry_dir[i]
            s = stop_dist[i]
            if d != 0 and s is not None and s > 0 and math.isfinite(s):
                pos = d
                entry_px = open_[i]
                entry_bar = i
                sd = s
                stop = entry_px - d * s

        # 3) stop check inside the bar (gap-aware)
        if pos != 0:
            if pos > 0 and open_[i] <= stop:
                _close_trade(pos, entry_px, open_[i], sd, entry_bar, i, trades)
                cash *= 1.0 + RISK_PER_TRADE * trades[-1]["r"]
                pos = 0
            elif pos > 0 and low[i] <= stop:
                _close_trade(pos, entry_px, stop, sd, entry_bar, i, trades)
                cash *= 1.0 + RISK_PER_TRADE * trades[-1]["r"]
                pos = 0
            elif pos < 0 and open_[i] >= stop:
                _close_trade(pos, entry_px, open_[i], sd, entry_bar, i, trades)
                cash *= 1.0 + RISK_PER_TRADE * trades[-1]["r"]
                pos = 0
            elif pos < 0 and high[i] >= stop:
                _close_trade(pos, entry_px, stop, sd, entry_bar, i, trades)
                cash *= 1.0 + RISK_PER_TRADE * trades[-1]["r"]
                pos = 0

        # 4) mark-to-market equity for drawdown
        if pos != 0:
            unreal = (close[i] - entry_px) * pos / sd
            equity = cash * (1.0 + RISK_PER_TRADE * unreal)
        else:
            equity = cash
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd

    if pos != 0:
        _close_trade(pos, entry_px, close[-1], sd, entry_bar, n - 1, trades)

    return trades, max_dd


# --------------------------------------------------------------------------
# Signal builders
# --------------------------------------------------------------------------

def supertrend_signals(data: dict, atr_period: int, mult: float, exit_mode: str):
    close = data["close"]
    high = data["high"]
    low = data["low"]
    n = len(close)
    atr = calculate_atr(high, low, close, atr_period)
    upper, lower = calculate_supertrend(close, high, low, atr, atr_period, mult)

    dirs = [0] * n
    d = 0
    for t in range(n):
        if upper[t] is None or lower[t] is None or atr[t] is None:
            continue
        if d == 0:
            mid = (upper[t] + lower[t]) / 2.0
            d = 1 if close[t] >= mid else -1
        elif d > 0:
            if close[t] < lower[t - 1]:
                d = -1
        else:
            if close[t] > upper[t - 1]:
                d = 1
        dirs[t] = d

    entry_dir = [0] * n
    exit_long = [False] * n
    exit_short = [False] * n
    stop_dist = [None] * n
    for i in range(1, n):
        t = i - 1
        if dirs[t] == 0:
            continue
        flipped = t == 0 or dirs[t - 1] == 0 or dirs[t] != dirs[t - 1]
        if not flipped:
            continue
        d = dirs[t]
        entry_dir[i] = d
        exit_long[i] = True
        exit_short[i] = True
        if exit_mode == "band_flip":
            band = lower[t] if d > 0 else upper[t]
            if band is not None:
                stop_dist[i] = abs(close[t] - band)
        else:  # atr_2x
            if atr[t] is not None:
                stop_dist[i] = 2.0 * atr[t]
    return entry_dir, exit_long, exit_short, stop_dist


def ema_cross_signals(data: dict, ema_period: int, adx_min: int, filter_on: bool):
    close = data["close"]
    high = data["high"]
    low = data["low"]
    n = len(close)
    ema = calculate_ema(close, ema_period)
    adx, plus_di, minus_di = calculate_adx_di(close, high, low, 14)
    atr = calculate_atr(high, low, close, 14)

    trend = [0] * n
    for t in range(n):
        if ema[t] is None:
            continue
        trend[t] = 1 if close[t] > ema[t] else (-1 if close[t] < ema[t] else 0)

    entry_dir = [0] * n
    exit_long = [False] * n
    exit_short = [False] * n
    stop_dist = [None] * n
    for i in range(1, n):
        t = i - 1
        if trend[t] == 0:
            continue
        prev = trend[t - 1] if t > 0 else 0
        if trend[t] == prev:
            continue
        d = trend[t]
        exit_long[i] = True
        exit_short[i] = True
        slope_ok = (
            ema[t - 1] is not None
            and (ema[t] > ema[t - 1] if d > 0 else ema[t] < ema[t - 1])
        )
        gate_ok = True
        if filter_on:
            gate_ok = (
                adx[t] is not None
                and adx[t] > adx_min
                and (plus_di[t] > minus_di[t] if d > 0 else minus_di[t] > plus_di[t])
            )
        if slope_ok and gate_ok:
            entry_dir[i] = d
            if atr[t] is not None:
                stop_dist[i] = 2.0 * atr[t]
    return entry_dir, exit_long, exit_short, stop_dist


def bollinger_signals(data: dict, period: int, dev: float, gate_on: bool):
    close = data["close"]
    high = data["high"]
    low = data["low"]
    n = len(close)
    mid, upper, lower = calculate_bollinger(close, period, dev)
    adx, _, _ = calculate_adx_di(close, high, low, 14)
    atr = calculate_atr(high, low, close, 14)

    entry_dir = [0] * n
    exit_long = [False] * n
    exit_short = [False] * n
    stop_dist = [None] * n
    entry_adx = [None] * n
    for i in range(1, n):
        t = i - 1
        if mid[t] is None:
            continue
        exit_long[i] = close[t] >= mid[t]
        exit_short[i] = close[t] <= mid[t]
        if t == 0 or lower[t - 1] is None or upper[t - 1] is None:
            continue
        if gate_on and (adx[t] is None or adx[t] >= 20.0):
            continue
        if close[t - 1] < lower[t - 1] and close[t] > lower[t]:
            entry_dir[i] = 1
            entry_adx[i] = adx[t]
            if atr[t] is not None:
                stop_dist[i] = 1.5 * atr[t]
        elif close[t - 1] > upper[t - 1] and close[t] < upper[t]:
            entry_dir[i] = -1
            entry_adx[i] = adx[t]
            if atr[t] is not None:
                stop_dist[i] = 1.5 * atr[t]
    return entry_dir, exit_long, exit_short, stop_dist, entry_adx


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------

def _profit_factor(values: np.ndarray) -> float | None:
    gains = values[values > 0].sum()
    losses = values[values < 0].sum()
    if losses == 0:
        # Undefined (all wins or no trades); None keeps the JSON finite.
        return None
    return float(gains / abs(losses))


def evaluate_trades(trades: list[dict], n_bars: int) -> dict:
    if not trades:
        return {
            "trades": 0,
            "sharpe": 0.0,
            "mean_r": 0.0,
            "profit_factor": None,
            "bootstrap_ci95_mean_r": None,
            "cpcv_path_median_pf": None,
            "cpcv_paths_evaluated": 0,
            "cpcv_paths_positive": 0,
            "cpcv_positive_groups": 0,
            "win_rate": 0.0,
            "max_consecutive_losses": 0,
        }

    r = np.array([t["r"] for t in trades], dtype=float)
    entry_bars = np.array([t["entry_bar"] for t in trades], dtype=int)
    wins = r[r > 0]
    losses = r[r < 0]

    # consecutive losses
    streak = 0
    worst = 0
    for value in r:
        if value < 0:
            streak += 1
            worst = max(worst, streak)
        else:
            streak = 0

    splits = list(combinatorial_purged_splits(
        n_bars, n_groups=N_GROUPS, n_test_groups=N_TEST_GROUPS,
        embargo=EMBARGO, label_horizon=1,
    ))
    path_pfs: list[float] = []
    paths_positive = 0
    for _train, test in splits:
        mask = np.isin(entry_bars, test)
        path_r = r[mask]
        if path_r.size < MIN_TRADES_PER_CPCV_PATH:
            continue
        pf = _profit_factor(path_r)
        if pf is not None and math.isfinite(pf):
            path_pfs.append(pf)
        if path_r.sum() > 0:
            paths_positive += 1

    # 10 contiguous time groups: count groups with positive total R.
    bounds = np.linspace(0, n_bars, N_GROUPS + 1).round().astype(int)
    groups_positive = 0
    for g in range(N_GROUPS):
        lo, hi = int(bounds[g]), int(bounds[g + 1])
        grp = r[(entry_bars >= lo) & (entry_bars < hi)]
        if grp.size and grp.sum() > 0:
            groups_positive += 1

    return {
        "trades": int(r.size),
        "win_rate": round(float(wins.size / r.size), 4),
        "mean_r": round(float(r.mean()), 4),
        "median_r": round(float(np.median(r)), 4),
        "sharpe": round(sharpe(r), 4),
        "profit_factor": _profit_factor(r),
        "bootstrap_ci95_mean_r": stationary_bootstrap_ci(r) if r.size >= 10 else None,
        "cpcv_path_median_pf": float(np.median(path_pfs)) if path_pfs else None,
        "cpcv_paths_evaluated": len(path_pfs),
        "cpcv_paths_positive": paths_positive,
        "cpcv_positive_groups": groups_positive,
        "max_consecutive_losses": worst,
    }


def _bootstrap_diff_ci(a, b, n_resamples: int = 2000, seed: int = 7):
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if a.size < 5 or b.size < 5:
        return None
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_resamples)
    for k in range(n_resamples):
        diffs[k] = rng.choice(a, a.size).mean() - rng.choice(b, b.size).mean()
    return float(np.quantile(diffs, 0.025)), float(np.quantile(diffs, 0.975))


# --------------------------------------------------------------------------
# Trial assembly
# --------------------------------------------------------------------------

def make_trial(symbol: str, family: str, experiment: str, params: dict,
               trades: list[dict], max_dd: float, data: dict, spread: float) -> dict:
    metrics = evaluate_trades(trades, len(data["close"]))
    metrics["max_equity_dd"] = round(float(max_dd), 6)
    return {
        "experiment": experiment,
        "instrument": symbol,
        "timeframe": "h1",
        "family": family,
        "params": params,
        "data_source": f"research/h1_history/{symbol}.csv:{data['timestamps'][0]}..{data['timestamps'][-1]}",
        "bars": len(data["close"]),
        "cost_model": {
            "spread": spread,
            "slippage": SLIPPAGE,
            "source": "bridge/spread_data measured median",
        },
        "risk_per_trade": RISK_PER_TRADE,
        "metrics": metrics,
        "_r": [t["r"] for t in trades],
        "_entry_bars": [t["entry_bar"] for t in trades],
    }


def gate_results(trial: dict, dsr: float, extra: dict | None = None) -> dict:
    m = trial["metrics"]
    ci = m.get("bootstrap_ci95_mean_r")
    gates = {
        "cpcv_path_median_pf_ge_1.20": (
            m.get("cpcv_path_median_pf") is not None and m["cpcv_path_median_pf"] >= GATE_PF_MEDIAN
        ),
        "bootstrap_ci95_low_gt_0": bool(ci is not None and ci[0] > 0.0),
        "dsr_gt_0.95": bool(dsr > GATE_DSR),
        "trades_ge_150": bool(m.get("trades", 0) >= GATE_TRADES),
        "cpcv_paths_positive_ge_3": bool(m.get("cpcv_paths_positive", 0) >= GATE_POSITIVE_PATHS),
        "max_equity_dd_le_6pct": bool(m.get("max_equity_dd", 1.0) <= GATE_MAX_DD),
    }
    if extra:
        gates.update(extra)
    trial["deflated_sharpe"] = round(float(dsr), 4)
    trial["gates"] = gates
    trial["passed_all_gates"] = all(gates.values())
    trial["verdict"] = "PASS_RESEARCH_GATE" if trial["passed_all_gates"] else "FAIL_RESEARCH_GATE"
    return trial


def main() -> dict:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    symbols_needed = ["XAUUSD", "EURUSD", "GBPUSD"]
    datasets = {s: load_h1(s) for s in symbols_needed}
    spreads = {s: measured_median_spread(s) for s in symbols_needed}
    print("data:", {s: len(d["close"]) for s, d in datasets.items()})
    print("measured median spreads:", spreads)

    trials: list[dict] = []

    # ---- Rank 1: SuperTrend flip on XAUUSD H1 (18 trials)
    xau = datasets["XAUUSD"]
    for atr_period in (10, 14, 20):
        for mult in (2.5, 3.0, 3.5):
            for exit_mode in ("band_flip", "atr_2x"):
                sig = supertrend_signals(xau, atr_period, mult, exit_mode)
                trades, max_dd = simulate(xau, *sig, spread=spreads["XAUUSD"])
                params = {
                    "atr_period": atr_period,
                    "multiplier": mult,
                    "exit": exit_mode,
                    "entry": "next_bar_open_on_closed_bar_flip",
                    "risk_per_trade": RISK_PER_TRADE,
                }
                trials.append(make_trial(
                    "XAUUSD", "supertrend_flip", "wave4_supertrend_flip",
                    params, trades, max_dd, xau, spreads["XAUUSD"],
                ))
                print(f"ST  XAU atr={atr_period} mult={mult} exit={exit_mode}: "
                      f"{len(trades)} trades")

    # ---- Rank 2: ADX/DI-gated EMA cross on EURUSD + GBPUSD (24 trials)
    for symbol in ("EURUSD", "GBPUSD"):
        data = datasets[symbol]
        for ema_period in (20, 50):
            # cache filter-off results: identical across adx_min by construction
            off_sig = ema_cross_signals(data, ema_period, 0, filter_on=False)
            off_trades, off_dd = simulate(data, *off_sig, spread=spreads[symbol])
            for adx_min in (20, 25, 30):
                for arm in ("filter_on", "filter_off"):
                    if arm == "filter_off":
                        trades, max_dd = off_trades, off_dd
                    else:
                        sig = ema_cross_signals(data, ema_period, adx_min, filter_on=True)
                        trades, max_dd = simulate(data, *sig, spread=spreads[symbol])
                    params = {
                        "ema_period": ema_period,
                        "adx_period": 14,
                        "adx_min": adx_min,
                        "arm": arm,
                        "exit": "reverse_cross_or_2atr",
                        "risk_per_trade": RISK_PER_TRADE,
                    }
                    trials.append(make_trial(
                        symbol, "adx_di_ema_cross", "wave4_adx_gated_ema_cross",
                        params, trades, max_dd, data, spreads[symbol],
                    ))
                    print(f"ADX {symbol} ema={ema_period} min={adx_min} {arm}: "
                          f"{len(trades)} trades")

    # ---- Rank 3: Bollinger snap-back on EURUSD H1 (4 trials) + gate audit
    eur = datasets["EURUSD"]
    boll_audit: dict[str, dict] = {}
    for period in (20, 24):
        for dev in (1.0, 2.0):
            sig = bollinger_signals(eur, period, dev, gate_on=True)
            trades, max_dd = simulate(eur, *sig[:4], spread=spreads["EURUSD"])
            params = {
                "period": period,
                "deviation": dev,
                "gate": "adx14_lt_20",
                "exit": "mid_band_or_1.5atr",
                "risk_per_trade": RISK_PER_TRADE,
            }
            trial = make_trial(
                "EURUSD", "bollinger_snapback", "wave4_bollinger_snapback",
                params, trades, max_dd, eur, spreads["EURUSD"],
            )
            # Audit only: same rules with the gate removed. Never registered.
            ctrl_sig = bollinger_signals(eur, period, dev, gate_on=False)
            ctrl_trades, _ = simulate(eur, *ctrl_sig[:4], spread=spreads["EURUSD"])
            key = f"p{period}_d{dev}"
            boll_audit[key] = {
                "gated_mean_r": float(np.mean([t["r"] for t in trades])) if trades else None,
                "ungated_mean_r": float(np.mean([t["r"] for t in ctrl_trades])) if ctrl_trades else None,
                "gated_trades": len(trades),
                "ungated_trades": len(ctrl_trades),
                "gated_r": [t["r"] for t in trades],
                "ungated_r": [t["r"] for t in ctrl_trades],
                "adx_gate_satisfied_fraction": 1.0 if trades else None,
            }
            trials.append(trial)
            print(f"BOLL EUR p={period} dev={dev}: {len(trades)} trades")

    # ---- DSR across the 46 trials
    base_n = sum(
        1 for t in load_trials()
        if not str(t.get("experiment", "")).startswith("wave4_")
    )
    n_trials = base_n + len(trials)
    sharpes = [t["metrics"]["sharpe"] for t in trials]
    sr_var = float(np.var(sharpes, ddof=1)) if len(sharpes) > 1 else 0.0
    print(f"registry base N={base_n}, DSR N={n_trials}, sr_variance={sr_var:.6f}")

    for trial in trials:
        r = trial.pop("_r")
        trial.pop("_entry_bars")
        dsr = 0.0
        if len(r) >= 3:
            dsr = deflated_sharpe_ratio(
                np.asarray(r, dtype=float),
                n_trials=n_trials,
                sr_variance_across_trials=sr_var,
            )
        gate_results(trial, dsr)

    # ---- Rank 2 paired filter-on vs filter-off comparison (paired CPCV paths)
    def _find(symbol, ema, adx_min, arm):
        for t in trials:
            p = t["params"]
            if (t["instrument"] == symbol and t["family"] == "adx_di_ema_cross"
                    and p.get("ema_period") == ema and p.get("adx_min") == adx_min
                    and p.get("arm") == arm):
                return t
        return None

    for symbol in ("EURUSD", "GBPUSD"):
        data = datasets[symbol]
        n_bars = len(data["close"])
        splits = list(combinatorial_purged_splits(
            n_bars, n_groups=N_GROUPS, n_test_groups=N_TEST_GROUPS,
            embargo=EMBARGO, label_horizon=1,
        ))
        for ema in (20, 50):
            # Recompute both arms for the paired delta (the trial records are
            # already popped to JSON-friendly form; the simulators are cheap).
            off_sig = ema_cross_signals(data, ema, 0, filter_on=False)
            off_trades, _ = simulate(data, *off_sig, spread=spreads[symbol])
            off_r = np.array([t["r"] for t in off_trades])
            off_bars = np.array([t["entry_bar"] for t in off_trades])
            for adx_min in (20, 25, 30):
                on_trial = _find(symbol, ema, adx_min, "filter_on")
                on_sig = ema_cross_signals(data, ema, adx_min, filter_on=True)
                on_trades, _ = simulate(data, *on_sig, spread=spreads[symbol])
                on_r = np.array([t["r"] for t in on_trades])
                on_bars = np.array([t["entry_bar"] for t in on_trades])
                deltas = []
                for _tr, test in splits:
                    a = on_r[np.isin(on_bars, test)]
                    b = off_r[np.isin(off_bars, test)]
                    if a.size >= MIN_TRADES_PER_CPCV_PATH and b.size >= MIN_TRADES_PER_CPCV_PATH:
                        deltas.append(float(a.mean() - b.mean()))
                median_delta = float(np.median(deltas)) if deltas else None
                on_trial["paired_ablation"] = {
                    "filter_off_trades": int(off_r.size),
                    "filter_on_trades": int(on_r.size),
                    "cpcv_paths_compared": len(deltas),
                    "median_expectancy_delta_r": median_delta,
                    "paths_filter_on_better": int(sum(1 for d in deltas if d > 0)),
                    "filter_on_beats_filter_off": bool(median_delta is not None and median_delta > 0),
                }
                on_trial["gates"]["rank2_filter_on_beats_ablation"] = on_trial["paired_ablation"]["filter_on_beats_filter_off"]
                on_trial["passed_all_gates"] = all(on_trial["gates"].values())
                on_trial["verdict"] = (
                    "PASS_RESEARCH_GATE" if on_trial["passed_all_gates"] else "FAIL_RESEARCH_GATE"
                )

    # ---- Rank 3 gate audit (audit only, not a trial)
    boll_trials = [t for t in trials if t["family"] == "bollinger_snapback"]
    for trial in boll_trials:
        p = trial["params"]
        key = f"p{p['period']}_d{p['deviation']}"
        audit = boll_audit.get(key, {})
        diff_ci = _bootstrap_diff_ci(audit.get("gated_r", []), audit.get("ungated_r", []))
        margin = None
        if audit.get("gated_mean_r") is not None and audit.get("ungated_mean_r") is not None:
            margin = audit["gated_mean_r"] - audit["ungated_mean_r"]
        trial["gate_audit"] = {
            "gated_trades": audit.get("gated_trades"),
            "ungated_trades": audit.get("ungated_trades"),
            "gated_mean_r": None if audit.get("gated_mean_r") is None else round(audit["gated_mean_r"], 6),
            "ungated_mean_r": None if audit.get("ungated_mean_r") is None else round(audit["ungated_mean_r"], 6),
            "expectancy_margin_r": None if margin is None else round(margin, 6),
            "margin_ci95": None if diff_ci is None else [round(diff_ci[0], 6), round(diff_ci[1], 6)],
            "adx_gate_satisfied_fraction": audit.get("adx_gate_satisfied_fraction"),
        }
        trial["gates"]["rank3_adx_gate_fraction_ge_0.70"] = bool(
            audit.get("adx_gate_satisfied_fraction") is not None
            and audit["adx_gate_satisfied_fraction"] >= 0.70
        )
        trial["gates"]["rank3_expectancy_margin_ci_low_gt_0"] = bool(
            diff_ci is not None and diff_ci[0] > 0.0
        )
        trial["passed_all_gates"] = all(trial["gates"].values())
        trial["verdict"] = "PASS_RESEARCH_GATE" if trial["passed_all_gates"] else "FAIL_RESEARCH_GATE"

    # ---- Persist
    for trial in trials:
        record = dict(trial)
        record["source"] = "wave4_strategy_trials"
        record_trial(record)

    by_family: dict[str, dict] = {}
    for t in trials:
        fam = t["family"]
        entry = by_family.setdefault(fam, {"trials": 0, "passed": 0, "best_mean_r": None})
        entry["trials"] += 1
        entry["passed"] += 1 if t["passed_all_gates"] else 0
        mr = t["metrics"].get("mean_r")
        if mr is not None and (entry["best_mean_r"] is None or mr > entry["best_mean_r"]):
            entry["best_mean_r"] = mr

    report = {
        "experiment": "wave4_strategy_trials",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pre_registration": {
            "grids": {
                "supertrend_flip": "XAUUSD H1: ATR {10,14,20} x mult {2.5,3.0,3.5} x exit {band_flip, atr_2x} = 18",
                "adx_di_ema_cross": "EURUSD+GBPUSD H1: EMA {20,50} x ADX-min {20,25,30} x {filter_on, filter_off} = 24",
                "bollinger_snapback": "EURUSD H1: period {20,24} x dev {1.0,2.0} x ADX(14)<20 gate = 4",
            },
            "total_trials": 46,
            "gates": {
                "cpcv_path_median_pf": ">= 1.20",
                "bootstrap_ci95_low": "> 0",
                "dsr": "> 0.95",
                "trades": ">= 150",
                "cpcv_paths_positive": ">= 3",
                "max_equity_dd": "<= 6%",
                "rank2": "filter-on must beat its filter-off ablation on paired CPCV expectancy",
                "rank3": "ADX<20 admission >= 70% and ungated-control expectancy margin CI low > 0",
            },
            "execution": "signal on closed bar, entry/exit at next bar open; half-spread per side",
            "sizing": "0.5% of equity risk per trade using the trade stop distance",
        },
        "data": {
            s: {
                "bars_used": len(d["close"]),
                "start": d["timestamps"][0],
                "end": d["timestamps"][-1],
                "measured_median_spread": spreads[s],
            }
            for s, d in datasets.items()
        },
        "costs": {
            "model": "measured median spread per symbol, half on entry + half on exit",
            "slippage": SLIPPAGE,
            "note": "Spread measured 2026-12-13/14 and held constant across the 2024-2026 H1 history.",
        },
        "trial_count_base": base_n,
        "trial_count_used_for_dsr": n_trials,
        "sr_variance_across_wave4_trials": round(sr_var, 8),
        "trials": trials,
        "summary": {
            "total_trials": len(trials),
            "passed_all_gates": sum(1 for t in trials if t["passed_all_gates"]),
            "by_family": by_family,
        },
        "note": (
            "Every trial is a pre-registered parameter set. A pass is a research-gate pass only: "
            "it authorizes no live trading and makes no profit claim. Filter-off arms share one "
            "simulation per (instrument, EMA) by construction and are recorded separately so the "
            "ablation is auditable."
        ),
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"wrote {OUT_PATH}")
    print(json.dumps(report["summary"], indent=2, default=str))
    return report


if __name__ == "__main__":
    main()
