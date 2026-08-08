from functools import lru_cache
from typing import Self
from urllib.parse import quote_plus

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Load from environment (Docker `env_file: .env`, Render, shell, …)."""

    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False)

    # Either set a full SQLAlchemy URL, or set POSTGRES_* below and the URL is built.
    DATABASE_URL: str = Field(default="", description="postgresql+psycopg2://…")

    POSTGRES_HOST: str = "127.0.0.1"
    POSTGRES_PORT: int = 5433
    POSTGRES_USER: str = "goinworks"
    POSTGRES_PASSWORD: str = "goinworks"
    POSTGRES_DB: str = "goinworks"

    JWT_SECRET: str = "change-me-use-openssl-rand-hex-32"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7
    PLATFORM_FEE_RATE: float = 0.10
    BOOST_PRICE_PER_DAY_MINOR: int = 500
    CORS_ORIGINS: str = "http://localhost:3000"
    # development | staging | production — used for startup checks and demo flags.
    ENVIRONMENT: str = "development"
    # Demo-only: arbitrary wallet credit. Must stay false in real production.
    ALLOW_WALLET_DEMO_TOPUP: bool = False

    # Live dispatch: a new job is broadcast to matched, available workers for
    # this many minutes; if no offer is accepted it auto-expires (customer can re-post).
    DISPATCH_WINDOW_MINUTES: int = 10

    # ── Object storage (S3-compatible: AWS S3, MinIO, Cloudinary S3 API, …) ──────
    # KYC documents (CNIC photo, police character certificate) are uploaded here.
    # Leave S3_ENDPOINT_URL empty for real AWS S3; set it (e.g. http://minio:9000)
    # for a self-hosted MinIO. Files are stored privately and streamed back through
    # the API (`GET /uploads/file/{key}`), so the bucket never needs to be public.
    S3_ENDPOINT_URL: str = ""
    S3_REGION: str = "us-east-1"
    S3_BUCKET: str = "goinworks-uploads"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    # MinIO and most self-hosted gateways require path-style addressing.
    S3_FORCE_PATH_STYLE: bool = True
    # Max upload size for a single KYC document (bytes). Default 8 MB.
    UPLOAD_MAX_BYTES: int = 8 * 1024 * 1024

    # ── Phone verification (OTP) ─────────────────────────────────────────────────
    # console | twilio — console logs the code (dev only); wire a real provider by
    # adding credentials + a branch in app/sms.py before going to production.
    SMS_PROVIDER: str = "console"
    OTP_TTL_MINUTES: int = 10
    OTP_MAX_ATTEMPTS: int = 5
    OTP_REQUEST_COOLDOWN_SECONDS: int = 60
    TWILIO_ACCOUNT_SID: str = ""
    TWILIO_AUTH_TOKEN: str = ""
    TWILIO_FROM_NUMBER: str = ""

    # ── Login lockout (brute-force protection) ───────────────────────────────────
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # ── Error tracking (optional) ─────────────────────────────────────────────────
    # Leave empty to disable Sentry entirely (default/local/dev).
    SENTRY_DSN: str = ""

    @model_validator(mode="after")
    def assemble_database_url(self) -> Self:
        explicit = (self.DATABASE_URL or "").strip()
        if explicit:
            object.__setattr__(self, "DATABASE_URL", explicit)
            return self
        built = (
            f"postgresql+psycopg2://{quote_plus(self.POSTGRES_USER)}:{quote_plus(self.POSTGRES_PASSWORD)}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )
        object.__setattr__(self, "DATABASE_URL", built)
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
