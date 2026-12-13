"""Trade Companion routes: support a human through a trade, end to end.

POST   /companion/plans                 declare a plan (entry/stop/target/risk/thesis)
GET    /companion/plans                 list plans (?status=OPEN|CLOSED)
GET    /companion/plans/{id}/support    live through-the-trade guidance for one plan
GET    /companion/summary               open-plan risk overview for the cockpit
POST   /companion/plans/{id}/close      record the outcome (exit price + reason)

Advisory only: no route here contacts a broker or can place/modify/close an order.
"""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.companion.engine import evaluate_companion, r_multiple, validate_plan
from app.core.config import get_settings
from app.database.models import TradeCompanionPlan
from app.database.session import get_db

router = APIRouter(prefix="/companion", tags=["trade-companion"])

INSTRUMENTS = ("EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD")
TIMEFRAMES = ("m5", "m15", "h1", "h4", "d1")


class PlanCreate(BaseModel):
    instrument: str
    timeframe: str = "h1"
    direction: str  # BUY | SELL
    entry_price: float | None = None  # defaults to current Deriv price
    stop_loss: float
    take_profit: float | None = None
    risk_pct: float = Field(default=1.0, gt=0)
    thesis: str | None = None


class PlanClose(BaseModel):
    exit_price: float | None = None  # defaults to current Deriv price
    reason: str = "Closed by trader"


def _plan_dict(plan: TradeCompanionPlan) -> dict:
    return {
        "id": str(plan.id),
        "instrument": plan.instrument,
        "timeframe": plan.timeframe,
        "direction": plan.direction,
        "entry_price": plan.entry_price,
        "stop_loss": plan.stop_loss,
        "take_profit": plan.take_profit,
        "risk_pct": plan.risk_pct,
        "thesis": plan.thesis,
        "status": plan.status,
        "exit_price": plan.exit_price,
        "exit_reason": plan.exit_reason,
        "r_multiple": plan.r_multiple,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "closed_at": plan.closed_at.isoformat() if plan.closed_at else None,
    }


async def _current_price(instrument: str) -> float | None:
    try:
        from app.data_engine.market_data import get_market_data_provider

        provider = get_market_data_provider(get_settings().market_data_provider, instrument)
        return await provider.get_current_price(instrument)
    except Exception:
        return None


@router.post("/plans", status_code=201)
async def create_plan(payload: PlanCreate, db: AsyncSession = Depends(get_db)) -> dict:
    instrument = payload.instrument.upper()
    timeframe = payload.timeframe.lower()
    direction = payload.direction.upper()
    if instrument not in INSTRUMENTS and not instrument.startswith("SYNTH:"):
        raise HTTPException(400, f"Unsupported instrument {payload.instrument!r}. Use one of {INSTRUMENTS}.")
    if timeframe not in TIMEFRAMES:
        raise HTTPException(400, f"Invalid timeframe {payload.timeframe!r}. Must be one of {TIMEFRAMES}.")

    entry = payload.entry_price
    if entry is None:
        entry = await _current_price(instrument)
        if entry is None:
            raise HTTPException(
                400,
                "No live price available right now (market may be closed) — pass entry_price explicitly, or wait for market open.",
            )

    errors = validate_plan(direction, entry, payload.stop_loss, payload.take_profit, payload.risk_pct)
    if errors:
        raise HTTPException(422, "; ".join(errors))

    # Portfolio guardrails (blueprint risk stack): no duplicate guided trade
    # on the same instrument+direction, aggregate heat cap 2% across plans.
    from app.bot_signals import aggregate_heat

    open_plans = (await db.execute(
        select(TradeCompanionPlan).where(TradeCompanionPlan.status == "OPEN")
    )).scalars().all()
    if any(p.instrument == instrument and p.direction == direction for p in open_plans):
        raise HTTPException(409, f"An open {direction} plan already guides {instrument}. Close it first or pick the other direction.")
    heat = aggregate_heat([float(p.risk_pct) for p in open_plans], payload.risk_pct, cap_pct=2.0)
    if heat["exceeded"]:
        raise HTTPException(422, f"Aggregate heat cap: open plans risk {heat['existing_pct']}% + this {payload.risk_pct}% = {heat['total_pct']}% (cap 2%). Close a plan first.")

    plan = TradeCompanionPlan(
        instrument=instrument,
        timeframe=timeframe,
        direction=direction,
        entry_price=float(entry),
        stop_loss=float(payload.stop_loss),
        take_profit=float(payload.take_profit) if payload.take_profit is not None else None,
        risk_pct=float(payload.risk_pct),
        thesis=(payload.thesis or "").strip()[:500] or None,
        status="OPEN",
    )
    db.add(plan)
    await db.commit()
    await db.refresh(plan)
    return {"plan": _plan_dict(plan), "message": "Plan saved. Tembo will now support this trade through its life — open Trade Companion for live guidance."}


@router.get("/plans")
async def list_plans(status: str | None = Query(None), db: AsyncSession = Depends(get_db)) -> dict:
    stmt = select(TradeCompanionPlan).order_by(TradeCompanionPlan.created_at.desc())
    if status:
        stmt = stmt.where(TradeCompanionPlan.status == status.upper())
    rows = (await db.execute(stmt)).scalars().all()
    return {"plans": [_plan_dict(p) for p in rows]}


