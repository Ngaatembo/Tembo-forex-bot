"""Demo auto-trader (Stage 3): Tembo places demo orders on its own when the
Bot briefing fires a fresh signal — the owner grants it once (PIN toggle)
and oversees via the dashboard + audit trail.

Every tick, in order:
  1. Auto-trail stops on open positions (breakeven at +1R, lock (R-1)R beyond).
  2. Profit ladder on bot-opened positions: bank 25% at +1R, 50% of the
     remainder at +2R, 50% again at +3R — continuous partials so run-ups
     convert to locked profit instead of evaporating. Deduped via deal
     history (OUT deals per position), survives restarts.
  3. Time stop: bot trades older than TIME_STOP_HOURS below +0.3R are closed.
  4. Daily (-1%) and weekly (-3%) realized-loss halts stop NEW entries
     (management above still runs).
  5. News blackout: no new entry within 1h of a HIGH central-bank event
     for that pair's currencies.
  6. Placement per configured auto instrument: fresh SIGNAL_READY only
     (freshness expiry enforced upstream), exactly `demo_auto_quantity`
     orders (default 2), each SL/TP attached, per-direction 1% cap,
     one signal window per instrument (open position / guided plan /
     recent audit guards), DEMO re-verified at send.

Real money: no code path. ENABLE_LIVE_EXECUTION is never consulted.
"""

import asyncio
import logging
import math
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
    "quantity_override": None,  # owner-chosen orders-per-signal (1 or 2)
}


def _effective_quantity() -> int:
    raw = _state.get("quantity_override") or get_settings().demo_auto_quantity or 1
    return max(1, min(int(raw), 2))

# Continuous partial-take ladder: (R threshold, fraction of CURRENT volume).
PARTIAL_LADDER = [(1.0, 0.25), (2.0, 0.5), (3.0, 0.5)]
TIME_STOP_HOURS = 12.0      # dead-trade exit: older than this...
TIME_STOP_MAX_R = 0.3       # ...and below +0.3R -> close
WEEKLY_LOSS_CAP_PCT = 3.0   # halt new auto trades for the week at -3% realized

# Magic numbers: every auto position is tagged with its strategy so bot and
# manual trades never mix (bridge accepts 20261214..20261299 only).
MAGIC_MANUAL = 20261214     # dashboard / legacy orders — never auto-managed
MAGIC_BY_STRATEGY = {
    "donchian_24_12_ema200": 20261221,
    "session_breakout": 20261222,
}
MAGIC_OTHER = 20261229      # any other / experimental auto strategy
BOT_MAGICS = frozenset({*MAGIC_BY_STRATEGY.values(), MAGIC_OTHER})
LADDER_COMMENT = "TEMBO ladder"
TIMESTOP_COMMENT = "TEMBO timestop"


def magic_for(strategy: str | None) -> int:
    return MAGIC_BY_STRATEGY.get(str(strategy or ""), MAGIC_OTHER)


def is_bot_position(p: dict) -> bool:
    """True only for positions the auto-trader opened. Legacy auto positions
    (pre-magic, MAGIC_MANUAL) are recognised by their "TEMBO auto" comment;
    dashboard orders ("TEMBO demo") and MT5-terminal trades are excluded."""
    magic = int(p.get("magic") or 0)
    if magic in BOT_MAGICS:
        return True
    return magic in (0, MAGIC_MANUAL) and str(p.get("comment") or "").upper().startswith("TEMBO AUTO")


_pending_logs: list[str] = []


def _record(action: str) -> None:
    _state["last_action"] = action
    history = _state["recent_actions"]
    history.insert(0, action)
    del history[50:]
    logger.info("AUTO-TRADER: %s", action)
    _pending_logs.append(action)


async def _flush_logs() -> None:
    """Persist this tick's actions to system_logs (best-effort)."""
    if not _pending_logs:
        return
    batch = list(_pending_logs)
    _pending_logs.clear()
    try:
        from app.database.models import SystemLog
        from app.database.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            for msg in batch:
                db.add(SystemLog(level="INFO", component="auto_trader", message=msg))
            await db.commit()
    except Exception:
        logger.exception("Could not persist %d auto-trader actions to system_logs.", len(batch))


async def _notify(title: str, body: str, tag: str) -> None:
    """Push notification via the existing alerts service. Best-effort:
    a notification failure must never fail a trading tick."""
    try:
        from app.alerts.service import _deliver

        await _deliver({"title": title, "body": body, "tag": tag, "url": "/#/bot", "kind": "auto"})
    except Exception:
        logger.exception("Auto-trader notification failed (trade actions unaffected).")


