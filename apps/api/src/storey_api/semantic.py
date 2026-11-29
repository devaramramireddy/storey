"""Semantic model API: definitions, formula check and preview, semantic queries.

Every number comes from storey_semantic; this module never builds SQL (ADR 0002).
"""

import dataclasses
import unicodedata
import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from storey_api import audit
from storey_api.db import SessionDep
from storey_api.deps import current_user, require_role
from storey_api.model_loader import load_model
from storey_api.models import (
    CalculatedField,
    Dataset,
    DatasetColumn,
    Measure,
    Membership,
    Relationship,
    Role,
    User,
)
from storey_formula.ast import BinOp, Call, Neg, Node, Ref
from storey_formula.check import check
from storey_formula.errors import FormulaError
from storey_formula.functions import FUNCTIONS
from storey_formula.parser import parse
from storey_semantic import model as sm
from storey_semantic.compiler import (
    CompiledQuery,
    QueryError,
    compile_query,
    preview_rows,
    preview_value,
    uniqueness_query,
)
from storey_semantic.executor import Result, executor_for
from storey_semantic.query import DimensionRef, Filter, FilterOp, SemanticQuery, TimeGrain

router = APIRouter()
READERS = (Role.OWNER, Role.EDITOR, Role.STEWARD)
EDITORS = (Role.OWNER, Role.EDITOR)
Readers = Annotated[Membership, Depends(require_role(*READERS))]
Editors = Annotated[Membership, Depends(require_role(*EDITORS))]
CurrentUser = Annotated[User, Depends(current_user)]


def unprocessable(message: str) -> HTTPException:
    return HTTPException(422, message)


def _clean_name(value: str) -> str:
    value = " ".join(value.split())
    if not 1 <= len(value) <= 63:
        raise ValueError("Name must be between 1 and 63 characters")
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in value):
        raise ValueError("Name cannot contain control or invalid characters")
    return value


# --- request bodies ------------------------------------------------------------


class FormulaBody(BaseModel):
    dataset_id: uuid.UUID
    formula: str = Field(max_length=2000)


class CalcBody(BaseModel):
    name: str
    formula: str = Field(max_length=2000)

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))


class CalcPatch(BaseModel):
    name: str | None = None
    formula: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def clean(cls, v: str | None) -> str | None:
        return None if v is None else _clean_name(v)


MeasureFormat = Literal["number", "currency", "percent"]


class MeasureBody(BaseModel):
    dataset_id: uuid.UUID
    name: str
    formula: str = Field(max_length=2000)
    description: str = Field(default="", max_length=500)
    format: MeasureFormat = "number"
    decimals: int = Field(default=0, ge=0, le=6)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")

    _name = field_validator("name")(classmethod(lambda cls, v: _clean_name(v)))


class MeasurePatch(BaseModel):
    name: str | None = None
    formula: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=500)
    format: MeasureFormat | None = None
    decimals: int | None = Field(default=None, ge=0, le=6)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")

    @field_validator("name")
    @classmethod
    def clean(cls, v: str | None) -> str | None:
        return None if v is None else _clean_name(v)


class RelationshipBody(BaseModel):
    from_dataset_id: uuid.UUID
    from_column: str
    to_dataset_id: uuid.UUID
    to_column: str
    cardinality: Literal["many_to_one", "one_to_one"] = "many_to_one"


class DimensionBody(BaseModel):
    field: str
    grain: TimeGrain | None = None


class FilterBody(BaseModel):
    field: str
    op: FilterOp
    values: list[str | int | float | bool] = Field(default_factory=list, max_length=500)


class QueryBody(BaseModel):
    dataset_id: uuid.UUID
    measures: list[str] = Field(default_factory=list, max_length=50)
    dimensions: list[DimensionBody] = Field(default_factory=list, max_length=10)
    filters: list[FilterBody] = Field(default_factory=list, max_length=50)
    sort: list[tuple[str, Literal["asc", "desc"]]] = Field(default_factory=list, max_length=10)
    limit: int = Field(default=1000, ge=1, le=10_000)


# --- helpers -------------------------------------------------------------------


def _model_dataset(model: sm.SemanticModel, dataset_id: uuid.UUID) -> sm.Dataset:
    ds = model.dataset(str(dataset_id))
    if ds is None:
        raise HTTPException(404, "Dataset not found")
    return ds


