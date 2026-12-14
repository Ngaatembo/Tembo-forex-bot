"""Bot Briefing: one controlled-decision view aggregating everything Tembo knows.

Live MT5/Deriv data -> market analysis (regime/RSI/ATR) -> strategy states
(Donchian, Session, SMA) -> macro gate -> risk plan sized from the REAL MT5
account equity (when connected) -> open companion plan guidance.

Controlled means: a SIGNAL_READY decision still requires the human to place
the trade in MT5. This route can never place/modify/close an order.
"""

from datetime import timedelta

import httpx
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.bot_signals import donchian_state, mt5_guard_issues, session_state
from app.core.config import get_settings
from app.database.models import ForwardSignal, TradeCompanionPlan
from app.database.session import AsyncSessionLocal

router = APIRouter(prefix="/bot", tags=["bot-briefing"])

INSTRUMENTS = ("EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD")
_TF_DELTA = {"m5": timedelta(minutes=5), "m15": timedelta(minutes=15), "h1": timedelta(hours=1),
             "h4": timedelta(hours=4), "d1": timedelta(days=1)}


async def _candles(instrument: str, timeframe: str):
    """Prefer the MT5 bridge provider (user's broker feed) when configured;
    fall back to the configured Tembo provider (Deriv). Completed bars only."""
    from datetime import datetime, timezone

    from app.data_engine.market_data import get_market_data_provider
    from app.data_engine.normalizer import normalize_candles

    settings = get_settings()
    errors = []
    attempts = []
    if settings.mt5_bridge_url and settings.mt5_bridge_token:
        attempts.append("mt5_bridge")
    if settings.market_data_provider not in attempts:
        attempts.append(settings.market_data_provider)
    for name in attempts:
        try:
            provider = get_market_data_provider(name, instrument)
            raw = normalize_candles(await provider.get_candles(instrument, timeframe, limit=500))
            delta = _TF_DELTA[timeframe]
            now = datetime.now(timezone.utc)
            done = [c for c in raw if c.timestamp + delta <= now]
            if done:
                price = None
                try:
                    price = await provider.get_current_price(instrument)
                except Exception:
                    price = done[-1].close
                return done, price, name
        except Exception as exc:
            errors.append(f"{name}: {type(exc).__name__}")
    raise HTTPException(503, f"No live candles available ({'; '.join(errors) or 'no provider'}). Market may be closed.")


_spread_stats_cache: dict = {"at": 0.0, "data": {}}


