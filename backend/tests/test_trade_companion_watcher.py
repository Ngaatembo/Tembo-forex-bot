"""Watcher bookkeeping logic (pure helpers only; no DB/network)."""

from app.companion.watcher import ALERT_ACTIONS, should_record


def test_first_sighting_and_changes_are_recorded():
    assert should_record(None, "HOLD_PLAN") is True
    assert should_record("HOLD_PLAN", "PROTECT_PROFITS") is True
    assert should_record("PROTECT_PROFITS", "PROTECT_PROFITS") is False


def test_alert_actions_cover_exit_and_protection():
    assert {"EXIT_NOW", "PROTECT_PROFITS", "REDUCE_OR_WAIT"} <= ALERT_ACTIONS
    assert "HOLD_PLAN" not in ALERT_ACTIONS