@router.get("/summary")
async def companion_summary(db: AsyncSession = Depends(get_db)) -> dict:
    rows = (await db.execute(
        select(TradeCompanionPlan).where(TradeCompanionPlan.status == "OPEN")
    )).scalars().all()
    closed_count = (await db.execute(
        select(func.count()).select_from(TradeCompanionPlan).where(TradeCompanionPlan.status == "CLOSED")
    )).scalar_one()
    rs = [p.r_multiple for p in rows if p.r_multiple is not None]
    return {
        "open_plans": len(rows),
        "closed_plans": int(closed_count),
        "total_open_risk_pct": round(sum(p.risk_pct for p in rows), 2),
        "instruments_open": sorted({p.instrument for p in rows}),
        "advisory_only": True,
        "execution_enabled": False,
    }


async def build_support_for_plan(plan: TradeCompanionPlan) -> tuple[dict, str | None]:
    """Live guidance for one plan. Shared by the API and the background watcher."""
    price = None
    regime = rsi = macro_level = None
    data_note = None
    if plan.status == "OPEN":
        price = await _current_price(plan.instrument)
        # Completed-candle features + macro risk, reusing the cockpit engines.
        try:
            from app.data_engine.market_data import get_market_data_provider
            from app.data_engine.normalizer import normalize_candles
            from app.news_engine.context import get_upcoming_macro_events
            from app.news_engine.macro_risk import compute_macro_event_risk
            from app.technical_engine.features import calculate_feature_snapshots

            provider = get_market_data_provider(get_settings().market_data_provider, plan.instrument)
            candles = normalize_candles(await provider.get_candles(plan.instrument, plan.timeframe, limit=200))
            if candles:
                snapshots = calculate_feature_snapshots(candles)
                if snapshots:
                    regime, rsi = snapshots[-1].regime, snapshots[-1].rsi_14
                    if price is None:
                        price = snapshots[-1].close
            events = await get_upcoming_macro_events(lookahead_hours=2, lookback_hours=0)
            macro_level = compute_macro_event_risk(plan.instrument, events).level
        except Exception as exc:  # market closed / provider down: degrade honestly
            data_note = f"Live check unavailable ({type(exc).__name__}); showing plan levels only."

    guidance = evaluate_companion(
        direction=plan.direction,
        entry=plan.entry_price,
        stop=plan.stop_loss,
        target=plan.take_profit,
        current_price=price if plan.status == "OPEN" else plan.exit_price,
        regime=regime,
        rsi_14=rsi,
        macro_level=macro_level,
    )
    return guidance, data_note


@router.get("/plans/{plan_id}/support")
async def plan_support(plan_id: UUID, db: AsyncSession = Depends(get_db)) -> dict:
    plan = (await db.execute(
        select(TradeCompanionPlan).where(TradeCompanionPlan.id == plan_id)
    )).scalar_one_or_none()
    if plan is None:
        raise HTTPException(404, "Trade companion plan not found.")
    guidance, data_note = await build_support_for_plan(plan)
    return {
        "plan": _plan_dict(plan),
        "support": guidance,
        "data_note": data_note,
        "note": "Advisory only — Tembo never places or closes orders. You decide; Tembo keeps watch with you.",
    }


@router.get("/watcher/status")
async def watcher_status_route() -> dict:
    from app.companion.watcher import watcher_status

    return {"watcher": watcher_status, "enabled": get_settings().enable_companion_watcher,
            "interval_seconds": get_settings().companion_watch_interval_seconds}


@router.get("/plans/{plan_id}/events")
async def plan_events(plan_id: UUID, limit: int = Query(50, ge=1, le=200), db: AsyncSession = Depends(get_db)) -> dict:
    from app.database.models import TradeCompanionEvent

    rows = (await db.execute(
        select(TradeCompanionEvent)
        .where(TradeCompanionEvent.plan_id == plan_id)
        .order_by(TradeCompanionEvent.created_at.desc())
        .limit(limit)
    )).scalars().all()
    return {
        "events": [
            {
                "id": str(e.id),
                "action": e.action,
                "headline": e.headline,
                "r_multiple": e.r_multiple,
                "current_price": e.current_price,
                "suggested_stop": e.suggested_stop,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in rows
        ]
    }


@router.post("/plans/{plan_id}/close")
async def close_plan(plan_id: UUID, payload: PlanClose, db: AsyncSession = Depends(get_db)) -> dict:
    plan = (await db.execute(
        select(TradeCompanionPlan).where(TradeCompanionPlan.id == plan_id)
    )).scalar_one_or_none()
    if plan is None:
        raise HTTPException(404, "Trade companion plan not found.")
    if plan.status == "CLOSED":
        raise HTTPException(409, "This plan is already closed.")
    exit_price = payload.exit_price or await _current_price(plan.instrument)
    if exit_price is None:
        raise HTTPException(400, "No exit price available (market may be closed) — pass exit_price explicitly.")
    plan.status = "CLOSED"
    plan.exit_price = float(exit_price)
    plan.exit_reason = (payload.reason or "Closed by trader")[:500]
    plan.r_multiple = round(r_multiple(plan.direction, plan.entry_price, plan.stop_loss, float(exit_price)), 3)
    plan.closed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(plan)
    return {
        "plan": _plan_dict(plan),
        "message": f"Trade closed and recorded at {plan.r_multiple:+.2f}R. This result now counts in your companion history.",
    }
