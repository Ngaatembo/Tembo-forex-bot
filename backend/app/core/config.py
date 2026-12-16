"""Application configuration.

Loads all runtime configuration from environment variables.
"""

from functools import lru_cache
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI Forex Research Platform"
    environment: str = "development"
    debug: bool = True
    cors_allowed_origins: str = "http://localhost:3000,http://localhost:5173"
    database_url: str = "postgresql+asyncpg://user:password@localhost:5432/ai_trading"

    market_data_provider: str = "mock"
    market_data_api_key: Optional[str] = None
    market_data_account_id: Optional[str] = None
    deriv_public_ws_url: Optional[str] = "wss://api.derivws.com/trading/v1/options/ws/public"
    deriv_api_token: Optional[str] = None
    deriv_app_id: Optional[str] = None
    deriv_account_id: Optional[str] = None
    deriv_trading_mode: str = "demo"
    # Comma-separated research config IDs that may be FORWARD-TESTED on the
    # paper runtime and the Deriv demo account while their research gate is
    # still PROMISING. Set to an empty value (or "none") to switch it off.
    # Every other gate (live signal, macro risk, full risk hierarchy) still
    # applies, and forward tests use half the normal per-trade risk.
    # Experiment 4 (2026-09-29): USD/JPY H1 breakout passed 2012-2022 and 2026 data;
    # the gold H1 breakout failed both under the live exits, so it was replaced.
    demo_forward_test_configs: str = "vsc_exp4_usdjpy_h1_breakout_55"
    # Phone alerts (Web Push): heads-up 5 minutes before an H1 candle closes
    # when a signal is forming, then the confirmed result after the close.
    enable_alerts: bool = True
    enable_shadow_tracking: bool = True
    # Background Trade Companion watcher: evaluates OPEN plans even when no
    # dashboard page is open, records guidance changes, alerts on key ones.
    enable_companion_watcher: bool = True
    companion_watch_interval_seconds: int = 60
    alerts_vapid_subject: str = "https://tembobot.ngaatendwew.workers.dev"
    mt5_bridge_url: Optional[str] = None
    mt5_bridge_token: Optional[str] = None
    news_provider: str = "mock"
    news_api_key: Optional[str] = None
    economic_calendar_provider: str = "mock"
    economic_calendar_api_key: Optional[str] = None

    ai_provider: str = "anthropic"
    ai_api_key: Optional[str] = None
    ai_model: str = "claude-sonnet-5"

    enable_live_execution: bool = False
    enable_historical_bootstrap: bool = False

    # Demo-only execution: the user clicks Confirm on a proposed MT5 order.
    # This never enables real-money trading; the bridge additionally refuses
    # any terminal whose account is not DEMO. Opt-in, off by default.
    enable_demo_execution: bool = False
    demo_execution_instrument: str = "USD/JPY"
    demo_execution_config_id: str = "vsc_exp4_usdjpy_h1_breakout_55"
    demo_execution_risk_pct: float = 0.5
    # Flat-dollar risk override (owner request): when > 0, each order is
    # sized to risk exactly this many USD at its stop instead of a % of
    # balance. 0 = percentage mode. Note broker volume_min may make tiny
    # flat risks unsizeable on wide-stop signals (builder refuses).
    demo_execution_risk_usd: float = 0.0
    demo_execution_max_lots: float = 0.05
    # One signal may place several identical demo orders (each with SL/TP) so
    # a strong signal can be sized up: quantity MULTIPLIES exposure (each
    # order risks demo_execution_risk_pct), bounded by a hard total-risk cap
    # per symbol+direction. The confirmation card shows the total risk
    # before anything is sent; the PIN press is the consent.
    demo_execution_max_orders: int = 10
    # Discipline lock (owner-agreed 2026-12-14): total risk per signal +
    # direction capped at 1% until the forward test produces real statistics
    # (interim gate: >=100 closed trades / >=3 months). Raise only on data.
    demo_execution_max_total_risk_pct: float = 1.0
    # Stage 3 demo automation: when on (and toggled on by the owner with the
    # PIN), Tembo places one demo order per fresh primary-pair signal —
    # same caps, DEMO-only, fully audited. Off by default.
    enable_demo_auto_trade: bool = False
    demo_auto_check_seconds: int = 60
    # Auto-trader coverage: comma-separated instruments it may place on
    # (each still under the per-direction 1% total-risk cap and freshness
    # expiry). Manual one-click stays primary-pair only.
    demo_auto_instruments: str = "USD/JPY"
    demo_auto_quantity: int = 2
    # Owner-set entry window (UTC hours, [start, end)); 0-24 = all day.
    # Persisted overrides live in risk_state; these are the defaults.
    demo_entry_window_start_hour: int = 0
    demo_entry_window_end_hour: int = 24
    # Extra gate on top of the family password: the confirm endpoint refuses
    # to place anything without this PIN. Family members can see the proposal
    # but cannot execute it. Empty = execution refuses to run at all.
    demo_execution_pin: str = ""
    enable_paper_runtime: bool = False
    paper_runtime_interval_seconds: int = 900

    max_risk_per_trade_pct: float = 1.0
    max_daily_loss_pct: float = 3.0
    max_weekly_loss_pct: float = 6.0
    max_drawdown_pct: float = 10.0
    max_open_positions: int = 5
    max_leverage: float = 10.0

    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    alert_email: Optional[str] = None
    secret_key: str = "change-me-in-env"
    access_token_expire_minutes: int = 60
    admin_download_token: Optional[str] = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
