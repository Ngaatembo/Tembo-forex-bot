"""
Tembo MT5 read-only bridge.

Run this on the same Windows machine/VPS as the MetaTrader 5 terminal.
It intentionally exposes market-data operations only. No order endpoint
exists in this first phase.
"""

import os
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import MetaTrader5 as mt5
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel


BRIDGE_TOKEN = os.environ.get("MT5_BRIDGE_TOKEN")
MT5_PATH = os.environ.get("MT5_PATH")
MT5_LOGIN = os.environ.get("MT5_LOGIN")
MT5_PASSWORD = os.environ.get("MT5_PASSWORD")
MT5_SERVER = os.environ.get("MT5_SERVER")

# --- Server time -> UTC -----------------------------------------------------
# MT5 reports deal/position/bar times in the BROKER SERVER's clock (e.g.
# MetaQuotes-Demo is EET, UTC+2/+3), not UTC. Every time this bridge returns
# is converted to true UTC epoch seconds. The offset is measured from a fresh
# tick (server tick time vs real UTC), cached, and can be pinned with
# MT5_SERVER_UTC_OFFSET_HOURS when the market is closed at startup.
_OFFSET_ENV = os.environ.get("MT5_SERVER_UTC_OFFSET_HOURS")
_offset_cache: dict = {"seconds": None, "source": None, "measured_at": None}
_OFFSET_PROBE_SYMBOLS = ("EURUSD", "USDJPY", "GBPUSD", "XAUUSD")


def server_utc_offset() -> tuple[int, str]:
    """Seconds to SUBTRACT from an MT5 server timestamp to get UTC."""
    import time as _time

    now = _time.time()
    for sym in _OFFSET_PROBE_SYMBOLS:
        try:
            tick = mt5.symbol_info_tick(sym)
        except Exception:
            tick = None
        if tick is None or not int(getattr(tick, "time", 0) or 0):
            continue
        diff = int(tick.time) - now
        rounded = int(round(diff / 1800.0)) * 1800  # brokers use whole/half hours
        if abs(diff - rounded) <= 300:  # tick is fresh (market open)
            _offset_cache.update(seconds=rounded, source=f"tick:{sym}", measured_at=int(now))
            return rounded, f"tick:{sym}"
    if _offset_cache["seconds"] is not None:
        return int(_offset_cache["seconds"]), f"cached:{_offset_cache['source']}"
    if _OFFSET_ENV not in (None, ""):
        return int(float(_OFFSET_ENV) * 3600), "env"
    return 0, "unknown(assumed UTC)"


def to_utc_epoch(server_ts: int, offset: int) -> int:
    return int(server_ts) - int(offset)


TIMEFRAMES = {
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
    "D1": mt5.TIMEFRAME_D1,
}


def require_token(authorization: str | None = Header(default=None)) -> None:
    if not BRIDGE_TOKEN:
        raise HTTPException(status_code=503, detail="MT5 bridge token is not configured.")
    if authorization != f"Bearer {BRIDGE_TOKEN}":
        raise HTTPException(status_code=401, detail="Unauthorized.")


_CONNECTED = False
_CONNECT_ERROR: str | None = None


def _terminal_running() -> bool:
    """True if terminal64.exe is up.

    mt5.initialize() can block for a long time (it may try to launch the
    terminal) when MT5 is closed, which would stall the whole bridge at
    startup. Checking the process first keeps the bridge responsive and lets
    the health endpoint report an honest 'terminal not running' instead.
    """
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/NH"],
            capture_output=True, text=True, timeout=10,
        ).stdout.lower()
        return "terminal64.exe" in out
    except Exception:
        return True  # unknown: let initialize decide


