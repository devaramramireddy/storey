"""Schema confirmation, datasets and snapshot pinning (ING-3, ING-6)."""

import unicodedata
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select

from storey_api import audit
from storey_api.db import SessionDep
from storey_api.deps import Queue, current_user, get_queue, require_role
from storey_api.models import (
    Dataset,
    DatasetColumn,
    Membership,
    Role,
    Snapshot,
    SnapshotColumn,
    UploadStatus,
    User,
)
from storey_api.uploads import EDITORS, UploadOut, get_upload_for, to_out
from storey_ingest.schema import ColumnType
from storey_privacy.levels import PII_LEVEL, Level, PiiType, level_rank

router = APIRouter()
READERS = (Role.OWNER, Role.EDITOR, Role.STEWARD)


def _clean(value: str, label: str, maximum: int) -> str:
    value = " ".join(value.split())
    if not 1 <= len(value) <= maximum:
        raise ValueError(f"{label} must be between 1 and {maximum} characters")
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in value):
        raise ValueError(f"{label} cannot contain control or invalid characters")
    return value


class ConfirmColumn(BaseModel):
    source: str
    name: str
    type: ColumnType
    include: bool

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        return _clean(value, "Column name", 63)


class DatasetTarget(BaseModel):
    new_name: str | None = None
    dataset_id: uuid.UUID | None = None


class ConfirmBody(BaseModel):
    table_key: str
    dataset: DatasetTarget
    columns: list[ConfirmColumn]


class ColumnOut(BaseModel):
    name: str
    original_name: str
    type: str


class SnapshotOut(BaseModel):
    id: uuid.UUID
    row_count: int
    created_at: datetime
    columns: list[ColumnOut]


class DatasetOut(BaseModel):
    id: uuid.UUID
    name: str
    pinned: bool
    current_snapshot: SnapshotOut | None
    needs_review: int = 0


class ClassifiedColumnOut(BaseModel):
    name: str
    type: str
    classification: str
    pii_type: str | None
    quasi_identifier: bool
    detected_classification: str
    detected_pii_type: str | None
    source: str
    reviewed: bool


class DatasetDetail(DatasetOut):
    columns: list[ClassifiedColumnOut]


def unprocessable(message: str) -> HTTPException:
    return HTTPException(422, message)


async def _target_dataset(
    session: SessionDep, workspace_id: uuid.UUID, target: DatasetTarget, user: User
) -> Dataset:
    if target.dataset_id is not None:
        dataset = await session.scalar(
            select(Dataset).where(
                Dataset.id == target.dataset_id, Dataset.workspace_id == workspace_id
            )
        )
        if dataset is None:
            raise unprocessable("Dataset not found")
        return dataset
    if target.new_name is None:
        raise unprocessable("Choose a new dataset name or an existing dataset")
    try:
        name = _clean(target.new_name, "Dataset name", 120)
    except ValueError as exc:
        raise unprocessable(str(exc)) from None
    exists = await session.scalar(
        select(Dataset.id).where(
            Dataset.workspace_id == workspace_id, func.lower(Dataset.name) == name.lower()
        )
    )
    if exists:
        raise unprocessable(f'A dataset named "{name}" already exists')
    dataset = Dataset(workspace_id=workspace_id, name=name, created_by=user.id)
    session.add(dataset)
    await session.flush()
    return dataset


def _confirmed_columns(table: dict[str, Any], columns: list[ConfirmColumn]) -> list[dict[str, Any]]:
    proposed = {c["name"]: c for c in table["columns"]}
    seen_sources: set[str] = set()
    for column in columns:
        if column.source not in proposed:
            raise unprocessable(f'Column "{column.source}" is not in this table')
        if column.source in seen_sources:
            raise unprocessable(f'Column "{column.source}" is listed twice')
        seen_sources.add(column.source)
    included = [c for c in columns if c.include]
    if not included:
        raise unprocessable("Include at least one column")
    names = [c.name.lower() for c in included]
    duplicate = next((n for n in names if names.count(n) > 1), None)
    if duplicate:
        raise unprocessable(f'The column name "{duplicate}" is used twice')
    result = []
    for column in columns:
        source = proposed[column.source]
        fmt = source.get("format") if source["type"] == column.type else None
        result.append({**column.model_dump(), "format": fmt})
    return result


