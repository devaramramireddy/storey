"""Publishing (PUB-1..3, PUB-6, ADR 0016): privacy check, publish, unpublish."""

import re
import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from storey_api import audit
from storey_api.dashboards import get_dashboard_row
from storey_api.db import SessionDep
from storey_api.deps import Queue, current_user, get_queue, get_storage, require_role
from storey_api.model_loader import load_model
from storey_api.models import DatasetColumn, Membership, Publication, PublicationGrant, Role, User
from storey_api.storage import LocalStorage
from storey_formula.ast import BinOp, Call, Neg, Node, Ref
from storey_formula.errors import FormulaError
from storey_formula.parser import parse
from storey_privacy.publish import ColumnPolicy, FieldUse, Issue, check
from storey_semantic import model as sm
from storey_semantic.compiler import resolve_field

router = APIRouter()
Editors = Annotated[Membership, Depends(require_role(Role.OWNER, Role.EDITOR))]
Owners = Annotated[Membership, Depends(require_role(Role.OWNER))]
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


# These return one row's actual value, so a group of k rows still reveals a person's data.
ORDER_STATISTICS = {"MIN", "MAX", "MEDIAN"}


def _calls(node: Node) -> set[str]:
    if isinstance(node, Call):
        return {node.name}.union(*[_calls(a) for a in node.args])
    if isinstance(node, BinOp):
        return _calls(node.left) | _calls(node.right)
    if isinstance(node, Neg):
        return _calls(node.operand)
    return set()


def _reveals_values(scope: sm.Scope, name: str, seen: set[str] | None = None) -> bool:
    """True if a measure (or anything it refers to) uses an order statistic."""
    seen = seen if seen is not None else set()
    d = scope.definition(name)
    if d is None or isinstance(d, sm.Column) or d.name.lower() in seen:
        return False
    seen.add(d.name.lower())
    try:
        tree = parse(d.formula)
    except FormulaError:
        return False
    if _calls(tree) & ORDER_STATISTICS:
        return True
    return any(_reveals_values(scope, r, seen) for r in _refs(tree))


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
                scope = model.scope(target)
                exposed = exposed or _reveals_values(scope, name)
                for column in _columns(scope, name):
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
        "dataset_id": i.dataset_id,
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
    issues, row_level, model = await run_check(session, membership.workspace_id, d.spec)
    from storey_api.extract import MAX_COMBINATIONS, count_combinations

    combinations = await run_in_threadpool(count_combinations, d.spec, model, body.k)
    return {
        "issues": [_issue_out(i) for i in issues],
        "row_level_tables": row_level,
        "combinations": combinations,
        "max_combinations": MAX_COMBINATIONS,
    }


def not_found() -> HTTPException:
    return HTTPException(404, "Not found")


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class PublishBody(CheckBody):
    emails: list[str] = Field(default_factory=list, max_length=500)
    confirm_row_level: bool = False

    @field_validator("emails")
    @classmethod
    def clean_emails(cls, emails: list[str]) -> list[str]:
        out: list[str] = []
        for raw in emails:
            email = raw.strip().lower()
            if not email:
                continue
            if not EMAIL.match(email) or len(email) > 320:
                raise ValueError(f"{raw!r} is not an email address")
            if email not in out:
                out.append(email)
        return out


def publication_url(pub: Publication) -> str:
    return f"/p/{pub.slug}" if pub.visibility == "public" else f"/v/{pub.slug}"


def _publication_out(pub: Publication, emails: list[str] | None = None) -> dict[str, Any]:
    return {
        "slug": pub.slug,
        "status": pub.status,
        "visibility": pub.visibility,
        "k": pub.k_threshold,
        "url": publication_url(pub),
        "error": pub.error,
        "suppressed_rows": pub.suppressed_rows,
        "published_at": pub.published_at,
        "chat_enabled": pub.chat_enabled,
        "monthly_token_budget": pub.monthly_token_budget,
        **({"emails": emails} if emails is not None else {}),
    }


async def _publication(
    session: SessionDep, workspace_id: uuid.UUID, dashboard_id: uuid.UUID
) -> Publication | None:
    pub: Publication | None = await session.scalar(
        select(Publication).where(
            Publication.dashboard_id == dashboard_id, Publication.workspace_id == workspace_id
        )
    )
    return pub