async def _run(compiled: CompiledQuery, model: sm.SemanticModel) -> Result:
    try:
        return await run_in_threadpool(executor_for(model).run, compiled.sql)
    except QueryError as err:
        raise unprocessable(err.message) from None


def _refs(node: Node) -> set[str]:
    if isinstance(node, Ref):
        return {node.name.lower()}
    if isinstance(node, Call):
        return set().union(*[_refs(a) for a in node.args]) if node.args else set()
    if isinstance(node, BinOp):
        return _refs(node.left) | _refs(node.right)
    if isinstance(node, Neg):
        return _refs(node.operand)
    return set()


def _formulas(ds: sm.Dataset) -> list[sm.CalculatedColumn | sm.Measure]:
    return [*ds.calculated, *ds.measures]


def _dependants(ds: sm.Dataset, name: str) -> list[str]:
    users = []
    for d in _formulas(ds):
        if d.name.lower() == name.lower():
            continue
        try:
            if name.lower() in _refs(parse(d.formula)):
                users.append(d.name)
        except FormulaError:
            continue
    return users


def _validate(
    ds: sm.Dataset,
    kind: Literal["column", "measure"],
    name: str,
    formula: str,
    replacing: str | None = None,
) -> str:
    """Check a new or changed definition in context. Returns its type."""
    every: list[sm.Column | sm.CalculatedColumn | sm.Measure] = [*ds.columns, *_formulas(ds)]
    taken = {
        d.name.lower() for d in every if replacing is None or d.name.lower() != replacing.lower()
    }
    if name.lower() in taken:
        raise unprocessable(f"The name [{name}] is already used in {ds.name}")
    calculated = [
        c for c in ds.calculated if replacing is None or c.name.lower() != replacing.lower()
    ]
    measures = [m for m in ds.measures if replacing is None or m.name.lower() != replacing.lower()]
    if kind == "column":
        calculated.append(sm.CalculatedColumn(name, formula))
    else:
        measures.append(sm.Measure(name, formula))
    scope = sm.Scope(dataclasses.replace(ds, calculated=calculated, measures=measures))
    try:
        checked = check(parse(formula), scope.field)
        found = scope.field(name)  # also detects cycles through other fields
    except FormulaError as err:
        raise unprocessable(err.message) from None
    if kind == "column" and checked.kind == "measure":
        raise unprocessable(
            "A calculated column can't use aggregates like SUM; create a measure instead"
        )
    if kind == "measure" and checked.kind == "column":
        raise unprocessable(
            "A measure needs an aggregate such as SUM([column]); "
            "for a row-level value create a calculated column"
        )
    for other in _formulas(ds):  # existing fields must still make sense
        if replacing and other.name.lower() != replacing.lower():
            try:
                scope.field(other.name)
            except FormulaError as err:
                raise unprocessable(err.message) from None
    return found.type if found else checked.type


async def _dataset_row(
    session: SessionDep, workspace_id: uuid.UUID, dataset_id: uuid.UUID
) -> Dataset:
    ds = await session.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.workspace_id == workspace_id)
    )
    if ds is None:
        raise HTTPException(404, "Dataset not found")
    return ds


def _calc_out(c: CalculatedField) -> dict[str, Any]:
    return {"id": str(c.id), "name": c.name, "formula": c.formula, "type": c.type}


def _measure_out(m: Measure) -> dict[str, Any]:
    return {
        "id": str(m.id),
        "dataset_id": str(m.dataset_id),
        "name": m.name,
        "formula": m.formula,
        "description": m.description,
        "format": m.format,
        "decimals": m.decimals,
        "currency": m.currency,
        "version": m.version,
        "certified": m.certified,
    }


