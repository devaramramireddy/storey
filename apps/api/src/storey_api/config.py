from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """API settings, read from STOREY_* environment variables or .env."""

    model_config = SettingsConfigDict(env_prefix="STOREY_", env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://storey:storey@localhost:5432/storey"
    valkey_url: str = "redis://localhost:6379/0"
    oidc_issuer: str = "http://localhost:8080/realms/storey"
    oidc_audience: str = "storey-api"
    oidc_jwks_url: str = "http://localhost:8080/realms/storey/protocol/openid-connect/certs"
    cors_origins: list[str] = ["http://localhost:5173"]
    litellm_url: str = "http://localhost:4000/v1"
    litellm_master_key: str = "sk-dev-change-me"
    chat_model: str = "local-small"
    # Shared by API and worker. Default: <repo>/var/data (ADR 0012).
    data_dir: Path = ROOT / "var" / "data"


@lru_cache
def get_settings() -> Settings:
    return Settings()
