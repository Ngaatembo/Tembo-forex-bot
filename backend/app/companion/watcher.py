"""Background Trade Companion watcher.

The dashboard page polls support every 30s while open; the watcher does the
same job with the page closed: it evaluates every OPEN plan on an interval,
records each guidance CHANGE as a TradeCompanionEvent, and pushes a phone
alert for the actions that need a human (exit / protect / reduce / target).
Advisory only, exactly like the API: it never contacts a broker.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import TradeCompanionEvent, TradeCompanionPlan
from app.database.session import AsyncSessionLocal

logger = logging.getLogger(__name__)

# Guidance changes a trader should be woken for (phone push).
ALERT_ACTIONS = {"EXIT_NOW", "EXIT_CONSIDER", "PROTECT_PROFITS", "TAKE_PROFIT_ZONE", "REDUCE_OR_WAIT"}

watcher_status: dict = {"started_at": None, "heartbeat_at": None, "last_cycle_at": None, "last_error": None, "open_plans": 0}


def should_record(last_action: str | None, new_action: str) -> bool:
    """Record the first sighting of a plan and every guidance change after it."""
    return last_action is None or last_action != new_action


async def _push(plan: TradeCompanionPlan, guidance: dict) -> None:
    """Best-effort phone push via the existing alerts delivery. Never raises."""
    try:
        from app.alerts.service import _deliver

        r = guidance.get("r_multiple")
        await _deliver({
            "title": f"{plan.instrument} {plan.direction}: {guidance['action'].replace('_', ' ').title()}",
            "body": (
                f"{guidance['headline']} · {r:+.2f}R " if r is not None else f"{guidance['headline']} · "
            ) + "Open Trade Companion for the full guidance.",
            "tag": f"tembo-companion-{plan.id}",
            "url": "/#/companion",
            "kind": "companion",
        })
    except Exception:
        logger.debug("Companion push unavailable (no subscribers / alerts off?)", exc_info=True)


_guard_alerted: dict[str, datetime] = {}
GUARD_ALERT_COOLDOWN_SECONDS = 1800


async def _mt5_guard_alerts() -> int:
    """Alert on small-but-costly accidents: MT5 positions with no stop-loss
    or no companion plan guiding them. Deduped per ticket+issues, 30-min cooldown."""
    from app.bot_signals import mt5_guard_issues
    from app.api.routes.bot import _mt5_account_and_positions

    _account, positions, _spread = await _mt5_account_and_positions()
    if not positions:
        return 0
    async with AsyncSessionLocal() as db:
        plans = (await db.execute(
            select(TradeCompanionPlan).where(TradeCompanionPlan.status == "OPEN")
        )).scalars().all()
    issues = mt5_guard_issues(positions, [{"instrument": p.instrument, "direction": p.direction} for p in plans])
    sent = 0
    now = datetime.now(timezone.utc)
    for item in issues:
        key = f"{item.get('ticket')}:{','.join(item['issues'])}"
        last = _guard_alerted.get(key)
        if last and (now - last).total_seconds() < GUARD_ALERT_COOLDOWN_SECONDS:
            continue
        _guard_alerted[key] = now
        try:
            from app.alerts.service import _deliver

            await _deliver({
                "title": f"MT5 guard: {item.get('symbol')} {item.get('type')} needs attention",
                "body": f"Ticket {item.get('ticket')}: {', '.join(item['issues'])}. Open Tembo Companion or MT5 to fix — add a stop or declare a plan.",
                "tag": f"tembo-guard-{item.get('ticket')}",
                "url": "/#/bot",
                "kind": "mt5_guard",
            })
            sent += 1
        except Exception:
            logger.debug("Guard push unavailable", exc_info=True)
    return sent


async def run_watcher_cycle() -> dict:
    """One sweep over all OPEN plans. Returns counts for status/logs."""
    from app.api.routes.companion import build_support_for_plan

    stats = {"plans": 0, "recorded": 0, "alerted": 0}
    async with AsyncSessionLocal() as session:
        plans = (await session.execute(
            select(TradeCompanionPlan).where(TradeCompanionPlan.status == "OPEN")
        )).scalars().all()
        stats["plans"] = len(plans)
        watcher_status["open_plans"] = len(plans)
        for plan in plans:
            try:
                guidance, _note = await build_support_for_plan(plan)
                last = (await session.execute(
                    select(TradeCompanionEvent.action)
                    .where(TradeCompanionEvent.plan_id == plan.id)
                    .order_by(TradeCompanionEvent.created_at.desc())
                    .limit(1)
                )).scalar_one_or_none()
                if not should_record(last, guidance["action"]):
                    continue
                session.add(TradeCompanionEvent(
                    plan_id=plan.id,
                    instrument=plan.instrument,
                    action=guidance["action"],
                    headline=guidance["headline"],
                    r_multiple=guidance["r_multiple"],
                    current_price=guidance["current_price"],
                    suggested_stop=guidance["suggested_stop"],
                ))
                await session.commit()
                stats["recorded"] += 1
                logger.info("Companion %s %s: %s (%s)", plan.instrument, plan.direction, guidance["action"], guidance["headline"])
                if guidance["action"] in ALERT_ACTIONS:
                    stats["alerted"] += 1
                    await _push(plan, guidance)
            except Exception:
                logger.exception("Companion watcher failed for plan %s", plan.id)
    try:
        stats["guard_alerts"] = await _mt5_guard_alerts()
    except Exception:
        logger.exception("MT5 guard check failed (non-fatal)")
    # Phase A forward-test detection/outcomes (same 60s heartbeat, no new loop)
    try:
        from app.forward_tracker import update_forward_test

        fwd = await update_forward_test()
        stats["forward_created"] = bool(fwd.get("created"))
    except Exception:
        logger.exception("Forward tracker update failed (non-fatal)")
    watcher_status["last_cycle_at"] = datetime.now(timezone.utc).isoformat()
    return stats


async def companion_loop() -> None:
    logger.info("Trade Companion watcher enabled: checking open plans every %ss.", get_settings().companion_watch_interval_seconds)
    watcher_status["started_at"] = datetime.now(timezone.utc).isoformat()
    while True:
        try:
            watcher_status["heartbeat_at"] = datetime.now(timezone.utc).isoformat()
            await run_watcher_cycle()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            watcher_status["last_error"] = {"at": datetime.now(timezone.utc).isoformat(), "error": f"{type(exc).__name__}: {exc}"[:300]}
            logger.exception("Companion watcher cycle failed; it will retry.")
        await asyncio.sleep(max(20, get_settings().companion_watch_interval_seconds))