# --- model ---------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/model")
async def get_model(membership: Readers, session: SessionDep) -> dict[str, Any]:
    model = await load_model(session, membership.workspace_id)
    classifications = {
        (str(c.dataset_id), c.name.lower()): c.classification
        for c in await session.scalars(
            select(DatasetColumn).where(
                DatasetColumn.dataset_id.in_([uuid.UUID(d.id) for d in model.datasets])
            )
        )
    }
    calcs = {
        str(c.id): c
        for c in await session.scalars(
            select(CalculatedField).where(
                CalculatedField.dataset_id.in_([uuid.UUID(d.id) for d in model.datasets])
            )
        )
    }
    measures = (
        await session.scalars(
            select(Measure)
            .where(Measure.workspace_id == membership.workspace_id)
            .order_by(func.lower(Measure.name))
        )
    ).all()
    relationships = (
        await session.scalars(
            select(Relationship).where(Relationship.workspace_id == membership.workspace_id)
        )
    ).all()
    out = []
    for ds in model.datasets:
        out.append(
            {
                "id": ds.id,
                "name": ds.name,
                "columns": [
                    {
                        "name": c.name,
                        "type": c.type,
                        "classification": classifications.get((ds.id, c.name.lower()), "internal"),
                    }
                    for c in ds.columns
                ],
                "calculated": [
                    _calc_out(c)
                    for c in sorted(calcs.values(), key=lambda c: c.name.lower())
                    if str(c.dataset_id) == ds.id
                ],
                "measures": [_measure_out(m) for m in measures if str(m.dataset_id) == ds.id],
                "errors": [e.message for e in sm.SemanticModel([ds], []).validate()],
            }
        )
    return {
        "datasets": out,
        "relationships": [
            {
                "id": str(r.id),
                "from_dataset_id": str(r.from_dataset_id),
                "from_column": r.from_column,
                "to_dataset_id": str(r.to_dataset_id),
                "to_column": r.to_column,
                "cardinality": r.cardinality,
                "error": r.error,
            }
            for r in relationships
        ],
        "functions": [{"name": f.name, "description": f.description} for f in FUNCTIONS.values()],
    }


# --- formulas (FRM-5) ------------------------------------------------------------


@router.post("/workspaces/{workspace_id}/formulas/check")
async def check_formula(
    body: FormulaBody, membership: Readers, session: SessionDep
) -> dict[str, Any]:
    model = await load_model(session, membership.workspace_id)
    ds = _model_dataset(model, body.dataset_id)
    try:
        checked = check(parse(body.formula), model.scope(ds).field)
    except FormulaError as err:
        return {
            "ok": False,
            "kind": None,
            "type": None,
            "error": {"message": err.message, "start": err.start, "end": err.end},
        }
    return {"ok": True, "kind": checked.kind, "type": checked.type, "error": None}


@router.post("/workspaces/{workspace_id}/formulas/preview")
async def preview_formula(
    body: FormulaBody, membership: Readers, session: SessionDep
) -> dict[str, Any]:
    model = await load_model(session, membership.workspace_id)
    ds = _model_dataset(model, body.dataset_id)

    def plan() -> tuple[str, CompiledQuery]:
        kind = check(parse(body.formula), model.scope(ds).field).kind
        compile_ = preview_rows if kind == "column" else preview_value
        return kind, compile_(model, ds.id, body.formula)

    try:
        kind, compiled = await run_in_threadpool(plan)
    except (FormulaError, QueryError) as err:
        raise unprocessable(err.message) from None
    result = await _run(compiled, model)
    return {"kind": kind, "columns": result.columns, "rows": [list(r) for r in result.rows]}


# --- calculated fields -----------------------------------------------------------


@router.post("/workspaces/{workspace_id}/datasets/{dataset_id}/calculated-fields", status_code=201)
async def create_calculated(
    dataset_id: uuid.UUID,
    body: CalcBody,
    membership: Editors,
    user: CurrentUser,
    session: SessionDep,
) -> dict[str, Any]:
    await _dataset_row(session, membership.workspace_id, dataset_id)
    model = await load_model(session, membership.workspace_id)
    ftype = _validate(_model_dataset(model, dataset_id), "column", body.name, body.formula)
    row = CalculatedField(
        dataset_id=dataset_id, name=body.name, formula=body.formula, type=ftype, created_by=user.id
    )
    session.add(row)
    await session.flush()
    await audit.record(
        session,
        "model.calculated.create",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="calculated_field",
        target_id=str(row.id),
        metadata={"name": row.name, "formula": row.formula},
    )
    return _calc_out(row)


async def _calc_row(
    session: SessionDep, workspace_id: uuid.UUID, dataset_id: uuid.UUID, field_id: uuid.UUID
) -> CalculatedField:
    await _dataset_row(session, workspace_id, dataset_id)
    row = await session.scalar(
        select(CalculatedField).where(
            CalculatedField.id == field_id, CalculatedField.dataset_id == dataset_id
        )
    )
    if row is None:
        raise HTTPException(404, "Calculated column not found")
    return row