def connect_terminal() -> None:
    """Connect if the terminal is installed/logged in; otherwise stay up in
    degraded mode so Tembo can honestly report 'MT5 not connected' instead
    of the whole bridge being down."""
    global _CONNECTED, _CONNECT_ERROR
    if not _terminal_running():
        _CONNECTED, _CONNECT_ERROR = False, "MetaTrader 5 terminal is not running."
        return
    kwargs = {}
    if MT5_LOGIN:
        kwargs["login"] = int(MT5_LOGIN)
    if MT5_PASSWORD:
        kwargs["password"] = MT5_PASSWORD
    if MT5_SERVER:
        kwargs["server"] = MT5_SERVER

    try:
        # Short timeout: if the terminal is closed, fail fast (and retry on the
        # next call) instead of blocking the whole bridge during startup.
        if MT5_PATH:
            initialized = mt5.initialize(MT5_PATH, timeout=5000, **kwargs)
        else:
            initialized = mt5.initialize(timeout=5000, **kwargs)
    except Exception as exc:  # terminal binary missing entirely
        _CONNECTED, _CONNECT_ERROR = False, f"MT5 terminal unavailable: {exc}"
        return
    if not initialized:
        _CONNECTED, _CONNECT_ERROR = False, f"MetaTrader 5 initialize failed: {mt5.last_error()}"
        return
    _CONNECTED, _CONNECT_ERROR = True, None


