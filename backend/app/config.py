import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./fitness_store.db")
    jwt_secret: str = os.getenv("JWT_SECRET", "development-only-change-me")
    pii_encryption_key: str = os.getenv("PII_ENCRYPTION_KEY", "")
    payment_webhook_secret: str = os.getenv("PAYMENT_WEBHOOK_SECRET", "")
    cors_origins: str = os.getenv(
        "CORS_ORIGINS", "http://localhost:3000,http://localhost:5173"
    )
    app_env: str = os.getenv("APP_ENV", "development")
    access_token_minutes: int = int(os.getenv("ACCESS_TOKEN_MINUTES", "30"))


settings = Settings()

if settings.app_env == "production" and (
    settings.jwt_secret == "development-only-change-me"
    or len(settings.jwt_secret) < 32
    or not settings.pii_encryption_key
    or not settings.payment_webhook_secret
    or not settings.database_url.startswith(("postgresql://", "postgresql+"))
    or settings.cors_origins == "http://localhost:3000,http://localhost:5173"
):
    raise RuntimeError(
        "Production requires PostgreSQL, explicit CORS_ORIGINS, strong secrets, and PAYMENT_WEBHOOK_SECRET."
    )