@router.patch("/workspaces/{workspace_id}/datasets/{dataset_id}/calculated-fields/{field_id}")
async def update_calculated(
    dataset_id: uuid.UUID,
    field_id: uuid.UUID,
    body: CalcPatch,
    membership: Editors,
    user: CurrentUser,
    session: SessionDep,
) -> dict[str, Any]:
    row = await _calc_row(session, membership.workspace_id, dataset_id, field_id)
    model = await load_model(session, membership.workspace_id)
    ds = _model_dataset(model, dataset_id)
    name, formula = body.name or row.name, body.formula or row.formula
    if name.lower() != row.name.lower() and (users := _dependants(ds, row.name)):
        raise HTTPException(
            409, f"Can't rename [{row.name}]; it is used by " + ", ".join(f"[{u}]" for u in users)
        )
    row.type = _validate(ds, "column", name, formula, replacing=row.name)
    before = {"name": row.name, "formula": row.formula}
    row.name, row.formula = name, formula
    await audit.record(
        session,
        "model.calculated.update",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="calculated_field",
        target_id=str(row.id),
        metadata={"before": before, "after": {"name": name, "formula": formula}},
    )
    return _calc_out(row)


@router.delete(
    "/workspaces/{workspace_id}/datasets/{dataset_id}/calculated-fields/{field_id}", status_code=204
)
async def delete_calculated(
    dataset_id: uuid.UUID,
    field_id: uuid.UUID,
    membership: Editors,
    user: CurrentUser,
    session: SessionDep,
) -> None:
    row = await _calc_row(session, membership.workspace_id, dataset_id, field_id)
    model = await load_model(session, membership.workspace_id)
    if users := _dependants(_model_dataset(model, dataset_id), row.name):
        raise HTTPException(
            409, f"Can't delete [{row.name}]; it is used by " + ", ".join(f"[{u}]" for u in users)
        )
    await session.delete(row)
    await audit.record(
        session,
        "model.calculated.delete",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="calculated_field",
        target_id=str(row.id),
        metadata={"name": row.name},
    )


# --- measures --------------------------------------------------------------------


@router.post("/workspaces/{workspace_id}/measures", status_code=201)
async def create_measure(
    body: MeasureBody, membership: Editors, user: CurrentUser, session: SessionDep
) -> dict[str, Any]:
    await _dataset_row(session, membership.workspace_id, body.dataset_id)
    model = await load_model(session, membership.workspace_id)
    _validate(_model_dataset(model, body.dataset_id), "measure", body.name, body.formula)
    row = Measure(
        workspace_id=membership.workspace_id,
        dataset_id=body.dataset_id,
        name=body.name,
        formula=body.formula,
        description=body.description,
        format=body.format,
        decimals=body.decimals,
        currency=body.currency,
        version=1,
        certified=False,
        created_by=user.id,
    )
    session.add(row)
    await session.flush()
    await audit.record(
        session,
        "model.measure.create",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="measure",
        target_id=str(row.id),
        metadata={"name": row.name, "formula": row.formula},
    )
    return _measure_out(row)


async def _measure_row(
    session: SessionDep, workspace_id: uuid.UUID, measure_id: uuid.UUID
) -> Measure:
    row = await session.scalar(
        select(Measure).where(Measure.id == measure_id, Measure.workspace_id == workspace_id)
    )
    if row is None:
        raise HTTPException(404, "Measure not found")
    return row


@router.patch("/workspaces/{workspace_id}/measures/{measure_id}")
async def update_measure(
    measure_id: uuid.UUID,
    body: MeasurePatch,
    membership: Editors,
    user: CurrentUser,
    session: SessionDep,
) -> dict[str, Any]:
    row = await _measure_row(session, membership.workspace_id, measure_id)
    model = await load_model(session, membership.workspace_id)
    ds = _model_dataset(model, row.dataset_id)
    name, formula = body.name or row.name, body.formula or row.formula
    if name.lower() != row.name.lower() and (users := _dependants(ds, row.name)):
        raise HTTPException(
            409, f"Can't rename [{row.name}]; it is used by " + ", ".join(f"[{u}]" for u in users)
        )
    _validate(ds, "measure", name, formula, replacing=row.name)
    before = _measure_out(row)
    if formula != row.formula:
        row.version += 1  # ready for SEM-5 impact analysis in M3
    row.name, row.formula = name, formula
    for key in ("description", "format", "decimals", "currency"):
        value = getattr(body, key)
        if value is not None:
            setattr(row, key, value)
    await audit.record(
        session,
        "model.measure.update",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="measure",
        target_id=str(row.id),
        metadata={"before": before, "after": _measure_out(row)},
    )
    return _measure_out(row)


