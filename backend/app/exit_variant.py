"""Phase 3 (backtest-only): partial-at-TP1 exit variant maths.

Applied post-hoc to validated-simulation trades: the market path is
exogenous (a position does not move price), so the same entries can be
rescored under a variant exit stack from the same bars.

Variant ("TP1 ladder"): leg A = 50% exits at +1R; leg B = 50% rides the
validated exit, but once leg A fills its stop moves to entry + round-trip
costs (breakeven-plus). Assumptions, deliberately conservative:
  * each leg pays the full round-trip cost (two tickets, two spreads),
  * pessimistic intrabar ordering: a breakeven breach on the fill bar
    itself counts (TP fills, then BE stops it the same bar),
  * TP can only fill on bars before the validated exit bar (the validated
    exit executes at that bar's open, before its intrabar range).
"""

from __future__ import annotations


def variant_r(trade: dict, highs, lows, rt_cost_r: float) -> float:
    """Blended net R for a validated trade under the TP1-ladder variant.

    trade keys: dir (+1/-1), entry_idx, exit_idx, entry_px, exit_px,
    risk_dist, net_r (validated net R incl. costs).
    highs/lows: full bar arrays (index-aligned with the simulation).
    """
    d = int(trade["dir"])
    entry = float(trade["entry_px"])
    risk = float(trade["risk_dist"])
    net_r = float(trade["net_r"])
    if risk <= 0:
        return net_r
    tp_price = entry + d * 1.0 * risk
    a_idx = None
    for i in range(int(trade["entry_idx"]), int(trade["exit_idx"])):
        if (d > 0 and highs[i] >= tp_price) or (d < 0 and lows[i] <= tp_price):
            a_idx = i
            break
    if a_idx is None:
        return net_r  # TP1 never reached: both legs ride the validated exit

    a_r = 1.0 - rt_cost_r
    validated_gross_r = net_r + rt_cost_r
    be_price = entry + d * rt_cost_r * risk
    be_hit = False
    for i in range(a_idx, int(trade["exit_idx"])):
        if (d > 0 and lows[i] <= be_price) or (d < 0 and highs[i] >= be_price):
            be_hit = True
            break
    b_r = 0.0 if be_hit else validated_gross_r - rt_cost_r
    return 0.5 * a_r + 0.5 * b_r


def summarise_rs(rs: list[float], risk_pct: float = 1.0) -> dict:
    """Expectancy / profit factor / compounded return / max drawdown (R series)."""
    if not rs:
        return {"trades": 0, "win_rate": None, "profit_factor": None,
                "expectancy_r": None, "compounded_pct": 0.0, "max_dd_pct": 0.0}
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    gross_w = sum(wins)
    gross_l = abs(sum(losses))
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in rs:
        equity *= (1.0 + risk_pct / 100.0 * r)
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
    return {
        "trades": len(rs),
        "win_rate": round(len(wins) / len(rs), 4),
        "profit_factor": round(gross_w / gross_l, 4) if gross_l > 0 else None,
        "expectancy_r": round(sum(rs) / len(rs), 4),
        "compounded_pct": round((equity - 1.0) * 100.0, 2),
        "max_dd_pct": round(max_dd, 2),
    }
