"""
Tembo MT5 read-only bridge.

Run this on the same Windows machine/VPS as the MetaTrader 5 terminal.
It intentionally exposes market-data operations only. No order endpoint
exists in this first phase.
"""

import os
from contextlib import asynccontextmanager

import MetaTrader5 as mt5
from fastapi import Depends, FastAPI, Header, HTTPException, Query


BRIDGE_TOKEN = os.environ.get("MT5_BRIDGE_TOKEN")
MT5_PATH = os.environ.get("MT5_PATH")
MT5_LOGIN = os.environ.get("MT5_LOGIN")
MT5_PASSWORD = os.environ.get("MT5_PASSWORD")
MT5_SERVER = os.environ.get("MT5_SERVER")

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


def connect_terminal() -> None:
    """Connect if the terminal is installed/logged in; otherwise stay up in
    degraded mode so Tembo can honestly report 'MT5 not connected' instead
    of the whole bridge being down."""
    global _CONNECTED, _CONNECT_ERROR
    kwargs = {}
    if MT5_LOGIN:
        kwargs["login"] = int(MT5_LOGIN)
    if MT5_PASSWORD:
        kwargs["password"] = MT5_PASSWORD
    if MT5_SERVER:
        kwargs["server"] = MT5_SERVER

    try:
        initialized = mt5.initialize(MT5_PATH, **kwargs) if MT5_PATH else mt5.initialize(**kwargs)
    except Exception as exc:  # terminal binary missing entirely
        _CONNECTED, _CONNECT_ERROR = False, f"MT5 terminal unavailable: {exc}"
        return
    if not initialized:
        _CONNECTED, _CONNECT_ERROR = False, f"MetaTrader 5 initialize failed: {mt5.last_error()}"
        return
    _CONNECTED, _CONNECT_ERROR = True, None


def require_connected() -> None:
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
    if not _CONNECTED:
        return {"status": "degraded", "terminal_connected": False, "detail": _CONNECT_ERROR}
    terminal = mt5.terminal_info()
    account = mt5.account_info()
    if terminal is None or account is None:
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
    """Open positions only. Read-only: this bridge can never place/modify/close orders."""
    require_connected()
    rows = mt5.positions_get() or []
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
            "time": int(p.time),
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

    result = []
    for row in rates:
        result.append(
            {
                "time": int(row["time"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "tick_volume": int(row["tick_volume"]),
                "real_volume": int(row["real_volume"]),
                "spread": int(row["spread"]),
            }
        )

    return {"symbol": symbol, "timeframe": timeframe, "candles": result}
