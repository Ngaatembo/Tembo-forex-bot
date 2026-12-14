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
}


def _record(action: str) -> None:
    _state["last_action"] = action
    history = _state["recent_actions"]
    history.insert(0, action)
    del history[8:]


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
    try:
        trail_res = await trade.demo_trade_trail({"pin": settings.demo_execution_pin})
        for act in trail_res.get("actions", []):
            _record(f"AUTO-TRAIL: {act['detail']}")
    except Exception:
        logger.exception("Auto-trail step failed; continuing with signal check.")

    # 2) Daily-loss halt: if today's realized P/L (closed deals, UTC) is at
    # or beyond -1x the total-risk cap, open nothing new today. Trailing
    # above still ran, so winners keep being protected.
    try:
        hist = await trade._bridge_get("/history", {"days": 2})
        acct_now = await trade._bridge_get("/account")
        today_pnl = float(hist.get("today_realized_usd") or 0)
        _state["today_realized_usd"] = round(today_pnl, 2)
        halt_limit = -float(acct_now["balance"]) * (float(settings.demo_execution_max_total_risk_pct) / 100.0)
        if today_pnl <= halt_limit:
            _state["daily_halt"] = True
            _record(
                f"Daily-loss halt: today ${today_pnl:,.2f} realized hits the "
                f"-${abs(halt_limit):,.2f} limit. No new auto trades today; trailing stays active."
            )
            return
        _state["daily_halt"] = False
    except Exception:
        logger.exception("Daily-loss check failed; failing closed (no new auto order this tick).")
        _record("Daily-loss check failed (bridge history unavailable) — no new order this tick.")
        return

    instrument = settings.demo_execution_instrument.upper()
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
    else:
        _state["last_action"] = (
            f"MT5 rejected the auto order (retcode {result.get('retcode')}: "
            f"{result.get('comment')}). Nothing opened; will not retry this signal."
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
