"""Phase 2 risk guards — pure decision functions (no I/O).

Equity-based halts (prop-firm style: floating P/L counts), a USD-bucket
exposure cap, a consecutive-loss pause, and the NFP release window.
The auto-trader supplies persisted start-of-day equity / high-water-mark
values from the risk_state table; these helpers stay deterministic.
"""

from __future__ import annotations

from datetime import datetime, timedelta

DAILY_EQUITY_LIMIT_PCT = 2.0   # flatten + halt for the server day
WEEKLY_EQUITY_LIMIT_PCT = 3.0  # (realized weekly halt already exists; kept aligned)
HWM_DRAWDOWN_PCT = 8.0         # manual restart required
USD_BUCKET_CAP_PCT = 1.5       # total open bot risk across USD-quoted pairs
MAX_BOT_POSITIONS = 3
LOSS_PAUSE_AFTER = 3
LOSS_PAUSE_HOURS = 24


def server_day_key(now_utc: datetime, offset_seconds: int) -> str:
    """Broker-server calendar day (YYYY-MM-DD) for a UTC instant."""
    return (now_utc + timedelta(seconds=int(offset_seconds))).date().isoformat()


def equity_breach(equity_now: float, reference: float, limit_pct: float) -> bool:
    """True when equity has fallen at least limit_pct below reference."""
    if not reference or reference <= 0:
        return False
    return equity_now <= reference * (1.0 - float(limit_pct) / 100.0)


def bucket_breach(existing_risk_usd: float, new_risk_usd: float, equity: float,
                  cap_pct: float = USD_BUCKET_CAP_PCT) -> bool:
    if not equity or equity <= 0:
        return False
    return (float(existing_risk_usd) + float(new_risk_usd)) > equity * (float(cap_pct) / 100.0)


def position_nets(deals: list[dict], bot_ids: set[int]) -> list[tuple[int, float]]:
    """Net P/L per bot position from exit deals, chronological by last exit.

    Partials and the final remainder sum into one net per position_id.
    Returns [(last_exit_ts, net_pnl_usd), ...] sorted by last exit time.
    """
    nets: dict[int, tuple[int, float]] = {}
    for d in deals:
        pid = d.get("position_id")
        if not pid or int(pid) not in bot_ids:
            continue
        is_exit = d.get("is_exit")
        if is_exit is None:
            is_exit = int(d.get("entry") or 0) in (1, 2, 3)
        if not is_exit:
            continue
        ts = int(d.get("time") or 0)
        prev_ts, prev_net = nets.get(int(pid), (0, 0.0))
        nets[int(pid)] = (max(prev_ts, ts), prev_net + float(d.get("pnl") or 0))
    return sorted(nets.values(), key=lambda x: x[0])


def consecutive_losses(nets: list[float]) -> int:
    streak = 0
    for n in reversed(nets):
        if n < 0:
            streak += 1
        else:
            break
    return streak


def pause_active(streak: int, last_loss_ts: int, now_ts: int) -> bool:
    if streak < LOSS_PAUSE_AFTER or not last_loss_ts:
        return False
    return (now_ts - int(last_loss_ts)) < LOSS_PAUSE_HOURS * 3600


def entry_window_allows(now_utc: datetime, start_hour: int, end_hour: int) -> bool:
    """Owner-set entry window in UTC [start, end). (0, 24) means all day.
    Same-day windows only (start < end); anything else is treated open."""
    try:
        start = int(start_hour)
        end = int(end_hour)
    except (TypeError, ValueError):
        return True
    if start >= end:
        return True
    return start <= now_utc.hour < end


def nfp_window_reason(now_utc: datetime) -> str | None:
    """US Non-Farm Payrolls: first Friday of the month, release 12:30 UTC
    (summer, 08:30 ET) or 13:30 UTC (winter). Window 12:15-14:15 UTC
    covers both DST cases without inventing a specific CPI schedule."""
    if now_utc.weekday() != 4:  # Friday
        return None
    if now_utc.day > 7:  # not the first Friday
        return None
    mins = now_utc.hour * 60 + now_utc.minute
    if 12 * 60 + 15 <= mins < 14 * 60 + 15:
        return "US NFP release window (first Friday)"
    return None