def _measured_spread_stats(symbol: str) -> dict | None:
    """Trailing measured spreads from the host MT5 collector (/spread_data).
    Cached 10 min (briefing polls every 30s). None until samples exist."""
    global _spread_stats_cache
    import csv as _csv
    import time as _time
    from pathlib import Path as _Path

    now = _time.monotonic()
    if symbol in _spread_stats_cache["data"] and now - _spread_stats_cache["at"] < 600:
        return _spread_stats_cache["data"][symbol]
    base = _Path("/spread_data")
    spreads: list[float] = []
    if base.exists():
        files = sorted(base.glob("spreads_*.csv"))[-3:]
        for f in files:
            try:
                with f.open() as fh:
                    for row in _csv.DictReader(fh):
                        if row.get("symbol") == symbol:
                            try:
                                spreads.append(float(row["spread"]))
                            except (ValueError, KeyError):
                                pass
            except OSError:
                pass
            if len(spreads) > 200_000:
                break
    result = None
    if len(spreads) >= 100:
        arr = sorted(spreads)
        result = {
            "samples": len(arr),
            "median": arr[len(arr) // 2],
            "p95": arr[min(len(arr) - 1, int(len(arr) * 0.95))],
            "source": "measured MT5 spreads (trailing files)",
        }
    _spread_stats_cache = {"at": now, "data": {symbol: result}}
    return result


async def _mt5_account_and_positions(symbol: str | None = None):
    s = get_settings()
    if not s.mt5_bridge_url or not s.mt5_bridge_token:
        return None, [], None
    headers = {"Authorization": f"Bearer {s.mt5_bridge_token}"}
    base = s.mt5_bridge_url.rstrip("/")
    try:
        async with httpx.AsyncClient(headers=headers, timeout=10.0) as client:
            acc = await client.get(f"{base}/account")
            pos = await client.get(f"{base}/positions")
            account = acc.json() if acc.status_code == 200 else None
            positions = pos.json().get("positions", []) if pos.status_code == 200 else []
            spread_info = None
            if symbol:
                pr = await client.get(f"{base}/price", params={"symbol": symbol})
                if pr.status_code == 200:
                    body = pr.json()
                    spread_info = {"bid": body.get("bid"), "ask": body.get("ask"),
                                   "spread": (float(body["ask"]) - float(body["bid"])) if body.get("ask") is not None else None}
            return account, positions, spread_info
    except Exception:
        return None, [], None


@router.get("/forward/status")
async def forward_status() -> dict:
    """Phase A Donchian XAU forward-test progress vs frozen graduation gates."""
    from app.database.session import AsyncSessionLocal
    from app.forward_tracker import FAMILY, aggregate
    from sqlalchemy import select as _select

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            _select(ForwardSignal).where(ForwardSignal.family == FAMILY).order_by(ForwardSignal.signal_ts)
        )).scalars().all()
    sig_dicts = [{
        "signal_ts": r.signal_ts, "direction": r.direction, "status": r.status,
        "r_multiple": r.r_multiple, "regime_at_signal": r.regime_at_signal,
        "entry_price": r.entry_price, "stop_price": r.stop_price, "exit_price": r.exit_price,
        "exit_reason": r.exit_reason,
        "entry_ts": r.entry_ts.isoformat() if r.entry_ts else None,
        "exit_ts": r.exit_ts.isoformat() if r.exit_ts else None,
    } for r in rows]
    agg = aggregate([{**s, "signal_ts": s["signal_ts"]} for s in sig_dicts])
    gates = {
        "interim_checkpoint": ">=100 closed trades and >=3 months (review only, no graduation)",
        "graduation": ">=200 trades, >=6 months, >=2 regimes, PF(R)>=1.2, DSR>=0.95 at full registry count",
        "interim_met": bool(agg["closed_trades"] >= 100 and (agg["span_days"] or 0) >= 90),
        "graduation_met": False,
    }
    return {"family": FAMILY, "aggregate": agg, "gates": gates, "recent_signals": sig_dicts[-10:][::-1],
            "protocol": "research/forward_test_protocol_phaseA.md"}


