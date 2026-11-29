from typing import Any, ClassVar

from arq import cron, func
from arq.connections import RedisSettings
from pydantic_settings import BaseSettings, SettingsConfigDict

from storey_api.config import get_settings
from storey_api.db import get_sessionmaker
from storey_api.storage import LocalStorage
from storey_ingest.scan import BuiltinScanner, ClamdScanner, Scanner
from storey_worker.jobs import (
    MISSING_RETRIES,
    build_publication,
    build_snapshot,
    fail_stale_publications,
    ingest_upload,
    ping,
    sweep_stuck_uploads,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STOREY_", env_file=".env", extra="ignore")

    valkey_url: str = "redis://localhost:6379/0"
    scanner: str = "builtin"  # or "clamd" (ADR 0013)
    clamd_url: str = "tcp://localhost:3310"


def make_scanner(settings: Settings) -> Scanner:
    if settings.scanner == "clamd":
        return ClamdScanner(settings.clamd_url)
    return BuiltinScanner()


async def startup(ctx: dict[str, Any]) -> None:
    settings = Settings()
    ctx["sessionmaker"] = get_sessionmaker()
    ctx["storage"] = LocalStorage(get_settings().data_dir)
    ctx["scanner"] = make_scanner(settings)
    await sweep_stuck_uploads(ctx)  # recover from a previous crash


class WorkerSettings:
    """Arq worker entry point: `arq storey_worker.main.WorkerSettings`."""

    functions: ClassVar[list[Any]] = [
        ping,
        func(ingest_upload, max_tries=MISSING_RETRIES),
        func(build_snapshot, max_tries=MISSING_RETRIES),
        func(build_publication, max_tries=1),
    ]
    cron_jobs: ClassVar[list[Any]] = [
        cron(sweep_stuck_uploads, minute=set(range(0, 60, 5)), run_at_startup=False),
        cron(fail_stale_publications, minute=set(range(0, 60, 5)), run_at_startup=False),
    ]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(Settings().valkey_url)
    job_timeout = 300
    max_tries = 1