def require_connected() -> None:
    # MT5 may be opened/logged in after the bridge started, or restarted by the
    # user. Retry on demand so the bridge heals instead of staying degraded
    # until it is restarted by hand.
    if not _CONNECTED:
        connect_terminal()
    if not _CONNECTED:
        raise HTTPException(status_code=503, detail=f"MT5 not connected: {_CONNECT_ERROR}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    connect_terminal()
    yield
    mt5.shutdown()


app = FastAPI(
    title="Tembo MT5 Bridge",
    description="Read-only market-data bridge between Tembo and a MetaTrader 5 terminal.",
    version="0.1.0",
    lifespan=lifespan,
)


def _account_payload(account) -> dict:
    # trade_mode: 0=demo, 1=contest, 2=real (MT5 ENUM_ACCOUNT_TRADE_MODE)
    mode = {0: "DEMO", 1: "CONTEST", 2: "REAL"}.get(int(account.trade_mode), "UNKNOWN")
    return {
        "login": int(account.login),
        "server": account.server,
        "name": account.name,
        "currency": account.currency,
        "balance": float(account.balance),
        "equity": float(account.equity),
        "margin": float(account.margin),
        "margin_free": float(account.margin_free),
        "margin_level": float(account.margin_level) if account.margin_level not in (0, 0.0) else None,
        "leverage": int(account.leverage),
        "trade_mode": mode,
        "trade_allowed": bool(account.trade_allowed),
    }


@app.get("/health", dependencies=[Depends(require_token)])
def health() -> dict:
    global _CONNECTED
    if not _CONNECTED:
        connect_terminal()
    if not _CONNECTED:
        return {"status": "degraded", "terminal_connected": False, "detail": _CONNECT_ERROR}
    terminal = mt5.terminal_info()
    account = mt5.account_info()
    if terminal is None or account is None:
        # The terminal was closed or logged out under us: allow the next call to
        # re-initialise rather than reporting stale "ok" forever.
        _CONNECTED = False
        return {"status": "degraded", "terminal_connected": False,
                "detail": f"MT5 information unavailable: {mt5.last_error()}"}
    return {
        "status": "ok",
        "terminal_connected": True,
        "terminal_version": list(mt5.version()) if mt5.version() else None,
        "account": _account_payload(account),
    }


@app.get("/account", dependencies=[Depends(require_token)])
def account() -> dict:
    require_connected()
    info = mt5.account_info()
    if info is None:
        raise HTTPException(status_code=503, detail=f"MT5 account unavailable: {mt5.last_error()}")
    return _account_payload(info)


@app.get("/positions", dependencies=[Depends(require_token)])
def positions() -> dict:
    """Open positions. Execution is limited to /order and /close, and both
    refuse to touch anything unless the terminal is on a DEMO account."""
    require_connected()
    rows = mt5.positions_get() or []
    offset, _src = server_utc_offset()
    result = []
    for p in rows:
        result.append({
            "ticket": int(p.ticket),
            "symbol": p.symbol,
            "type": "BUY" if int(p.type) == 0 else "SELL",  # POSITION_TYPE_BUY=0, SELL=1
            "volume": float(p.volume),
            "price_open": float(p.price_open),
            "price_current": float(p.price_current),
            "stop_loss": float(p.sl),
            "take_profit": float(p.tp),
            "profit": float(p.profit),
            "swap": float(p.swap),
            "comment": p.comment or "",
            "magic": int(p.magic),
            "identifier": int(p.identifier),
            "time": to_utc_epoch(p.time, offset),
            "time_server": int(p.time),
        })
    return {"positions": result, "count": len(result)}


@app.get("/price", dependencies=[Depends(require_token)])
def price(symbol: str = Query(..., min_length=1)) -> dict:
    require_connected()
    if not mt5.symbol_select(symbol, True):
        raise HTTPException(status_code=404, detail=f"MT5 symbol unavailable: {symbol}")

    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        raise HTTPException(status_code=503, detail=f"No tick available for {symbol}: {mt5.last_error()}")

    return {
        "symbol": symbol,
        "time": int(tick.time),
        "bid": float(tick.bid),
        "ask": float(tick.ask),
        "mid": (float(tick.bid) + float(tick.ask)) / 2.0,
    }


@app.get("/candles", dependencies=[Depends(require_token)])
def candles(
    symbol: str = Query(..., min_length=1),
    timeframe: str = Query(..., pattern="^(M5|M15|H1|H4|D1)$"),
    limit: int = Query(default=500, ge=1, le=5000),
) -> dict:
    require_connected()
    if timeframe not in TIMEFRAMES:
        raise HTTPException(status_code=400, detail=f"Unsupported timeframe: {timeframe}")

    if not mt5.symbol_select(symbol, True):
        raise HTTPException(status_code=404, detail=f"MT5 symbol unavailable: {symbol}")

    # Start at position 1 so the current still-forming bar is excluded.
    rates = mt5.copy_rates_from_pos(symbol, TIMEFRAMES[timeframe], 1, limit)
    if rates is None:
        raise HTTPException(status_code=503, detail=f"Could not read candles: {mt5.last_error()}")

    offset, offset_source = server_utc_offset()
    result = []
    for row in rates:
        result.append(
            {
                "time": to_utc_epoch(row["time"], offset),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "tick_volume": int(row["tick_volume"]),
                "real_volume": int(row["real_volume"]),
                "spread": int(row["spread"]),
            }
        )

    return {"symbol": symbol, "timeframe": timeframe, "candles": result,
            "server_utc_offset_seconds": offset, "offset_source": offset_source}


# ---------------------------------------------------------------------------
# DEMO-ONLY execution
#
# Every order path below refuses to run unless the logged-in terminal reports
# trade_mode == DEMO. That check is repeated immediately before order_send, on
# the live account object, so unplugging the terminal and logging into a real
# account cannot slip an order through on a stale assumption.
# ---------------------------------------------------------------------------

ALLOWED_SYMBOLS = {
    s.strip().upper() for s in os.environ.get("MT5_ALLOWED_SYMBOLS", "USDJPY").split(",") if s.strip()
}
MAX_VOLUME = float(os.environ.get("MT5_MAX_VOLUME", "0.05"))
MAGIC = 20261214  # legacy / manual dashboard orders
# Per-strategy magic numbers live in a reserved block so the bridge can
# reject anything outside Tembo's range. 20261214 = manual/legacy,
# 20261221 donchian, 20261222 session breakout, 20261229 other/experimental.
MAGIC_MIN, MAGIC_MAX = 20261214, 20261299


class OrderRequest(BaseModel):
    symbol: str
    direction: str
    volume: float
    stop_loss: float | None = None
    take_profit: float | None = None
    comment: str = "TEMBO"
    magic: int | None = None


class CloseRequest(BaseModel):
    ticket: int | None = None
    symbol: str | None = None
    volume: float | None = None  # partial close: less than the position volume
    comment: str | None = None  # exit reason tag, e.g. "TEMBO ladder"


class ModifyRequest(BaseModel):
    ticket: int
    stop_loss: float | None = None
    take_profit: float | None = None


def _require_demo_account():
    require_connected()
    info = mt5.account_info()
    if info is None:
        raise HTTPException(status_code=503, detail=f"MT5 account unavailable: {mt5.last_error()}")
    if int(info.trade_mode) != 0:  # ACCOUNT_TRADE_MODE_DEMO
        raise HTTPException(
            status_code=403,
            detail="Refusing to trade: the terminal is not on a DEMO account.",
        )
    return info


@app.get("/symbol", dependencies=[Depends(require_token)])
def symbol_contract(symbol: str = Query(..., min_length=1)) -> dict:
    """Contract facts needed to size a position in lots (tick value, step...)."""
    require_connected()
    if not mt5.symbol_select(symbol, True):
        raise HTTPException(status_code=404, detail=f"MT5 symbol unavailable: {symbol}")
    info = mt5.symbol_info(symbol)
    if info is None:
        raise HTTPException(status_code=503, detail=f"MT5 symbol info unavailable: {mt5.last_error()}")
    return {
        "symbol": info.name,
        "digits": int(info.digits),
        "point": float(info.point),
        "tick_size": float(info.trade_tick_size),
        "tick_value": float(info.trade_tick_value),
        "contract_size": float(info.trade_contract_size),
        "volume_min": float(info.volume_min),
        "volume_max": float(info.volume_max),
        "volume_step": float(info.volume_step),
        "spread": int(info.spread),
    }


def _order_send_with_filling(request: dict):
    """order_send, retrying the other filling modes MT5 brokers disagree on."""
    result = None
    for filling in (mt5.ORDER_FILLING_FOK, mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_RETURN):
        request["type_filling"] = filling
        result = mt5.order_send(request)
        if result is None:
            continue
        if result.retcode != mt5.TRADE_RETCODE_INVALID_FILL:
            return result
    return result


@app.post("/order", dependencies=[Depends(require_token)])
def place_order(body: OrderRequest) -> dict:
    info = _require_demo_account()

    symbol = body.symbol.strip().upper()
    direction = body.direction.strip().upper()
    if symbol not in ALLOWED_SYMBOLS:
        raise HTTPException(status_code=403, detail=f"{symbol} is not in MT5_ALLOWED_SYMBOLS.")
    if direction not in {"BUY", "SELL"}:
        raise HTTPException(status_code=400, detail="direction must be BUY or SELL.")
    magic = int(body.magic) if body.magic is not None else MAGIC
    if not (MAGIC_MIN <= magic <= MAGIC_MAX):
        raise HTTPException(status_code=400, detail=f"magic must be in {MAGIC_MIN}..{MAGIC_MAX}.")
    volume = round(float(body.volume), 2)
    if not (0 < volume <= MAX_VOLUME):
        raise HTTPException(status_code=400, detail=f"volume must be between 0 and {MAX_VOLUME} lots.")

    # NOTE: multiple positions per symbol are allowed on this hedging
    # account. Batch discipline (how many orders one signal may place) is
    # enforced by the backend token (quantity), not here — the bridge only
    # guarantees DEMO account, whitelist symbol, volume cap and SL/TP.

    if not mt5.symbol_select(symbol, True):
        raise HTTPException(status_code=404, detail=f"MT5 symbol unavailable: {symbol}")
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        raise HTTPException(status_code=503, detail=f"No tick for {symbol}: {mt5.last_error()}")

    sl = float(body.stop_loss) if body.stop_loss is not None else 0.0
    tp = float(body.take_profit) if body.take_profit is not None else 0.0
    ask, bid = float(tick.ask), float(tick.bid)
    if direction == "BUY":
        if not (sl and sl < ask):
            raise HTTPException(status_code=400, detail="BUY requires stop_loss below the ask.")
        if tp and tp <= ask:
            raise HTTPException(status_code=400, detail="BUY take_profit must be above the ask.")
        order_type, price = mt5.ORDER_TYPE_BUY, ask
    else:
        if not (sl and sl > bid):
            raise HTTPException(status_code=400, detail="SELL requires stop_loss above the bid.")
        if tp and tp >= bid:
            raise HTTPException(status_code=400, detail="SELL take_profit must be below the bid.")
        order_type, price = mt5.ORDER_TYPE_SELL, bid

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": volume,
        "type": order_type,
        "price": price,
        "sl": sl,
        "tp": tp,
        "deviation": 20,
        "magic": magic,
        "comment": (body.comment or "TEMBO")[:31],
        "type_time": mt5.ORDER_TIME_GTC,
    }
    result = _order_send_with_filling(request)
    if result is None:
        raise HTTPException(status_code=503, detail=f"order_send returned nothing: {mt5.last_error()}")

    return {
        "retcode": int(result.retcode),
        "success": int(result.retcode) in {mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_PLACED},
        "comment": result.comment,
        "order": int(result.order) if result.order else None,
        "deal": int(result.deal) if result.deal else None,
        "magic": magic,
        "requested_price": price,
        "price": float(result.price) if result.price else price,
        "volume": float(result.volume) if result.volume else volume,
        "account_mode": "DEMO",
        "trade_mode_raw": int(info.trade_mode),
        "symbol": symbol,
        "direction": direction,
        "stop_loss": sl,
        "take_profit": tp,
    }


