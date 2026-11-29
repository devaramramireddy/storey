"""Background jobs. File parsing happens in an isolated child process (ING-8).

Every job ends with the upload in a final state: a failure of any kind, including
timeouts and cancellation, marks it failed with a plain-English message.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from arq.worker import Retry
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from storey_api import audit
from storey_api.model_loader import load_model
from storey_api.models import (
    Dataset,
    DatasetColumn,
    Relationship,
    Snapshot,
    SnapshotColumn,
    Upload,
    UploadStatus,
    User,
)
from storey_api.storage import LocalStorage
from storey_ingest.build import BuildResult, ConfirmedColumn, build_parquet
from storey_ingest.isolate import run_isolated
from storey_ingest.pipeline import propose_file
from storey_ingest.schema import IngestError, TableProposal, table_from_dict, table_to_dict
from storey_privacy.levels import level_rank
from storey_semantic.compiler import uniqueness_query
from storey_semantic.executor import executor_for

log = logging.getLogger(__name__)
GENERIC_ERROR = "We could not read this file. Please check it and try again."
STUCK_ERROR = "This upload stopped unexpectedly. Please try again."
PARSE_TIMEOUT = 240  # below the Arq job timeout, so we fail cleanly first
PARSE_MEMORY_MB = 2048
STUCK_AFTER = timedelta(minutes=10)
MISSING_RETRIES = 5


async def ping(ctx: dict[str, Any]) -> str:
    """Liveness job used to check the worker end to end."""
    return "pong"


def _sessionmaker(ctx: dict[str, Any]) -> async_sessionmaker[AsyncSession]:
    sm: async_sessionmaker[AsyncSession] = ctx["sessionmaker"]
    return sm


async def _set_status(
    ctx: dict[str, Any], upload_id: uuid.UUID, status: str, **fields: Any
) -> None:
    async with _sessionmaker(ctx)() as session, session.begin():
        upload = await session.get_one(Upload, upload_id)
        upload.status = status
        for key, value in fields.items():
            setattr(upload, key, value)


async def _fail(ctx: dict[str, Any], upload_id: uuid.UUID, message: str) -> None:
    try:
        await _set_status(ctx, upload_id, UploadStatus.FAILED, error=message)
    except Exception:  # never mask the original problem
        log.exception("could not mark upload %s failed", upload_id)


async def _load(ctx: dict[str, Any], upload_id: uuid.UUID) -> Upload:
    async with _sessionmaker(ctx)() as session:
        upload = await session.get(Upload, upload_id)
        if upload is None:
            # The API commits before queueing, but be safe against replicas lagging.
            if ctx.get("job_try", 1) < MISSING_RETRIES:
                raise Retry(defer=1)
            raise LookupError(f"upload {upload_id} not found")
        session.expunge(upload)
        return upload


def _limits(ctx: dict[str, Any]) -> dict[str, Any]:
    return {
        "timeout": ctx.get("parse_timeout", PARSE_TIMEOUT),
        "memory_mb": ctx.get("parse_memory_mb", PARSE_MEMORY_MB),
    }


async def ingest_upload(ctx: dict[str, Any], upload_id: str) -> None:
    uid = uuid.UUID(upload_id)
    upload = await _load(ctx, uid)
    if upload.status != UploadStatus.PENDING:
        return  # already handled (idempotent)
    storage: LocalStorage = ctx["storage"]
    path = storage.upload_path(upload.workspace_id, upload.id, upload.extension)
    try:
        await _set_status(ctx, uid, UploadStatus.PROCESSING)
        fmt, tables = await _in_thread(
            run_isolated, propose_file, ctx["scanner"], path, upload.filename, **_limits(ctx)
        )
        await _set_status(
            ctx,
            uid,
            UploadStatus.AWAITING_CONFIRMATION,
            format=fmt,
            error=None,
            proposal={"format": fmt, "tables": [table_to_dict(t) for t in tables]},
        )
    except IngestError as exc:
        await _fail(ctx, uid, str(exc))
    except Exception:
        log.exception("ingest_upload failed for %s", upload_id)
        await _fail(ctx, uid, GENERIC_ERROR)
    except BaseException:  # cancelled or timed out by Arq: record, then let it propagate
        await _fail(ctx, uid, GENERIC_ERROR)
        raise


async def _in_thread(fn: Any, *args: Any, **kwargs: Any) -> Any:
    import asyncio

    return await asyncio.to_thread(fn, *args, **kwargs)


async def build_snapshot(ctx: dict[str, Any], upload_id: str) -> None:
    uid = uuid.UUID(upload_id)
    upload = await _load(ctx, uid)
    if upload.status != UploadStatus.BUILDING:
        return
    storage: LocalStorage = ctx["storage"]
    out: Path | None = None
    dataset_id: uuid.UUID | None = None
    try:
        confirmation = upload.confirmation or {}
        proposal = upload.proposal or {}
        table = next(
            table_from_dict(t) for t in proposal["tables"] if t["key"] == confirmation["table_key"]
        )
        columns = [ConfirmedColumn(**c) for c in confirmation["columns"]]
        dataset_id = uuid.UUID(confirmation["dataset_id"])
        snapshot_id = uuid.uuid4()
        source = storage.upload_path(upload.workspace_id, upload.id, upload.extension)
        out = storage.snapshot_path(upload.workspace_id, dataset_id, snapshot_id)
        result: BuildResult = await _in_thread(
            run_isolated,
            build_parquet,
            source,
            proposal["format"],
            table,
            columns,
            out,
            **_limits(ctx),
        )
        await _finalise(ctx, upload, table, columns, dataset_id, snapshot_id, out, result)
        await _recheck_relationships(ctx, upload.workspace_id, dataset_id)
    except BaseException as exc:
        if isinstance(exc, IngestError):
            message = str(exc)
        else:
            log.exception("build_snapshot failed for %s", upload_id)
            message = GENERIC_ERROR
        await _cleanup_failed_build(ctx, uid, out, dataset_id, message)
        if not isinstance(exc, Exception):
            raise


async def _finalise(
    ctx: dict[str, Any],
    upload: Upload,
    table: TableProposal,
    columns: list[ConfirmedColumn],
    dataset_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    out: Path,
    result: BuildResult,
) -> None:
    async with _sessionmaker(ctx)() as session, session.begin():
        dataset = await session.get_one(Dataset, dataset_id)
        session.add(
            Snapshot(
                id=snapshot_id,
                dataset_id=dataset.id,
                workspace_id=upload.workspace_id,
                upload_id=upload.id,
                path=str(out),
                source_sha256=upload.sha256,
                row_count=result.row_count,
            )
        )
        await session.flush()
        included = [c for c in columns if c.include]
        originals = {c.name: c.original_name for c in table.columns}
        for position, column in enumerate(included):
            session.add(
                SnapshotColumn(
                    snapshot_id=snapshot_id,
                    position=position,
                    name=column.name,
                    original_name=originals.get(column.source, column.source)[:255],
                    type=column.type,
                )
            )
        if dataset.pinned_snapshot_id is None:
            dataset.current_snapshot_id = snapshot_id  # ING-6: latest unless pinned
            # Classifications describe the live snapshot only (ADR 0015).
            await _sync_dataset_columns(session, dataset.id, table, included)
        actor = await session.get(User, upload.created_by)
        await audit.record(
            session,
            "dataset.snapshot.create",
            actor=actor,
            workspace_id=upload.workspace_id,
            target_type="snapshot",
            target_id=str(snapshot_id),
            metadata={
                "dataset_id": str(dataset.id),
                "row_count": result.row_count,
                "cast_failures": result.cast_failures,
            },
        )
        row = await session.get_one(Upload, upload.id)
        row.status = UploadStatus.READY
        row.error = None


async def _cleanup_failed_build(
    ctx: dict[str, Any],
    upload_id: uuid.UUID,
    out: Path | None,
    dataset_id: uuid.UUID | None,
    message: str,
) -> None:
    if out is not None:
        await _in_thread(out.unlink, missing_ok=True)
    await _fail(ctx, upload_id, message)
    if dataset_id is None:
        return
    try:
        async with _sessionmaker(ctx)() as session, session.begin():
            snapshots = await session.scalar(
                select(func.count()).select_from(Snapshot).where(Snapshot.dataset_id == dataset_id)
            )
            if not snapshots:  # created for this upload; free the name for a retry
                await session.execute(delete(Dataset).where(Dataset.id == dataset_id))
    except Exception:
        log.exception("could not remove empty dataset %s", dataset_id)


async def sweep_stuck_uploads(ctx: dict[str, Any]) -> int:
    """Fail uploads left mid-way by a crashed or restarted worker."""
    cutoff = datetime.now(UTC) - STUCK_AFTER
    async with _sessionmaker(ctx)() as session, session.begin():
        result = await session.execute(
            update(Upload)
            .where(
                Upload.status.in_(
                    [UploadStatus.PENDING, UploadStatus.PROCESSING, UploadStatus.BUILDING]
                ),
                Upload.updated_at < cutoff,
            )
            .values(status=UploadStatus.FAILED, error=STUCK_ERROR)
        )
    count = int(getattr(result, "rowcount", 0) or 0)
    if count:
        log.warning("marked %d stuck uploads as failed", count)
    return count


async def _sync_dataset_columns(
    session: AsyncSession,
    dataset_id: uuid.UUID,
    table: TableProposal,
    included: list[ConfirmedColumn],
) -> None:
    """Record detected classifications (ING-5). User choices survive new versions;
    columns that disappear are dropped, so they are re-detected if they return."""
    existing = {
        row.name.lower(): row
        for row in await session.scalars(
            select(DatasetColumn).where(DatasetColumn.dataset_id == dataset_id)
        )
    }
    proposed = {c.name: c for c in table.columns}
    keep: set[str] = set()
    for column in included:
        detected = proposed[column.source]
        key = column.name.lower()
        keep.add(key)
        row = existing.get(key)
        if row is None:
            row = DatasetColumn(dataset_id=dataset_id, name=column.name)
            session.add(row)
        row.name = column.name
        row.type = column.type
        changed = row.detected_pii_type != detected.pii_type
        row.detected_classification = detected.classification
        row.detected_pii_type = detected.pii_type
        if row.source == "user":
            escalated = level_rank(detected.classification) > level_rank(row.classification)
            if escalated or (changed and detected.pii_type is not None):
                row.reviewed = False  # new evidence: someone must look again
            continue
        row.classification = detected.classification
        row.pii_type = detected.pii_type
        row.quasi_identifier = detected.quasi_identifier
        row.source = "detected"
        if changed or row.reviewed is None:
            row.reviewed = detected.pii_type is None
    gone = [row.id for key, row in existing.items() if key not in keep]
    if gone:
        await session.execute(delete(DatasetColumn).where(DatasetColumn.id.in_(gone)))


async def _recheck_relationships(
    ctx: dict[str, Any], workspace_id: uuid.UUID, dataset_id: uuid.UUID
) -> None:
    """SEM-3: the 'one' side of a relationship must stay unique as data changes.
    A broken relationship is flagged and never joined, so measures can't double-count."""
    try:
        async with _sessionmaker(ctx)() as session, session.begin():
            model = await load_model(session, workspace_id)
            rels = (
                await session.scalars(
                    select(Relationship).where(
                        Relationship.workspace_id == workspace_id,
                        (Relationship.to_dataset_id == dataset_id)
                        | (Relationship.from_dataset_id == dataset_id),
                    )
                )
            ).all()
            for rel in rels:
                sides = [(rel.to_dataset_id, rel.to_column)]
                if rel.cardinality == "one_to_one":
                    sides.append((rel.from_dataset_id, rel.from_column))
                problem: str | None = None
                for side_id, column in sides:
                    ds = model.dataset(str(side_id))
                    if ds is None:
                        problem = "One of its datasets has no data"
                        break
                    compiled = uniqueness_query(model, ds.id, column)
                    result = await _in_thread(executor_for(model).run, compiled.sql)
                    duplicates = result.rows[0][0] if result.rows else 0
                    if duplicates:
                        problem = (
                            f"Each [{column}] must appear only once in {ds.name}; "
                            f"{duplicates} rows repeat a value"
                        )
                        break
                rel.error = problem
    except Exception:
        log.exception("relationship re-check failed for dataset %s", dataset_id)


