"""Pure Trade Companion evaluation engine (no I/O, no broker access).

Rules are deterministic and documented in priority order. evaluate_companion
answers one question for an OPEN plan: "given the current price, the latest
completed-candle features and the macro risk level, what should the trader
consider doing next, and why?" It never returns an order instruction for a
broker; action labels are advice to the human (HOLD / PROTECT / REDUCE / EXIT).
"""

from __future__ import annotations

MAX_RISK_PCT = 5.0  # hard companion cap regardless of account settings


def validate_plan(direction: str, entry: float, stop: float, target: float | None, risk_pct: float) -> list[str]:
    errors: list[str] = []
    if direction not in {"BUY", "SELL"}:
        errors.append("direction must be BUY or SELL")
        return errors
    if entry <= 0 or stop <= 0 or (target is not None and target <= 0):
        errors.append("prices must be positive")
        return errors
    if risk_pct <= 0 or risk_pct > MAX_RISK_PCT:
        errors.append(f"risk_pct must be > 0 and <= {MAX_RISK_PCT}")
    if direction == "BUY":
        if stop >= entry:
            errors.append("for BUY, stop_loss must be below entry_price")
        if target is not None and target <= entry:
            errors.append("for BUY, take_profit must be above entry_price")
    else:
        if stop <= entry:
            errors.append("for SELL, stop_loss must be above entry_price")
        if target is not None and target >= entry:
            errors.append("for SELL, take_profit must be below entry_price")
    return errors


def r_multiple(direction: str, entry: float, stop: float, price: float) -> float:
    risk = abs(entry - stop)
    if risk <= 0:
        return 0.0
    return (price - entry) / risk if direction == "BUY" else (entry - price) / risk


def _suggested_stop(direction: str, entry: float, risk_distance: float, r_value: float) -> float | None:
    """Breakeven at +1R, then lock +1R at +2R and trail by 1R beyond that."""
    if r_value < 1.0:
        return None
    lock_r = 0.0 if r_value < 2.0 else min(r_value - 1.0, 3.0)
    if direction == "BUY":
        return entry + lock_r * risk_distance
    return entry - lock_r * risk_distance


