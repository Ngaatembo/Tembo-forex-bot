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
from app.risk_guards import entry_window_allows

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
    return max(1, min(int(raw), 10))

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


async def _risk_get(key: str) -> float | None:
    try:
        from app.database.models import RiskState
        from app.database.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            row = await db.get(RiskState, key)
            return float(row.value) if row is not None and row.value is not None else None
    except Exception:
        logger.exception("risk_state read failed for %s", key)
        return None


async def _risk_set(key: str, value: float) -> None:
    try:
        from app.database.models import RiskState
        from app.database.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            row = await db.get(RiskState, key)
            if row is None:
                db.add(RiskState(key=key, value=float(value)))
            else:
                row.value = float(value)
            await db.commit()
    except Exception:
        logger.exception("risk_state write failed for %s", key)


async def _risk_delete(key: str) -> None:
    try:
        from app.database.models import RiskState
        from app.database.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            row = await db.get(RiskState, key)
            if row is not None:
                await db.delete(row)
                await db.commit()
    except Exception:
        logger.exception("risk_state delete failed for %s", key)


def _entry_window_cached() -> tuple[int, int]:
    cached = _state.get("entry_window")
    if cached:
        return int(cached[0]), int(cached[1])
    settings = get_settings()
    return int(settings.demo_entry_window_start_hour), int(settings.demo_entry_window_end_hour)


