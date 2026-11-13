"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # Demo-only default credentials; real values come from the environment (.env / compose).
    database_url: str = "postgresql+psycopg://fixflow:fixflow_demo_password@localhost:5432/fixflow"
    # Comma-separated list of allowed browser origins for CORS.
    cors_origins: str = "http://localhost:3000"
    log_level: str = "INFO"
    # Seconds to wait for a DB connection before giving up (keeps /ready fast when DB is down).
    db_connect_timeout: int = 3

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
