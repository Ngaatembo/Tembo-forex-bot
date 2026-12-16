"""Phase 1 exit policies — live exits must equal the validated exits.

Pure functions over completed H1 candles (tuples of (high, low, close) in
chronological order, plus timestamps where needed). No I/O, no broker
access: the auto-trader executes whatever these functions decide.

Validated sources:
  * Donchian (XAU/USD): scripts/run_mt5_logic_retest.py simulate_donchian —
    entry on 24-bar breakout + EMA200 filter, 2.5xATR intrabar stop, NO
    take-profit, exit at next open when a close breaks the opposite
    12-bar channel (reverse instead if the opposite entry also fires).
  * Session (USD/JPY v3turbo): simulate_session(range_start=2, buffer=0,
    sl_atr=1.25, trail_atr=3.0, skip_monday=True) — chandelier trail from
    the best close, entries 07:00-12:00 UTC, force-close triggered by the
    18:00 bar (executed at the 19:00 open in the backtest).
"""

from __future__ import annotations

from datetime import datetime

DONCHIAN_ENTRY_LOOKBACK = 24
DONCHIAN_EXIT_LOOKBACK = 12
EMA_PERIOD = 200
# Broker-SL ratchet: channel extreme buffered outward by this many ATR,
# moved only when it improves the live stop by at least the minimum.
RATCHET_BUFFER_ATR = 0.35
RATCHET_MIN_IMPROVE_ATR = 0.1

SESSION_TRAIL_ATR = 3.0
SESSION_ENTRY_START_HOUR = 7
SESSION_ENTRY_END_HOUR = 12  # exclusive
SESSION_FLATTEN_HOUR = 19  # 18:00 bar close -> executed at 19:00 open in backtest


def policy_for_magic(magic: int | None) -> str | None:
    if magic == 20261221:
        return "donchian"
    if magic == 20261222:
        return "session"
    return None


def _ema_last(closes: list[float], span: int = EMA_PERIOD) -> float | None:
    if len(closes) < span:
        return None
    alpha = 2.0 / (span + 1.0)
    ema = closes[0]
    for c in closes[1:]:
        ema = alpha * c + (1.0 - alpha) * ema
    return ema


def donchian_state(direction: str, bars: list[tuple[float, float, float]]) -> dict:
    """bars = [(high, low, close), ...] completed, chronological.

    Returns exit/reverse flags for an open position in `direction`
    ("BUY"/"SELL") plus the prior 12-bar channel extremes.
    """
    out = {"exit": False, "reverse": False, "channel_high": None, "channel_low": None}
    if len(bars) < DONCHIAN_EXIT_LOOKBACK + 1:
        return out
    highs = [b[0] for b in bars]
    lows = [b[1] for b in bars]
    closes = [b[2] for b in bars]
    prior_hi12 = max(highs[-13:-1])
    prior_lo12 = min(lows[-13:-1])
    out["channel_high"] = prior_hi12
    out["channel_low"] = prior_lo12
    last = closes[-1]
    ema = _ema_last(closes)
    if direction == "BUY":
        out["exit"] = last < prior_lo12
        if out["exit"] and len(bars) > DONCHIAN_ENTRY_LOOKBACK and ema is not None:
            prior_lo24 = min(lows[-25:-1])
            out["reverse"] = last < prior_lo24 and last < ema
    elif direction == "SELL":
        out["exit"] = last > prior_hi12
        if out["exit"] and len(bars) > DONCHIAN_ENTRY_LOOKBACK and ema is not None:
            prior_hi24 = max(highs[-25:-1])
            out["reverse"] = last > prior_hi24 and last > ema
    return out


def donchian_ratchet_sl(
    direction: str,
    bars: list[tuple[float, float, float]],
    atr: float | None,
    current_sl: float,
) -> float | None:
    """Broker-SL candidate ratcheted toward the opposite channel extreme
    (buffered outward). Returns None unless it improves the live stop by
    at least RATCHET_MIN_IMPROVE_ATR — bounds offline give-back without
    tightening on noise."""
    if not atr or atr <= 0 or len(bars) < DONCHIAN_EXIT_LOOKBACK + 1:
        return None
    prior_hi12 = max(b[0] for b in bars[-13:-1])
    prior_lo12 = min(b[1] for b in bars[-13:-1])
    min_improve = RATCHET_MIN_IMPROVE_ATR * atr
    if direction == "BUY":
        candidate = prior_lo12 - RATCHET_BUFFER_ATR * atr
        if current_sl == 0 or candidate > current_sl + min_improve:
            return candidate
    else:
        candidate = prior_hi12 + RATCHET_BUFFER_ATR * atr
        if current_sl == 0 or candidate < current_sl - min_improve:
            return candidate
    return None


def session_chandelier_sl(
    direction: str,
    closes_since_entry: list[float],
    atr: float | None,
    current_sl: float,
) -> float | None:
    """3xATR chandelier from the best close since entry (validated rule:
    trail from best close, ratcheted at each bar close)."""
    if not atr or atr <= 0 or not closes_since_entry:
        return None
    if direction == "BUY":
        candidate = max(closes_since_entry) - SESSION_TRAIL_ATR * atr
        if current_sl == 0 or candidate > current_sl:
            return candidate
    else:
        candidate = min(closes_since_entry) + SESSION_TRAIL_ATR * atr
        if current_sl == 0 or candidate < current_sl:
            return candidate
    return None


def session_entry_allowed(now: datetime) -> bool:
    """Entries 07:00-12:00 UTC, never on Mondays (validated v3turbo)."""
    if now.weekday() == 0:  # Monday (UTC)
        return False
    return SESSION_ENTRY_START_HOUR <= now.hour < SESSION_ENTRY_END_HOUR


def session_flatten_due(now: datetime) -> bool:
    """Backtest: exit triggered by the 18:00 bar, filled at the 19:00 open.
    Live equivalent: flatten from 19:00 UTC."""
    return now.hour >= SESSION_FLATTEN_HOUR
