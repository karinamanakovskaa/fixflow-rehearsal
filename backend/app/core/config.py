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

    # Sessions: opaque random tokens; only their SHA-256 hash is stored in the DB.
    session_ttl_hours: int = 12
    session_cookie_name: str = "fixflow_session"
    # Must be true behind HTTPS; false for local http://localhost development.
    cookie_secure: bool = False

    # Login rate limit (SEC-03), counted from the login_attempts table (shared by all workers).
    login_rate_limit_per_email: int = 5
    login_rate_limit_per_ip: int = 20
    login_rate_window_minutes: int = 15

    # Uploaded images (COMM-05): a persistent volume in compose (`uploads`).
    upload_dir: str = "/data/uploads"
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MiB per file
    max_image_side: int = 10_000  # pixels, width and height
    max_image_pixels: int = 40_000_000  # width * height; also guards decompression bombs
    # Request body limits (SEC-04): multipart uploads may carry one image + form fields.
    max_body_bytes: int = 1024 * 1024
    max_upload_body_bytes: int = 10 * 1024 * 1024 + 256 * 1024

    # Live updates (API-06): seconds between SSE heartbeats / session re-checks.
    sse_heartbeat_seconds: float = 15.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
