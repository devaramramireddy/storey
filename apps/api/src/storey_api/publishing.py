"""Publishing (PUB-1..3, PUB-6, ADR 0016): privacy check, publish, unpublish."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from storey_api.dashboards import get_dashboard_row
from storey_api.db import SessionDep
from storey_api.deps import require_role
from storey_api.model_loader import load_model
from storey_api.models import DatasetColumn, Membership, Role
from storey_formula.ast import BinOp, Call, Neg, Node, Ref
from storey_formula.errors import FormulaError
from storey_formula.parser import parse
from storey_privacy.publish import ColumnPolicy, FieldUse, Issue, check
from storey_semantic import model as sm
from storey_semantic.compiler import resolve_field

router = APIRouter()
Editors = Annotated[Membership, Depends(require_role(Role.OWNER, Role.EDITOR))]
Visibility = Literal["private", "invited", "public"]


def _refs(node: Node) -> list[str]:
    if isinstance(node, Ref):
        return [node.name]
    if isinstance(node, Call):
        return [r for a in node.args for r in _refs(a)]
    if isinstance(node, BinOp):
        return _refs(node.left) + _refs(node.right)
    if isinstance(node, Neg):
        return _refs(node.operand)
    return []


def _columns(scope: sm.Scope, name: str, seen: set[str] | None = None) -> set[str]:
    """Physical columns behind a field, following calculated columns and measures."""
    seen = seen if seen is not None else set()
    d = scope.definition(name)
    if d is None or d.name.lower() in seen:
        return set()
    seen.add(d.name.lower())
    if isinstance(d, sm.Column):
        return {d.name}
    try:
        refs = _refs(parse(d.formula))
    except FormulaError:
        return set()
    return set().union(*[_columns(scope, r, seen) for r in refs]) if refs else set()


def field_uses(
    spec: dict[str, Any], model: sm.SemanticModel
) -> tuple[list[FieldUse], list[dict[str, Any]]]:
    uses: list[FieldUse] = []
    row_level: list[dict[str, Any]] = []
    for page in spec["pages"]:
        for w in page["widgets"]:
            base = model.dataset(w.get("dataset_id", "")) if "dataset_id" in w else None
            if base is None:
                continue

            def add(
                ref: str, exposed: bool, widget: dict[str, Any] = w, ds: sm.Dataset = base
            ) -> None:
                if not ref:
                    return
                target, name = resolve_field(model, ds, ref)
                for column in _columns(model.scope(target), name):
                    uses.append(FieldUse(target.id, column, exposed, widget["id"]))

            kind = w["type"]
            exposed = {
                "kpi": [w.get("time_field") or ""],
                "bar": [w.get("dimension", "")],
                "line": [w.get("time_field", "")],
                "table": list(w.get("dimensions", [])),
                "filter": [w.get("field", "")],
            }.get(kind, [])
            for ref in exposed:
                add(ref, True)
            measures = [w["measure"]] if kind == "kpi" else list(w.get("measures", []))
            for m in measures:
                add(m, False)
            if kind == "table" and not w.get("measures"):
                row_level.append(
                    {
                        "widget_id": w["id"],
                        "title": w.get("title") or "Table",
                        "columns": list(w.get("dimensions", [])),
                    }
                )
    return uses, row_level


async def policies_for(
    session: SessionDep, dataset_ids: set[str]
) -> dict[tuple[str, str], ColumnPolicy]:
    ids = [uuid.UUID(i) for i in dataset_ids]
    rows = await session.scalars(select(DatasetColumn).where(DatasetColumn.dataset_id.in_(ids)))
    return {
        (str(r.dataset_id), r.name.lower()): ColumnPolicy(
            r.classification, r.pii_type, r.detected_pii_type, r.reviewed, r.source
        )
        for r in rows
    }


class CheckBody(BaseModel):
    visibility: Visibility = "public"
    k: int = Field(default=5, ge=5, le=1000)


def _issue_out(i: Issue) -> dict[str, Any]:
    return {
        "widget_id": i.widget_id,
        "column": i.column,
        "message": i.message,
        "blocking": i.blocking,
    }


async def run_check(
    session: SessionDep, workspace_id: uuid.UUID, spec: dict[str, Any]
) -> tuple[list[Issue], list[dict[str, Any]], sm.SemanticModel]:
    model = await load_model(session, workspace_id)
    uses, row_level = field_uses(spec, model)
    policies = await policies_for(session, {u.dataset_id for u in uses})
    return check(uses, policies), row_level, model


@router.post("/workspaces/{workspace_id}/dashboards/{dashboard_id}/publish/check")
async def publish_check(
    dashboard_id: uuid.UUID, body: CheckBody, membership: Editors, session: SessionDep
) -> dict[str, Any]:
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    issues, row_level, _ = await run_check(session, membership.workspace_id, d.spec)
    return {"issues": [_issue_out(i) for i in issues], "row_level_tables": row_level}


def not_found() -> HTTPException:
    return HTTPException(404, "Not found")
