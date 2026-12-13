"""MT5 alongside Tembo: read-only status + live positions from the
Windows bridge beside the user's MT5 terminal.

The bridge (bridge/mt5_bridge.py) exposes NO order endpoints. These routes
only proxy its read-only health/account/positions. When the bridge is not
configured or the terminal is closed, they return an honest degraded
payload (HTTP 200 with status fields) so the dashboard can guide setup.
"""

import httpx
from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter(prefix="/mt5", tags=["mt5"])


def _configured() -> tuple[str, dict] | None:
    s = get_settings()
    if not s.mt5_bridge_url or not s.mt5_bridge_token:
        return None
    return s.mt5_bridge_url.rstrip("/"), {"Authorization": f"Bearer {s.mt5_bridge_token}"}


@router.get("/status")
async def mt5_status() -> dict:
    cfg = _configured()
    if cfg is None:
        return {
            "status": "not_configured",
            "terminal_connected": False,
            "setup_hint": "Set MT5_BRIDGE_URL + MT5_BRIDGE_TOKEN in .env.selfhost and start bridge/start-mt5-bridge.ps1 beside your MT5 terminal.",
            "read_only": True,
            "execution_enabled": False,
        }
    base, headers = cfg
    try:
        async with httpx.AsyncClient(headers=headers, timeout=10.0) as client:
            resp = await client.get(f"{base}/health")
            resp.raise_for_status()
            health = resp.json()
    except Exception as exc:
        return {
            "status": "unavailable",
            "terminal_connected": False,
            "detail": f"MT5 bridge unreachable: {type(exc).__name__}",
            "setup_hint": "Start the bridge on this PC: bridge\\start-mt5-bridge.ps1 (MT5 terminal must be logged in).",
            "read_only": True,
            "execution_enabled": False,
        }
    account = health.get("account") if health.get("terminal_connected") else None
    return {
        "status": health.get("status", "degraded"),
        "terminal_connected": bool(health.get("terminal_connected")),
        "detail": health.get("detail"),
        "terminal_version": health.get("terminal_version"),
        "account": account,
        "read_only": True,
        "execution_enabled": False,
        "note": "Read-only mirror of your MT5 terminal. Tembo cannot place/modify/close orders through this bridge.",
    }


@router.get("/positions")
async def mt5_positions() -> dict:
    cfg = _configured()
    if cfg is None:
        return {"status": "not_configured", "positions": [], "count": 0, "read_only": True}
    base, headers = cfg
    try:
        async with httpx.AsyncClient(headers=headers, timeout=15.0) as client:
            resp = await client.get(f"{base}/positions")
            if resp.status_code == 503:
                return {"status": "unavailable", "detail": resp.json().get("detail"), "positions": [], "count": 0, "read_only": True}
            resp.raise_for_status()
            body = resp.json()
    except Exception as exc:
        return {"status": "unavailable", "detail": f"MT5 bridge unreachable: {type(exc).__name__}",
                "positions": [], "count": 0, "read_only": True}
    return {"status": "ok", "positions": body.get("positions", []), "count": body.get("count", 0), "read_only": True}