@router.post("/workspaces/{workspace_id}/uploads/{upload_id}/confirm", status_code=202)
async def confirm_upload(
    upload_id: uuid.UUID,
    body: ConfirmBody,
    membership: Annotated[Membership, Depends(require_role(*EDITORS))],
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
    queue: Annotated[Queue, Depends(get_queue)],
) -> UploadOut:
    upload = await get_upload_for(session, membership.workspace_id, upload_id, for_update=True)
    if upload.status != UploadStatus.AWAITING_CONFIRMATION:
        raise HTTPException(409, "This upload is not waiting for confirmation")
    tables = (upload.proposal or {}).get("tables", [])
    table = next((t for t in tables if t["key"] == body.table_key), None)
    if table is None:
        raise unprocessable("That table is not in this file")
    columns = _confirmed_columns(table, body.columns)
    dataset = await _target_dataset(session, membership.workspace_id, body.dataset, user)

    upload.confirmation = {
        "table_key": body.table_key,
        "dataset_id": str(dataset.id),
        "columns": columns,
    }
    upload.dataset_id = dataset.id
    upload.status = UploadStatus.BUILDING
    await audit.record(
        session,
        "upload.confirm",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="upload",
        target_id=str(upload.id),
        metadata={"dataset_id": str(dataset.id), "table_key": body.table_key},
    )
    await session.flush()
    await session.refresh(upload)
    out = to_out(upload)
    await session.commit()  # the worker must be able to see the confirmation
    await queue.enqueue_job("build_snapshot", str(upload.id))
    return out


async def _snapshot_out(session: SessionDep, snapshot_id: uuid.UUID | None) -> SnapshotOut | None:
    if snapshot_id is None:
        return None
    snapshot = await session.get_one(Snapshot, snapshot_id)
    columns = (
        await session.scalars(
            select(SnapshotColumn)
            .where(SnapshotColumn.snapshot_id == snapshot_id)
            .order_by(SnapshotColumn.position)
        )
    ).all()
    return SnapshotOut(
        id=snapshot.id,
        row_count=snapshot.row_count,
        created_at=snapshot.created_at,
        columns=[
            ColumnOut(name=c.name, original_name=c.original_name, type=c.type) for c in columns
        ],
    )


async def _needs_review(session: SessionDep, dataset_id: uuid.UUID) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(DatasetColumn)
        .where(DatasetColumn.dataset_id == dataset_id, DatasetColumn.reviewed.is_(False))
    )
    return int(count or 0)


async def _dataset_out(session: SessionDep, dataset: Dataset) -> DatasetOut:
    return DatasetOut(
        id=dataset.id,
        name=dataset.name,
        pinned=dataset.pinned_snapshot_id is not None,
        current_snapshot=await _snapshot_out(session, dataset.current_snapshot_id),
        needs_review=await _needs_review(session, dataset.id),
    )


def _column_out(c: DatasetColumn) -> ClassifiedColumnOut:
    return ClassifiedColumnOut(
        name=c.name,
        type=c.type,
        classification=c.classification,
        pii_type=c.pii_type,
        quasi_identifier=c.quasi_identifier,
        detected_classification=c.detected_classification,
        detected_pii_type=c.detected_pii_type,
        source=c.source,
        reviewed=c.reviewed,
    )


async def _detail(session: SessionDep, dataset: Dataset) -> DatasetDetail:
    columns = (
        await session.scalars(
            select(DatasetColumn)
            .where(DatasetColumn.dataset_id == dataset.id)
            .order_by(DatasetColumn.name)
        )
    ).all()
    base = await _dataset_out(session, dataset)
    return DatasetDetail(**base.model_dump(), columns=[_column_out(c) for c in columns])


