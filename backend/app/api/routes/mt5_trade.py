"""Demo-only one-click execution against the MT5 bridge.

Flow (never automatic):
    GET  /mt5/trade/proposal  -> Tembo shows the exact order + a short-lived
                                 signed token.
    POST /mt5/trade/confirm   -> the user pressed Confirm; re-verify everything
                                 and send the order to the bridge.
    GET  /mt5/trade/orders    -> audit trail of everything sent.

Safety layers, all of which must hold at confirm time:
  1. ENABLE_DEMO_EXECUTION must be true (off by default).
  2. The instrument must be the configured forward-test instrument.
  3. Tembo's live decision must still be the same BUY/SELL and still eligible.
  4. The MT5 account must report trade_mode == DEMO and match the login the
     user was shown.
  5. The bridge re-checks DEMO on the live account object right before send.
  6. The token binds instrument/side/volume/entry/stop/target/account and
     expires in 120 seconds, so a stale or edited proposal cannot execute.
"""

import logging
import base64
import hashlib
import hmac
import json
import math
import time
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException

from app.core.config import get_settings

router = APIRouter(prefix="/mt5/trade", tags=["mt5-demo-trade"])
logger = logging.getLogger(__name__)

TOKEN_TTL_SECONDS = 120


def _bridge() -> tuple[str, dict]:
    settings = get_settings()
    if not settings.mt5_bridge_url or not settings.mt5_bridge_token:
        raise HTTPException(
            status_code=503,
            detail="MT5 bridge is not configured (MT5_BRIDGE_URL / MT5_BRIDGE_TOKEN).",
        )
    return (
        settings.mt5_bridge_url.rstrip("/"),
        {"Authorization": f"Bearer {settings.mt5_bridge_token}"},
    )


async def _bridge_get(path: str, params: dict | None = None) -> dict:
    base, headers = _bridge()
    try:
        async with httpx.AsyncClient(headers=headers, timeout=20.0) as client:
            resp = await client.get(f"{base}{path}", params=params)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"MT5 bridge unreachable: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"MT5 bridge error: {resp.text[:300]}")
    return resp.json()


async def _bridge_post(path: str, payload: dict) -> dict:
    base, headers = _bridge()
    try:
        async with httpx.AsyncClient(headers=headers, timeout=30.0) as client:
            resp = await client.post(f"{base}{path}", json=payload)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"MT5 bridge unreachable: {type(exc).__name__}") from exc
    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"MT5 bridge error: {resp.text[:300]}")
    return resp.json()


def _sign(payload: dict) -> str:
    settings = get_settings()
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    body = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    sig = hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def _verify(token: str) -> dict:
    settings = get_settings()
    try:
        body, sig = token.split(".", 1)
        expected = hmac.new(settings.secret_key.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError("bad signature")
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if int(payload["expires_at"]) < int(time.time()):
            raise ValueError("expired")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="This confirmation has expired. Refresh the proposal and confirm again.",
        ) from exc


def _per_order_risk_usd(balance: float) -> float:
    """Per-order risk budget: flat USD override when configured, else % of balance."""
    settings = get_settings()
    flat = float(getattr(settings, "demo_execution_risk_usd", 0) or 0)
    if flat > 0:
        return flat
    return balance * (settings.demo_execution_risk_pct / 100.0)


def _round_step(value: float, step: float) -> float:
    if step <= 0:
        return value
    return math.floor(value / step + 1e-9) * step


async def _breakout_watch(instrument: str, lookback: int = 55) -> dict | None:
    """What the next H1 close would have to do to fire the breakout.

    Mirrors the strategy: the forming candle is compared with the high/low of
    the `lookback` completed candles before it. Purely explanatory; never an
    order signal.
    """
    try:
        from datetime import datetime, timedelta, timezone

        from app.data_engine.market_data import get_market_data_provider
        from app.data_engine.normalizer import normalize_candles

        provider = get_market_data_provider(get_settings().market_data_provider, instrument)
        raw = normalize_candles(await provider.get_candles(instrument, "h1", limit=300))
        now = datetime.now(timezone.utc)
        done = [c for c in raw if c.timestamp + timedelta(hours=1) <= now]
        if len(done) < lookback:
            return None
        window = done[-lookback:]
        channel_high = max(c.high for c in window)
        channel_low = min(c.low for c in window)
        try:
            current = float(await provider.get_current_price(instrument))
        except Exception:
            current = float(done[-1].close)
        if current > channel_high:
            position = "above"
        elif current < channel_low:
            position = "below"
        else:
            position = "inside"
        return {
            "lookback": lookback,
            "channel_high": round(channel_high, 5),
            "channel_low": round(channel_low, 5),
            "current_price": round(current, 5),
            "distance_to_high": round(channel_high - current, 5),
            "distance_to_low": round(current - channel_low, 5),
            "position": position,
            "next_close_utc": (done[-1].timestamp + timedelta(hours=2)).isoformat(),
        }
    except Exception:
        return None


