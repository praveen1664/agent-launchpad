"""Application settings with pydantic-settings."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Launchpad application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LAUNCHPAD_",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Database ---
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_user: str = "launchpad"
    postgres_password: str = "launchpad"
    postgres_db: str = "launchpad_db"

    # --- LiteLLM Proxy ---
    litellm_url: str = "http://localhost:4000"
    litellm_master_key: str = "sk-litellm-dev-key"

    # --- Application ---
    environment: str = "development"
    log_level: str = "INFO"
    debug: bool = False

    # --- MCP Server ---
    mcp_host: str = "0.0.0.0"
    mcp_port: int = 8100

    @property
    def database_url(self) -> str:
        """Async database URL for SQLAlchemy."""
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def database_url_sync(self) -> str:
        """Sync database URL for Alembic migrations."""
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    """Cached singleton settings instance."""
    return Settings()
