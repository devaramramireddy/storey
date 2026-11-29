from typing import Any

import httpx
import pytest
from api_support import auth
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import AuditEvent, Dataset, DatasetColumn, Membership, Role, User


async def setup(client: httpx.AsyncClient, session: AsyncSession) -> tuple[str, Dataset]:
    ws = (await client.post("/workspaces", json={"name": "Acme"}, headers=auth())).json()["id"]
    alice = (await session.scalars(select(User).where(User.oidc_sub == "alice"))).one()
    dataset = Dataset(workspace_id=ws, name="Leads", created_by=alice.id)
    session.add(dataset)
    await session.flush()
    for name, level, pii, reviewed in [
        ("lead_id", "internal", None, True),
        ("email", "confidential", "email", False),
        ("full_name", "confidential", "name", False),
    ]:
        session.add(
            DatasetColumn(
                dataset_id=dataset.id,
                name=name,
                type="string",
                classification=level,
                pii_type=pii,
                detected_classification=level,
                detected_pii_type=pii,
                source="detected",
                reviewed=reviewed,
            )
        )
    await session.flush()
    return ws, dataset


def url(ws: str, dataset: Dataset, suffix: str = "") -> str:
    return f"/workspaces/{ws}/datasets/{dataset.id}{suffix}"


async def test_detail_lists_column_classifications(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    ws, dataset = await setup(client, session)
    body = (await client.get(url(ws, dataset), headers=auth())).json()
    assert body["name"] == "Leads"
    assert body["needs_review"] == 2
    email = next(c for c in body["columns"] if c["name"] == "email")
    assert email == {
        "name": "email",
        "type": "string",
        "classification": "confidential",
        "pii_type": "email",
        "quasi_identifier": False,
        "detected_classification": "confidential",
        "detected_pii_type": "email",
        "source": "detected",
        "reviewed": False,
    }


async def test_list_includes_needs_review(client: httpx.AsyncClient, session: AsyncSession) -> None:
    ws, _ = await setup(client, session)
    listed = (await client.get(f"/workspaces/{ws}/datasets", headers=auth())).json()
    assert listed[0]["needs_review"] == 2


async def patch(
    client: httpx.AsyncClient,
    ws: str,
    dataset: Dataset,
    column: str,
    body: dict[str, Any],
    token: str = "token-alice",
) -> httpx.Response:
    return await client.patch(
        url(ws, dataset, f"/columns/{column}"), json=body, headers=auth(token)
    )


async def test_downgrade_without_reason_is_422(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    ws, dataset = await setup(client, session)
    response = await patch(
        client, ws, dataset, "email", {"classification": "public", "pii_type": None}
    )
    assert response.status_code == 422
    assert "less sensitive than detected" in response.text
    short = await patch(
        client, ws, dataset, "email", {"classification": "public", "pii_type": None, "reason": "ok"}
    )
    assert short.status_code == 422


async def test_downgrade_with_reason_is_saved_and_audited(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    ws, dataset = await setup(client, session)
    response = await patch(
        client,
        ws,
        dataset,
        "email",
        {
            "classification": "internal",
            "pii_type": None,
            "reason": "Shared team inbox, not a person",
        },
    )
    assert response.status_code == 200
    column = response.json()
    assert (column["classification"], column["pii_type"], column["source"], column["reviewed"]) == (
        "internal",
        None,
        "user",
        True,
    )
    event = (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "column.classify"))
    ).one()
    assert event.details == {
        "column": "email",
        "from": "confidential",
        "to": "internal",
        "pii_from": "email",
        "pii_to": None,
        "reason": "Shared team inbox, not a person",
    }


async def test_upgrade_needs_no_reason(client: httpx.AsyncClient, session: AsyncSession) -> None:
    ws, dataset = await setup(client, session)
    response = await patch(
        client, ws, dataset, "lead_id", {"classification": "restricted", "pii_type": None}
    )
    assert response.status_code == 200
    assert response.json()["classification"] == "restricted"


async def test_unknown_column_is_404(client: httpx.AsyncClient, session: AsyncSession) -> None:
    ws, dataset = await setup(client, session)
    response = await patch(
        client, ws, dataset, "nope", {"classification": "internal", "pii_type": None}
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"classification": "secret", "pii_type": None},
        {"classification": "internal", "pii_type": "dna"},
    ],
)
async def test_invalid_values_are_422(
    client: httpx.AsyncClient, session: AsyncSession, body: dict[str, Any]
) -> None:
    ws, dataset = await setup(client, session)
    assert (await patch(client, ws, dataset, "lead_id", body)).status_code == 422


