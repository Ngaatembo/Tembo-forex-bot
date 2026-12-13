"""Bot briefing strategy-state helpers (pure, offline)."""

import numpy as np

from app.bot_signals import aggregate_heat, donchian_state, mt5_guard_issues, session_state, spread_too_wide, vol_scaled_risk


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


def test_mt5_guard_catches_accidental_trade_without_sl_or_plan():
    positions = [{"ticket": 1, "symbol": "USDJPY", "type": "BUY", "stop_loss": 0.0, "take_profit": 0.0}]
    issues = mt5_guard_issues(positions, [])
    assert issues and issues[0]["issues"] == ["NO_STOP_LOSS", "NO_TAKE_PROFIT", "NO_COMPANION_PLAN"]
    planned = mt5_guard_issues(
        [{"ticket": 2, "symbol": "XAUUSD", "type": "BUY", "stop_loss": 3700.0, "take_profit": 3800.0}],
        [{"instrument": "XAU/USD", "direction": "BUY"}],
    )
    assert planned == []


def test_heat_cap_and_spread_veto():
    assert aggregate_heat([0.5, 1.0], 0.5)["exceeded"] is False  # total 2.0 == cap
    assert aggregate_heat([1.0, 1.0], 0.5)["exceeded"] is True
    assert spread_too_wide(6.0, 20.0) is True   # 30% of ATR
    assert spread_too_wide(2.0, 20.0) is False
    assert spread_too_wide(None, 20.0) is False


def test_vol_scaler_down_only():
    # ATR double its median -> scale floored at 0.5, never above requested
    assert vol_scaled_risk(1.0, 40.0, 20.0)["applied_risk_pct"] == 0.625
    assert vol_scaled_risk(1.0, 10.0, 20.0)["applied_risk_pct"] == 1.0  # low vol: unchanged, never lever up
    assert vol_scaled_risk(1.0, None, None)["applied_risk_pct"] == 1.0


def test_session_state_range_and_fire():
    dates = ["2026-12-14"] * 12
    hours = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13]
    highs = [150.0] * 5 + [151.0] * 7
    lows = [149.0] * 5 + [150.2] * 7
    closes = [149.5] * 5 + [150.5] * 6 + [151.5]
    st = session_state(hours, dates, highs, lows, closes)
    assert st["range_high"] == 150.0 and st["signal"] == "BUY"
