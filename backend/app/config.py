"""Application settings, loaded from environment variables (never hardcode secrets)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Persistence. SQLite by default for zero-setup local dev; docker-compose sets PostgreSQL.
    database_url: str = "sqlite:///./capitallens.db"

    # Live data (optional). Demo mode always works without any keys.
    live_data_enabled: bool = False
    sec_user_agent: str = "CapitalLens research app (set SEC_USER_AGENT to 'Name email')"
    # Daily prices and intraday quotes come from one provider. "auto" uses Alpaca when both Alpaca keys
    # are set (free plan: 200 requests/minute), otherwise Tiingo (free tier: about 50 requests/hour).
    price_provider: str = "auto"  # auto | alpaca | tiingo
    alpaca_api_key_id: str | None = None
    alpaca_api_secret_key: str | None = None
    alpaca_data_url: str = "https://data.alpaca.markets"
    # Daily bars: "sip" is the consolidated tape (official volume and closes), which the free plan allows
    # for data at least 15 minutes old; the client falls back to "iex" if the account cannot use it.
    alpaca_history_feed: str = "sip"
    tiingo_api_key: str | None = None
    tiingo_base_url: str = "https://api.tiingo.com"
    sec_base_url: str = "https://data.sec.gov"
    sec_www_url: str = "https://www.sec.gov"
    # Intraday quotes (IEX last sale, from Alpaca or Tiingo) are refreshed at most this often, in one
    # batched request for every tracked ticker, and only while the US market is open. With Tiingo's
    # free tier (about 50 requests/hour, 1,000/day) keep this at 120 seconds or more.
    live_quote_ttl_seconds: int = 120
    # End-of-day history is re-downloaded at most this often; the latest intraday quote is laid
    # over the last bar between downloads.
    live_history_ttl_seconds: int = 12 * 3600
    # Companies shown on the dashboard in live mode (comma-separated). Banks and insurers are left
    # out because they do not report operating income in XBRL.
    # Development/testing only: treat the US market as open so quote refresh can be exercised
    # on a weekend or at night (pair with a fake upstream, see tests/fake_upstream.py).
    live_force_market_open: bool = False
    live_universe: str = "AAPL,MSFT,NVDA,AMZN,GOOGL,META,AVGO,JNJ,CVX,WMT,COST,CAT"

    # Macro dashboard. Treasury, NY Fed and BLS need no key; a free FRED key adds GDP, sentiment,
    # credit spreads, oil, recession dates and release calendars (fred.stlouisfed.org/docs/api/api_key.html).
    macro_data_enabled: bool = True
    fred_api_key: str | None = None

    # AI assistant (optional). Without a key the deterministic, rule-based analyst is used.
    anthropic_api_key: str | None = None
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"

    # Market assumptions used as defaults in valuation tools.
    risk_free_rate: float = 0.042
    equity_risk_premium: float = 0.055

    # Accounts and public demo (both off by default: a single-user local app with no sign-in).
    # AUTH_ENABLED: every browser gets a private guest workspace and can create an account to keep it.
    # PUBLIC_DEMO: for a public deployment - guest workspaces only, demonstration data forced (protects
    # API quotas), a reset button, and guest data deleted after GUEST_TTL_DAYS without a visit.
    auth_enabled: bool = False
    public_demo: bool = False
    guest_ttl_days: int = 7
    session_days: int = 30
    # Set true when served over HTTPS so the session cookie is only ever sent encrypted.
    session_cookie_secure: bool = False

    cache_ttl_seconds: int = 6 * 3600
    cors_origins: str = "http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