@app.post("/close", dependencies=[Depends(require_token)])
def close_position(body: CloseRequest) -> dict:
    _require_demo_account()

    rows = list(mt5.positions_get() or [])
    if body.ticket is not None:
        rows = [p for p in rows if int(p.ticket) == int(body.ticket)]
    elif body.symbol:
        symbol = body.symbol.strip().upper()
        if symbol not in ALLOWED_SYMBOLS:
            raise HTTPException(status_code=403, detail=f"{symbol} is not in MT5_ALLOWED_SYMBOLS.")
        rows = [p for p in rows if p.symbol == symbol]
    else:
        raise HTTPException(status_code=400, detail="Provide a ticket or a symbol.")

    if not rows:
        raise HTTPException(status_code=404, detail="No matching open position.")

    position = rows[0]
    tick = mt5.symbol_info_tick(position.symbol)
    if tick is None:
        raise HTTPException(status_code=503, detail=f"No tick for {position.symbol}.")

    closing_buy = int(position.type) == 1  # closing a SELL is a BUY
    close_volume = float(position.volume)
    if body.volume is not None:
        close_volume = min(float(body.volume), float(position.volume))
        info = mt5.symbol_info(position.symbol)
        if info is not None and float(info.volume_step) > 0:
            step = float(info.volume_step)
            close_volume = round(close_volume / step) * step
        if close_volume < float(info.volume_min if info else 0.01):
            raise HTTPException(status_code=400, detail="Partial-close volume below the symbol minimum.")
    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": position.symbol,
        "volume": close_volume,
        "type": mt5.ORDER_TYPE_BUY if closing_buy else mt5.ORDER_TYPE_SELL,
        "position": int(position.ticket),
        "price": float(tick.ask) if closing_buy else float(tick.bid),
        "deviation": 20,
        # Keep the position's own magic so exit deals stay attributable.
        "magic": int(getattr(position, "magic", 0) or MAGIC),
        "comment": (body.comment or "TEMBO close")[:31],
        "type_time": mt5.ORDER_TIME_GTC,
    }
    result = _order_send_with_filling(request)
    if result is None:
        raise HTTPException(status_code=503, detail=f"order_send returned nothing: {mt5.last_error()}")
    return {
        "retcode": int(result.retcode),
        "success": int(result.retcode) in {mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_PLACED},
        "comment": result.comment,
        "ticket": int(position.ticket),
        "symbol": position.symbol,
    }


