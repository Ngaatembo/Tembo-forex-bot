"""Pure strategy-state helpers for the Bot Briefing (no I/O).

Clean-room implementations of the classic logics retested in Step 2
(run_mt5_logic_retest.py): Donchian 24/12 breakout with EMA200 trend
filter, and the Asian-session range breakout. All inputs must be
COMPLETED candles in chronological order; state is evaluated on the
last completed bar only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def donchian_state(closes, highs, lows, entry_channel: int = 24, ema_period: int = 200) -> dict:
    closes = np.asarray(closes, dtype=float)
    highs = np.asarray(highs, dtype=float)
    lows = np.asarray(lows, dtype=float)
    if len(closes) <= max(entry_channel, ema_period):
        return {"state": "WARMUP", "signal": None, "detail": "Not enough completed candles for Donchian + EMA200."}
    prior_hi = float(highs[-1 - entry_channel:-1].max())
    prior_lo = float(lows[-1 - entry_channel:-1].min())
    ema = float(pd.Series(closes).ewm(span=ema_period, adjust=False).mean().iloc[-1])
    last = float(closes[-1])
    long_break = last > prior_hi
    short_break = last < prior_lo
    if long_break and last > ema:
        state, signal = "LONG_SIGNAL", "BUY"
    elif short_break and last < ema:
        state, signal = "SHORT_SIGNAL", "SELL"
    elif long_break or short_break:
        state, signal = "BREAKOUT_BLOCKED_BY_EMA200", None
    else:
        state, signal = "INSIDE_CHANNEL", None
    return {
        "state": state, "signal": signal,
        "prior_channel_high": prior_hi, "prior_channel_low": prior_lo,
        "ema200": round(ema, 6), "last_close": last,
        "distance_to_high_pct": round((prior_hi - last) / last * 100, 3) if last else None,
        "distance_to_low_pct": round((last - prior_lo) / last * 100, 3) if last else None,
    }


def aggregate_heat(existing_risks: list[float], new_risk_pct: float, cap_pct: float = 2.0) -> dict:
    """Portfolio heat cap (Phase A): sum of open companion-plan risks + new risk."""
    existing = round(float(sum(existing_risks or [])), 3)
    total = round(existing + float(new_risk_pct), 3)
    return {"existing_pct": existing, "new_pct": float(new_risk_pct), "total_pct": total,
            "cap_pct": cap_pct, "exceeded": total > cap_pct}


def spread_too_wide(spread: float | None, atr: float | None, threshold: float = 0.25) -> bool:
    """Spread veto: live spread wider than 25% of ATR means costs eat the edge."""
    if spread is None or atr is None or atr <= 0:
        return False
    return float(spread) > threshold * float(atr)


def vol_scaled_risk(risk_pct: float, atr: float | None, atr_median_100: float | None) -> dict:
    """Conditional DOWN-ONLY vol scaler (wave-2 spec): cut risk only when
    current ATR exceeds 1.25x its 100-bar median; floor 0.5x; never lever up
    (ATR stops already scale ~1/sigma, so full vol-targeting adds nothing)."""
    if not atr or not atr_median_100 or atr_median_100 <= 0:
        return {"applied_risk_pct": float(risk_pct), "vol_ratio": None, "scale": 1.0}
    ratio = float(atr) / float(atr_median_100)
    scale = 1.0
    if ratio > 1.25:
        scale = max(0.5, 1.25 / ratio)
    return {"applied_risk_pct": round(float(risk_pct) * scale, 4), "vol_ratio": round(ratio, 3), "scale": round(scale, 3)}


def mt5_guard_issues(positions: list[dict], open_plans: list[dict]) -> list[dict]:
    """Guardrail check for live MT5 positions (pure).

    Catches the 'small things' that hurt accounts: a position with NO
    stop-loss, and a position that has no matching companion plan (so
    Tembo is not guiding it). Matching = same instrument + direction.
    """
    issues: list[dict] = []
    for p in positions or []:
        found: list[str] = []
        if not p.get("stop_loss"):
            found.append("NO_STOP_LOSS")
        if not p.get("take_profit"):
            found.append("NO_TAKE_PROFIT")
        sym = p.get("symbol", "")
        pdir = p.get("type", "")
        matched = any(
            plan.get("instrument", "").replace("/", "") == sym and plan.get("direction") == pdir
            for plan in open_plans
        )
        if not matched:
            found.append("NO_COMPANION_PLAN")
        if found:
            issues.append({**p, "issues": found})
    return issues


def session_state(hours, dates, highs, lows, closes, range_start: int = 2, range_end: int = 7) -> dict:
    """Today's Asian-range state from completed bars (UTC hours)."""
    hours = np.asarray(hours); highs = np.asarray(highs, dtype=float)
    lows = np.asarray(lows, dtype=float); closes = np.asarray(closes, dtype=float)
    if len(closes) == 0:
        return {"state": "NO_DATA"}
    today = dates[-1]
    mask_today = np.array([d == today for d in dates])
    in_range = mask_today & (hours >= range_start) & (hours < range_end)
    if in_range.sum() < 3:
        return {"state": "RANGE_BUILDING", "bars_in_range": int(in_range.sum())}
    r_hi, r_lo = float(highs[in_range].max()), float(lows[in_range].min())
    last = float(closes[-1])
    fired = None
    if last > r_hi:
        fired = "BUY"
    elif last < r_lo:
        fired = "SELL"
    return {
        "state": "FIRED_BUY" if fired == "BUY" else "FIRED_SELL" if fired == "SELL" else "RANGE_INTACT",
        "signal": fired, "range_high": r_hi, "range_low": r_lo,
        "range_width": round(r_hi - r_lo, 6), "last_close": last,
        "bars_in_range": int(in_range.sum()),
    }
