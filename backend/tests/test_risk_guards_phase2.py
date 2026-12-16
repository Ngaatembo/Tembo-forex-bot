"""Phase 2 risk-guard tests (pure functions only)."""

from datetime import datetime, timezone

from app.risk_guards import (
    bucket_breach,
    consecutive_losses,
    entry_window_allows,
    equity_breach,
    nfp_window_reason,
    pause_active,
    position_nets,
    server_day_key,
)


def test_server_day_key_uses_broker_offset():
    # 23:30 UTC Dec 15 is already Dec 16 at UTC+2 (broker server day).
    now = datetime(2026, 12, 15, 23, 30, tzinfo=timezone.utc)
    assert server_day_key(now, 7200) == "2026-12-16"
    now2 = datetime(2026, 12, 15, 21, 30, tzinfo=timezone.utc)
    assert server_day_key(now2, 7200) == "2026-12-15"
    assert server_day_key(now, 0) == "2026-12-15"


def test_equity_breach_at_limit():
    assert equity_breach(980.0, 1000.0, 2.0) is True   # exactly -2%
    assert equity_breach(981.0, 1000.0, 2.0) is False
    assert equity_breach(900.0, 1000.0, 8.0) is True   # HWM -8% (allow small float)
    assert equity_breach(1000.0, 0.0, 2.0) is False    # no reference -> no breach


def test_consecutive_losses():
    assert consecutive_losses([1.0, -1.0, -2.0, -3.0]) == 3
    assert consecutive_losses([-1.0, -2.0, 5.0]) == 0
    assert consecutive_losses([]) == 0
    assert consecutive_losses([-0.01]) == 1


def _deal(pid, ts, pnl, entry=1):
    return {"position_id": pid, "time": ts, "pnl": pnl, "entry": entry, "is_exit": entry == 1}


def test_position_nets_groups_partials_and_orders_chronologically():
    deals = [
        _deal(1, 100, 5.0),          # partial bank
        _deal(1, 200, -8.0),         # remainder stopped -> net -3 (loss)
        _deal(2, 300, 4.0),          # win
        _deal(3, 400, -1.0),         # manual/other position, not bot
        _deal(2, 250, 0.0, entry=0), # entry deal ignored
    ]
    nets = position_nets(deals, bot_ids={1, 2})
    # chronological by last exit: pos1 (ts200, -3) then pos2 (ts300, +4)
    assert nets == [(200, -3.0), (300, 4.0)]
    assert consecutive_losses([n for _, n in nets]) == 0


def test_pause_active_window():
    # 3 losses, last 1h ago -> paused; last 25h ago -> resumed
    assert pause_active(3, 10_000, 10_000 + 3600) is True
    assert pause_active(3, 10_000, 10_000 + 25 * 3600) is False
    assert pause_active(2, 10_000, 10_000 + 60) is False


def test_nfp_first_friday_window():
    # Dec 2026: first Friday is Dec 4. NFP typically 13:30 UTC (winter).
    fri_13 = datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc)
    fri_10 = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    second_fri_13 = datetime(2026, 12, 11, 13, 0, tzinfo=timezone.utc)
    assert nfp_window_reason(fri_13) is not None
    assert nfp_window_reason(fri_10) is None
    assert nfp_window_reason(second_fri_13) is None


def test_entry_window_allows():
    at = lambda h: datetime(2026, 12, 15, h, 30, tzinfo=timezone.utc)
    assert entry_window_allows(at(8), 7, 19) is True
    assert entry_window_allows(at(7), 7, 19) is True   # start inclusive
    assert entry_window_allows(at(19), 7, 19) is False  # end exclusive
    assert entry_window_allows(at(6), 7, 19) is False
    assert entry_window_allows(at(3), 0, 24) is True   # all day default
    assert entry_window_allows(at(3), 19, 7) is True   # invalid window -> open


def test_bucket_breach():
    # equity 3000, cap 1.5% = $45; existing $30 + new $16 = $46 -> breach
    assert bucket_breach(30.0, 16.0, 3000.0) is True
    assert bucket_breach(30.0, 14.0, 3000.0) is False
    assert bucket_breach(0.0, 10.0, 0.0) is False  # unknown equity -> no breach claim