@app.post("/modify", dependencies=[Depends(require_token)])
def modify_position(body: ModifyRequest) -> dict:
    """Attach/change SL+TP on an existing position (e.g. a manual MT5 trade
    placed without protections). DEMO-only, same guards as /order."""
    _require_demo_account()
    rows = [p for p in (mt5.positions_get() or []) if int(p.ticket) == int(body.ticket)]
    if not rows:
        raise HTTPException(status_code=404, detail=f"No open position with ticket {body.ticket}.")
    position = rows[0]
    if position.symbol not in ALLOWED_SYMBOLS:
        raise HTTPException(status_code=403, detail=f"{position.symbol} is not in MT5_ALLOWED_SYMBOLS.")
    if body.stop_loss is None and body.take_profit is None:
        raise HTTPException(status_code=400, detail="Provide stop_loss and/or take_profit.")

    tick = mt5.symbol_info_tick(position.symbol)
    if tick is None:
        raise HTTPException(status_code=503, detail=f"No tick for {position.symbol}.")
    is_buy = int(position.type) == 0
    sl = float(body.stop_loss) if body.stop_loss is not None else float(position.sl)
    tp = float(body.take_profit) if body.take_profit is not None else float(position.tp)
    if is_buy:
        if sl and sl >= float(tick.bid):
            raise HTTPException(status_code=400, detail="BUY stop_loss must be below the current bid.")
        if tp and tp <= float(tick.ask):
            raise HTTPException(status_code=400, detail="BUY take_profit must be above the current ask.")
    else:
        if sl and sl <= float(tick.ask):
            raise HTTPException(status_code=400, detail="SELL stop_loss must be above the current ask.")
        if tp and tp >= float(tick.bid):
            raise HTTPException(status_code=400, detail="SELL take_profit must be below the current bid.")

    result = mt5.order_send({
        "action": mt5.TRADE_ACTION_SLTP,
        "position": int(position.ticket),
        "symbol": position.symbol,
        "sl": sl,
        "tp": tp,
    })
    if result is None:
        raise HTTPException(status_code=503, detail=f"order_send returned nothing: {mt5.last_error()}")
    return {
        "retcode": int(result.retcode),
        "success": int(result.retcode) == mt5.TRADE_RETCODE_DONE,
        "comment": result.comment,
        "ticket": int(position.ticket),
        "symbol": position.symbol,
        "stop_loss": sl,
        "take_profit": tp,
    }