@router.get("/briefing")
async def briefing(
    instrument: str = Query("XAU/USD"),
    timeframe: str = Query("h1"),
    risk_pct: float = Query(1.0, ge=0.1, le=5.0),
    account_equity: float | None = Query(None, description="Optional manual equity override; defaults to MT5 equity"),
) -> dict:
    instrument = instrument.upper()
    timeframe = timeframe.lower()
    if instrument not in INSTRUMENTS:
        raise HTTPException(400, f"Unsupported instrument {instrument!r}. Use one of {INSTRUMENTS}.")
    if timeframe not in _TF_DELTA:
        raise HTTPException(400, f"Invalid timeframe {timeframe!r}.")

    candles, price, source = await _candles(instrument, timeframe)
    closes = [c.close for c in candles]; highs = [c.high for c in candles]; lows = [c.low for c in candles]

    from app.news_engine.context import get_upcoming_macro_events
    from app.news_engine.macro_risk import compute_macro_event_risk
    from app.technical_engine.features import calculate_feature_snapshots

    snapshots = calculate_feature_snapshots(candles)
    last_snap = snapshots[-1] if snapshots else None
    atr = float(last_snap.atr_14) if last_snap and last_snap.atr_14 else None

    donchian = donchian_state(closes, highs, lows)
    session = session_state(
        [c.timestamp.hour for c in candles],
        [c.timestamp.date() for c in candles],
        highs, lows, closes,
    )
    sma_up = bool(last_snap and last_snap.sma_10 and last_snap.sma_50 and last_snap.sma_10 > last_snap.sma_50)

    macro_events = await get_upcoming_macro_events(lookahead_hours=2, lookback_hours=0)
    macro = compute_macro_event_risk(instrument, macro_events)

    mt5_symbol = {"EUR/USD": "EURUSD", "GBP/USD": "GBPUSD", "USD/JPY": "USDJPY", "XAU/USD": "XAUUSD"}[instrument]
    account, positions, spread_info = await _mt5_account_and_positions(mt5_symbol)
    mt5_open = [p for p in positions if p.get("symbol") == mt5_symbol]

    async with AsyncSessionLocal() as db:
        all_open_plans = (await db.execute(
            select(TradeCompanionPlan)
            .where(TradeCompanionPlan.status == "OPEN")
            .order_by(TradeCompanionPlan.created_at.desc())
        )).scalars().all()
    from app.bot_signals import aggregate_heat, spread_too_wide, vol_scaled_risk

    heat = aggregate_heat([float(p.risk_pct) for p in all_open_plans], risk_pct, cap_pct=2.0)
    measured_spread = _measured_spread_stats(mt5_symbol)
    live_spread_val = spread_info["spread"] if spread_info else None
    if measured_spread and live_spread_val is not None and atr:
        spread_wide = float(live_spread_val) > max(measured_spread["p95"], 0.10 * atr)
    else:
        spread_wide = spread_too_wide(live_spread_val, atr)
    _atr_series = [s.atr_14 for s in snapshots if s.atr_14]
    _atr_median = float(sorted(_atr_series[-100:])[len(_atr_series[-100:]) // 2]) if _atr_series else None
    vol_scaler = vol_scaled_risk(risk_pct, atr, _atr_median)
    effective_risk_pct = vol_scaler["applied_risk_pct"]

    equity = account_equity
    equity_source = "manual override"
    if equity is None and account:
        equity = float(account["equity"]); equity_source = "MT5 account equity"
    if equity is None:
        equity = 0.0; equity_source = "unavailable (connect MT5 or pass account_equity)"

    # Controlled decision: strategy signal + macro gate + computable risk.
    strategy_signal, stop_mult, strategy_name = None, 2.5, None
    if donchian.get("signal"):
        strategy_signal, strategy_name = donchian["signal"], "donchian_24_12_ema200"
    elif instrument == "USD/JPY" and session.get("signal"):
        strategy_signal, strategy_name, stop_mult = session["signal"], "session_breakout", 1.25

    risk_plan = None
    if atr and equity > 0:
        stop_dist = stop_mult * atr
        risk_amount = equity * effective_risk_pct / 100.0
        size_units = risk_amount / stop_dist if stop_dist > 0 else None
        risk_plan = {
            "equity": round(equity, 2), "equity_source": equity_source,
            "risk_pct": risk_pct, "risk_amount": round(risk_amount, 2),
            "atr": round(atr, 6), "stop_distance": round(stop_dist, 6),
            "size_units_approx": round(size_units, 3) if size_units else None,
            "size_note": "Units of base currency (oz for XAU). Confirm lot size in MT5 before sending.",
        }
        if strategy_signal:
            ref = price if price is not None else closes[-1]
            d = 1 if strategy_signal == "BUY" else -1
            risk_plan["suggested_entry"] = round(float(ref), 6)
            risk_plan["suggested_stop"] = round(float(ref - d * stop_dist), 6)
            risk_plan["suggested_target_2r"] = round(float(ref + d * 2 * stop_dist), 6)
        risk_plan["aggregate_heat"] = heat
        risk_plan["live_spread"] = spread_info
        risk_plan["measured_spread"] = measured_spread
        risk_plan["vol_scaler"] = {**vol_scaler, "atr_median_100": _atr_median}
        risk_plan["effective_risk_pct"] = effective_risk_pct

    floating_pct = None
    if account and equity > 0:
        floating_pct = round((float(account["equity"]) - float(account["balance"])) / equity * 100, 3)
    # Forward-test discipline breakers (Phase A protocol): 3-loss pause, 6% DD suspension.
    fwd_streak_reason = None
    try:
        from app.forward_tracker import aggregate as _fwd_agg

        async with AsyncSessionLocal() as _db:
            _rows = (await _db.execute(
                select(ForwardSignal).where(ForwardSignal.family == "donchian_xau_phaseA",
                                             ForwardSignal.r_multiple.is_not(None))
                .order_by(ForwardSignal.exit_ts.desc())
            )).scalars().all()
        _rs = [float(r.r_multiple) for r in _rows]
        _streak = 0
        for _r in _rs:
            if _r < 0:
                _streak += 1
            else:
                break
        _agg = _fwd_agg([{"r_multiple": r.r_multiple, "status": r.status, "regime_at_signal": r.regime_at_signal,
                          "signal_ts": r.signal_ts} for r in _rows])
        if _streak >= 3:
            fwd_streak_reason = f"3-loss pause: forward test lost {_streak} in a row. New signals paused until review."
        elif _agg["max_drawdown_pct_compounded"] >= 6.0:
            fwd_streak_reason = (f"Experiment suspension: forward-test drawdown {_agg['max_drawdown_pct_compounded']:.1f}% "
                                 "hit the 6% limit. Review before any new signal.")
    except Exception:
        fwd_streak_reason = None

    # Signal freshness: the strategies were backtested entering at the NEXT
    # bar open after the signal close. A SIGNAL_READY that lingers all hour
    # invites entering anytime at any price — chasing. If price has already
    # run more than 0.5xATR from the signal candle's close in the signal
    # direction, the signal is stale and expires (no entry).
    chase_atr = None
    signal_stale = False
    if strategy_signal and atr and closes and price is not None:
        signal_close = float(closes[-1])
        directed_move = (float(price) - signal_close) if strategy_signal == "BUY" else (signal_close - float(price))
        chase_atr = directed_move / float(atr)
        signal_stale = chase_atr > 0.5

    if floating_pct is not None and floating_pct <= -1.5:
        decision = "NO_TRADE"
        reason = (f"Equity breaker tripped: floating loss {floating_pct:.2f}% of equity (limit −1.5%). "
                  "No new signals until you review and the drawdown recovers.")
    elif fwd_streak_reason:
        decision, reason = "NO_TRADE", fwd_streak_reason
    elif heat["exceeded"]:
        decision = "NO_TRADE"
        reason = (f"Aggregate heat cap: open plans already risk {heat['existing_pct']}% + this {risk_pct}% = {heat['total_pct']}% "
                  f"(cap {heat['cap_pct']}%). Close a plan or reduce risk first.")
    elif spread_wide:
        decision = "NO_TRADE"
        _thr = f"measured p95 {measured_spread['p95']}" if measured_spread else f"25% of ATR ({atr})"
        reason = (f"Spread veto: live MT5 spread {live_spread_val} exceeds {_thr}. "
                  "Costs would eat the edge — wait for normal spread.")
    elif str(macro.level).upper() == "HIGH":
        decision, reason = "NO_TRADE", f"Macro news risk is HIGH ({macro.reason}). Stand aside until the event passes."
    elif signal_stale:
        decision, reason = "NO_TRADE", (
            f"{strategy_name} fired {strategy_signal} at the last {timeframe} close, but price has already "
            f"run {chase_atr:.2f}x ATR from that close — entering now is chasing, not the backtested "
            "next-open entry. This signal has expired; wait for the next candle."
        )
    elif strategy_signal and risk_plan:
        decision = "SIGNAL_READY"
        reason = (f"{strategy_name} fired {strategy_signal} on the last completed {timeframe} candle. "
                  f"Risk plan computed from {equity_source}. Press Confirm below (demo account, trade PIN) "
                  "and Tembo sends the order with stop + target attached — or place it yourself in MT5.")
    elif strategy_signal:
        decision, reason = "NO_TRADE", f"{strategy_name} fired {strategy_signal}, but risk cannot be sized (connect MT5 for live equity)."
    else:
        decision, reason = "NO_TRADE", "No strategy signal on the last completed candle. Patience is a position."

    companion = None
    plan = next((p for p in all_open_plans if p.instrument == instrument), None)
    guard_issues = mt5_guard_issues(
        positions,
        [{"instrument": p.instrument, "direction": p.direction} for p in all_open_plans],
    )
    if plan is not None:
        from app.api.routes.companion import build_support_for_plan

        guidance, _note = await build_support_for_plan(plan)
        companion = {"plan_id": str(plan.id), "direction": plan.direction, "support": guidance}

    return {
        "instrument": instrument, "timeframe": timeframe,
        "data_source": source, "current_price": price,
        "last_completed_close": closes[-1] if closes else None,
        "market_analysis": {
            "regime": last_snap.regime if last_snap else None,
            "rsi_14": round(last_snap.rsi_14, 1) if last_snap and last_snap.rsi_14 is not None else None,
            "atr_14": round(atr, 6) if atr else None,
            "sma10_above_sma50": sma_up,
            "macro_risk": macro.level, "macro_reason": macro.reason,
        },
        "strategies": {"donchian": donchian, "session": session},
        "decision": decision, "decision_reason": reason,
        "signal": strategy_signal, "strategy": strategy_name,
        "risk_plan": risk_plan,
        "mt5": {"connected": account is not None, "account": account, "floating_pct": floating_pct,
                "open_positions_this_symbol": mt5_open},
        "mt5_guard": guard_issues,
        "companion": companion,
        "execution": {
            "enabled": bool(get_settings().enable_demo_execution),
            "note": (
                "Demo-confirm on: only after you press Confirm + enter the trade PIN, and only on a DEMO "
                "account. Real money stays off."
                if get_settings().enable_demo_execution
                else "Controlled decisions only. Demo execution is switched off."
            ),
        },
    }
