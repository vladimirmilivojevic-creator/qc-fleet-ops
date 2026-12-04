"""Application settings, read from environment variables (or a local .env file)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """Turn a plain Postgres URL (as hosting providers give it) into an asyncpg URL.

    Hosted Postgres (Neon, RDS ...) hands out ``postgresql://...?sslmode=require``.
    SQLAlchemy needs the ``postgresql+asyncpg://`` scheme, and asyncpg expects ``ssl=require``
    instead of libpq's ``sslmode`` / ``channel_binding`` options.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url.removeprefix("postgresql://")

    if url.startswith("postgresql+asyncpg://") and "?" in url:
        base, query = url.split("?", 1)
        params = [p for p in query.split("&") if not p.startswith(("sslmode=", "channel_binding="))]
        if "sslmode=require" in query:
            params.append("ssl=require")
        url = base + ("?" + "&".join(params) if params else "")
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SQLite works out of the box for local dev; PostgreSQL in Docker, CI and production.
    database_url: str = "sqlite+aiosqlite:///./fleet.db"
    db_pool: bool = True  # tests switch pooling off because every test gets a fresh event loop

    jwt_secret: str = "dev-only-secret-change-me-in-production"
    jwt_expire_minutes: int = 8 * 60  # one working shift
    bcrypt_rounds: int = 12

    cors_origins: str = "http://localhost:3000"
    dashboard_url: str = "http://localhost:3000"  # used for links inside Slack / Discord messages

    auto_create_tables: bool = True  # dev convenience; production runs Alembic migrations instead
    seed_demo_data: bool = True

    # Simulated fleet: one health check + metrics sample per node every tick.
    sim_tick_seconds: float = 5.0
    sim_max_catchup_ticks: int = 60  # after a long idle period, simulate only the last 5 minutes
    sim_auto_advance: bool = True  # API requests move the simulated fleet forward to "now"
    metrics_retention_minutes: int = 120

    # Alert delivery. Empty = dry run: the message is built and logged, but not sent.
    slack_webhook_url: str = ""
    discord_webhook_url: str = ""

    @property
    def async_database_url(self) -> str:
        return normalize_database_url(self.database_url)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()
