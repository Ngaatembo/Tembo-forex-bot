"""
Clean-room Wave 4 indicator set.

These are re-implementations of classic, public-domain indicator formulas
(Wilder 1978 for SuperTrend and ADX/DI; Bollinger 1980s; EMA smoothing),
written from the published formulas only. No EA31337 / MetaQuotes sample
code is used (see research_notes/Paid EA success patterns/wave2_ea31337_logic.md,
license section).

Conventions (shared with the rest of Tembo's research code):
- Every function is a pure function of ordered numeric sequences and
  returns a list of the same length; entries where the window is not
  complete are None (never fabricated).
- Wilder's smoothing (ATR, ADX/DI) uses alpha = 1 / period and is seeded
  with the simple mean of the first `period` values; the plain EMA uses
  alpha = 2 / (period + 1).
"""

from __future__ import annotations

import math


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def calculate_ema(values: list[float], period: int) -> list[float | None]:
    """Wilder EMA (alpha = 2/(period+1)), trailing.

    Returns None until the seed window (first `period` values) is complete.
    """
    n = len(values)
    _require(period > 0, "period must be positive")
    if n < period:
        return [None] * n
    alpha = 2.0 / (period + 1.0)
    seed = sum(values[:period]) / period
    out: list[float | None] = [None] * n
    out[period - 1] = seed
    e = seed
    for i in range(period, n):
        e = alpha * (values[i] - e) + e
        out[i] = e
    return out


def calculate_atr(highs: list[float], lows: list[float], closes: list[float], period: int) -> list[float | None]:
    """Wilder Average True Range, trailing (alpha = 1/period)."""
    n = len(highs)
    _require(period > 0, "period must be positive")
    if n < 3 or len(highs) != len(lows) or len(lows) != len(closes):
        raise ValueError("highs, lows, closes must be equal-length sequences")
    tr = [0.0] * n
    for i in range(1, n):
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
    out: list[float | None] = [None] * n
    if n < period:
        return out
    alpha = 1.0 / period
    seed = sum(tr[:period]) / period
    e = seed
    out[period - 1] = e
    for i in range(period, n):
        e = alpha * (tr[i] - e) + e
        out[i] = e
    return out


def _wilder_smooth(values: list[float | None], period: int) -> list[float | None]:
    """Wilder smoothing (alpha = 1/period) over the non-None values of
    `values`; results are aligned to the original indices. None until
    `period` valid values have been seen."""
    n = len(values)
    out: list[float | None] = [None] * n
    valid_idx = [i for i, v in enumerate(values) if v is not None]
    if len(valid_idx) < period:
        return out
    alpha = 1.0 / period
    seed = sum(values[valid_idx[k]] for k in range(period)) / period
    e = seed
    out[valid_idx[period - 1]] = e
    for k in range(period, len(valid_idx)):
        i = valid_idx[k]
        e = alpha * (values[i] - e) + e
        out[i] = e
    return out


def calculate_adx_di(closes: list[float], highs: list[float], lows: list[float], period: int) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Wilder ADX / +DI / -DI.

    ADX = Wilder smoothing of +DI/-DI directional movement, ADX+ and
    ADX- are smoothed versions of +DM/-DM. Returns (adx, plus_di, minus_di).
    """
    n = len(closes)
    if n < 3 or len(closes) != len(highs) or len(highs) != len(lows):
        raise ValueError("closes, highs, lows must be equal-length sequences")
    if period <= 0:
        raise ValueError("period must be positive")
    adx: list[float | None] = [None] * n
    plus_di: list[float | None] = [None] * n
    minus_di: list[float | None] = [None] * n
    if n < period + 1:
        return adx, plus_di, minus_di

    # Wilder directional movement: only the larger of the up/down moves counts,
    # and it can never be negative.
    tr: list[float | None] = [None] * n
    plus_dm: list[float | None] = [None] * n
    minus_dm: list[float | None] = [None] * n
    for i in range(1, n):
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        up_move = highs[i] - highs[i - 1]
        down_move = lows[i - 1] - lows[i]
        plus_dm[i] = up_move if (up_move > down_move and up_move > 0) else 0.0
        minus_dm[i] = down_move if (down_move > up_move and down_move > 0) else 0.0

    tr_smooth = _wilder_smooth(tr, period)
    plus_smooth = _wilder_smooth(plus_dm, period)
    minus_smooth = _wilder_smooth(minus_dm, period)
    for i in range(n):
        t = tr_smooth[i]
        p = plus_smooth[i]
        m = minus_smooth[i]
        if t is not None and t > 0 and p is not None and m is not None:
            plus_di[i] = 100.0 * p / t
            minus_di[i] = 100.0 * m / t

    dx = [None] * n
    for i in range(n):
        p = plus_di[i]
        m = minus_di[i]
        if p is not None and m is not None:
            denom = p + m
            if denom > 0:
                dx[i] = 100.0 * abs(p - m) / denom
    adx = _wilder_smooth(dx, period)
    return adx, plus_di, minus_di


def calculate_supertrend(closes: list[float], highs: list[float], lows: list[float], atr: list[float | None], period: int, mult: float) -> tuple[list[float | None], list[float | None]]:
    """Classic SuperTrend final bands (ATR band on the candle midpoint).

    basicUpper = hl2 + mult*atr ; basicLower = hl2 - mult*atr. The final
    upper band only moves down (or resets when the prior close was above it)
    and the final lower band only moves up (or resets when the prior close was
    below it), which is the classic flip behaviour. Returns (upper, lower)
    with upper >= price-side resistance and lower <= price-side support;
    None before the first complete period.
    """
    n = len(highs)
    _require(period > 0, "period must be positive")
    _require(mult > 0, "mult must be positive")
    if len(closes) != n or len(lows) != n:
        raise ValueError("closes, highs, lows must be equal-length sequences")
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    prev_upper: float | None = None
    prev_lower: float | None = None
    for t in range(n):
        if t < 1 or t < period - 1 or atr[t] is None:
            continue
        hl2 = (highs[t] + lows[t]) / 2.0
        basic_upper = hl2 + mult * atr[t]
        basic_lower = hl2 - mult * atr[t]
        prev_close = closes[t - 1]
        if prev_upper is None or prev_lower is None:
            final_upper = basic_upper
            final_lower = basic_lower
        else:
            final_upper = (
                basic_upper
                if (basic_upper < prev_upper or prev_close > prev_upper)
                else prev_upper
            )
            final_lower = (
                basic_lower
                if (basic_lower > prev_lower or prev_close < prev_lower)
                else prev_lower
            )
        upper[t] = final_upper
        lower[t] = final_lower
        prev_upper = final_upper
        prev_lower = final_lower
    return upper, lower


def calculate_bollinger(closes: list[float], period: int, dev: float) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """Bollinger Bands: mid = SMA(closes, period); upper/lower = mid ± dev*stdev.

    The stdev is the population stdev of the last `period` closes.
    Returns (mid, upper, lower); None before the first complete period.
    """
    n = len(closes)
    _require(period > 0, "period must be positive")
    _require(dev >= 0, "dev must be >= 0")
    mid: list[float | None] = [None] * n
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    for t in range(period - 1, n):
        window = closes[t - period + 1 : t + 1]
        m = sum(window) / period
        var = sum((x - m) ** 2 for x in window) / period
        s = math.sqrt(var)
        mid[t] = m
        upper[t] = m + dev * s
        lower[t] = m - dev * s
    return mid, upper, lower
