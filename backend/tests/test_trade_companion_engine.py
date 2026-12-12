"""Pure-engine tests for the Trade Companion (no network, no DB)."""

from app.companion.engine import evaluate_companion, r_multiple, validate_plan


def test_validate_plan_geometry():
    assert validate_plan("BUY", 1.1000, 1.0950, 1.1100, 1.0) == []
    assert validate_plan("BUY", 1.1000, 1.1050, 1.1100, 1.0)  # stop above entry
    assert validate_plan("SELL", 1.1000, 1.0950, 1.0900, 1.0)  # stop below entry for SELL
    assert validate_plan("BUY", 1.1000, 1.0950, None, 9.0)  # risk over companion cap


def test_r_multiple_long_and_short():
    assert abs(r_multiple("BUY", 1.1000, 1.0950, 1.1050) - 1.0) < 1e-9
    assert abs(r_multiple("SELL", 1.1000, 1.1050, 1.0950) - 1.0) < 1e-9
    assert abs(r_multiple("BUY", 1.1000, 1.0950, 1.0950) + 1.0) < 1e-9


def test_stop_breach_takes_priority_over_everything():
    g = evaluate_companion(direction="BUY", entry=1.10, stop=1.095, target=1.11,
                           current_price=1.094, regime="TRENDING_UP", macro_level="LOW")
    assert g["action"] == "EXIT_NOW" and g["advisory_only"] and not g["execution_enabled"]


def test_profit_at_2r_suggests_moving_stop_to_plus_1r():
    g = evaluate_companion(direction="BUY", entry=1.10, stop=1.095, target=1.115,
                           current_price=1.110, regime="TRENDING_UP", macro_level="LOW")
    assert g["action"] == "PROTECT_PROFITS"
    assert abs(g["suggested_stop"] - 1.105) < 1e-9  # entry + 1R


def test_losing_against_trend_says_consider_exit():
    g = evaluate_companion(direction="BUY", entry=1.10, stop=1.095, target=1.11,
                           current_price=1.097, regime="TRENDING_DOWN", macro_level="LOW")
    assert g["action"] == "EXIT_CONSIDER"


def test_macro_high_blocks_complacency():
    g = evaluate_companion(direction="SELL", entry=1.10, stop=1.105, target=1.09,
                           current_price=1.099, regime="TRENDING_DOWN", macro_level="HIGH")
    assert g["action"] == "REDUCE_OR_WAIT"


def test_on_plan_holds():
    g = evaluate_companion(direction="BUY", entry=1.10, stop=1.095, target=1.11,
                           current_price=1.101, regime="TRENDING_UP", macro_level="LOW")
    assert g["action"] == "HOLD_PLAN"
    assert any(c["label"] == "Stop intact" for c in g["checklist"])