def _r_of(p: dict, initial_risk: float | None = None) -> float | None:
    """Current R. 1R = the INITIAL stop distance recorded at entry
    (demo_orders.stop_loss); falls back to TP/2 or the live stop only for
    positions with no recorded order."""
    from app.api.routes.mt5_trade import fallback_risk_distance

    entry = float(p.get("price_open") or 0)
    current = float(p.get("price_current") or entry)
    risk_dist = initial_risk if initial_risk and initial_risk > 0 else fallback_risk_distance(p)
    if not risk_dist:
        return None
    move = (current - entry) if p.get("type") == "BUY" else (entry - current)
    return round(move / risk_dist, 2)


def ladder_counts(deals: list[dict]) -> dict[int, int]:
    """Ladder rungs already banked per position: exit deals the auto-trader
    itself sent with the ladder comment. Broker SL/TP hits, manual closes
    and time stops do not count."""
    counts: dict[int, int] = {}
    for r in deals:
        is_exit = r.get("is_exit")
        if is_exit is None:  # older bridge: OUT only
            is_exit = int(r.get("entry") or 0) == 1
        if not is_exit or not r.get("position_id"):
            continue
        if not str(r.get("comment") or "").startswith(LADDER_COMMENT):
            continue
        pid = int(r["position_id"])
        counts[pid] = counts.get(pid, 0) + 1
    return counts


def _next_partial(r_value: float | None, taken: int, volume: float, step: float, vmin: float) -> float | None:
    """Next ladder rung fraction for a position, or None.

    taken = partial closes already recorded for this position (OUT deals).
    Due when R reaches ladder[taken]'s threshold; volume must round down
    to at least the symbol minimum or the rung is skipped this tick.
    """
    if r_value is None or taken >= len(PARTIAL_LADDER):
        return None
    threshold, fraction = PARTIAL_LADDER[taken]
    if r_value < threshold:
        return None
    vol = math.floor(volume * fraction / step) * step if step > 0 else volume * fraction
    if vol < vmin:
        return None
    return round(vol, 2)


def _runtime_enabled() -> bool:
    if _state["runtime_enabled"] is None:
        _state["runtime_enabled"] = bool(get_settings().enable_demo_auto_trade)
    return bool(_state["runtime_enabled"])


def _auto_instruments() -> list[str]:
    raw = get_settings().demo_auto_instruments or ""
    out = [s.strip().upper() for s in raw.split(",") if s.strip()]
    return out or [get_settings().demo_execution_instrument.upper()]


