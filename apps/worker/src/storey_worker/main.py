from typing import Any, ClassVar

from arq.connections import RedisSettings
from pydantic_settings import BaseSettings, SettingsConfigDict

from storey_worker.jobs import ping


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STOREY_", env_file=".env", extra="ignore")

    valkey_url: str = "redis://localhost:6379/0"


class WorkerSettings:
    """Arq worker entry point: `arq storey_worker.main.WorkerSettings`."""

    functions: ClassVar[list[Any]] = [ping]
    redis_settings = RedisSettings.from_dsn(Settings().valkey_url)