async def _build_proposal() -> dict:
    settings = get_settings()
    if not settings.enable_demo_execution:
        return {"available": False, "reason": "Demo execution is switched off (ENABLE_DEMO_EXECUTION)."}

    instrument = settings.demo_execution_instrument
    from app.api.routes.live import live_decision

    decision = await live_decision(instrument=instrument, timeframe="h1")
    if decision.get("decision") not in {"BUY", "SELL"}:
        watch = await _breakout_watch(instrument)
        return {
            "available": False,
            "instrument": instrument,
            "reason": decision.get("decision_reason")
            or decision.get("message")
            or "No signal on the last completed candle.",
            "watch": watch,
            "context": {
                "regime": (decision.get("market_analysis") or {}).get("regime"),
                "current_price": decision.get("current_price"),
            },
        }
    eligibility = decision.get("paper_eligibility") or {}
    if not eligibility.get("eligible"):
        return {
            "available": False,
            "instrument": instrument,
            "reason": eligibility.get("reason") or "The risk layer did not approve this signal.",
        }

    plan = decision.get("trade_plan") or {}
    entry = plan.get("entry")
    stop = plan.get("stop_loss")
    target = plan.get("take_profit")
    if entry is None or stop is None:
        return {"available": False, "instrument": instrument, "reason": "The decision has no entry/stop yet."}

    direction = decision["decision"]
    account = await _bridge_get("/account")
    if account.get("trade_mode") != "DEMO":
        raise HTTPException(status_code=403, detail="Refusing to trade: MT5 account is not a DEMO account.")

    contract = await _bridge_get("/symbol", {"symbol": settings.demo_execution_instrument.replace("/", "")})
    positions = await _bridge_get("/positions")
    if int(positions.get("count") or 0) and any(
        p.get("symbol") == contract["symbol"] for p in positions.get("positions", [])
    ):
        return {
            "available": False,
            "instrument": instrument,
            "reason": "A position on this symbol is already open. Close it before confirming another.",
        }

    # Freshness expiry (same rule as the Bot briefing): the validated entry
    # is the signal candle's close, backtested at the next open. If the live
    # bridge price has already run >0.5xATR from that close in the trade
    # direction, the signal is stale — refuse instead of inviting a chase.
    atr_value = (decision.get("market_evidence") or {}).get("atr_14")
    if atr_value:
        tick = await _bridge_get("/price", {"symbol": contract["symbol"]})
        live_price = float(tick.get("ask") or 0) if direction == "BUY" else float(tick.get("bid") or 0)
        if live_price > 0:
            directed = (live_price - float(entry)) if direction == "BUY" else (float(entry) - live_price)
            if directed / float(atr_value) > 0.5:
                return {
                    "available": False,
                    "instrument": instrument,
                    "reason": (f"Signal expired: price already ran {directed / float(atr_value):.2f}x ATR from "
                               "the signal close. Entering now is chasing — wait for the next candle."),
                    "watch": await _breakout_watch(instrument),
                }

    balance = float(account["balance"])
    risk_usd = _per_order_risk_usd(balance)
    stop_distance = abs(float(entry) - float(stop))
    if stop_distance <= 0:
        return {"available": False, "instrument": instrument, "reason": "Stop distance is zero; refusing to size."}

    tick_size = float(contract["tick_size"]) or float(contract["point"])
    tick_value = float(contract["tick_value"])
    if tick_size <= 0 or tick_value <= 0:
        return {"available": False, "instrument": instrument, "reason": "MT5 returned no usable tick value."}

    loss_per_lot = (stop_distance / tick_size) * tick_value
    raw_lots = risk_usd / loss_per_lot if loss_per_lot > 0 else 0.0
    lots = _round_step(raw_lots, float(contract["volume_step"]))
    lots = min(lots, float(settings.demo_execution_max_lots), float(contract["volume_max"]))
    if lots < float(contract["volume_min"]):
        return {
            "available": False,
            "instrument": instrument,
            "reason": (
                f"Stop is too wide for this balance: {lots:.2f} lots is below the "
                f"{contract['volume_min']} lot minimum."
            ),
        }

    payload = {
        "instrument": instrument,
        "mt5_symbol": contract["symbol"],
        "direction": direction,
        "volume": round(lots, 2),
        "entry": float(entry),
        "stop_loss": float(stop),
        "take_profit": float(target) if target is not None else None,
        "login": int(account["login"]),
        "expires_at": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    return {
        "available": True,
        "instrument": instrument,
        "mt5_symbol": contract["symbol"],
        "direction": direction,
        "volume": round(lots, 2),
        "entry": float(entry),
        "stop_loss": float(stop),
        "take_profit": float(target) if target is not None else None,
        "risk_usd": round(lots * loss_per_lot, 2),
        "risk_pct": round(lots * loss_per_lot / balance * 100, 3) if balance else settings.demo_execution_risk_pct,
        "stop_distance": round(stop_distance, 5),
        "account": {
            "login": int(account["login"]),
            "server": account.get("server"),
            "balance": balance,
            "equity": account.get("equity"),
            "currency": account.get("currency"),
            "trade_mode": account.get("trade_mode"),
        },
        "contract": {
            "tick_value": tick_value,
            "tick_size": tick_size,
            "volume_step": contract.get("volume_step"),
            "volume_min": contract.get("volume_min"),
        },
        "strategy": {
            "config_id": settings.demo_execution_config_id,
            "reason": decision.get("decision_reason") or (decision.get("strategy") or {}).get("reason"),
        },
        "expires_in_seconds": TOKEN_TTL_SECONDS,
        "watch": await _breakout_watch(instrument),
        "token": _sign(payload),
    }


@router.get("/proposal")
async def demo_trade_proposal() -> dict:
    return await _build_proposal()


@router.post("/confirm")
async def demo_trade_confirm(payload: dict) -> dict:
    settings = get_settings()
    if not settings.enable_demo_execution:
        raise HTTPException(status_code=403, detail="Demo execution is switched off.")
    if not settings.demo_execution_pin:
        raise HTTPException(status_code=403, detail="DEMO_EXECUTION_PIN is not set, so no order can be confirmed.")
    if not hmac.compare_digest(str(payload.get("pin", "")), settings.demo_execution_pin):
        raise HTTPException(status_code=403, detail="Wrong trade PIN.")

    signed = _verify(str(payload.get("token", "")).strip())

    from app.api.routes.live import live_decision

    decision = await live_decision(instrument=signed["instrument"], timeframe="h1")
    if decision.get("decision") != signed["direction"]:
        raise HTTPException(
            status_code=409,
            detail="Tembo's signal changed since the proposal was shown. Confirm a fresh one.",
        )
    if not (decision.get("paper_eligibility") or {}).get("eligible"):
        raise HTTPException(status_code=409, detail="The setup is no longer eligible.")

    account = await _bridge_get("/account")
    if account.get("trade_mode") != "DEMO":
        raise HTTPException(status_code=403, detail="Refusing to trade: MT5 account is not DEMO.")
    if int(account["login"]) != int(signed["login"]):
        raise HTTPException(status_code=409, detail="The MT5 account changed since the proposal was shown.")

    plan = decision.get("trade_plan") or {}
    entry = float(plan.get("entry") or signed["entry"])
    stop = float(plan.get("stop_loss") or signed["stop_loss"])
    target = plan.get("take_profit")
    target = float(target) if target is not None else signed.get("take_profit")

    result = await _bridge_post(
        "/order",
        {
            "symbol": signed["mt5_symbol"],
            "direction": signed["direction"],
            "volume": float(signed["volume"]),
            "stop_loss": stop,
            "take_profit": target,
            "comment": "TEMBO demo",
        },
    )

    from app.database.models import DemoOrder
    from app.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        row = DemoOrder(
            status="FILLED" if result.get("success") else "REJECTED",
            instrument=signed["instrument"],
            timeframe="h1",
            direction=signed["direction"],
            volume=float(signed["volume"]),
            entry_price=entry,
            stop_loss=stop,
            take_profit=target,
            risk_usd=None,
            account_login=int(account["login"]),
            account_balance=float(account["balance"]),
            ticket=result.get("order"),
            fill_price=result.get("price"),
            retcode=result.get("retcode"),
            detail=result.get("comment"),
            bridge_response=result,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        order_id = str(row.id)

    if not result.get("success"):
        raise HTTPException(
            status_code=502,
            detail=(
                f"MT5 rejected the order (retcode {result.get('retcode')}: "
                f"{result.get('comment')}). Nothing was opened."
            ),
        )

    return {
        "status": "FILLED",
        "order_id": order_id,
        "ticket": result.get("order"),
        "fill_price": result.get("price"),
        "volume": result.get("volume"),
        "direction": signed["direction"],
        "instrument": signed["instrument"],
        "stop_loss": stop,
        "take_profit": target,
        "account": {
            "login": int(account["login"]),
            "trade_mode": account.get("trade_mode"),
            "balance": float(account["balance"]),
        },
    }


BRIEFING_INSTRUMENTS = {"EUR/USD", "GBP/USD", "USD/JPY", "XAU/USD"}


async def _briefing_signal(instrument: str) -> dict | None:
    """Current Bot-briefing signal for one instrument, or None if not ready."""
    from app.api.routes.bot import briefing

    result = await briefing(instrument=instrument, timeframe="h1", risk_pct=1.0, account_equity=None)
    if result.get("decision") != "SIGNAL_READY" or not result.get("signal"):
        return result
    return result


def _require_pin(payload: dict) -> None:
    settings = get_settings()
    if not settings.enable_demo_execution:
        raise HTTPException(status_code=403, detail="Demo execution is switched off.")
    if not settings.demo_execution_pin:
        raise HTTPException(status_code=403, detail="DEMO_EXECUTION_PIN is not set, so no order can be confirmed.")
    if not hmac.compare_digest(str(payload.get("pin", "")), settings.demo_execution_pin):
        raise HTTPException(status_code=403, detail="Wrong trade PIN.")


async def _build_briefing_proposal(instrument: str, quantity: int = 1, bypass_primary_lock: bool = False) -> dict:
    settings = get_settings()
    if not settings.enable_demo_execution:
        return {"available": False, "instrument": instrument,
                "reason": "Demo execution is switched off (ENABLE_DEMO_EXECUTION)."}
    instrument = instrument.upper()
    if instrument not in BRIEFING_INSTRUMENTS:
        return {"available": False, "instrument": instrument,
                "reason": f"Demo-confirm is not enabled for {instrument}. Use one of {sorted(BRIEFING_INSTRUMENTS)}."}
    # Discipline lock (owner-agreed 2026-12-14): one primary pair at a time.
    # New bot orders only on the configured primary instrument until the
    # forward test has real statistics. Managing existing positions
    # (close/trail/protect) is unaffected.
    primary = settings.demo_execution_instrument.upper()
    if instrument != primary and not bypass_primary_lock:
        return {"available": False, "instrument": instrument, "primary_instrument": primary,
                "reason": (f"Paused by the one-pair rule: new bot orders run on {primary} only "
                           "until the forward test has real statistics. You can still manage "
                           "open positions on any pair below.")}

    briefing_result = await _briefing_signal(instrument)
    if not briefing_result or briefing_result.get("decision") != "SIGNAL_READY":
        return {
            "available": False,
            "instrument": instrument,
            "reason": (briefing_result or {}).get("decision_reason") or "No Bot-briefing signal right now.",
            "strategy": (briefing_result or {}).get("strategy"),
        }

    direction = briefing_result["signal"]
    plan = briefing_result.get("risk_plan") or {}
    entry = plan.get("suggested_entry")
    stop = plan.get("suggested_stop")
    target = plan.get("suggested_target_2r")
    if entry is None or stop is None:
        return {"available": False, "instrument": instrument,
                "reason": "Signal fired but Tembo could not compute entry/stop from live MT5 equity."}

    account = await _bridge_get("/account")
    if account.get("trade_mode") != "DEMO":
        raise HTTPException(status_code=403, detail="Refusing to trade: MT5 account is not a DEMO account.")

    quantity = max(1, min(int(quantity or 1), int(settings.demo_execution_max_orders or 1)))
    contract = await _bridge_get("/symbol", {"symbol": instrument.replace("/", "")})
    # Multiple positions per symbol are allowed (hedging account). Existing
    # positions are reported, not blocking — the quantity in the signed
    # token is what bounds this batch.
    positions = await _bridge_get("/positions")
    existing_count = sum(1 for p in positions.get("positions", []) if p.get("symbol") == contract["symbol"])

    balance = float(account["balance"])
    stop_distance = abs(float(entry) - float(stop))
    if stop_distance <= 0:
        return {"available": False, "instrument": instrument, "reason": "Stop distance is zero; refusing to size."}

    tick_size = float(contract["tick_size"]) or float(contract["point"])
    tick_value = float(contract["tick_value"])
    if tick_size <= 0 or tick_value <= 0:
        return {"available": False, "instrument": instrument, "reason": "MT5 returned no usable tick value."}

    loss_per_lot = (stop_distance / tick_size) * tick_value
    if loss_per_lot <= 0:
        return {"available": False, "instrument": instrument, "reason": "Cannot compute loss per lot from MT5 tick facts."}

    # MULTIPLIER MODE (owner request, 2026-12-14): each order is sized to
    # risk demo_execution_risk_pct (0.5%) at its stop, and `quantity`
    # multiplies exposure for more profit — and proportionally more loss.
    # Hard bound: existing same-direction risk + this batch may never exceed
    # demo_execution_max_total_risk_pct (5%) of the balance. Quantity is
    # capped down to what the bound allows; the card shows the exact total
    # risk before the PIN press.
    per_order_risk_usd = _per_order_risk_usd(balance)
    risk_budget_usd = balance * (float(settings.demo_execution_max_total_risk_pct) / 100.0)
    same_dir = [p for p in positions.get("positions", [])
                if p.get("symbol") == contract["symbol"] and p.get("type") == direction]
    existing_risk_usd = 0.0
    for p in same_dir:
        p_stop = float(p["stop_loss"]) if p.get("stop_loss") else float(entry)
        p_dist = abs(float(p["price_open"]) - p_stop) if p.get("stop_loss") else stop_distance
        existing_risk_usd += (p_dist / tick_size) * tick_value * float(p["volume"])
    available_risk_usd = risk_budget_usd - existing_risk_usd
    if available_risk_usd <= 0:
        return {"available": False, "instrument": instrument,
                "reason": (f"Total-risk cap reached: {direction} {instrument} already risks "
                           f"${existing_risk_usd:,.2f} at its stops (cap ${risk_budget_usd:,.2f}). "
                           "Close some exposure before adding more.")}

    lots = _round_step(per_order_risk_usd / loss_per_lot, float(contract["volume_step"]))
    lots = min(lots, float(settings.demo_execution_max_lots), float(contract["volume_max"]))
    if lots < float(contract["volume_min"]):
        return {"available": False, "instrument": instrument,
                "reason": (f"Stop is too wide for this balance: {lots:.2f} lots is below the "
                           f"{contract['volume_min']} lot minimum.")}

    per_order_risk = lots * loss_per_lot
    max_qty_by_budget = int(available_risk_usd // per_order_risk) if per_order_risk > 0 else 0
    if max_qty_by_budget < 1:
        return {"available": False, "instrument": instrument,
                "reason": (f"Only ${available_risk_usd:,.2f} of risk headroom remains under the "
                           f"{float(settings.demo_execution_max_total_risk_pct)}% cap — not enough for one order.")}
    if quantity > max_qty_by_budget:
        quantity = max_qty_by_budget

    strategy_name = briefing_result.get("strategy") or "bot_briefing"
    payload = {
        "instrument": instrument,
        "mt5_symbol": contract["symbol"],
        "direction": direction,
        "volume": round(lots, 2),
        "entry": float(entry),
        "stop_loss": float(stop),
        "take_profit": float(target) if target is not None else None,
        "login": int(account["login"]),
        "source": "bot_briefing",
        "strategy": strategy_name,
        "quantity": quantity,
        "expires_at": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    evidence_note = (
        "Bot-briefing signal. Donchian 24/12+EMA200 was clean-room retested on XAU/USD "
        "(PF 1.49R) and is forward-testing on XAU only; on other symbols this is a demo "
        "observation, not a validated edge."
        if strategy_name.startswith("donchian") and instrument != "XAU/USD"
        else "Bot-briefing signal with computed stop/target from live ATR and MT5 equity."
    ) + " Freshness: valid only while price stays within 0.5xATR of the signal close — after that it expires instead of inviting a late chase."
    return {
        "available": True,
        "instrument": instrument,
        "mt5_symbol": contract["symbol"],
        "direction": direction,
        "volume": round(lots, 2),
        "entry": float(entry),
        "stop_loss": float(stop),
        "take_profit": float(target) if target is not None else None,
        "risk_usd": round(lots * loss_per_lot, 2),
        "risk_pct": round(lots * loss_per_lot / balance * 100, 3) if balance else settings.demo_execution_risk_pct,
        "quantity": quantity,
        "total_volume": round(lots * quantity, 2),
        "total_risk_usd": round(lots * loss_per_lot * quantity, 2),
        "total_risk_pct": round(lots * loss_per_lot * quantity / balance * 100, 2) if balance else 0,
        "risk_budget_usd": round(risk_budget_usd, 2),
        "existing_risk_usd": round(existing_risk_usd, 2),
        "existing_positions": existing_count,
        "stop_distance": round(stop_distance, 6),
        "account": {
            "login": int(account["login"]), "server": account.get("server"),
            "balance": balance, "equity": account.get("equity"),
            "currency": account.get("currency"), "trade_mode": account.get("trade_mode"),
        },
        "strategy": {
            "config_id": strategy_name,
            "name": strategy_name,
            "reason": briefing_result.get("decision_reason"),
            "evidence_note": evidence_note,
        },
        "expires_in_seconds": TOKEN_TTL_SECONDS,
        "token": _sign(payload),
    }


@router.get("/briefing-proposal")
async def demo_briefing_proposal(instrument: str = "USD/JPY", quantity: int = 1) -> dict:
    return await _build_briefing_proposal(instrument, quantity=quantity)


@router.post("/briefing-confirm")
async def demo_briefing_confirm(payload: dict) -> dict:
    settings = get_settings()
    if not settings.enable_demo_execution:
        raise HTTPException(status_code=403, detail="Demo execution is switched off.")
    if not settings.demo_execution_pin:
        raise HTTPException(status_code=403, detail="DEMO_EXECUTION_PIN is not set, so no order can be confirmed.")
    if not hmac.compare_digest(str(payload.get("pin", "")), settings.demo_execution_pin):
        raise HTTPException(status_code=403, detail="Wrong trade PIN.")

    signed = _verify(str(payload.get("token", "")).strip())
    if signed.get("source") != "bot_briefing":
        raise HTTPException(status_code=400, detail="This token is not a Bot-briefing proposal. Refresh and confirm again.")

    briefing_result = await _briefing_signal(signed["instrument"])
    if not briefing_result or briefing_result.get("decision") != "SIGNAL_READY" or briefing_result.get("signal") != signed["direction"]:
        raise HTTPException(status_code=409, detail="Tembo's signal changed since the proposal was shown. Confirm a fresh one.")

    account = await _bridge_get("/account")
    if account.get("trade_mode") != "DEMO":
        raise HTTPException(status_code=403, detail="Refusing to trade: MT5 account is not DEMO.")
    if int(account["login"]) != int(signed["login"]):
        raise HTTPException(status_code=409, detail="The MT5 account changed since the proposal was shown.")

    stop = float(signed["stop_loss"])
    target = signed.get("take_profit")
    target = float(target) if target is not None else None
    quantity = max(1, min(int(signed.get("quantity") or 1), int(settings.demo_execution_max_orders or 1)))
    results: list[dict] = []
    for _ in range(quantity):
        res = await _bridge_post(
            "/order",
            {
                "symbol": signed["mt5_symbol"],
                "direction": signed["direction"],
                "volume": float(signed["volume"]),
                "stop_loss": stop,
                "take_profit": target,
                "comment": "TEMBO demo",
            },
        )
        results.append(res)
        if not res.get("success"):
            break
    result = next((r for r in results if r.get("success")), results[0] if results else {})

    from app.database.models import DemoOrder, TradeCompanionPlan
    from app.database.session import AsyncSessionLocal

    fill_price = result.get("price") or signed["entry"]
    companion_id = None
    companion_note = None
    async with AsyncSessionLocal() as db:
        order_id = None
        for res in results:
            row = DemoOrder(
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
                detail=res.get("comment"),
                bridge_response=res,
            )
            db.add(row)
            await db.commit()
            await db.refresh(row)
            order_id = str(row.id)

        # Guide the filled trade: a companion plan gives live HOLD/PROTECT/EXIT
        # evaluation (in R) on the Bot and Companion pages.
        if result.get("success"):
            from sqlalchemy import select

            from app.companion.engine import validate_plan

            errors = validate_plan(signed["direction"], float(fill_price), stop, target,
                                   float(settings.demo_execution_risk_pct))
            existing = (
                await db.execute(
                    select(TradeCompanionPlan).where(
                        TradeCompanionPlan.status == "OPEN",
                        TradeCompanionPlan.instrument == signed["instrument"],
                        TradeCompanionPlan.direction == signed["direction"],
                    )
                )
            ).scalars().first()
            if errors:
                companion_note = "Fill price moved outside the planned stop/target, so no companion plan was created: " + "; ".join(errors)
            elif existing is not None:
                companion_id = str(existing.id)
                companion_note = "An open companion plan already guides this trade."
            else:
                plan_row = TradeCompanionPlan(
                    instrument=signed["instrument"],
                    timeframe="h1",
                    direction=signed["direction"],
                    entry_price=float(fill_price),
                    stop_loss=stop,
                    take_profit=target,
                    risk_pct=float(settings.demo_execution_risk_pct),
                    thesis=f"Bot briefing {signed.get('strategy') or ''} demo-confirm, ticket {result.get('order')}",
                    status="OPEN",
                )
                db.add(plan_row)
                await db.commit()
                await db.refresh(plan_row)
                companion_id = str(plan_row.id)

    filled = [r for r in results if r.get("success")]
    if not filled:
        raise HTTPException(
            status_code=502,
            detail=(f"MT5 rejected the order (retcode {result.get('retcode')}: "
                    f"{result.get('comment')}). Nothing was opened."),
        )

    return {
        "status": "FILLED",
        "order_id": order_id,
        "ticket": result.get("order"),
        "tickets": [r.get("order") for r in filled],
        "quantity_filled": len(filled),
        "quantity_requested": quantity,
        "partial": len(filled) < quantity,
        "fill_price": result.get("price"),
        "volume": result.get("volume"),
        "direction": signed["direction"],
        "instrument": signed["instrument"],
        "stop_loss": stop,
        "take_profit": target,
        "companion_plan_id": companion_id,
        "companion_note": companion_note,
        "account": {
            "login": int(account["login"]),
            "trade_mode": account.get("trade_mode"),
            "balance": float(account["balance"]),
        },
    }


@router.get("/positions")
async def demo_trade_positions() -> dict:
    """Open MT5 positions with protection flags and risk-at-stop totals.

    Risk is grouped by symbol+direction (one idea = one risk), checked
    against the owner's 0.5% rule: if that group's stops all hit together,
    the loss must not exceed demo_execution_risk_pct of the balance.
    """
    settings = get_settings()
    body = await _bridge_get("/positions")
    positions = body.get("positions", [])
    contracts: dict[str, dict] = {}
    for p in positions:
        sym = p.get("symbol", "")
        if sym and sym not in contracts:
            try:
                contracts[sym] = await _bridge_get("/symbol", {"symbol": sym})
            except Exception:
                contracts[sym] = {}
    account = await _bridge_get("/account")
    balance = float(account.get("balance") or 0)
    risk_budget = balance * (float(settings.demo_execution_max_total_risk_pct) / 100.0)

    groups: dict[tuple[str, str], dict] = {}
    for p in positions:
        p["has_stop_loss"] = bool(p.get("stop_loss"))
        p["has_take_profit"] = bool(p.get("take_profit"))
        p["naked"] = not p["has_stop_loss"] or not p["has_take_profit"]
        p["source"] = "bot" if str(p.get("comment") or "").upper().startswith("TEMBO") else "manual"
        contract = contracts.get(p.get("symbol", ""), {})
        tick_size = float(contract.get("tick_size") or contract.get("point") or 0)
        tick_value = float(contract.get("tick_value") or 0)
        if p.get("stop_loss") and tick_size > 0 and tick_value > 0:
            p["risk_usd"] = round(abs(float(p["price_open"]) - float(p["stop_loss"]))
                                  / tick_size * tick_value * float(p["volume"]), 2)
        else:
            p["risk_usd"] = None
        key = (p.get("symbol", ""), p.get("type", ""))
        g = groups.setdefault(key, {"symbol": key[0], "type": key[1], "count": 0,
                                    "volume": 0.0, "risk_usd": 0.0, "floating_profit": 0.0})
        g["count"] += 1
        g["volume"] = round(g["volume"] + float(p.get("volume") or 0), 2)
        g["risk_usd"] = round(g["risk_usd"] + float(p["risk_usd"] or 0), 2)
        g["floating_profit"] = round(g["floating_profit"] + float(p.get("profit") or 0), 2)
    risk_by_group = []
    for g in groups.values():
        g["risk_pct"] = round(g["risk_usd"] / balance * 100, 2) if balance else 0.0
        g["rule_breach"] = g["risk_usd"] > risk_budget + 1e-9
        risk_by_group.append(g)

    return {
        "positions": positions,
        "count": len(positions),
        "naked_count": sum(1 for p in positions if p["naked"]),
        "floating_profit": round(sum(float(p.get("profit") or 0) for p in positions), 2),
        "balance": balance,
        "risk_budget_usd": round(risk_budget, 2),
        "risk_pct_rule": float(settings.demo_execution_max_total_risk_pct),
        "risk_by_group": sorted(risk_by_group, key=lambda g: -g["risk_usd"]),
    }


def _digits_for(symbol: str) -> int:
    if "JPY" in symbol:
        return 3
    if symbol.startswith("XAU"):
        return 2
    return 5


async def _atr_for(instrument: str) -> float | None:
    from app.api.routes.bot import briefing

    result = await briefing(instrument=instrument, timeframe="h1", risk_pct=1.0, account_equity=None)
    return (result.get("risk_plan") or {}).get("atr")


@router.post("/protect")
async def demo_trade_protect(payload: dict) -> dict:
    """Attach SL (2.5xATR from entry) + TP (2R) to naked positions.

    Scope: {"pin": ..., "ticket": N} | {"pin": ..., "symbol": "EUR/USD"} |
    {"pin": ..., "all_naked": true}. Default scope when nothing given:
    all naked positions. Positions that already have SL+TP are untouched
    unless a specific ticket is named.
    """
    _require_pin(payload)
    body = await _bridge_get("/positions")
    positions = body.get("positions", [])
    if payload.get("ticket") is not None:
        targets = [p for p in positions if int(p["ticket"]) == int(payload["ticket"])]
    elif payload.get("symbol"):
        sym = str(payload["symbol"]).replace("/", "").upper()
        targets = [p for p in positions if p["symbol"] == sym and (not p.get("stop_loss") or not p.get("take_profit"))]
    else:
        targets = [p for p in positions if not p.get("stop_loss") or not p.get("take_profit")]

    protected, failed = [], []
    atr_cache: dict[str, float | None] = {}
    for p in targets:
        symbol = p["symbol"]
        instrument = {"EURUSD": "EUR/USD", "GBPUSD": "GBP/USD",
                      "USDJPY": "USD/JPY", "XAUUSD": "XAU/USD"}.get(symbol)
        if instrument is None:
            failed.append({"ticket": p["ticket"], "detail": f"Unsupported symbol {symbol}"})
            continue
        if instrument not in atr_cache:
            atr_cache[instrument] = await _atr_for(instrument)
        atr = atr_cache[instrument]
        if not atr:
            failed.append({"ticket": p["ticket"], "detail": "No ATR available to size the stop"})
            continue
        dist = 2.5 * float(atr)
        entry = float(p["price_open"])
        digits = _digits_for(symbol)
        if p["type"] == "BUY":
            sl, tp = round(entry - dist, digits), round(entry + 2 * dist, digits)
        else:
            sl, tp = round(entry + dist, digits), round(entry - 2 * dist, digits)
        try:
            res = await _bridge_post("/modify", {"ticket": int(p["ticket"]), "stop_loss": sl, "take_profit": tp})
            if res.get("success"):
                protected.append({"ticket": p["ticket"], "symbol": symbol, "stop_loss": sl, "take_profit": tp})
            else:
                failed.append({"ticket": p["ticket"], "detail": f"retcode {res.get('retcode')}: {res.get('comment')}"})
        except HTTPException as exc:
            failed.append({"ticket": p["ticket"], "detail": exc.detail})
    return {"protected": protected, "protected_count": len(protected), "failed": failed, "failed_count": len(failed)}


def fallback_risk_distance(p: dict) -> float:
    """Legacy 1R estimate for positions with no recorded order: TP/2 when a
    2R target exists, else the live stop distance (wrong once trailed)."""
    entry = float(p.get("price_open") or 0)
    tp = float(p.get("take_profit") or 0)
    sl = float(p.get("stop_loss") or 0)
    if tp:
        return abs(tp - entry) / 2.0
    if sl:
        return abs(entry - sl)
    return 0.0


async def initial_risk_map(tickets: list[int]) -> dict[int, float]:
    """1R per position = |fill price - INITIAL stop| from demo_orders.

    The MT5 position ticket equals the ticket of the order that opened it,
    which is what demo_orders.ticket stores. Stops moved later (trail /
    breakeven) never change R."""
    if not tickets:
        return {}
    try:
        from sqlalchemy import select

        from app.database.models import DemoOrder
        from app.database.session import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(DemoOrder.ticket, DemoOrder.fill_price, DemoOrder.entry_price, DemoOrder.stop_loss)
                    .where(DemoOrder.ticket.in_([int(t) for t in tickets]))
                )
            ).all()
    except Exception:
        logger.exception("initial_risk_map lookup failed; falling back to TP/SL estimate.")
        return {}
    out: dict[int, float] = {}
    for ticket, fill, entry, stop in rows:
        price = fill if fill else entry
        if ticket is None or not price or not stop:
            continue
        dist = abs(float(price) - float(stop))
        if dist > 0:
            out[int(ticket)] = dist
    return out


@router.post("/close")
async def demo_trade_close(payload: dict) -> dict:
    """Close positions on the DEMO account at market.

    Scope: {"pin": ..., "ticket": N} | {"pin": ..., "symbol": "EUR/USD"} |
    {"pin": ..., "all": true}. Closing is irreversible — the UI confirms
    first; the PIN is still required here.
    """
    _require_pin(payload)
    body = await _bridge_get("/positions")
    positions = body.get("positions", [])
    if payload.get("ticket") is not None:
        targets = [p for p in positions if int(p["ticket"]) == int(payload["ticket"])]
    elif payload.get("symbol"):
        sym = str(payload["symbol"]).replace("/", "").upper()
        targets = [p for p in positions if p["symbol"] == sym]
    elif payload.get("all_profit"):
        targets = [p for p in positions if float(p.get("profit") or 0) > 0]
    elif payload.get("all_loss"):
        targets = [p for p in positions if float(p.get("profit") or 0) < 0]
    elif payload.get("all"):
        targets = positions
    else:
        raise HTTPException(status_code=400, detail="Provide a ticket, a symbol, all=true, all_profit=true, or all_loss=true.")

    fraction = payload.get("fraction")
    close_comment = str(payload.get("comment") or "TEMBO manual")[:31]
    closed, failed = [], []
    fully_closed: set[int] = set()
    for p in targets:
        try:
            close_payload: dict = {"ticket": int(p["ticket"]), "comment": close_comment}
            if fraction:
                contract = await _bridge_get("/symbol", {"symbol": p["symbol"]})
                step = float(contract.get("volume_step") or 0.01)
                import math as _math
                vol = _math.floor(float(p["volume"]) * float(fraction) / step) * step
                vol = round(vol, 2)
                if vol < float(contract.get("volume_min") or 0.01):
                    # Remainder would be dust: treat take-% as close-all.
                    vol = float(p["volume"])
                close_payload["volume"] = vol
            elif payload.get("volume"):
                # Direct partial volume (auto-trader ladder pre-rounds it
                # against the symbol step/minimum before calling).
                close_payload["volume"] = float(payload["volume"])
            res = await _bridge_post("/close", close_payload)
            if res.get("success"):
                closed.append({"ticket": p["ticket"], "symbol": p["symbol"],
                               "profit_at_close": p.get("profit")})
                # If this was the last slice of the position, close its guide
                # plan too — a phantom OPEN plan blocks new signals/auto-trades.
                partial = (close_payload.get("volume") is not None
                           and float(close_payload["volume"]) < float(p["volume"]))
                if not partial:
                    fully_closed.add(int(p["ticket"]))
                # Remaining = same symbol+side positions NOT closed in this
                # request (the pre-close snapshot still lists the earlier
                # ones, which used to leave the plan OPEN forever).
                remaining = [q for q in positions
                             if q["symbol"] == p["symbol"] and q["type"] == p["type"]
                             and int(q["ticket"]) not in fully_closed]
                if not remaining and not partial:
                    from sqlalchemy import select

                    from app.companion.engine import r_multiple as _r_multiple
                    from app.database.models import TradeCompanionPlan
                    from app.database.session import AsyncSessionLocal

                    async with AsyncSessionLocal() as db:
                        plan = (
                            await db.execute(
                                select(TradeCompanionPlan).where(
                                    TradeCompanionPlan.status == "OPEN",
                                    TradeCompanionPlan.instrument == p["symbol"].replace("USDJPY", "USD/JPY").replace("EURUSD", "EUR/USD").replace("GBPUSD", "GBP/USD").replace("XAUUSD", "XAU/USD"),
                                    TradeCompanionPlan.direction == p["type"],
                                )
                            )
                        ).scalars().first()
                        if plan is not None:
                            exit_price = float(p.get("price_current") or plan.entry_price)
                            plan.exit_price = exit_price
                            plan.r_multiple = _r_multiple(plan.direction, float(plan.entry_price),
                                                          float(plan.stop_loss), exit_price)
                            plan.status = "CLOSED"
                            plan.exit_reason = "Position closed via Bot close button"
                            plan.closed_at = datetime.now(timezone.utc)
                            await db.commit()
            else:
                failed.append({"ticket": p["ticket"], "detail": f"retcode {res.get('retcode')}: {res.get('comment')}"})
        except HTTPException as exc:
            failed.append({"ticket": p["ticket"], "detail": exc.detail})
    return {"closed": closed, "closed_count": len(closed), "failed": failed, "failed_count": len(failed)}


@router.post("/trail")
async def demo_trade_trail(payload: dict) -> dict:
    """Lock in profit by trailing stops. The '+$16 became +$4' fix.

    Rules (same ladder as the Trade Companion guidance):
      below +1R  -> leave the stop alone (nothing earned yet)
      +1R..+2R   -> move stop to breakeven (entry): worst case is scratch
      beyond +2R -> lock (R-1)R: at +3R the stop locks +2R, and so on
    The stop only ever moves in the trader's favour. Scope: ticket /
    symbol / all (default: every open position with a stop).
    R is measured against the INITIAL stop recorded at entry (demo_orders);
    positions without a record fall back to TP/2, else the current stop.
    bot_only=true (the auto-trader) restricts it to auto-trader positions so
    the owner's manual stops are never moved automatically.
    """
    _require_pin(payload)
    body = await _bridge_get("/positions")
    positions = body.get("positions", [])
    if payload.get("bot_only"):
        from app.auto_trader import is_bot_position

        positions = [p for p in positions if is_bot_position(p)]
    if payload.get("ticket") is not None:
        targets = [p for p in positions if int(p["ticket"]) == int(payload["ticket"])]
    elif payload.get("symbol"):
        sym = str(payload["symbol"]).replace("/", "").upper()
        targets = [p for p in positions if p["symbol"] == sym]
    else:
        targets = positions

    risk_map = await initial_risk_map([int(p["ticket"]) for p in targets])
    actions, skipped = [], []
    for p in targets:
        entry = float(p["price_open"])
        current = float(p.get("price_current") or entry)
        sl = float(p.get("stop_loss") or 0)
        tp = float(p.get("take_profit") or 0)
        is_buy = p.get("type") == "BUY"
        risk_dist = risk_map.get(int(p["ticket"])) or fallback_risk_distance(p)
        if not risk_dist:
            skipped.append({"ticket": p["ticket"], "detail": "No stop-loss or take-profit to trail from — protect it first."})
            continue
        if risk_dist <= 0:
            skipped.append({"ticket": p["ticket"], "detail": "Cannot measure the original risk distance."})
            continue
        move = (current - entry) if is_buy else (entry - current)
        r_value = round(move / risk_dist, 2)
        if r_value <= 0:
            skipped.append({"ticket": p["ticket"],
                            "detail": f"At {r_value:+.2f}R — not in profit yet, nothing to lock."})
            continue
        # Lock half the current gain at any profit; beyond +2R the ladder
        # takes over (lock (R-1)R, capped +3R). The stop only ever ratchets
        # in the trader's favour (already_better check below).
        if r_value >= 2.0:
            lock_dist = min(r_value - 1.0, 3.0) * risk_dist
        else:
            lock_dist = 0.5 * abs(move)
        lock_r = lock_dist / risk_dist if risk_dist else 0.0
        digits = _digits_for(p["symbol"])
        new_sl = round(entry + lock_dist, digits) if is_buy else round(entry - lock_dist, digits)
        already_better = (is_buy and sl and new_sl <= sl) or (not is_buy and sl and new_sl >= sl)
        if already_better:
            skipped.append({"ticket": p["ticket"],
                            "detail": f"At {r_value:+.2f}R the stop already locks as much as this rule allows."})
            continue
        try:
            res = await _bridge_post("/modify", {"ticket": int(p["ticket"]), "stop_loss": new_sl})
            if res.get("success"):
                locked_usd = lock_r * risk_dist
                actions.append({
                    "ticket": p["ticket"], "symbol": p["symbol"], "type": p["type"],
                    "r_multiple": r_value, "old_stop": sl, "new_stop": new_sl,
                    "take_profit": tp,
                    "detail": (f"{p['symbol']} {p['type']} at {r_value:+.2f}R: stop moved "
                               f"{sl or '—'} → {new_sl} (locks {lock_r:g}R)."),
                })
            else:
                skipped.append({"ticket": p["ticket"],
                                "detail": f"MT5 refused (retcode {res.get('retcode')}): {res.get('comment')}"})
        except HTTPException as exc:
            skipped.append({"ticket": p["ticket"], "detail": str(exc.detail)})
    return {"actions": actions, "trailed_count": len(actions), "skipped": skipped, "skipped_count": len(skipped)}


@router.get("/review")
async def demo_trade_review(days: int = 7) -> dict:
    """Weekly scoreboard from real MT5 deal history: net P/L, win rate,
    profit factor, best/worst, per-symbol breakdown. Read-only."""
    hist = await _bridge_get("/history", {"days": int(days) + 1})
    now_ts = int(time.time())
    cutoff = now_ts - int(days) * 86400
    outs = [r for r in hist.get("deals", [])
            if (r.get("is_exit") if r.get("is_exit") is not None else int(r.get("entry") or 0) == 1)
            and int(r.get("time") or 0) >= cutoff]
    pnls = [float(r["pnl"]) for r in outs]
    gross_wins = sum(p for p in pnls if p > 0)
    gross_losses = abs(sum(p for p in pnls if p < 0))
    by_symbol: dict[str, dict] = {}
    for r in outs:
        g = by_symbol.setdefault(r["symbol"], {"symbol": r["symbol"], "deals": 0, "net_pnl": 0.0})
        g["deals"] += 1
        g["net_pnl"] = round(g["net_pnl"] + float(r["pnl"]), 2)
    return {
        "days": int(days),
        "closed_deals": len(outs),
        "wins": sum(1 for p in pnls if p > 0),
        "losses": sum(1 for p in pnls if p < 0),
        "win_rate_pct": round(100.0 * sum(1 for p in pnls if p > 0) / len(pnls), 1) if pnls else None,
        "net_pnl_usd": round(sum(pnls), 2),
        "profit_factor": round(gross_wins / gross_losses, 3) if gross_losses > 0 else None,
        "best_deal_usd": round(max(pnls), 2) if pnls else None,
        "worst_deal_usd": round(min(pnls), 2) if pnls else None,
        "today_realized_usd": hist.get("today_realized_usd"),
        "by_symbol": sorted(by_symbol.values(), key=lambda g: -abs(g["net_pnl"])),
    }


@router.get("/orders")
async def demo_trade_orders(limit: int = 20) -> dict:
    from sqlalchemy import select

    from app.database.models import DemoOrder
    from app.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(select(DemoOrder).order_by(DemoOrder.created_at.desc()).limit(max(1, min(limit, 100))))
        ).scalars().all()
    return {
        "orders": [
            {
                "id": str(r.id),
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "status": r.status,
                "instrument": r.instrument,
                "direction": r.direction,
                "volume": r.volume,
                "entry_price": r.entry_price,
                "stop_loss": r.stop_loss,
                "take_profit": r.take_profit,
                "ticket": r.ticket,
                "fill_price": r.fill_price,
                "retcode": r.retcode,
                "detail": r.detail,
            }
            for r in rows
        ],
        "count": len(rows),
    }