async def _load_entry_window() -> tuple[int, int]:
    start = await _risk_get("entry_window_start")
    end = await _risk_get("entry_window_end")
    settings = get_settings()
    s = int(start) if start is not None else int(settings.demo_entry_window_start_hour)
    e = int(end) if end is not None else int(settings.demo_entry_window_end_hour)
    _state["entry_window"] = (s, e)
    return s, e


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
        "guard_ctx": _state.get("guard_ctx"),
        "entry_window": {
            "start_hour": _entry_window_cached()[0],
            "end_hour": _entry_window_cached()[1],
            "in_window": entry_window_allows(datetime.now(timezone.utc), *_entry_window_cached()),
        },
        "note": (
            "Demo auto-trader (Phase 1 validated exits): XAU/USD Donchian and USD/JPY "
            "session only, one order per signal, broker stop attached, no fixed "
            "take-profit — Donchian exits on the opposite channel close, session on "
            "its 3xATR chandelier / 18:00-bar rule. Daily/weekly loss halts and the "
            "news blackout still apply. Real money stays off."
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
        _state["quantity_override"] = max(1, min(int(payload["quantity"]), 10))
        _record(f"Orders-per-signal set to {_state['quantity_override']}x by owner.")
    if "entry_window_start" in payload or "entry_window_end" in payload:
        start_h = int(payload.get("entry_window_start", _entry_window_cached()[0]))
        end_h = int(payload.get("entry_window_end", _entry_window_cached()[1]))
        if not (0 <= start_h < end_h <= 24):
            raise HTTPException(status_code=400, detail="Entry window must satisfy 0 <= start < end <= 24 (UTC hours).")
        await _risk_set("entry_window_start", float(start_h))
        await _risk_set("entry_window_end", float(end_h))
        _state["entry_window"] = (start_h, end_h)
        _record(f"Entry window set to {start_h:02d}:00-{end_h:02d}:00 UTC by owner.")
    if payload.get("flatten"):
        # Kill-switch flatten option: close every bot-opened position now.
        try:
            from app.api.routes import mt5_trade as _trade

            body = await _trade._bridge_get("/positions")
            closed_n = 0
            for p in body.get("positions", []):
                if not is_bot_position(p):
                    continue
                res = await _trade.demo_trade_close(
                    {"pin": settings.demo_execution_pin, "ticket": int(p["ticket"]),
                     "comment": "TEMBO manual"})
                closed_n += int(res.get("closed_count") or 0)
            _record(f"FLATTEN: closed {closed_n} bot position(s) via kill-switch option.")
            await _notify("Tembo flattened bot positions", f"Closed {closed_n} bot position(s).", "tembo-auto-flatten")
        except Exception:
            logger.exception("Kill-switch flatten failed.")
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
        if enabled:
            # Manual restart semantics for the HWM kill: re-enabling by the
            # owner clears the halt and re-anchors the high-water mark.
            await _risk_delete("hwm_halt")
            await _risk_delete("hwm_equity")
            _record("HWM halt cleared by owner re-enable (manual restart).")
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


async def _completed_h1(settings, instrument: str):
    """Completed H1 candles (true UTC) for policy evaluation."""
    from app.data_engine.market_data import get_market_data_provider
    from app.data_engine.normalizer import normalize_candles

    provider = get_market_data_provider(settings.market_data_provider, instrument)
    raw = normalize_candles(await provider.get_candles(instrument, "h1", limit=300))
    now = datetime.now(timezone.utc)
    return [c for c in raw if c.timestamp + timedelta(hours=1) <= now]


def _digits_for(sym: str) -> int:
    return 3 if sym.endswith("JPY") else 2 if sym.startswith("XAU") else 5


async def _manage_positions(trade, settings, deals: list[dict]) -> None:
    """Phase 1 per-strategy exit policies (validated exits only):

    Donchian (XAU/USD): no TP; close at market when a completed close
    breaks the opposite 12-bar channel; broker SL ratcheted toward the
    channel extreme between bars.
    Session (USD/JPY): 3xATR chandelier from best close ratcheted into
    the broker SL; forced flat from 19:00 UTC (the 18:00-bar exit).
    Bot positions only (magic-tagged or legacy TEMBO auto); manual trades
    are never managed here. Generic ladder/trail/time-stop no longer run
    for bot positions — manual buttons remain available.
    """
    try:
        from sqlalchemy import select

        from app.database.models import DemoOrder
        from app.database.session import AsyncSessionLocal
        from app.exit_policy import (
            donchian_ratchet_sl,
            donchian_state,
            policy_for_magic,
            session_chandelier_sl,
            session_flatten_due,
        )
        from app.technical_engine.features import calculate_feature_snapshots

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

        pos_now = await trade._bridge_get("/positions")
        bot_positions = [p for p in pos_now.get("positions", []) if is_bot_position(p)]
        now_utc = datetime.now(timezone.utc)
        candles_cache: dict[str, list] = {}
        atr_cache: dict[str, float | None] = {}

        for p in bot_positions:
            ticket = int(p["ticket"])
            sym = p["symbol"]
            instrument = {"XAUUSD": "XAU/USD", "USDJPY": "USD/JPY"}.get(sym)
            policy = policy_for_magic(p.get("magic")) or (
                "donchian" if sym == "XAUUSD" else "session" if sym == "USDJPY" else None
            )
            if policy is None or instrument is None:
                continue

            if instrument not in candles_cache:
                candles_cache[instrument] = await _completed_h1(settings, instrument)
                snaps = calculate_feature_snapshots(candles_cache[instrument])
                atr_cache[instrument] = float(snaps[-1].atr_14) if snaps and snaps[-1].atr_14 else None
            candles = candles_cache[instrument]
            atr = atr_cache[instrument]
            bars = [(float(c.high), float(c.low), float(c.close)) for c in candles]
            digits = _digits_for(sym)
            cur_sl = float(p.get("stop_loss") or 0)

            if policy == "donchian":
                st = donchian_state(p["type"], bars)
                if st["exit"]:
                    closed = await trade.demo_trade_close(
                        {"pin": settings.demo_execution_pin, "ticket": ticket,
                         "comment": "TEMBO chanexit"})
                    if closed.get("closed_count"):
                        kind = "reverse signal" if st["reverse"] else "channel exit"
                        msg = (f"AUTO CHANEXIT: {sym} {p['type']} ticket {ticket} closed on "
                               f"{kind} (close beyond opposite 12-bar channel).")
                        _record(msg)
                        await _notify("Tembo Donchian exit", msg, f"tembo-chanexit-{ticket}")
                    continue
                cand = donchian_ratchet_sl(p["type"], bars, atr, cur_sl)
                if cand is not None:
                    cand_r = round(cand, digits)
                    res = await trade._bridge_post("/modify", {"ticket": ticket, "stop_loss": cand_r})
                    if res.get("success"):
                        msg = (f"AUTO RATCHET: {sym} {p['type']} ticket {ticket} broker SL "
                               f"{cur_sl} -> {cand_r} (channel extreme, offline-safe).")
                        _record(msg)
                        await _notify("Tembo moved stop (channel ratchet)", msg, f"tembo-ratchet-{ticket}")
                continue

            # session policy
            if session_flatten_due(now_utc):
                closed = await trade.demo_trade_close(
                    {"pin": settings.demo_execution_pin, "ticket": ticket,
                     "comment": "TEMBO 18utc"})
                if closed.get("closed_count"):
                    msg = (f"AUTO 18UTC FLAT: session {sym} {p['type']} ticket {ticket} "
                           "closed by the validated 18:00-bar rule.")
                    _record(msg)
                    await _notify("Tembo session flat (18:00 rule)", msg, f"tembo-18utc-{ticket}")
                continue
            created = entry_times.get(ticket)
            since = [c for c in candles if created is None or c.timestamp >= created]
            closes_since = [float(c.close) for c in since] or [float(candles[-1].close)]
            cand = session_chandelier_sl(p["type"], closes_since, atr, cur_sl)
            if cand is not None:
                cand_r = round(cand, digits)
                res = await trade._bridge_post("/modify", {"ticket": ticket, "stop_loss": cand_r})
                if res.get("success"):
                    msg = (f"AUTO CHANDELIER: {sym} {p['type']} ticket {ticket} broker SL "
                           f"{cur_sl} -> {cand_r} (3xATR from best close).")
                    _record(msg)
                    await _notify("Tembo chandelier stop moved", msg, f"tembo-chand-{ticket}")
    except Exception:
        logger.exception("Auto profit-management (Phase 1 policies) failed; continuing.")


async def _news_blackout(instrument: str) -> str | None:
    """Event name if a HIGH central-bank decision for this pair's currencies
    lands within 1 hour, else None. Fail-open (briefing macro gate remains)."""
    from app.risk_guards import nfp_window_reason

    nfp = nfp_window_reason(datetime.now(timezone.utc))
    if nfp:
        return nfp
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


# Phase 1: auto entries only on the two validated setups.
VALIDATED_AUTO_INSTRUMENTS = {"XAU/USD": "donchian", "USD/JPY": "session"}


async def _place_for_instrument(trade, settings, instrument: str) -> None:
    ctx = _state.get("guard_ctx") or {}
    if ctx.get("pause_active"):
        _state["last_action"] = (
            f"No order ({instrument}): loss pause — {ctx.get('loss_streak', 3)} consecutive bot losses "
            "within 24h. Auto entries paused."
        )
        return
    if int(ctx.get("bot_open_count") or 0) >= 3:
        _state["last_action"] = f"No order ({instrument}): max bot positions (3) already open."
        return
    if instrument not in VALIDATED_AUTO_INSTRUMENTS:
        _state["last_action"] = (
            f"No order ({instrument}): Phase 1 restricts auto entries to validated pairs "
            "(XAU/USD Donchian, USD/JPY session). Experimental pairs stay manual/shadow."
        )
        return
    # Owner entry window (UTC): outside your hours, no new auto entries.
    from app.risk_guards import entry_window_allows

    ws, we = _entry_window_cached()
    if not entry_window_allows(datetime.now(timezone.utc), ws, we):
        _state["last_action"] = (
            f"No order ({instrument}): outside your entry window "
            f"({ws:02d}:00-{we:02d}:00 UTC). Entries resume at {ws:02d}:00 UTC."
        )
        return

    blocked_event = await _news_blackout(instrument)
    if blocked_event:
        _record(f"News blackout ({instrument}): {blocked_event} within 1h — no new auto entry.")
        return

    try:
        # Orders per signal: owner-chosen (1x/2x selector), still bounded by
        # the proposal builder's per-direction 1% total-risk cap.
        proposal = await trade._build_briefing_proposal(
            instrument, quantity=_effective_quantity(), bypass_primary_lock=True)
    except Exception as exc:
        _state["last_action"] = f"{instrument} check failed: {type(exc).__name__} (no order sent)."
        return
    if not proposal.get("available"):
        _state["last_action"] = f"No order ({instrument}): {proposal.get('reason') or 'no signal.'}"
        return

    # USD-bucket cap: existing bot risk + this order must stay <= 1.5% equity.
    from app.risk_guards import bucket_breach

    if bucket_breach(float(ctx.get("bucket_risk_usd") or 0),
                     float(proposal.get("total_risk_usd") or proposal.get("risk_usd") or 0),
                     float(ctx.get("equity_now") or 0)):
        _state["last_action"] = (
            f"No order ({instrument}): USD-bucket cap — open bot risk "
            f"${float(ctx.get('bucket_risk_usd') or 0):,.2f} + this signal would exceed 1.5% of equity."
        )
        return

    signed = trade._verify(str(proposal.get("token", "")).strip())

    # Session entry gate (validated v3turbo): 07:00-12:00 UTC, never Mondays.
    if signed.get("strategy") == "session_breakout":
        from app.exit_policy import session_entry_allowed

        if not session_entry_allowed(datetime.now(timezone.utc)):
            _state["last_action"] = (
                "No order (USD/JPY): session signal outside the validated entry window "
                "(07:00-12:00 UTC, no Mondays) — skipped."
            )
            return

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
    strategy = signed.get("strategy")
    # Phase 1 validated exits carry NO fixed take-profit: Donchian exits on
    # the opposite channel, session on its chandelier / 18:00-bar rule.
    if strategy in ("donchian_24_12_ema200", "session_breakout"):
        target = None
    else:
        target = signed.get("take_profit")
        target = float(target) if target is not None else None
    quantity = max(1, int(signed.get("quantity") or 1))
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
            _bal = float(account["balance"])
            _eff_pct = (float(settings.demo_execution_risk_usd) / _bal * 100.0
                        if float(getattr(settings, "demo_execution_risk_usd", 0) or 0) > 0
                        else float(settings.demo_execution_risk_pct))
            plan_risk_pct = round(_eff_pct * len(filled), 4)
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


async def _evaluate_guards(trade, settings, hist: dict, balance_now: float, equity_now: float) -> dict:
    """Phase 2 equity guards. Returns a context dict for placement checks;
    flatten_and_halt=True means bot positions were flattened and no new
    entries may be placed this tick."""
    from app.risk_guards import (
        HWM_DRAWDOWN_PCT,
        MAX_BOT_POSITIONS,
        consecutive_losses,
        equity_breach,
        pause_active,
        position_nets,
        server_day_key,
    )

    now = datetime.now(timezone.utc)
    now_ts = int(now.timestamp())
    offset = int(hist.get("server_utc_offset_seconds") or 7200)
    day_key = server_day_key(now, offset)
    sod_key = f"sod_equity:{day_key}"
    sod = await _risk_get(sod_key)
    if sod is None:
        sod = equity_now
        await _risk_set(sod_key, sod)
    hwm = await _risk_get("hwm_equity")
    if hwm is None or equity_now > hwm:
        hwm = equity_now
        await _risk_set("hwm_equity", hwm)
    was_hwm_halt = bool(await _risk_get("hwm_halt"))
    hwm_halt = was_hwm_halt or equity_breach(equity_now, hwm, HWM_DRAWDOWN_PCT)
    if hwm_halt and not was_hwm_halt:
        await _risk_set("hwm_halt", 1.0)
    daily_equity_halt = equity_breach(equity_now, sod, 2.0)

    pos_now = await trade._bridge_get("/positions")
    bot_pos = [p for p in pos_now.get("positions", []) if is_bot_position(p)]

    # Consecutive-loss pause from real bot position outcomes.
    streak = 0
    last_loss_ts = 0
    paused = False
    try:
        from sqlalchemy import select

        from app.database.models import DemoOrder
        from app.database.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            tickets = (await db.execute(
                select(DemoOrder.ticket).where(DemoOrder.ticket.is_not(None)).limit(300)
            )).scalars().all()
        nets = position_nets(hist.get("deals", []), {int(t) for t in tickets if t})
        streak = consecutive_losses([n for _, n in nets])
        last_loss_ts = nets[-1][0] if nets and streak > 0 else 0
        paused = pause_active(streak, last_loss_ts, now_ts)
    except Exception:
        logger.exception("Consecutive-loss evaluation failed; treating as not paused.")

    # USD-bucket open risk (all tracked pairs are USD-quoted).
    bucket_risk = 0.0
    try:
        risk_map = await trade.initial_risk_map([int(p["ticket"]) for p in bot_pos])
        contracts: dict[str, dict] = {}
        for p in bot_pos:
            sym = p["symbol"]
            if sym not in contracts:
                contracts[sym] = await trade._bridge_get("/symbol", {"symbol": sym})
            dist = risk_map.get(int(p["ticket"])) or trade.fallback_risk_distance(p)
            ts = float(contracts[sym].get("tick_size") or contracts[sym].get("point") or 0)
            tv = float(contracts[sym].get("tick_value") or 0)
            if dist and ts > 0 and tv > 0:
                bucket_risk += (float(dist) / ts) * tv * float(p["volume"])
    except Exception:
        logger.exception("Bucket-risk evaluation failed; assuming 0 (placement caps still apply).")

    ctx = {
        "equity_now": round(equity_now, 2),
        "sod_equity": round(float(sod), 2),
        "hwm_equity": round(float(hwm), 2),
        "hwm_halt": bool(hwm_halt),
        "daily_equity_halt": bool(daily_equity_halt),
        "bot_open_count": len(bot_pos),
        "bucket_risk_usd": round(bucket_risk, 2),
        "loss_streak": streak,
        "pause_active": bool(paused),
        "flatten_and_halt": False,
    }

    if daily_equity_halt or hwm_halt:
        closed_n = 0
        for p in bot_pos:
            try:
                res = await trade.demo_trade_close(
                    {"pin": settings.demo_execution_pin, "ticket": int(p["ticket"]),
                     "comment": "TEMBO riskflat"})
                closed_n += int(res.get("closed_count") or 0)
            except Exception:
                logger.exception("Risk flatten close failed for ticket %s.", p.get("ticket"))
        reason = ("HWM drawdown kill (-8% from peak): manual restart required."
                  if hwm_halt else
                  f"Daily equity stop: equity ${equity_now:,.2f} vs start-of-day ${float(sod):,.2f} (-2%).")
        ctx["flatten_and_halt"] = True
        _record(f"RISK GUARD: {reason} Flattened {closed_n} bot position(s); no new auto trades.")
        await _notify("Tembo risk guard triggered", f"{reason} Flattened {closed_n} bot position(s).", "tembo-risk-guard")
    return ctx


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

    # Phase 2 equity guards (flatten + halt on breach; context for placement).
    try:
        equity_now = float(acct_now.get("equity") or balance_now)
        guard_ctx = await _evaluate_guards(trade, settings, hist, balance_now, equity_now)
        _state["guard_ctx"] = guard_ctx
        if guard_ctx.get("flatten_and_halt"):
            return
    except Exception:
        logger.exception("Risk-guard evaluation failed; proceeding with realized halts only.")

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

    await _load_entry_window()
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