@router.delete("/workspaces/{workspace_id}/measures/{measure_id}", status_code=204)
async def delete_measure(
    measure_id: uuid.UUID, membership: Editors, user: CurrentUser, session: SessionDep
) -> None:
    row = await _measure_row(session, membership.workspace_id, measure_id)
    model = await load_model(session, membership.workspace_id)
    if users := _dependants(_model_dataset(model, row.dataset_id), row.name):
        raise HTTPException(
            409, f"Can't delete [{row.name}]; it is used by " + ", ".join(f"[{u}]" for u in users)
        )
    await session.delete(row)
    await audit.record(
        session,
        "model.measure.delete",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="measure",
        target_id=str(row.id),
        metadata={"name": row.name},
    )


# --- relationships -------------------------------------------------------------


@router.post("/workspaces/{workspace_id}/relationships", status_code=201)
async def create_relationship(
    body: RelationshipBody, membership: Editors, user: CurrentUser, session: SessionDep
) -> dict[str, Any]:
    for ds_id in (body.from_dataset_id, body.to_dataset_id):
        await _dataset_row(session, membership.workspace_id, ds_id)
    if body.from_dataset_id == body.to_dataset_id:
        raise unprocessable("A relationship must join two different datasets")
    model = await load_model(session, membership.workspace_id)
    left, right = (
        _model_dataset(model, body.from_dataset_id),
        _model_dataset(model, body.to_dataset_id),
    )
    candidate = sm.SemanticModel(
        [left, right],
        [sm.Relationship(left.id, body.from_column, right.id, body.to_column, body.cardinality)],
    )
    if errors := candidate._relationship_errors():
        raise unprocessable(errors[0].message)
    result = await _run(uniqueness_query(model, right.id, body.to_column), model)
    if result.rows and result.rows[0][0]:
        raise unprocessable(
            f"Each [{body.to_column}] must appear only once in {right.name} for this to be "
            f"many-to-one; {result.rows[0][0]} rows repeat a value"
        )
    if body.cardinality == "one_to_one":
        dup = await _run(uniqueness_query(model, left.id, body.from_column), model)
        if dup.rows and dup.rows[0][0]:
            raise unprocessable(f"Each [{body.from_column}] must appear only once in {left.name}")
    row = Relationship(
        workspace_id=membership.workspace_id,
        from_dataset_id=body.from_dataset_id,
        from_column=body.from_column,
        to_dataset_id=body.to_dataset_id,
        to_column=body.to_column,
        cardinality=body.cardinality,
    )
    session.add(row)
    await session.flush()
    await audit.record(
        session,
        "model.relationship.create",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="relationship",
        target_id=str(row.id),
        metadata=body.model_dump(mode="json"),
    )
    return {"id": str(row.id), **body.model_dump(mode="json")}


@router.delete("/workspaces/{workspace_id}/relationships/{relationship_id}", status_code=204)
async def delete_relationship(
    relationship_id: uuid.UUID, membership: Editors, user: CurrentUser, session: SessionDep
) -> None:
    row = await session.scalar(
        select(Relationship).where(
            Relationship.id == relationship_id, Relationship.workspace_id == membership.workspace_id
        )
    )
    if row is None:
        raise HTTPException(404, "Relationship not found")
    await session.delete(row)
    await audit.record(
        session,
        "model.relationship.delete",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="relationship",
        target_id=str(row.id),
    )


# --- semantic query --------------------------------------------------------------


@router.post("/workspaces/{workspace_id}/query")
async def run_query(body: QueryBody, membership: Readers, session: SessionDep) -> dict[str, Any]:
    model = await load_model(session, membership.workspace_id)
    ds = _model_dataset(model, body.dataset_id)
    query = SemanticQuery(
        dataset=ds.id,
        measures=body.measures,
        dimensions=[DimensionRef(d.field, d.grain) for d in body.dimensions],
        filters=[Filter(f.field, f.op, list(f.values)) for f in body.filters],
        sort=list(body.sort),
        limit=body.limit,
    )
    try:
        # Compilation can be CPU-heavy for big models; keep it off the event loop.
        compiled = await run_in_threadpool(compile_query, model, query)
    except QueryError as err:
        raise unprocessable(err.message) from None
    result = await _run(compiled, model)
    return {
        "columns": result.columns,
        "rows": [list(r) for r in result.rows],
        "truncated": result.truncated,
    }