def _status() -> dict:
    settings = get_settings()
    return {
        "enabled": _runtime_enabled(),
        "configured": bool(settings.enable_demo_auto_trade),
        "demo_execution_enabled": bool(settings.enable_demo_execution),
        "primary_instrument": settings.demo_execution_instrument,
        "auto_instruments": _auto_instruments(),
        "auto_quantity": _effective_quantity(),
        "auto_quantity_configured": int(settings.demo_auto_quantity),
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
            "Demo auto-trader: places orders itself on fresh signals for the tracked "
            "pairs (2 orders per signal, stop+target attached, 0.5% risk each, 1% "
            "total cap per direction), banks partials at +1R/+2R/+3R, trails stops, "
            "stops dead trades after 12h, halts on daily/weekly loss limits. "
            "Real money stays off."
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
    if "quantity" in payload:
        _state["quantity_override"] = max(1, min(int(payload["quantity"]), 2))
        _record(f"Orders-per-signal set to {_state['quantity_override']}x by owner.")
    if "enabled" in payload:
        enabled = bool(payload.get("enabled"))
        _state["runtime_enabled"] = enabled
        _record(
            "Auto-trader ENABLED by owner (demo only, tracked pairs, caps on)."
            if enabled else
            "Auto-trader STOPPED by owner (kill switch). Open positions are not closed automatically."
        )
        await _flush_logs()
        logger.info("Demo auto-trader %s by owner toggle.", "enabled" if enabled else "STOPPED")
    return _status()


async def _reconcile_plans(trade, settings) -> None:
    """Close guide plans whose MT5 position no longer exists (closed by
    broker SL/TP or manually in MT5). Phantom OPEN plans otherwise block
    new signals via the heat cap and the auto-trader's guided-plan guard.
    Runs before placement dedupe, every tick."""
    try:
        from sqlalchemy import select

        from app.companion.engine import r_multiple as _r_multiple
        from app.database.models import TradeCompanionPlan
        from app.database.session import AsyncSessionLocal

        sym_of = {"EUR/USD": "EURUSD", "GBP/USD": "GBPUSD", "USD/JPY": "USDJPY", "XAU/USD": "XAUUSD"}
        pos_now = await trade._bridge_get("/positions")
        open_keys = {(p.get("symbol"), p.get("type")) for p in pos_now.get("positions", [])}
        async with AsyncSessionLocal() as db:
            plans = (
                await db.execute(select(TradeCompanionPlan).where(TradeCompanionPlan.status == "OPEN"))
            ).scalars().all()
            for plan in plans:
                key = (sym_of.get(plan.instrument, plan.instrument.replace("/", "")), plan.direction)
                if key in open_keys:
                    continue
                exit_price = float(plan.entry_price)
                try:
                    tick = await trade._bridge_get("/price", {"symbol": key[0]})
                    exit_price = float(tick.get("bid") or tick.get("ask") or exit_price)
                except Exception:
                    pass
                plan.exit_price = exit_price
                plan.r_multiple = _r_multiple(plan.direction, float(plan.entry_price),
                                               float(plan.stop_loss), exit_price)
                plan.status = "CLOSED"
                plan.exit_reason = "Reconciled: no matching MT5 position (closed by SL/TP or manually)"
                plan.closed_at = datetime.now(timezone.utc)
                _record(f"PLAN RECONCILED: closed stale guide for {plan.instrument} {plan.direction} (no open position).")
            await db.commit()
    except Exception:
        logger.exception("Plan reconciliation failed; continuing.")


async def _manage_positions(trade, settings, deals: list[dict]) -> None:
    """Auto-trail (via the shared endpoint logic), continuous partial
    ladder, breakeven-after-partial protection, and time stop —
    bot-opened positions only."""
    trail_details: list[str] = []
    try:
        trail_res = await trade.demo_trade_trail({"pin": settings.demo_execution_pin, "bot_only": True})
        for act in trail_res.get("actions", []):
            trail_details.append(act["detail"])
            _record(f"AUTO-TRAIL: {act['detail']}")
        if trail_details:
            await _notify("Tembo locked in profit", "; ".join(trail_details)[:300], "tembo-auto-trail")
    except Exception:
        logger.exception("Auto-trail step failed; continuing.")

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
        # Ladder rungs already taken = the BOT's own ladder exits only.
        # Manual "Take 50%" presses no longer advance (or stall) the ladder.
        out_counts = ladder_counts(deals)

        pos_now = await trade._bridge_get("/positions")
        bot_positions = [p for p in pos_now.get("positions", []) if is_bot_position(p)]
        risk_map = await trade.initial_risk_map([int(p["ticket"]) for p in bot_positions])
        contracts: dict[str, dict] = {}
        for p in bot_positions:  # manual trades stay under the owner's hands
            ticket = int(p["ticket"])
            r_now = _r_of(p, risk_map.get(ticket))
            if r_now is None:
                continue

            sym = p["symbol"]
            if sym not in contracts:
                contracts[sym] = await trade._bridge_get("/symbol", {"symbol": sym})
            step = float(contracts[sym].get("volume_step") or 0.01)
            vmin = float(contracts[sym].get("volume_min") or 0.01)
            fraction_vol = _next_partial(r_now, out_counts.get(ticket, 0), float(p["volume"]), step, vmin)
            if fraction_vol is not None:
                part = await trade.demo_trade_close(
                    {"pin": settings.demo_execution_pin, "ticket": ticket, "volume": fraction_vol,
                     "comment": LADDER_COMMENT}
                )
                if part.get("closed_count"):
                    msg = (f"AUTO PARTIAL: banked {fraction_vol} of {float(p['volume'])} lots on "
                           f"{sym} {p['type']} ticket {ticket} at {r_now:+.2f}R. Rest keeps running.")
                    _record(msg)
                    await _notify("Tembo banked partial profit", msg, f"tembo-auto-partial-{ticket}-{out_counts.get(ticket, 0)}")
                continue

            # Breakeven-after-partial: once any slice is banked, the
            # remainder's stop moves to entry (when still in profit) so a
            # harvested winner can never round-trip into a full loss.
            if out_counts.get(ticket, 0) > 0 and r_now > 0:
                digits = 3 if sym.endswith("JPY") else 2 if sym.startswith("XAU") else 5
                entry_r = round(float(p["price_open"]), digits)
                cur_sl = float(p.get("stop_loss") or 0)
                needs_be = (p["type"] == "BUY" and cur_sl < entry_r) or (p["type"] != "BUY" and (not cur_sl or cur_sl > entry_r))
                if needs_be:
                    try:
                        res = await trade._bridge_post(
                            "/modify", {"ticket": ticket, "stop_loss": entry_r})
                        if res.get("success"):
                            msg = (f"AUTO BREAKEVEN: partials already banked on {sym} {p['type']} "
                                   f"ticket {ticket} — stop moved to entry {entry_r}, remainder now risk-free.")
                            _record(msg)
                            await _notify("Tembo protected the remainder", msg, f"tembo-auto-be-{ticket}")
                    except Exception:
                        logger.exception("Breakeven-after-partial failed for ticket %s.", ticket)
                continue

            created = entry_times.get(ticket)
            if created is not None:
                age_h = (now_ts - int(created.timestamp())) / 3600.0
                if age_h >= TIME_STOP_HOURS and r_now < TIME_STOP_MAX_R:
                    closed = await trade.demo_trade_close(
                        {"pin": settings.demo_execution_pin, "ticket": ticket,
                         "comment": TIMESTOP_COMMENT}
                    )
                    if closed.get("closed_count"):
                        msg = (f"AUTO TIME-STOP: closed dead {sym} {p['type']} ticket {ticket} "
                               f"after {age_h:.1f}h at {r_now:+.2f}R (was going nowhere).")
                        _record(msg)
                        await _notify("Tembo time-stop closed a dead trade", msg, f"tembo-auto-timestop-{ticket}")
    except Exception:
        logger.exception("Auto profit-management step failed; continuing.")


async def _news_blackout(instrument: str) -> str | None:
    """Event name if a HIGH central-bank decision for this pair's currencies
    lands within 1 hour, else None. Fail-open (briefing macro gate remains)."""
    try:
        from app.news_engine.context import get_upcoming_macro_events

        events = await get_upcoming_macro_events(lookahead_hours=2, lookback_hours=0) or []
        pair_ccys = {"USDJPY": {"USD", "JPY"}, "EURUSD": {"EUR", "USD"},
                     "GBPUSD": {"GBP", "USD"}, "XAUUSD": {"USD"}}.get(
            instrument.replace("/", ""), set())
        now_utc = datetime.now(timezone.utc)
        for e in events:
            if (e.currency in pair_ccys and str(e.importance).upper() == "HIGH"
                    and e.timestamp <= now_utc + timedelta(hours=1)):
                return e.event_name
    except Exception:
        logger.exception("News blackout check failed; briefing macro gate still applies.")
    return None


async def _place_for_instrument(trade, settings, instrument: str) -> None:
    blocked_event = await _news_blackout(instrument)
    if blocked_event:
        _record(f"News blackout ({instrument}): {blocked_event} within 1h — no new auto entry.")
        return

    try:
        proposal = await trade._build_briefing_proposal(
            instrument, quantity=_effective_quantity(), bypass_primary_lock=True)
    except Exception as exc:
        _state["last_action"] = f"{instrument} check failed: {type(exc).__name__} (no order sent)."
        return
    if not proposal.get("available"):
        _state["last_action"] = f"No order ({instrument}): {proposal.get('reason') or 'no signal.'}"
        return

    signed = trade._verify(str(proposal.get("token", "")).strip())
    account = await trade._bridge_get("/account")
    if account.get("trade_mode") != "DEMO":
        _state["last_action"] = "Refused: MT5 account is not DEMO. Nothing sent."
        return
    if int(account["login"]) != int(signed["login"]):
        _state["last_action"] = "Refused: MT5 login changed since proposal. Nothing sent."
        return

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
            if datetime.now(timezone.utc) - recent.created_at < timedelta(minutes=55):
                _state["last_action"] = f"Signal present but {instrument} was traded within 55 minutes — waiting for the next signal."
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
            _state["last_action"] = f"Signal present but a companion plan is already guiding {instrument} — not stacking."
            return

    stop = float(signed["stop_loss"])
    target = signed.get("take_profit")
    target = float(target) if target is not None else None
    quantity = max(1, int(signed.get("quantity") or 1))
    strategy = signed.get("strategy")
    magic = magic_for(strategy)
    results: list[dict] = []
    for _ in range(quantity):
        res = await trade._bridge_post(
            "/order",
            {
                "symbol": signed["mt5_symbol"],
                "direction": signed["direction"],
                "volume": float(signed["volume"]),
                "stop_loss": stop,
                "take_profit": target,
                "comment": f"TEMBO auto {str(strategy or '')[:16]}".strip(),
                "magic": magic,
            },
        )
        results.append(res)
        if not res.get("success"):
            break
    filled = [r for r in results if r.get("success")]
    first = filled[0] if filled else (results[0] if results else {})
    fill_price = first.get("price") or signed["entry"]

    async with AsyncSessionLocal() as db:
        for res in results:
            db.add(DemoOrder(
                status="FILLED" if res.get("success") else "REJECTED",
                instrument=signed["instrument"],
                timeframe="h1",
                direction=signed["direction"],
                volume=float(signed["volume"]),
                entry_price=float(res.get("price") or signed["entry"]),
                stop_loss=stop,
                take_profit=target,
                risk_usd=None,
                account_login=int(account["login"]),
                account_balance=float(account["balance"]),
                ticket=res.get("order"),
                fill_price=res.get("price"),
                retcode=res.get("retcode"),
                detail=f"AUTO: {res.get('comment')}",
                bridge_response=res,
            ))
        await db.commit()

        if filled:
            from app.companion.engine import validate_plan

            # The plan guides ALL filled orders of this signal, so its risk
            # is per-order risk x fills (2 x 0.5% = 1%), not one order's.
            plan_risk_pct = round(float(settings.demo_execution_risk_pct) * len(filled), 4)
            errors = validate_plan(signed["direction"], float(fill_price), stop, target, plan_risk_pct)
            if not errors:
                db.add(TradeCompanionPlan(
                    instrument=signed["instrument"],
                    timeframe="h1",
                    direction=signed["direction"],
                    entry_price=float(fill_price),
                    stop_loss=stop,
                    take_profit=target,
                    risk_pct=plan_risk_pct,
                    thesis=(f"Auto-trader {strategy or ''} demo (magic {magic}), tickets "
                            f"{', '.join(str(r.get('order')) for r in filled)}"),
                    status="OPEN",
                ))
                await db.commit()

    if filled:
        _state["placed_count"] += len(filled)
        _state["last_ticket"] = first.get("order")
        tickets = ", ".join(str(r.get("order")) for r in filled)
        _record(
            f"PLACED {len(filled)}x {signed['direction']} {signed['volume']} lots {signed['instrument']} "
            f"@ {first.get('price')} (tickets {tickets}), stop {stop}, target {target}."
        )
        logger.info("Demo auto-trader placed %sx %s %s %s tickets=%s",
                    len(filled), signed["direction"], signed["volume"], signed["instrument"], tickets)
        await _notify(
            f"Tembo auto-trade: {signed['direction']} {signed['instrument']}",
            f"{len(filled)}x {signed['volume']} lots @ {first.get('price')} · stop {stop} · target {target} · tickets {tickets}",
            f"tembo-auto-{first.get('order')}",
        )
    else:
        _state["last_action"] = (
            f"MT5 rejected the auto order (retcode {first.get('retcode')}: "
            f"{first.get('comment')}). Nothing opened; will not retry this signal."
        )
        await _notify(
            "Tembo auto order rejected",
            f"MT5 retcode {first.get('retcode')}: {first.get('comment')}. Nothing opened.",
            "tembo-auto-rejected",
        )


async def _tick() -> None:
    settings = get_settings()
    _state["last_check_at"] = datetime.now(timezone.utc).isoformat()
    if not _runtime_enabled() or not settings.enable_demo_execution:
        return

    from app.api.routes import mt5_trade as trade

    # Deal history (8 days): partial-take dedupe + daily/weekly realized P/L.
    try:
        hist = await trade._bridge_get("/history", {"days": 8})
        acct_now = await trade._bridge_get("/account")
        balance_now = float(acct_now["balance"])
        today_pnl = float(hist.get("today_realized_usd") or 0)
        _state["today_realized_usd"] = round(today_pnl, 2)
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        week_pnl = sum(
            float(r["pnl"]) for r in hist.get("deals", [])
            if (r.get("is_exit") if r.get("is_exit") is not None else int(r.get("entry") or 0) == 1)
            and int(r.get("time") or 0) >= int(week_ago.timestamp())
        )
        _state["week_realized_usd"] = round(week_pnl, 2)
        deals = hist.get("deals", [])
    except Exception:
        logger.exception("History fetch failed; failing closed (no new auto order this tick).")
        _record("History check failed (bridge unavailable) — no new order this tick.")
        return

    # Profit management runs even during a halt: winners stay protected.
    # Plan reconciliation first, so phantom guides never block placement.
    await _reconcile_plans(trade, settings)
    await _manage_positions(trade, settings, deals)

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

    for instrument in _auto_instruments():
        try:
            await _place_for_instrument(trade, settings, instrument)
        except Exception:
            logger.exception("Auto placement failed for %s; continuing with next pair.", instrument)


async def auto_trade_loop() -> None:
    while True:
        try:
            await _tick()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Demo auto-trader tick failed; no order was sent by this tick.")
        await _flush_logs()
        await asyncio.sleep(max(20, int(get_settings().demo_auto_check_seconds)))
