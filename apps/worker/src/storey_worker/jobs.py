"""Background jobs. File parsing happens here, never in the API process (ING-8)."""

import asyncio
import logging
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from storey_api import audit
from storey_api.models import (
    Dataset,
    DatasetColumn,
    Snapshot,
    SnapshotColumn,
    Upload,
    UploadStatus,
    User,
)
from storey_api.storage import LocalStorage
from storey_ingest.build import BuildResult, ConfirmedColumn, build_parquet
from storey_ingest.detect import detect_format
from storey_ingest.propose import propose
from storey_ingest.scan import Scanner, blocked
from storey_ingest.schema import (
    FileFormat,
    IngestError,
    TableProposal,
    table_from_dict,
    table_to_dict,
)

log = logging.getLogger(__name__)
GENERIC_ERROR = "We could not read this file. Please check it and try again."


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


async def _load(ctx: dict[str, Any], upload_id: uuid.UUID) -> Upload:
    async with _sessionmaker(ctx)() as session:
        upload = await session.get_one(Upload, upload_id)
        session.expunge(upload)
        return upload


def _propose_sync(
    scanner: Scanner, path: Path, filename: str
) -> tuple[FileFormat, list[TableProposal]]:
    try:
        fmt = detect_format(path, filename)
        scanner.scan(path, fmt)
        return fmt, propose(path, fmt)
    except PermissionError as exc:  # host antivirus quarantined the file
        raise blocked("the server's security software prevented reading it") from exc


async def ingest_upload(ctx: dict[str, Any], upload_id: str) -> None:
    uid = uuid.UUID(upload_id)
    upload = await _load(ctx, uid)
    storage: LocalStorage = ctx["storage"]
    path = storage.upload_path(upload.workspace_id, upload.id, upload.extension)
    await _set_status(ctx, uid, UploadStatus.PROCESSING)
    try:
        fmt, tables = await asyncio.to_thread(_propose_sync, ctx["scanner"], path, upload.filename)
    except IngestError as exc:
        await _set_status(ctx, uid, UploadStatus.FAILED, error=str(exc))
        return
    except Exception:
        log.exception("ingest_upload failed for %s", upload_id)
        await _set_status(ctx, uid, UploadStatus.FAILED, error=GENERIC_ERROR)
        return
    await _set_status(
        ctx,
        uid,
        UploadStatus.AWAITING_CONFIRMATION,
        format=fmt,
        error=None,
        proposal={"format": fmt, "tables": [table_to_dict(t) for t in tables]},
    )


async def build_snapshot(ctx: dict[str, Any], upload_id: str) -> None:
    uid = uuid.UUID(upload_id)
    upload = await _load(ctx, uid)
    storage: LocalStorage = ctx["storage"]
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
        result: BuildResult = await asyncio.to_thread(
            build_parquet, source, proposal["format"], table, columns, out
        )
    except IngestError as exc:
        await _set_status(ctx, uid, UploadStatus.FAILED, error=str(exc))
        return
    except Exception:
        log.exception("build_snapshot failed for %s", upload_id)
        await _set_status(ctx, uid, UploadStatus.FAILED, error=GENERIC_ERROR)
        return

    async with _sessionmaker(ctx)() as session, session.begin():
        dataset = await session.get_one(Dataset, dataset_id)
        snapshot = Snapshot(
            id=snapshot_id,
            dataset_id=dataset.id,
            workspace_id=upload.workspace_id,
            upload_id=upload.id,
            path=str(out),
            source_sha256=upload.sha256,
            row_count=result.row_count,
        )
        session.add(snapshot)
        await session.flush()
        included = [c for c in columns if c.include]
        originals = {c.name: c.original_name for c in table.columns}
        for position, column in enumerate(included):
            session.add(
                SnapshotColumn(
                    snapshot_id=snapshot.id,
                    position=position,
                    name=column.name,
                    original_name=originals.get(column.source, column.source),
                    type=column.type,
                )
            )
        await _sync_dataset_columns(session, dataset.id, table, included)
        if dataset.pinned_snapshot_id is None:
            dataset.current_snapshot_id = snapshot.id  # ING-6: latest unless pinned
        actor = await session.get(User, upload.created_by)
        await audit.record(
            session,
            "dataset.snapshot.create",
            actor=actor,
            workspace_id=upload.workspace_id,
            target_type="snapshot",
            target_id=str(snapshot.id),
            metadata={
                "dataset_id": str(dataset.id),
                "row_count": result.row_count,
                "cast_failures": result.cast_failures,
            },
        )
        row = await session.get_one(Upload, uid)
        row.status = UploadStatus.READY
        row.error = None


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