@router.post("/workspaces/{workspace_id}/dashboards/{dashboard_id}/publish", status_code=202)
async def publish(
    dashboard_id: uuid.UUID,
    body: PublishBody,
    membership: Editors,
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
    queue: Annotated[Queue, Depends(get_queue)],
) -> dict[str, Any]:
    d = await get_dashboard_row(session, membership.workspace_id, dashboard_id)
    if body.visibility == "invited" and not body.emails:
        raise HTTPException(422, "Add at least one email address to invite")
    issues, row_level, _ = await run_check(session, membership.workspace_id, d.spec)
    if issues:
        raise HTTPException(
            422,
            {
                "message": "Fix the privacy issues before publishing",
                "issues": [_issue_out(i) for i in issues],
            },
        )
    if row_level and body.visibility == "public" and not body.confirm_row_level:
        raise HTTPException(
            422,
            {
                "message": "This dashboard has tables that list individual rows. "
                "Check the preview and confirm before publishing publicly.",
                "issues": [],
            },
        )
    pub = await _publication(session, membership.workspace_id, dashboard_id)
    if pub is None:
        pub = Publication(
            workspace_id=membership.workspace_id,
            dashboard_id=d.id,
            slug=secrets.token_urlsafe(16)[:22],
            spec=d.spec,
            published_by=user.id,
            visibility=body.visibility,
            status="building",
            k_threshold=body.k,
        )
        session.add(pub)
    pub.spec = d.spec
    pub.visibility = body.visibility
    pub.k_threshold = body.k
    pub.status = "building"
    pub.build_id = uuid.uuid4()
    pub.error = None
    pub.published_by = user.id
    pub.published_at = datetime.now(UTC)
    await session.flush()
    for grant in await session.scalars(
        select(PublicationGrant).where(PublicationGrant.publication_id == pub.id)
    ):
        await session.delete(grant)
    await session.flush()
    emails = body.emails if body.visibility == "invited" else []
    for email in emails:
        session.add(PublicationGrant(publication_id=pub.id, email=email))
    await audit.record(
        session,
        "publication.publish",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="publication",
        target_id=str(pub.id),
        metadata={"visibility": pub.visibility, "k": pub.k_threshold, "invited": len(emails)},
    )
    await session.flush()
    await session.refresh(pub)
    out = _publication_out(pub, emails)
    await session.commit()  # the worker must see the publication
    await queue.enqueue_job("build_publication", str(pub.id), str(pub.build_id))
    return out


@router.get("/workspaces/{workspace_id}/dashboards/{dashboard_id}/publication")
async def get_publication(
    dashboard_id: uuid.UUID, membership: Editors, session: SessionDep
) -> dict[str, Any]:
    pub = await _publication(session, membership.workspace_id, dashboard_id)
    if pub is None:
        raise HTTPException(404, "Not published")
    emails = list(
        await session.scalars(
            select(PublicationGrant.email)
            .where(PublicationGrant.publication_id == pub.id)
            .order_by(PublicationGrant.email)
        )
    )
    return _publication_out(pub, emails)


class ChatSettingsBody(BaseModel):
    enabled: bool
    monthly_token_budget: int = Field(ge=0, le=100_000_000)


@router.patch("/workspaces/{workspace_id}/dashboards/{dashboard_id}/publication/chat")
async def set_chat_settings(
    dashboard_id: uuid.UUID,
    body: ChatSettingsBody,
    membership: Owners,
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
) -> dict[str, Any]:
    pub = await _publication(session, membership.workspace_id, dashboard_id)
    if pub is None:
        raise HTTPException(404, "Not published")
    pub.chat_enabled = body.enabled
    pub.monthly_token_budget = body.monthly_token_budget
    await audit.record(
        session,
        "publication.chat_settings",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="publication",
        target_id=str(pub.id),
        metadata={"enabled": body.enabled, "monthly_token_budget": body.monthly_token_budget},
    )
    await session.flush()
    return _publication_out(pub)


@router.delete("/workspaces/{workspace_id}/dashboards/{dashboard_id}/publication", status_code=204)
async def unpublish(
    dashboard_id: uuid.UUID,
    membership: Editors,
    user: Annotated[User, Depends(current_user)],
    session: SessionDep,
    storage: Annotated[LocalStorage, Depends(get_storage)],
) -> None:
    pub = await _publication(session, membership.workspace_id, dashboard_id)
    if pub is None:
        raise HTTPException(404, "Not published")
    await run_in_threadpool(storage.remove_extracts, pub.workspace_id, pub.id)
    pub.extract_path = None
    pub.extract_sha256 = None
    pub.build_id = None  # a running build can no longer go live
    pub.status = "unpublished"
    await audit.record(
        session,
        "publication.unpublish",
        actor=user,
        workspace_id=membership.workspace_id,
        target_type="publication",
        target_id=str(pub.id),
    )