async def test_viewer_cannot_see_or_change(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    ws, dataset = await setup(client, session)
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=ws, role=Role.VIEWER))
    await session.flush()
    assert (await client.get(url(ws, dataset), headers=auth("token-bob"))).status_code == 403
    response = await patch(
        client,
        ws,
        dataset,
        "email",
        {"classification": "restricted", "pii_type": "email"},
        "token-bob",
    )
    assert response.status_code == 403


async def test_steward_can_change(client: httpx.AsyncClient, session: AsyncSession) -> None:
    ws, dataset = await setup(client, session)
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=ws, role=Role.STEWARD))
    await session.flush()
    response = await patch(
        client,
        ws,
        dataset,
        "email",
        {"classification": "restricted", "pii_type": "email"},
        "token-bob",
    )
    assert response.status_code == 200


async def test_other_workspace_is_404(client: httpx.AsyncClient, session: AsyncSession) -> None:
    _ws, dataset = await setup(client, session)
    other = (
        await client.post("/workspaces", json={"name": "B"}, headers=auth("token-bob"))
    ).json()["id"]
    assert (await client.get(url(other, dataset), headers=auth("token-bob"))).status_code == 404


async def test_mark_all_reviewed(client: httpx.AsyncClient, session: AsyncSession) -> None:
    ws, dataset = await setup(client, session)
    response = await client.post(url(ws, dataset, "/columns/review"), headers=auth())
    assert response.status_code == 200
    assert response.json()["needs_review"] == 0
    assert (
        await session.scalars(select(AuditEvent).where(AuditEvent.action == "dataset.review"))
    ).one()


# --- M1.2 review fixes -----------------------------------------------------


async def test_clearing_detected_pii_type_needs_a_reason(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    ws, dataset = await setup(client, session)
    body = {"classification": "confidential", "pii_type": None}
    response = await patch(client, ws, dataset, "email", body)
    assert response.status_code == 422
    assert "personal data" in response.text
    ok = await patch(client, ws, dataset, "email", {**body, "reason": "Generic team mailbox"})
    assert ok.status_code == 200


async def test_level_below_pii_minimum_needs_a_reason(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    ws, dataset = await setup(client, session)
    body = {"classification": "public", "pii_type": "national_id"}
    assert (await patch(client, ws, dataset, "lead_id", body)).status_code == 422
    ok = await patch(client, ws, dataset, "lead_id", {**body, "reason": "Masked test numbers"})
    assert ok.status_code == 200


async def test_only_owner_can_lower_a_restricted_column(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    ws, dataset = await setup(client, session)
    session.add(
        DatasetColumn(
            dataset_id=dataset.id,
            name="eid",
            type="string",
            classification="restricted",
            pii_type="national_id",
            detected_classification="restricted",
            detected_pii_type="national_id",
            source="detected",
            reviewed=False,
        )
    )
    await client.get("/me", headers=auth("token-bob"))
    bob = (await session.scalars(select(User).where(User.oidc_sub == "bob"))).one()
    session.add(Membership(user_id=bob.id, workspace_id=ws, role=Role.EDITOR))
    await session.flush()
    body = {"classification": "confidential", "pii_type": "national_id", "reason": "Partly masked"}
    editor = await patch(client, ws, dataset, "eid", body, "token-bob")
    assert editor.status_code == 403
    assert "Only a workspace owner" in editor.text
    assert (await patch(client, ws, dataset, "eid", body)).status_code == 200
