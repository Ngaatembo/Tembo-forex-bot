"""Phase A forward tracker: deterministic outcome replay (pure)."""

from datetime import datetime, timedelta, timezone

from app.forward_tracker import aggregate, replay_outcome

T0 = datetime(2026, 12, 14, tzinfo=timezone.utc)


def _candles(n=40, start=3700.0, step=0.0):
    return [{"ts": T0 + timedelta(hours=i), "o": start + step * i, "h": start + step * i + 1,
             "l": start + step * i - 1, "c": start + step * i} for i in range(n)]


def test_replay_pending_without_next_bar():
    candles = _candles(10)
    sig = {"signal_ts": candles[-1]["ts"], "direction": "BUY", "atr_at_signal": 10.0}
    out = replay_outcome(sig, candles)
    assert out["status"] == "PENDING_ENTRY"


def test_replay_atr_stop_exit():
    candles = _candles(30)
    candles[5] = {**candles[5], "l": candles[5]["c"] - 100}  # crash bar hits stop
    sig = {"signal_ts": candles[0]["ts"], "direction": "BUY", "atr_at_signal": 10.0}
    out = replay_outcome(sig, candles)
    assert out["status"] == "CLOSED_STOP" and out["r_multiple"] < -0.9


def test_aggregate_metrics():
    sigs = [
        {"r_multiple": 2.0, "status": "CLOSED_CHANNEL", "regime_at_signal": "TRENDING_UP", "signal_ts": T0},
        {"r_multiple": -1.0, "status": "CLOSED_STOP", "regime_at_signal": "RANGING", "signal_ts": T0 + timedelta(days=30)},
    ]
    agg = aggregate(sigs)
    assert agg["closed_trades"] == 2 and agg["profit_factor_r"] == 2.0 and agg["sum_r"] == 1.0
    assert set(agg["regimes_seen"]) == {"TRENDING_UP", "RANGING"}