PUBLISH_STUCK_AFTER = timedelta(minutes=15)


async def build_publication(ctx: dict[str, Any], publication_id: str, build_id: str) -> None:
    """PUB-1: precompute every widget result per published filter choice (ADR 0016).

    Only the latest publish may go live: the result is written only if the
    publication is still building with this build_id (review C1), and the
    privacy check runs again on exactly the model the extract is built from.
    """
    import hashlib
    import json

    from storey_api.extract import PublishError, build_extract
    from storey_api.models import Publication
    from storey_api.publishing import run_check

    pid, bid = uuid.UUID(publication_id), uuid.UUID(build_id)
    storage: LocalStorage = ctx["storage"]
    async with _sessionmaker(ctx)() as session:
        pub = await session.get(Publication, pid)
        if pub is None or pub.status != "building" or pub.build_id != bid:
            return
        spec, k, workspace_id = pub.spec, pub.k_threshold, pub.workspace_id
        issues, _, model = await run_check(session, workspace_id, spec)

    async def finish(**fields: Any) -> bool:
        async with _sessionmaker(ctx)() as session, session.begin():
            result = await session.execute(
                update(Publication)
                .where(
                    Publication.id == pid,
                    Publication.status == "building",
                    Publication.build_id == bid,
                )
                .values(**fields)
            )
        return bool(getattr(result, "rowcount", 0))

    if issues:
        await finish(status="failed", error=f"Publishing stopped: {issues[0].message}")
        return
    path = storage.extract_path(workspace_id, pid)
    staged = path.with_name(f"extract-{bid.hex}.json")
    try:
        extract = await _in_thread(build_extract, spec, model, k)
        extract["published_at"] = datetime.now(UTC).isoformat()
        data = json.dumps(extract, separators=(",", ":"), default=str).encode()

        def write() -> None:
            with storage.open_write(staged) as f:
                f.write(data)

        await _in_thread(write)
        went_live = await finish(
            status="live",
            extract_path=str(staged),
            extract_sha256=hashlib.sha256(data).hexdigest(),
            suppressed_rows=int(extract["suppressed"]),
            error=None,
        )
        # Superseded or unpublished meanwhile: never leave this data on disk.
        # Once live, older extracts of this publication are no longer served.
        for old in staged.parent.glob("extract*.json"):
            if not went_live or old != staged:
                await _in_thread(old.unlink, True)
    except PublishError as exc:
        await finish(status="failed", error=str(exc))
    except BaseException as exc:
        log.exception("build_publication failed for %s", publication_id)
        await _in_thread(staged.unlink, True)
        await finish(status="failed", error="Publishing failed. Please try again.")
        if not isinstance(exc, Exception):
            raise


async def fail_stale_publications(ctx: dict[str, Any]) -> int:
    """Builds left by a crashed worker would otherwise stay 'building' forever (review I7)."""
    from storey_api.models import Publication

    cutoff = datetime.now(UTC) - PUBLISH_STUCK_AFTER
    async with _sessionmaker(ctx)() as session, session.begin():
        result = await session.execute(
            update(Publication)
            .where(Publication.status == "building", Publication.updated_at < cutoff)
            .values(
                status="failed", build_id=None, error="Publishing took too long. Please try again."
            )
        )
    return int(getattr(result, "rowcount", 0) or 0)
