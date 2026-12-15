"""Phase 0 exit-management plumbing: bot-vs-manual scoping, per-strategy
magic numbers, ladder dedupe, initial-R, and same-symbol close bookkeeping.
No bridge, no MT5, no database: everything external is faked."""

from types import SimpleNamespace

import pytest

from app import auto_trader as at
from app.api.routes import mt5_trade as trade


# --- magic numbers / bot scoping --------------------------------------------

def test_magic_per_strategy_and_fallback():
    assert at.magic_for("donchian_24_12_ema200") == 20261221
    assert at.magic_for("session_breakout") == 20261222
    assert at.magic_for("something_new") == at.MAGIC_OTHER
    assert at.magic_for(None) == at.MAGIC_OTHER
    assert all(20261214 < m <= 20261299 for m in at.BOT_MAGICS)
    assert at.MAGIC_MANUAL not in at.BOT_MAGICS


@pytest.mark.parametrize(
    "pos,expected",
    [
        ({"magic": 20261221, "comment": "anything"}, True),
        ({"magic": 20261229, "comment": ""}, True),
        ({"magic": 20261214, "comment": "TEMBO auto"}, True),        # legacy auto
        ({"magic": 20261214, "comment": "TEMBO demo"}, False),       # dashboard order
        ({"magic": 0, "comment": ""}, False),                        # MT5 terminal trade
        ({"magic": 0, "comment": "TEMBO auto"}, True),               # legacy, no magic field
        ({"comment": "TEMBO demo"}, False),
        ({"magic": 123456, "comment": "TEMBO auto"}, False),         # someone else's EA
    ],
)
def test_is_bot_position(pos, expected):
    assert at.is_bot_position(pos) is expected


# --- ladder dedupe ----------------------------------------------------------

def test_ladder_counts_only_bot_ladder_exits():
    deals = [
        {"position_id": 1, "entry": 1, "is_exit": True, "comment": "TEMBO ladder"},
        {"position_id": 1, "entry": 1, "is_exit": True, "comment": "TEMBO ladder"},
        {"position_id": 1, "entry": 1, "is_exit": True, "comment": "TEMBO manual"},   # owner's Take 50%
        {"position_id": 2, "entry": 1, "is_exit": True, "comment": "[sl 1.08500]"},   # broker SL
        {"position_id": 3, "entry": 3, "is_exit": True, "comment": "TEMBO ladder"},   # OUT_BY counts
        {"position_id": 4, "entry": 0, "is_exit": False, "comment": "TEMBO ladder"},  # entry deal
        {"position_id": 5, "entry": 1, "comment": "TEMBO ladder"},                    # old bridge row
    ]
    assert at.ladder_counts(deals) == {1: 2, 3: 1, 5: 1}


def test_ladder_advances_after_manual_partial():
    # Manual partial does not count, so rung 0 (+1R, 25%) is still due.
    counts = at.ladder_counts([{"position_id": 9, "is_exit": True, "comment": "TEMBO manual"}])
    assert at._next_partial(1.2, counts.get(9, 0), 0.04, 0.01, 0.01) == 0.01


# --- initial R ----------------------------------------------------------------

def test_r_uses_initial_stop_not_trailed_stop():
    # Entry 2000, initial stop 1990 (1R = 10). Stop since trailed to 2005,
    # TP removed: the old code would measure R against 5 and report +4R.
    p = {"type": "BUY", "price_open": 2000.0, "price_current": 2020.0,
         "stop_loss": 2005.0, "take_profit": 0.0}
    assert at._r_of(p, 10.0) == 2.0
    assert at._r_of(p) == 4.0  # fallback path, documented legacy behaviour


def test_r_fallback_uses_tp_over_two():
    p = {"type": "SELL", "price_open": 1.1000, "price_current": 1.0950,
         "stop_loss": 1.1050, "take_profit": 1.0900}
    assert at._r_of(p) == 1.0


def test_fallback_risk_distance_no_protection():
    assert trade.fallback_risk_distance({"price_open": 1.0}) == 0.0


# --- close bookkeeping: two same-symbol positions in one request -------------

class _FakeResult:
    def __init__(self, plan):
        self._plan = plan

    def scalars(self):
        return self

    def first(self):
        return self._plan


