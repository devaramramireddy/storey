"""Build the workspace's SemanticModel from stored definitions and current snapshots."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import (
    CalculatedField,
    Dataset,
    Measure,
    Relationship,
    Snapshot,
    SnapshotColumn,
)
from storey_formula.functions import FType
from storey_semantic import model as sm

INGEST_TO_FORMULA: dict[str, FType] = {
    "integer": "number",
    "decimal": "number",
    "string": "string",
    "boolean": "boolean",
    "date": "date",
    "datetime": "datetime",
}


async def load_model(session: AsyncSession, workspace_id: uuid.UUID) -> sm.SemanticModel:
    datasets = (
        await session.scalars(
            select(Dataset)
            .where(Dataset.workspace_id == workspace_id, Dataset.current_snapshot_id.is_not(None))
            .order_by(Dataset.name)
        )
    ).all()
    ids = [d.id for d in datasets]
    snapshots = {
        s.id: s
        for s in await session.scalars(
            select(Snapshot).where(Snapshot.id.in_([d.current_snapshot_id for d in datasets]))
        )
    }
    columns: dict[uuid.UUID, list[sm.Column]] = {}
    for c in await session.scalars(
        select(SnapshotColumn)
        .where(SnapshotColumn.snapshot_id.in_(list(snapshots)))
        .order_by(SnapshotColumn.position)
    ):
        columns.setdefault(c.snapshot_id, []).append(
            sm.Column(c.name, INGEST_TO_FORMULA.get(c.type, "string"))
        )
    calcs: dict[uuid.UUID, list[sm.CalculatedColumn]] = {}
    for f in await session.scalars(
        select(CalculatedField)
        .where(CalculatedField.dataset_id.in_(ids))
        .order_by(CalculatedField.name)
    ):
        calcs.setdefault(f.dataset_id, []).append(sm.CalculatedColumn(f.name, f.formula))
    measures: dict[uuid.UUID, list[sm.Measure]] = {}
    for m in await session.scalars(
        select(Measure).where(Measure.dataset_id.in_(ids)).order_by(Measure.name)
    ):
        measures.setdefault(m.dataset_id, []).append(
            sm.Measure(m.name, m.formula, m.format, m.decimals, m.currency, m.description)  # type: ignore[arg-type]
        )
    model_datasets = [
        sm.Dataset(
            id=str(d.id),
            name=d.name,
            parquet_path=snapshots[d.current_snapshot_id].path,  # type: ignore[index]
            columns=columns.get(d.current_snapshot_id, []),  # type: ignore[arg-type]
            calculated=calcs.get(d.id, []),
            measures=measures.get(d.id, []),
        )
        for d in datasets
    ]
    relationships = [
        sm.Relationship(
            str(r.from_dataset_id),
            r.from_column,
            str(r.to_dataset_id),
            r.to_column,
            r.cardinality,  # type: ignore[arg-type]
            r.error,
        )
        for r in await session.scalars(
            select(Relationship).where(Relationship.workspace_id == workspace_id)
        )
    ]
    return sm.SemanticModel(model_datasets, relationships)