async def _dataset_for(
    session: SessionDep, workspace_id: uuid.UUID, dataset_id: uuid.UUID
) -> Dataset:
    dataset = await session.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.workspace_id == workspace_id)
    )
    if dataset is None:
        raise HTTPException(404, "Dataset not found")
    return dataset


@router.get("/workspaces/{workspace_id}/datasets")
async def list_datasets(
    membership: Annotated[Membership, Depends(require_role(*READERS))], session: SessionDep
) -> list[DatasetOut]:
    datasets = (
        await session.scalars(
            select(Dataset)
            .where(Dataset.workspace_id == membership.workspace_id)
            .order_by(func.lower(Dataset.name))
        )
    ).all()
    return [await _dataset_out(session, d) for d in datasets]


@router.get("/workspaces/{workspace_id}/datasets/{dataset_id}/snapshots")
async def list_snapshots(
    dataset_id: uuid.UUID,
    membership: Annotated[Membership, Depends(require_role(*READERS))],
    session: SessionDep,
) -> list[SnapshotOut]:
    dataset = await _dataset_for(session, membership.workspace_id, dataset_id)
    ids = (
        await session.scalars(
            select(Snapshot.id)
            .where(Snapshot.dataset_id == dataset.id)
            .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
        )
    ).all()
    return [s for s in [await _snapshot_out(session, i) for i in ids] if s is not None]


async def ensure_classified(
    session: SessionDep, dataset_id: uuid.UUID, snapshot_id: uuid.UUID
) -> None:
    """Every live column needs a classification; unknown ones fail closed (ADR 0015)."""
    known = {
        name.lower()
        for name in await session.scalars(
            select(DatasetColumn.name).where(DatasetColumn.dataset_id == dataset_id)
        )
    }
    for column in await session.scalars(
        select(SnapshotColumn).where(SnapshotColumn.snapshot_id == snapshot_id)
    ):
        if column.name.lower() in known:
            continue
        session.add(
            DatasetColumn(
                dataset_id=dataset_id,
                name=column.name,
                type=column.type,
                classification="restricted",
                detected_classification="restricted",
                source="detected",
                reviewed=False,
            )
        )
    await session.flush()


class PinBody(BaseModel):
    snapshot_id: uuid.UUID


@router.post("/workspaces/{workspace_id}/datasets/{dataset_id}/pin")
async def pin_snapshot(
    dataset_id: uuid.UUID,
    body: PinBody,
    membership: Annotated[Membership, Depends(require_role(*EDITORS))],
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
) -> DatasetOut:
    dataset = await _dataset_for(session, membership.workspace_id, dataset_id)
    snapshot = await session.scalar(
        select(Snapshot).where(Snapshot.id == body.snapshot_id, Snapshot.dataset_id == dataset.id)
    )
    if snapshot is None:
        raise unprocessable("That snapshot does not belong to this dataset")
    dataset.pinned_snapshot_id = snapshot.id
    dataset.current_snapshot_id = snapshot.id
    await ensure_classified(session, dataset.id, snapshot.id)
    await audit.record(
        session,
        "dataset.pin",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dataset",
        target_id=str(dataset.id),
        metadata={"snapshot_id": str(snapshot.id)},
    )
    return await _dataset_out(session, dataset)


@router.delete("/workspaces/{workspace_id}/datasets/{dataset_id}/pin")
async def unpin_snapshot(
    dataset_id: uuid.UUID,
    membership: Annotated[Membership, Depends(require_role(*EDITORS))],
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
) -> DatasetOut:
    dataset = await _dataset_for(session, membership.workspace_id, dataset_id)
    latest = await session.scalar(
        select(Snapshot.id)
        .where(Snapshot.dataset_id == dataset.id)
        .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
        .limit(1)
    )
    dataset.pinned_snapshot_id = None
    dataset.current_snapshot_id = latest  # back to "latest by default" (ING-6)
    if latest is not None:
        await ensure_classified(session, dataset.id, latest)
    await audit.record(
        session,
        "dataset.unpin",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dataset",
        target_id=str(dataset.id),
    )
    return await _dataset_out(session, dataset)