def evaluate_companion(
    *,
    direction: str,
    entry: float,
    stop: float,
    target: float | None,
    current_price: float | None,
    regime: str | None = None,
    rsi_14: float | None = None,
    macro_level: str | None = None,
) -> dict:
    risk_distance = abs(entry - stop)
    price = current_price
    # Round before comparing: at exactly +2R, raw float maths gives 1.9999...R,
    # which must not flip PROTECT_PROFITS / the suggested stop at the boundary.
    r_value = round(r_multiple(direction, entry, stop, price), 6) if price is not None else None

    trend_against = (
        (direction == "BUY" and regime == "TRENDING_DOWN")
        or (direction == "SELL" and regime == "TRENDING_UP")
    )
    trend_with = (
        (direction == "BUY" and regime == "TRENDING_UP")
        or (direction == "SELL" and regime == "TRENDING_DOWN")
    )
    rsi_extreme_against = (
        (direction == "BUY" and rsi_14 is not None and rsi_14 >= 75)
        or (direction == "SELL" and rsi_14 is not None and rsi_14 <= 25)
    )
    macro_high = bool(macro_level and str(macro_level).upper() in {"HIGH", "EXTREME", "BLOCKED"})

    stop_breached = price is not None and (
        (direction == "BUY" and price <= stop) or (direction == "SELL" and price >= stop)
    )
    target_hit = (
        price is not None and target is not None
        and ((direction == "BUY" and price >= target) or (direction == "SELL" and price <= target))
    )

    # Priority-ordered guidance. First match wins; reasons always explain.
    if price is None:
        action, headline = "WATCH_NO_DATA", "No live price right now — plan levels still apply"
        reasons = ["Tembo could not fetch a current price (market may be closed). Your stop/target are unchanged; re-check when the market reopens."]
    elif stop_breached:
        action, headline = "EXIT_NOW", "Stop level reached — thesis invalidated"
        reasons = [f"Price has reached/passed your stop ({r_value:+.2f}R). The plan said exit here; do not widen the stop to hope."]
    elif target_hit:
        action, headline = "TAKE_PROFIT_ZONE", "Target reached — secure your plan's profit"
        reasons = [f"Price reached your take-profit ({r_value:+.2f}R). Consider closing or taking partial profit per your plan."]
    elif macro_high:
        action, headline = "REDUCE_OR_WAIT", "High-impact news risk is imminent"
        reasons = [f"Macro risk is {macro_level}. Spread/spike risk is elevated — consider reducing size or waiting for the event to pass."]
    elif r_value is not None and r_value >= 1.0 and trend_against:
        action, headline = "PROTECT_AND_WATCH", "In profit but trend has turned against you"
        reasons = [
            f"You are +{r_value:.2f}R, but the H1 regime ({regime}) now opposes a {direction}.",
            "Consider tightening the stop toward breakeven and being ready to exit if momentum confirms.",
        ]
    elif r_value is not None and r_value >= 1.0:
        action, headline = "PROTECT_PROFITS", "Trade is working — protect it"
        reasons = [
            f"You are +{r_value:.2f}R. Move risk management in your favour (see suggested stop) and let the target work.",
        ]
        if rsi_extreme_against:
            reasons.append(f"RSI {rsi_14:.0f} is stretched against new momentum in your direction — avoid adding.")
    elif r_value is not None and r_value <= -0.5 and trend_against:
        action, headline = "EXIT_CONSIDER", "Losing and trend against you — thesis weakening"
        reasons = [
            f"You are {r_value:.2f}R and the regime is {regime}, against your {direction}.",
            "This is the moment plans are for: consider exiting before the stop instead of hoping for a reversal.",
        ]
    elif trend_against:
        action, headline = "WATCH_CLOSE", "Trend is against your trade"
        reasons = [f"H1 regime is {regime}, opposing your {direction}. Stay honest: if price also breaks structure, exit per plan."]
    elif r_value is not None and r_value <= -0.75:
        action, headline = "NO_ADDING", "Approaching stop — do not add"
        reasons = [f"You are {r_value:.2f}R. Adding to a losing trade increases risk beyond your plan; the stop is the exit."]
    else:
        action, headline = "HOLD_PLAN", "On plan — hold and let it work"
        reasons = ["Price, trend and risk are consistent with your plan. No action needed; Tembo will keep checking."]
        if trend_with:
            reasons.append(f"H1 regime ({regime}) supports your {direction}.")

    checklist = [
        {
            "label": "Stop intact",
            "status": "bad" if stop_breached else "good" if price is not None else "warn",
            "detail": f"Stop {stop} · now {price if price is not None else '—'}",
        },
        {
            "label": "Trend (H1 regime)",
            "status": "bad" if trend_against else "good" if trend_with else "warn",
            "detail": regime or "unknown",
        },
        {
            "label": "RSI momentum",
            "status": "warn" if rsi_extreme_against else "good",
            "detail": f"RSI14 {rsi_14:.0f}" if rsi_14 is not None else "RSI14 —",
        },
        {
            "label": "News / calendar risk",
            "status": "bad" if macro_high else "good",
            "detail": str(macro_level or "low"),
        },
        {
            "label": "Reward still offered",
            "status": "warn" if (target is not None and r_value is not None and target_hit) else "good",
            "detail": (
                f"Target {target} ({(abs(target-entry)/risk_distance if risk_distance else 0):.1f}R planned)"
                if target is not None else "No target set — define an exit"
            ),
        },
    ]

    return {
        "action": action,
        "headline": headline,
        "reasons": reasons,
        "advisory_only": True,
        "execution_enabled": False,
        "current_price": price,
        "r_multiple": round(r_value, 3) if r_value is not None else None,
        "distance_to_stop_r": (
            round(abs(price - stop) / risk_distance, 3) if price is not None and risk_distance else None
        ),
        "distance_to_target_r": (
            round(abs(target - price) / risk_distance, 3)
            if price is not None and target is not None and risk_distance else None
        ),
        "suggested_stop": (
            _suggested_stop(direction, entry, risk_distance, r_value)
            if r_value is not None else None
        ),
        "planned_risk_reward": (
            round(abs(target - entry) / risk_distance, 2)
            if target is not None and risk_distance else None
        ),
        "regime": regime,
        "rsi_14": round(rsi_14, 1) if rsi_14 is not None else None,
        "macro_risk": macro_level,
        "checklist": checklist,
    }