@app.get("/history", dependencies=[Depends(require_token)])
def deal_history(days: int = Query(2, ge=1, le=30)) -> dict:
    """Closed-deal history with today's realized P/L (true UTC day).

    Read-only. Powers the auto-trader's daily-loss halt. Deal times are
    converted from broker-server time to UTC epoch ("time"); the raw server
    value is kept as "time_server". Realized P/L counts every exit deal
    type (OUT, INOUT, OUT_BY), flagged per row as "is_exit".
    """
    require_connected()
    offset, offset_source = server_utc_offset()
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    # history_deals_get compares against server-clock timestamps: query a
    # window padded by a day on both sides, then filter on true UTC.
    deals = mt5.history_deals_get(
        (start - timedelta(days=1)).replace(tzinfo=None),
        (now + timedelta(days=1)).replace(tzinfo=None),
    ) or []
    start_ts = int(start.timestamp())
    today_utc = now.date()
    today_realized = 0.0
    today_deals = 0
    rows = []
    exit_entries = {1, 2, 3}  # DEAL_ENTRY_OUT, DEAL_ENTRY_INOUT, DEAL_ENTRY_OUT_BY
    for d in deals:
        try:
            utc_ts = to_utc_epoch(d.time, offset)
            deal_time = datetime.fromtimestamp(utc_ts, tz=timezone.utc)
        except Exception:
            continue
        if utc_ts < start_ts:
            continue
        pnl = float(d.profit) + float(d.swap) + float(d.commission) + float(getattr(d, "fee", 0) or 0)
        is_today = deal_time.date() == today_utc
        is_exit = int(d.entry) in exit_entries
        if is_today and is_exit:
            today_realized += pnl
            today_deals += 1
        rows.append({
            "ticket": int(d.ticket),
            "time": utc_ts,
            "time_server": int(d.time),
            "is_exit": is_exit,
            "magic": int(getattr(d, "magic", 0) or 0),
            "reason": int(getattr(d, "reason", -1)),
            "symbol": d.symbol,
            "type": int(d.type),
            "entry": int(d.entry),
            "volume": float(d.volume),
            "price": float(d.price),
            "profit": float(d.profit),
            "swap": float(d.swap),
            "commission": float(d.commission),
            "pnl": round(pnl, 2),
            "position_id": int(d.position_id),
            "comment": d.comment,
        })
    rows.sort(key=lambda r: r["time"], reverse=True)
    return {
        "today_realized_usd": round(today_realized, 2),
        "today_closed_deals": today_deals,
        "deals": rows[:1000],
        "deal_count": len(rows),
        "server_utc_offset_seconds": offset,
        "offset_source": offset_source,
    }