class _FakeSession:
    def __init__(self, store):
        self.store = store

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, _stmt):
        open_plans = [p for p in self.store if p.status == "OPEN"]
        return _FakeResult(open_plans[0] if open_plans else None)

    async def commit(self):
        self.store_commits = getattr(self, "store_commits", 0) + 1


@pytest.mark.asyncio
async def test_closing_both_same_symbol_positions_closes_plan(monkeypatch):
    plan = SimpleNamespace(status="OPEN", direction="BUY", entry_price=150.0, stop_loss=149.0,
                           exit_price=None, r_multiple=None, exit_reason=None, closed_at=None)
    store = [plan]
    positions = [
        {"ticket": 11, "symbol": "USDJPY", "type": "BUY", "volume": 0.02, "price_current": 150.5, "profit": 1.0},
        {"ticket": 12, "symbol": "USDJPY", "type": "BUY", "volume": 0.02, "price_current": 150.5, "profit": 1.0},
    ]
    sent = []

    async def fake_get(path, params=None):
        assert path == "/positions"
        return {"positions": positions}

    async def fake_post(path, body):
        sent.append(body)
        return {"success": True}

    import app.database.session as session_mod

    monkeypatch.setattr(trade, "_require_pin", lambda payload: None)
    monkeypatch.setattr(trade, "_bridge_get", fake_get)
    monkeypatch.setattr(trade, "_bridge_post", fake_post)
    monkeypatch.setattr(session_mod, "AsyncSessionLocal", lambda: _FakeSession(store))

    res = await trade.demo_trade_close({"pin": "x", "symbol": "USD/JPY"})
    assert res["closed_count"] == 2
    assert plan.status == "CLOSED"
    assert all(b["comment"] == "TEMBO manual" for b in sent)


@pytest.mark.asyncio
async def test_partial_close_keeps_plan_open_and_tags_comment(monkeypatch):
    plan = SimpleNamespace(status="OPEN", direction="BUY", entry_price=150.0, stop_loss=149.0,
                           exit_price=None, r_multiple=None, exit_reason=None, closed_at=None)
    positions = [{"ticket": 11, "symbol": "USDJPY", "type": "BUY", "volume": 0.04,
                  "price_current": 150.5, "profit": 1.0}]
    sent = []

    async def fake_get(path, params=None):
        return {"positions": positions}

    async def fake_post(path, body):
        sent.append(body)
        return {"success": True}

    import app.database.session as session_mod

    monkeypatch.setattr(trade, "_require_pin", lambda payload: None)
    monkeypatch.setattr(trade, "_bridge_get", fake_get)
    monkeypatch.setattr(trade, "_bridge_post", fake_post)
    monkeypatch.setattr(session_mod, "AsyncSessionLocal", lambda: _FakeSession([plan]))

    res = await trade.demo_trade_close({"pin": "x", "ticket": 11, "volume": 0.01, "comment": at.LADDER_COMMENT})
    assert res["closed_count"] == 1
    assert plan.status == "OPEN"
    assert sent[0]["comment"] == "TEMBO ladder" and sent[0]["volume"] == 0.01


@pytest.mark.asyncio
async def test_trail_bot_only_skips_manual_positions(monkeypatch):
    positions = [
        {"ticket": 21, "symbol": "EURUSD", "type": "BUY", "magic": 20261214, "comment": "",
         "price_open": 1.1000, "price_current": 1.1030, "stop_loss": 1.0990, "take_profit": 0.0},
        {"ticket": 22, "symbol": "EURUSD", "type": "BUY", "magic": 20261221, "comment": "TEMBO auto",
         "price_open": 1.1000, "price_current": 1.1030, "stop_loss": 1.0990, "take_profit": 0.0},
    ]
    modified = []

    async def fake_get(path, params=None):
        return {"positions": positions}

    async def fake_post(path, body):
        modified.append(body["ticket"])
        return {"success": True}

    async def fake_risk_map(tickets):
        return {22: 0.0010}

    monkeypatch.setattr(trade, "_require_pin", lambda payload: None)
    monkeypatch.setattr(trade, "_bridge_get", fake_get)
    monkeypatch.setattr(trade, "_bridge_post", fake_post)
    monkeypatch.setattr(trade, "initial_risk_map", fake_risk_map)

    res = await trade.demo_trade_trail({"pin": "x", "bot_only": True})
    assert modified == [22]
    assert res["trailed_count"] == 1
