"""Phase 1 exit-policy tests (pure functions, no broker/network)."""

from datetime import datetime, timezone

from app.exit_policy import (
    donchian_ratchet_sl,
    donchian_state,
    policy_for_magic,
    session_chandelier_sl,
    session_entry_allowed,
    session_flatten_due,
)


def _bars(n=300, last_close=100.0, drift=0.0):
    bars = []
    price = 100.0
    for i in range(n):
        price += drift
        bars.append((price + 1.0, price - 1.0, price))
    # final bar with the requested close inside its range
    h, l, _ = bars[-1]
    bars[-1] = (max(h, last_close), min(l, last_close), last_close)
    return bars


def test_policy_for_magic():
    assert policy_for_magic(20261221) == "donchian"
    assert policy_for_magic(20261222) == "session"
    assert policy_for_magic(20261214) is None
    assert policy_for_magic(None) is None


def test_donchian_no_exit_inside_channel():
    bars = _bars(last_close=100.0)
    st = donchian_state("BUY", bars)
    assert st["exit"] is False


def test_donchian_long_exit_on_close_below_prior12_low():
    bars = _bars(last_close=90.0)  # below every prior low (~99)
    st = donchian_state("BUY", bars)
    assert st["exit"] is True


def test_donchian_short_exit_on_close_above_prior12_high():
    bars = _bars(last_close=110.0)
    st = donchian_state("SELL", bars)
    assert st["exit"] is True


def test_donchian_reverse_requires_opposite_entry_signal():
    # Falling series: last close below prior-24 low and below EMA200.
    bars = []
    price = 200.0
    for _ in range(300):
        price -= 0.3
        bars.append((price + 1.0, price - 1.0, price))
    bars[-1] = (bars[-1][0], bars[-1][1] - 5.0, bars[-1][1] - 5.0)
    st = donchian_state("BUY", bars)
    assert st["exit"] is True
    assert st["reverse"] is True


def test_donchian_ratchet_only_on_real_improvement():
    bars = _bars(last_close=120.0)
    # channel low12 ~119 area; candidate = low - 0.35*atr
    atr = 2.0
    # current SL far below candidate -> ratchet fires
    assert donchian_ratchet_sl("BUY", bars, atr, current_sl=50.0) is not None
    # current SL already above candidate -> no move
    assert donchian_ratchet_sl("BUY", bars, atr, current_sl=500.0) is None
    assert donchian_ratchet_sl("BUY", bars, None, current_sl=50.0) is None
    assert donchian_ratchet_sl("BUY", bars[:5], atr, current_sl=50.0) is None


def test_session_chandelier_from_best_close():
    closes = [100.0, 110.0, 105.0]  # best 110
    cand = session_chandelier_sl("BUY", closes, atr=2.0, current_sl=90.0)
    assert cand == 110.0 - 3.0 * 2.0
    # already tighter -> None
    assert session_chandelier_sl("BUY", closes, atr=2.0, current_sl=200.0) is None
    cand_s = session_chandelier_sl("SELL", [100.0, 90.0, 95.0], atr=2.0, current_sl=120.0)
    assert cand_s == 90.0 + 3.0 * 2.0


def test_session_entry_window_and_monday():
    tue_8 = datetime(2026, 12, 15, 8, 0, tzinfo=timezone.utc)  # Tuesday
    mon_8 = datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc)  # Monday
    tue_13 = datetime(2026, 12, 15, 13, 0, tzinfo=timezone.utc)
    tue_6 = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
    assert session_entry_allowed(tue_8) is True
    assert session_entry_allowed(mon_8) is False
    assert session_entry_allowed(tue_13) is False
    assert session_entry_allowed(tue_6) is False


def test_session_flatten_from_19utc():
    assert session_flatten_due(datetime(2026, 12, 15, 18, 59, tzinfo=timezone.utc)) is False
    assert session_flatten_due(datetime(2026, 12, 15, 19, 0, tzinfo=timezone.utc)) is True
    assert session_flatten_due(datetime(2026, 12, 15, 23, 30, tzinfo=timezone.utc)) is True
