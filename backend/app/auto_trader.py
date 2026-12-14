"""Demo auto-trader (Stage 3): Tembo places demo orders on its own when the
Bot briefing fires a fresh signal on the primary instrument — the owner
grants it once (PIN toggle) and oversees via the dashboard + audit trail.

Hard guardrails, every tick, no exceptions:
  * ENABLE_DEMO_EXECUTION and the runtime auto toggle must both be on.
  * Primary instrument only (settings.demo_execution_instrument).
  * Exactly one order per signal: refuses while any position is open on the
    symbol, while a companion plan guides that instrument, or if this
    instrument was ordered (filled or rejected) in the last 55 minutes.
  * Sizing/SL/TP come from the same proposal builder the manual button
    uses (0.5% risk per order, 1% total cap for the discipline lock).
  * DEMO account re-verified on the live bridge account at send time; the
    bridge re-checks again immediately before order_send.
  * Real money: no code path. ENABLE_LIVE_EXECUTION is never consulted.
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException

from app.core.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/mt5/trade/auto", tags=["mt5-demo-auto"])

_state: dict = {
    "runtime_enabled": None,  # lazily initialised from settings
    "last_check_at": None,
    "last_action": "Auto-trader has not checked yet.",
    "placed_count": 0,
    "last_ticket": None,
    "recent_actions": [],
    "today_realized_usd": None,
    "daily_halt": False,
    "week_realized_usd": None,
    "weekly_halt": False,
    "_halt_notified_day": None,
}

# Profit-locking ladder thresholds (owner bundle 2026-12-14).
PARTIAL_TAKE_R = 2.0        # bank 50% automatically at +2R
PARTIAL_FRACTION = 0.5
TIME_STOP_HOURS = 12.0      # dead-trade exit: older than this...
TIME_STOP_MAX_R = 0.3       # ...and below +0.3R -> close
WEEKLY_LOSS_CAP_PCT = 3.0   # halt new auto trades for the week at -3% realized


def _record(action: str) -> None:
    _state["last_action"] = action
    history = _state["recent_actions"]
    history.insert(0, action)
    del history[8:]


async def _notify(title: str, body: str, tag: str) -> None:
    """Push notification via the existing alerts service. Best-effort:
    a notification failure must never fail a trading tick."""
    try:
        from app.alerts.service import _deliver

        await _deliver({"title": title, "body": body, "tag": tag, "url": "/#/bot", "kind": "auto"})
    except Exception:
        logger.exception("Auto-trader notification failed (trade actions unaffected).")


def _r_of(p: dict) -> float | None:
    entry = float(p.get("price_open") or 0)
    current = float(p.get("price_current") or entry)
    tp = float(p.get("take_profit") or 0)
    sl = float(p.get("stop_loss") or 0)
    risk_dist = abs(tp - entry) / 2.0 if tp else (abs(entry - sl) if sl else 0)
    if not risk_dist:
        return None
    move = (current - entry) if p.get("type") == "BUY" else (entry - current)
    return round(move / risk_dist, 2)


def _runtime_enabled() -> bool:
    if _state["runtime_enabled"] is None:
        _state["runtime_enabled"] = bool(get_settings().enable_demo_auto_trade)
    return bool(_state["runtime_enabled"])


def _status() -> dict:
    settings = get_settings()
    return {
        "enabled": _runtime_enabled(),
        "configured": bool(settings.enable_demo_auto_trade),
        "demo_execution_enabled": bool(settings.enable_demo_execution),
        "primary_instrument": settings.demo_execution_instrument,
        "check_interval_seconds": settings.demo_auto_check_seconds,
        "last_check_at": _state["last_check_at"],
        "last_action": _state["last_action"],
        "placed_count": _state["placed_count"],
        "last_ticket": _state["last_ticket"],
        "recent_actions": _state["recent_actions"],
        "today_realized_usd": _state["today_realized_usd"],
        "daily_halt_active": bool(_state["daily_halt"]),
        "week_realized_usd": _state["week_realized_usd"],
        "weekly_halt_active": bool(_state["weekly_halt"]),
        "note": (
            "Demo auto-trader: places ONE order per fresh USD/JPY signal, each with "
            "stop + target attached, 0.5% risk, 1% total cap. Never stacks while a "
            "position is open. Real money stays off."
        ),
    }


@router.get("/status")
async def auto_status() -> dict:
    return _status()


@router.post("/toggle")
async def auto_toggle(payload: dict) -> dict:
    import hmac

    settings = get_settings()
    if not settings.demo_execution_pin:
        raise HTTPException(status_code=403, detail="DEMO_EXECUTION_PIN is not set.")
    if not hmac.compare_digest(str(payload.get("pin", "")), settings.demo_execution_pin):
        raise HTTPException(status_code=403, detail="Wrong trade PIN.")
    enabled = bool(payload.get("enabled"))
    _state["runtime_enabled"] = enabled
    _record(
        "Auto-trader ENABLED by owner (demo only, primary pair only, caps on)."
        if enabled else
        "Auto-trader STOPPED by owner (kill switch). Open positions are not closed automatically."
    )
    logger.info("Demo auto-trader %s by owner toggle.", "enabled" if enabled else "STOPPED")
    return _status()


async def _tick() -> None:
    settings = get_settings()
    _state["last_check_at"] = datetime.now(timezone.utc).isoformat()
    if not _runtime_enabled() or not settings.enable_demo_execution:
        return

    from app.api.routes import mt5_trade as trade

    # 1) Auto-trail: lock profits on open positions without waiting for the
    # owner to press Lock profit. Internal server-side call with the
    # configured PIN (same endpoint/logic as the manual button).
    trail_details: list[str] = []
    try:
        trail_res = await trade.demo_trade_trail({"pin": settings.demo_execution_pin})
        for act in trail_res.get("actions", []):
            trail_details.append(act["detail"])
            _record(f"AUTO-TRAIL: {act['detail']}")
        if trail_details:
            await _notify(
                "Tembo locked in profit",
                "; ".join(trail_details)[:300],
                "tembo-auto-trail",
            )
    except Exception:
        logger.exception("Auto-trail step failed; continuing with signal check.")

    # 2) Deal history (8 days): powers the partial-take dedupe, entry times
    # for the time stop, and the daily + weekly loss halts below.
    try:
        hist = await trade._bridge_get("/history", {"days": 8})
        acct_now = await trade._bridge_get("/account")
        balance_now = float(acct_now["balance"])
        today_pnl = float(hist.get("today_realized_usd") or 0)
        _state["today_realized_usd"] = round(today_pnl, 2)
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        week_pnl = sum(
            float(r["pnl"]) for r in hist.get("deals", [])
            if int(r.get("entry") or 0) == 1 and int(r.get("time") or 0) >= int(week_ago.timestamp())
        )
        _state["week_realized_usd"] = round(week_pnl, 2)
        deals = hist.get("deals", [])
    except Exception:
        logger.exception("History fetch failed; failing closed (no new auto order this tick).")
        _record("History check failed (bridge unavailable) — no new order this tick.")
        return

    # 3) Profit management on bot-opened positions: automatic partial
    # take-profit at +2R (bank 50% once per position), and a time stop that
    # closes dead trades (older than TIME_STOP_HOURS and below +0.3R).
    try:
        from sqlalchemy import select

        from app.database.models import DemoOrder
        from app.database.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(DemoOrder.ticket, DemoOrder.created_at)
                    .where(DemoOrder.ticket.is_not(None))
                    .order_by(DemoOrder.created_at.desc())
                    .limit(200)
                )
            ).all()
        entry_times = {int(t): c for t, c in rows if c is not None}
        now_ts = int(datetime.now(timezone.utc).timestamp())
        took_partial_ids = {
            int(r["position_id"]) for r in deals
            if int(r.get("entry") or 0) == 1 and r.get("position_id")
        }
        pos_now = await trade._bridge_get("/positions")
        for p in pos_now.get("positions", []):
            if not str(p.get("comment") or "").upper().startswith("TEMBO"):
                continue  # manual trades stay under the owner's hands
            ticket = int(p["ticket"])
            r_now = _r_of(p)
            if r_now is None:
                continue
            if r_now >= PARTIAL_TAKE_R and ticket not in took_partial_ids:
                part = await trade.demo_trade_close(
                    {"pin": settings.demo_execution_pin, "ticket": ticket, "fraction": PARTIAL_FRACTION}
                )
                if part.get("closed_count"):
                    msg = (f"AUTO PARTIAL: banked 50% of {p['symbol']} {p['type']} ticket {ticket} "
                           f"at {r_now:+.2f}R (profit at close ${p.get('profit')}). Rest trails to target.")
                    _record(msg)
                    await _notify("Tembo banked 50% profit", msg, f"tembo-auto-partial-{ticket}")
                continue
            created = entry_times.get(ticket)
            if created is not None:
                age_h = (now_ts - int(created.timestamp())) / 3600.0
                if age_h >= TIME_STOP_HOURS and r_now < TIME_STOP_MAX_R:
                    closed = await trade.demo_trade_close(
                        {"pin": settings.demo_execution_pin, "ticket": ticket}
                    )
                    if closed.get("closed_count"):
                        msg = (f"AUTO TIME-STOP: closed dead {p['symbol']} {p['type']} ticket {ticket} "
                               f"after {age_h:.1f}h at {r_now:+.2f}R (was going nowhere).")
                        _record(msg)
                        await _notify("Tembo time-stop closed a dead trade", msg, f"tembo-auto-timestop-{ticket}")
    except Exception:
        logger.exception("Auto profit-management step failed; continuing.")

    # 4) Daily + weekly loss halts: open nothing new beyond the limits.
    # Management above still ran, so winners stay protected during a halt.
    day_key = datetime.now(timezone.utc).date().isoformat()
    daily_limit = -balance_now * (float(settings.demo_execution_max_total_risk_pct) / 100.0)
    weekly_limit = -balance_now * (WEEKLY_LOSS_CAP_PCT / 100.0)
    halt_reason = None
    if today_pnl <= daily_limit:
        halt_reason = (f"Daily-loss halt: today ${today_pnl:,.2f} realized hits the "
                       f"-${abs(daily_limit):,.2f} limit.")
    elif week_pnl <= weekly_limit:
        halt_reason = (f"Weekly-loss halt: this week ${week_pnl:,.2f} realized hits the "
                       f"-${abs(weekly_limit):,.2f} (3%) limit.")
    _state["daily_halt"] = halt_reason is not None and today_pnl <= daily_limit
    _state["weekly_halt"] = halt_reason is not None and week_pnl <= weekly_limit
    if halt_reason:
        _record(f"{halt_reason} No new auto trades; trailing/partials stay active.")
        if _state.get("_halt_notified_day") != day_key:
            _state["_halt_notified_day"] = day_key
            await _notify("Tembo auto-trader halted (loss limit)", halt_reason + " No new auto trades until the window resets.", "tembo-auto-halt")
        return

    instrument = settings.demo_execution_instrument.upper()

    # 5) News blackout: no brand-new auto entry within 1 hour before a
    # HIGH-importance central-bank decision for this pair's currencies
    # (USD/JPY -> USD/JPY events). The briefing macro gate still applies too.
    try:
        from app.news_engine.context import get_upcoming_macro_events

        events = await get_upcoming_macro_events(lookahead_hours=2, lookback_hours=0) or []
        pair_ccys = {"USDJPY": {"USD", "JPY"}, "EURUSD": {"EUR", "USD"},
                     "GBPUSD": {"GBP", "USD"}, "XAUUSD": {"USD"}}.get(
            instrument.replace("/", ""), set())
        now_utc = datetime.now(timezone.utc)
        blocking = [
            e for e in events
            if e.currency in pair_ccys
            and str(e.importance).upper() == "HIGH"
            and e.timestamp <= now_utc + timedelta(hours=1)
        ]
        if blocking:
            _record(f"News blackout: {blocking[0].event_name} within 1h — no new auto entry.")
            return
    except Exception:
        logger.exception("News blackout check failed; briefing macro gate still applies.")

    try:
        proposal = await trade._build_briefing_proposal(instrument, quantity=1)
    except Exception as exc:  # bridge down etc. — log, never crash the loop
        _state["last_action"] = f"Check failed: {type(exc).__name__} (no order sent)."
        return
    if not proposal.get("available"):
        _state["last_action"] = f"No order: {proposal.get('reason') or 'no signal.'}"
        return

    signed = trade._verify(str(proposal.get("token", "")).strip())
    account = await trade._bridge_get("/account")
    if account.get("trade_mode") != "DEMO":
        _state["last_action"] = "Refused: MT5 account is not DEMO. Nothing sent."
        return
    if int(account["login"]) != int(signed["login"]):
        _state["last_action"] = "Refused: MT5 login changed since proposal. Nothing sent."
        return

    # One order per signal: no stacking on an open position or guided plan,
    # and no retry-spam after a rejection within the same signal window.
    positions = await trade._bridge_get("/positions")
    if any(p.get("symbol") == signed["mt5_symbol"] for p in positions.get("positions", [])):
        _state["last_action"] = f"Signal present but a {signed['mt5_symbol']} position is already open — not stacking."
        return

    from sqlalchemy import select

    from app.database.models import DemoOrder, TradeCompanionPlan
    from app.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        recent = (
            await db.execute(
                select(DemoOrder)
                .where(DemoOrder.instrument == instrument)
                .order_by(DemoOrder.created_at.desc())
                .limit(1)
            )
        ).scalars().first()
        if recent is not None and recent.created_at is not None:
            age = datetime.now(timezone.utc) - recent.created_at
            if age < timedelta(minutes=55):
                _state["last_action"] = "Signal present but this instrument was traded within the last 55 minutes — waiting for the next signal."
                return
        guided = (
            await db.execute(
                select(TradeCompanionPlan).where(
                    TradeCompanionPlan.status == "OPEN",
                    TradeCompanionPlan.instrument == instrument,
                )
            )
        ).scalars().first()
        if guided is not None:
            _state["last_action"] = "Signal present but a companion plan is already guiding this instrument — not stacking."
            return

    stop = float(signed["stop_loss"])
    target = signed.get("take_profit")
    target = float(target) if target is not None else None
    result = await trade._bridge_post(
        "/order",
        {
            "symbol": signed["mt5_symbol"],
            "direction": signed["direction"],
            "volume": float(signed["volume"]),
            "stop_loss": stop,
            "take_profit": target,
            "comment": "TEMBO auto",
        },
    )

    fill_price = result.get("price") or signed["entry"]
    async with AsyncSessionLocal() as db:
        db.add(DemoOrder(
            status="FILLED" if result.get("success") else "REJECTED",
            instrument=signed["instrument"],
            timeframe="h1",
            direction=signed["direction"],
            volume=float(signed["volume"]),
            entry_price=float(fill_price),
            stop_loss=stop,
            take_profit=target,
            risk_usd=None,
            account_login=int(account["login"]),
            account_balance=float(account["balance"]),
            ticket=result.get("order"),
            fill_price=result.get("price"),
            retcode=result.get("retcode"),
            detail=f"AUTO: {result.get('comment')}",
            bridge_response=result,
        ))
        await db.commit()

        if result.get("success"):
            from app.companion.engine import validate_plan

            errors = validate_plan(signed["direction"], float(fill_price), stop, target,
                                   float(settings.demo_execution_risk_pct))
            if not errors:
                db.add(TradeCompanionPlan(
                    instrument=signed["instrument"],
                    timeframe="h1",
                    direction=signed["direction"],
                    entry_price=float(fill_price),
                    stop_loss=stop,
                    take_profit=target,
                    risk_pct=float(settings.demo_execution_risk_pct),
                    thesis=f"Auto-trader {signed.get('strategy') or ''} demo, ticket {result.get('order')}",
                    status="OPEN",
                ))
                await db.commit()

    if result.get("success"):
        _state["placed_count"] += 1
        _state["last_ticket"] = result.get("order")
        _record(
            f"PLACED {signed['direction']} {signed['volume']} lots {signed['instrument']} "
            f"@ {result.get('price')} (ticket {result.get('order')}), "
            f"stop {stop}, target {target}."
        )
        logger.info("Demo auto-trader placed %s %s %s ticket=%s",
                    signed["direction"], signed["volume"], signed["instrument"], result.get("order"))
        await _notify(
            f"Tembo auto-trade: {signed['direction']} {signed['instrument']}",
            f"{signed['volume']} lots @ {result.get('price')} · stop {stop} · target {target} · ticket {result.get('order')}",
            f"tembo-auto-{result.get('order')}",
        )
    else:
        _state["last_action"] = (
            f"MT5 rejected the auto order (retcode {result.get('retcode')}: "
            f"{result.get('comment')}). Nothing opened; will not retry this signal."
        )
        await _notify(
            "Tembo auto order rejected",
            f"MT5 retcode {result.get('retcode')}: {result.get('comment')}. Nothing opened.",
            "tembo-auto-rejected",
        )
        logger.warning("Demo auto-trader order rejected: retcode=%s", result.get("retcode"))


async def auto_trade_loop() -> None:
    while True:
        try:
            await _tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Demo auto-trader tick failed; no order was sent by this tick.")
        await asyncio.sleep(max(20, int(get_settings().demo_auto_check_seconds)))