@router.get("/workspaces/{workspace_id}/datasets/{dataset_id}")
async def get_dataset(
    dataset_id: uuid.UUID,
    membership: Annotated[Membership, Depends(require_role(*READERS))],
    session: SessionDep,
) -> DatasetDetail:
    return await _detail(session, await _dataset_for(session, membership.workspace_id, dataset_id))


class ClassifyBody(BaseModel):
    classification: Level
    pii_type: PiiType | None
    reason: str | None = None


def classification_needs_reason(
    column: DatasetColumn, level: str, pii_type: str | None
) -> str | None:
    """ADR 0015: changes that make a column look less sensitive must be justified."""
    if level_rank(level) < level_rank(column.detected_classification):
        return "This column is less sensitive than detected."
    if column.detected_pii_type and pii_type != column.detected_pii_type:
        return "This removes or changes the personal data we detected."
    if pii_type and level_rank(level) < level_rank(PII_LEVEL[pii_type]):  # type: ignore[index]
        return "This level is below what this kind of personal data needs."
    return None


@router.patch("/workspaces/{workspace_id}/datasets/{dataset_id}/columns/{column_name}")
async def classify_column(
    dataset_id: uuid.UUID,
    column_name: str,
    body: ClassifyBody,
    membership: Annotated[Membership, Depends(require_role(*READERS))],
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
) -> ClassifiedColumnOut:
    """ING-5 override. Lowering below the detected level needs a reason (audited)."""
    dataset = await _dataset_for(session, membership.workspace_id, dataset_id)
    column = await session.scalar(
        select(DatasetColumn).where(
            DatasetColumn.dataset_id == dataset.id,
            func.lower(DatasetColumn.name) == column_name.lower(),
        )
    )
    if column is None:
        raise HTTPException(404, "Column not found")
    reason = " ".join((body.reason or "").split())
    if (
        (column.classification == "restricted" or column.detected_classification == "restricted")
        and body.classification != "restricted"
        and membership.role != Role.OWNER
    ):
        raise HTTPException(403, "Only a workspace owner can lower a restricted column")
    problem = classification_needs_reason(column, body.classification, body.pii_type)
    if problem and not 5 <= len(reason) <= 500:
        raise unprocessable(f"{problem} Explain why (5 to 500 characters).")
    details = {
        "column": column.name,
        "from": column.classification,
        "to": body.classification,
        "pii_from": column.pii_type,
        "pii_to": body.pii_type,
        "reason": reason or None,
    }
    column.classification = body.classification
    column.pii_type = body.pii_type
    column.source = "user"
    column.reviewed = True
    column.updated_by = user.id
    await audit.record(
        session,
        "column.classify",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dataset",
        target_id=str(dataset.id),
        metadata=details,
    )
    return _column_out(column)


@router.post("/workspaces/{workspace_id}/datasets/{dataset_id}/columns/review")
async def mark_reviewed(
    dataset_id: uuid.UUID,
    membership: Annotated[Membership, Depends(require_role(*READERS))],
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
) -> DatasetDetail:
    dataset = await _dataset_for(session, membership.workspace_id, dataset_id)
    pending = (
        await session.scalars(
            select(DatasetColumn).where(
                DatasetColumn.dataset_id == dataset.id, DatasetColumn.reviewed.is_(False)
            )
        )
    ).all()
    for column in pending:
        column.reviewed = True
        column.updated_by = user.id
    await audit.record(
        session,
        "dataset.review",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="dataset",
        target_id=str(dataset.id),
        metadata={"columns": [c.name for c in pending]},
    )
    await session.flush()
    return await _detail(session, dataset)
