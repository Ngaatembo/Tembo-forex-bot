"""Bot briefing strategy-state helpers (pure, offline)."""

import numpy as np

from app.bot_signals import donchian_state, session_state


def _series(price_path):
    closes = np.array(price_path, dtype=float)
    return closes, closes + 0.001, closes - 0.001


def test_donchian_long_signal_after_breakout_above_ema():
    # 260 flat bars then breakout closes above prior high and EMA200
    path = [1.1000] * 260 + [1.1005, 1.1010, 1.1020]
    c, h, l = _series(path)
    st = donchian_state(c, h, l)
    assert st["signal"] == "BUY" and st["state"] == "LONG_SIGNAL"


def test_donchian_inside_channel_no_signal():
    path = [1.1000 + 0.0001 * (i % 7) for i in range(300)]
    c, h, l = _series(path)
    st = donchian_state(c, h, l)
    assert st["signal"] is None


def test_session_state_range_and_fire():
    dates = ["2026-12-14"] * 12
    hours = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
    highs = [150.0] * 5 + [151.0] * 7
    lows = [149.0] * 5 + [150.2] * 7
    closes = [149.5] * 5 + [150.5] * 6 + [151.5]
    st = session_state(hours, dates, highs, lows, closes)
    assert st["range_high"] == 150.0 and st["signal"] == "BUY"
