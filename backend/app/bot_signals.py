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
