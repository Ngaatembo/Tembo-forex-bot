"""Phase A forward-test tracker (Donchian XAU/USD H1, frozen protocol).

Signals are recorded when a completed H1 candle fires, BEFORE the outcome
exists. Entries fill at the next bar's open; exits are the frozen rules
(ATR stop intrabar, opposite-channel close). Outcomes are replayed
deterministically from fetched real candles each cycle — idempotent, so a
restart can never rewrite history. Advisory only: no orders anywhere.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import select

from app.bot_signals import donchian_state
from app.database.models import ForwardSignal
from app.database.session import AsyncSessionLocal

logger = logging.getLogger(__name__)

FAMILY = "donchian_xau_phaseA"
INSTRUMENT = "XAU/USD"
TIMEFRAME = "h1"
ENTRY_CHANNEL = 24
EXIT_CHANNEL = 12
SL_ATR_MULT = 2.5
PHASE_A_RISK_PCT = 0.5


def replay_outcome(signal: dict, candles: list[dict]) -> dict:
    """Pure: given a signal and chronological OHLC dicts, return updated fields.

    candles: [{ts (datetime), o, h, l, c}] completed bars only.
    Deterministic — same inputs always produce the same outcome.
    """
    out = {k: signal.get(k) for k in ("status", "entry_ts", "entry_price", "stop_price", "exit_ts", "exit_price", "exit_reason", "r_multiple")}
    by_ts = {c["ts"]: i for i, c in enumerate(candles)}
    sig_idx = by_ts.get(signal["signal_ts"])
    if sig_idx is None:
        return out
    entry_idx = sig_idx + 1
    if entry_idx >= len(candles):
        out["status"] = "PENDING_ENTRY"
        return out
    atr = signal.get("atr_at_signal") or 0.0
    direction = 1 if signal["direction"] == "BUY" else -1
    entry_px = float(candles[entry_idx]["o"])
    risk_dist = SL_ATR_MULT * float(atr)
    stop_px = entry_px - direction * risk_dist
    out.update(status="OPEN", entry_ts=candles[entry_idx]["ts"], entry_price=entry_px, stop_price=stop_px)
    if risk_dist <= 0:
        return out
    closes = np.array([c["c"] for c in candles]); highs = np.array([c["h"] for c in candles]); lows = np.array([c["l"] for c in candles])
    for i in range(entry_idx, len(candles)):
        stopped = (direction > 0 and lows[i] <= stop_px) or (direction < 0 and highs[i] >= stop_px)
        if stopped:
            exit_px = min(stop_px, candles[i]["o"]) if direction > 0 else max(stop_px, candles[i]["o"])
            if i == entry_idx:
                exit_px = entry_px
            out.update(status="CLOSED_STOP", exit_ts=candles[i]["ts"], exit_price=float(exit_px), exit_reason="ATR_STOP")
            out["r_multiple"] = round(direction * (exit_px - entry_px) / risk_dist - 0.02, 4)  # ~RT cost in R, documented approx
            return out
        if i >= EXIT_CHANNEL and i + 1 < len(candles):
            exit_now = direction > 0 and closes[i] < lows[i - EXIT_CHANNEL:i].min()
            exit_now = exit_now or (direction < 0 and closes[i] > highs[i - EXIT_CHANNEL:i].max())
            if exit_now:
                exit_px = float(candles[i + 1]["o"])
                out.update(status="CLOSED_CHANNEL", exit_ts=candles[i + 1]["ts"], exit_price=exit_px, exit_reason="OPPOSITE_CHANNEL")
                out["r_multiple"] = round(direction * (exit_px - entry_px) / risk_dist - 0.02, 4)
                return out
    return out


def aggregate(signals: list[dict]) -> dict:
    closed = [s for s in signals if s.get("r_multiple") is not None]
    rs = np.array([s["r_multiple"] for s in closed], dtype=float) if closed else np.array([])
    wins = rs[rs > 0]; losses = rs[rs < 0]
    pf = float(wins.sum() / abs(losses.sum())) if losses.size and wins.size else None
    eq, peak, max_dd_r = 1.0, 1.0, 0.0
    for r in rs:
        eq *= (1 + PHASE_A_RISK_PCT / 100.0 * float(r))
        peak = max(peak, eq)
        max_dd_r = max(max_dd_r, (peak - eq) / peak if peak else 0.0)
    regimes = sorted({s["regime_at_signal"] for s in signals if s.get("regime_at_signal")})
    span_days = None
    if signals:
        t0 = min(s["signal_ts"] for s in signals); t1 = max(s["signal_ts"] for s in signals)
        span_days = round((t1 - t0).total_seconds() / 86400, 1)
    return {
        "signals_total": len(signals),
        "closed_trades": int(rs.size),
        "open_trades": int(sum(1 for s in signals if s.get("status") in ("OPEN", "PENDING_ENTRY"))),
        "win_rate_pct": round(float((rs > 0).mean() * 100), 1) if rs.size else None,
        "profit_factor_r": round(pf, 3) if pf else None,
        "sum_r": round(float(rs.sum()), 2) if rs.size else 0.0,
        "compounded_pct_at_phase_a_risk": round((eq - 1) * 100, 2) if rs.size else 0.0,
        "max_drawdown_pct_compounded": round(max_dd_r * 100, 2),
        "regimes_seen": regimes, "span_days": span_days,
    }


async def _fetch_candles_dicts():
    from app.api.routes.bot import _candles

    candles, _price, _src = await _candles(INSTRUMENT, TIMEFRAME)
    return [{"ts": c.timestamp, "o": float(c.open), "h": float(c.high), "l": float(c.low), "c": float(c.close)} for c in candles]


async def update_forward_test() -> dict:
    """Detect new Donchian signals + replay outcomes. Called by the watcher."""
    from app.technical_engine.features import calculate_feature_snapshots

    try:
        dicts = await _fetch_candles_dicts()
    except Exception as exc:
        logger.debug("Forward tracker: no candles (%s)", type(exc).__name__)
        return {"skipped": True}
    if len(dicts) < 250:
        return {"skipped": True, "reason": "warmup"}
    closes = [d["c"] for d in dicts]; highs = [d["h"] for d in dicts]; lows = [d["l"] for d in dicts]
    state = donchian_state(closes, highs, lows, ENTRY_CHANNEL)
    async with AsyncSessionLocal() as db:
        # outcomes first (idempotent replay)
        open_rows = (await db.execute(
            select(ForwardSignal).where(ForwardSignal.family == FAMILY,
                                         ForwardSignal.status.in_(["PENDING_ENTRY", "OPEN"]))
        )).scalars().all()
        for row in open_rows:
            sig = {"signal_ts": row.signal_ts, "direction": row.direction, "atr_at_signal": row.atr_at_signal}
            upd = replay_outcome(sig, dicts)
            for k in ("status", "entry_ts", "entry_price", "stop_price", "exit_ts", "exit_price", "exit_reason", "r_multiple"):
                setattr(row, k, upd.get(k))
        await db.commit()
        # detection: new signal on last completed candle?
        created = False
        if state.get("signal"):
            from app.data_engine.market_data import Candle
            from app.technical_engine.features import calculate_feature_snapshots as _cfs

            sig_ts = dicts[-1]["ts"]
            exists = (await db.execute(
                select(ForwardSignal.id).where(ForwardSignal.family == FAMILY,
                                                ForwardSignal.instrument == INSTRUMENT,
                                                ForwardSignal.signal_ts == sig_ts)
            )).scalar_one_or_none()
            open_exists = (await db.execute(
                select(ForwardSignal.id).where(ForwardSignal.family == FAMILY,
                                                ForwardSignal.status.in_(["PENDING_ENTRY", "OPEN"]))
            )).scalar_one_or_none()
            if exists is None and open_exists is None:
                candles_objs = [Candle(symbol=INSTRUMENT, timeframe=TIMEFRAME, timestamp=d["ts"],
                                       open=d["o"], high=d["h"], low=d["l"], close=d["c"]) for d in dicts]
                snaps = _cfs(candles_objs)
                regime = snaps[-1].regime if snaps else None
                atr = float(snaps[-1].atr_14) if snaps and snaps[-1].atr_14 else None
                db.add(ForwardSignal(
                    family=FAMILY, instrument=INSTRUMENT, timeframe=TIMEFRAME,
                    direction=state["signal"], signal_ts=sig_ts, atr_at_signal=atr,
                    regime_at_signal=regime, status="PENDING_ENTRY",
                ))
                await db.commit()
                created = True
                logger.info("Forward test %s SIGNAL recorded %s at %s", FAMILY, state["signal"], sig_ts)
        rows = (await db.execute(
            select(ForwardSignal).where(ForwardSignal.family == FAMILY).order_by(ForwardSignal.signal_ts)
        )).scalars().all()
        sig_dicts = [{
            "signal_ts": r.signal_ts, "direction": r.direction, "status": r.status,
            "r_multiple": r.r_multiple, "regime_at_signal": r.regime_at_signal,
            "entry_price": r.entry_price, "stop_price": r.stop_price,
            "exit_price": r.exit_price, "exit_reason": r.exit_reason,
            "entry_ts": r.entry_ts.isoformat() if r.entry_ts else None,
            "exit_ts": r.exit_ts.isoformat() if r.exit_ts else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows]
        agg = aggregate([{**s, "signal_ts": s["signal_ts"]} for s in sig_dicts])
        return {"created": created, "aggregate": agg, "signals": sig_dicts[-10:]}
