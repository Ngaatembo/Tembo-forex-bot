"""
Application entrypoint.

Run with:
    uvicorn app.main:app --reload
"""

from contextlib import asynccontextmanager
import logging
import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import admin_data, alerts, backtest, bot, companion, decisions, deriv, health, market_data, markets, mt5, mt5_trade, news, paper_trading, research, shadow, strategy, technical_analysis, reliability, strategy_health
from app.api.routes.live import router as live_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.data_engine.historical_ingestion import ingest_historical_range
from app.data_engine.market_data import get_market_data_provider
from app.database.init import initialize_database
from app.database.session import AsyncSessionLocal
from app.paper_trading.runtime import run_paper_cycle

settings = get_settings()
configure_logging("DEBUG" if settings.debug else "INFO")
logger = logging.getLogger(__name__)

# Non-secret startup observability: records the effective runtime mode in host logs.
# Never log provider URLs, tokens, account IDs, API keys, or other credentials.
logger.info(
    "Tembo runtime config: market_data_provider=%s paper_runtime=%s "
    "live_execution=%s news_provider=%s economic_calendar_provider=%s "
    "mt5_bridge_configured=%s deriv_demo_mode=%s",
    settings.market_data_provider,
    settings.enable_paper_runtime,
    settings.enable_live_execution,
    settings.news_provider,
    settings.economic_calendar_provider,
    bool(settings.mt5_bridge_url and settings.mt5_bridge_token),
    settings.deriv_trading_mode == "demo",
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await initialize_database()
        logger.info("Database schema initialization/check completed.")
    except Exception:
        logger.exception("Database schema initialization failed; starting API in degraded database mode.")
    historical_bootstrap_task = None
    if settings.enable_historical_bootstrap:
        async def _historical_bootstrap():
            try:
                async with AsyncSessionLocal() as session:
                    row = await session.execute(
                        text("SELECT completed_at FROM historical_bootstrap_state WHERE id = 1")
                    )
                    completed_at = row.scalar_one_or_none()
                    if completed_at is not None:
                        logger.info("Historical bootstrap already completed at %s; skipping.", completed_at)
                        return

                    provider = get_market_data_provider(settings.market_data_provider)
                    if settings.market_data_provider == "mock":
                        logger.warning("Historical bootstrap is enabled but MARKET_DATA_PROVIDER=mock; skipping.")
                        return

                    start = datetime(2023, 1, 1, tzinfo=timezone.utc)
                    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
                    logger.info(
                        "Starting one-time historical H1 bootstrap: %s to %s.",
                        start.isoformat(),
                        end.isoformat(),
                    )
                    result = await ingest_historical_range(session, provider, start, end)
                    results = result["results"]
                    if len(results) != 3 or any(r["fetched_candles"] <= 0 for r in results):
                        raise RuntimeError(
                            "Historical bootstrap did not produce complete datasets for all supported instruments."
                        )
                    await session.execute(
                        text("UPDATE historical_bootstrap_state SET completed_at = NOW() WHERE id = 1")
                    )
                    await session.commit()
                    logger.info(
                        "Historical bootstrap completed: fetched=%s inserted=%s.",
                        result["fetched_candles"],
                        result["inserted_candles"],
                    )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Historical bootstrap failed; it will retry on the next service restart.")

        historical_bootstrap_task = asyncio.create_task(_historical_bootstrap())

    paper_task = None
    if settings.enable_paper_runtime:
        async def _paper_loop():
            if historical_bootstrap_task is not None:
                await historical_bootstrap_task
            while True:
                try:
                    async with AsyncSessionLocal() as session:
                        if settings.market_data_provider != "mock":
                            refresh_end = datetime.now(timezone.utc).replace(
                                minute=0, second=0, microsecond=0
                            )
                            refresh_start = refresh_end - timedelta(days=3)
                            provider = get_market_data_provider(settings.market_data_provider)
                            refresh_result = await ingest_historical_range(
                                session,
                                provider,
                                refresh_start,
                                refresh_end,
                                request_spacing_seconds=2.0,
                            )
                            logger.info(
                                "Recent market history synchronized: fetched=%s inserted=%s.",
                                refresh_result["fetched_candles"],
                                refresh_result["inserted_candles"],
                            )
                        await run_paper_cycle(session)
                        logger.info("Paper runtime cycle completed.")
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Paper runtime cycle failed; no broker action was attempted.")
                await asyncio.sleep(max(60, settings.paper_runtime_interval_seconds))

        paper_task = asyncio.create_task(_paper_loop())
        logger.info("Paper runtime enabled: interval=%ss; execution remains disabled.", max(60, settings.paper_runtime_interval_seconds))
    alert_task = None
    if settings.enable_alerts:
        from app.alerts.service import alert_loop

        alert_task = asyncio.create_task(alert_loop())
    shadow_task = None
    if settings.enable_shadow_tracking:
        from app.research.shadow_store import shadow_loop

        shadow_task = asyncio.create_task(shadow_loop())
    auto_trade_task = None
    if settings.enable_demo_execution:
        from app.auto_trader import auto_trade_loop

        auto_trade_task = asyncio.create_task(auto_trade_loop())
        logger.info("Demo auto-trader checker started (runtime toggle governs placement).")
    companion_task = None
    if settings.enable_companion_watcher:
        from app.companion.watcher import companion_loop

        companion_task = asyncio.create_task(companion_loop())
    try:
        yield
    finally:
        if auto_trade_task is not None:
            auto_trade_task.cancel()
            try:
                await auto_trade_task
            except asyncio.CancelledError:
                pass
        if companion_task is not None:
            companion_task.cancel()
            try:
                await companion_task
            except asyncio.CancelledError:
                pass
        if shadow_task is not None:
            shadow_task.cancel()
            try:
                await shadow_task
            except asyncio.CancelledError:
                pass
        if alert_task is not None:
            alert_task.cancel()
            try:
                await alert_task
            except asyncio.CancelledError:
                pass
        if paper_task is not None:
            paper_task.cancel()
            try:
                await paper_task
            except asyncio.CancelledError:
                pass
        if historical_bootstrap_task is not None:
            historical_bootstrap_task.cancel()
            try:
                await historical_bootstrap_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title=settings.app_name,
    description=(
        "Modular research platform for forex market analysis, backtesting, "
        "and paper trading. Not an autonomous trading system. See README.md."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_allowed_origins.split(",") if o.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(health.router, tags=["system"])
app.include_router(live_router)
app.include_router(deriv.router)
app.include_router(alerts.router)
app.include_router(shadow.router)
app.include_router(market_data.router)
app.include_router(markets.router)
app.include_router(technical_analysis.router)
app.include_router(strategy.router)
app.include_router(backtest.router)
app.include_router(research.router)
app.include_router(decisions.router)
app.include_router(paper_trading.router)
app.include_router(news.router)
app.include_router(bot.router)
app.include_router(mt5.router)
app.include_router(mt5_trade.router)
from app.auto_trader import router as auto_trader_router  # noqa: E402

app.include_router(auto_trader_router)
app.include_router(companion.router)
app.include_router(admin_data.router)
app.include_router(reliability.router)
app.include_router(strategy_health.router)


@app.get("/")
async def root() -> dict:
    return {
        "name": settings.app_name,
        "phase": "Persistent paper-runtime stage",
        "live_execution_enabled": settings.enable_live_execution,
    }


@app.head("/")
async def root_head() -> Response:
    return Response(status_code=200)
