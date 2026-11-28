from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """API settings, read from STOREY_* environment variables or .env."""

    model_config = SettingsConfigDict(env_prefix="STOREY_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://storey:storey@localhost:5432/storey"
    valkey_url: str = "redis://localhost:6379/0"
    oidc_issuer: str = "http://localhost:8080/realms/storey"
    oidc_audience: str = "storey-api"
    oidc_jwks_url: str = "http://localhost:8080/realms/storey/protocol/openid-connect/certs"
    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
