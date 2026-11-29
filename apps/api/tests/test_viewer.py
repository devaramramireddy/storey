"""Viewer endpoints (PUB-2, PUB-4): only live extracts, only to the right people."""

import json
from pathlib import Path

import httpx
import pytest
from api_support import auth
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from storey_api.models import Publication, PublicationGrant, User

DS = "0190a000-0000-7000-8000-0000000000d1"
SPEC = {
    "version": 1,
    "title": "Sales",
    "theme": {"palette": "storey", "mode": "light", "font": "inter"},
    "pages": [
        {
            "id": "p1",
            "title": "Overview",
            "layout": {"desktop": [{"i": "b1", "x": 0, "y": 0, "w": 6, "h": 4}]},
            "widgets": [
                {
                    "id": "b1",
                    "type": "bar",
                    "title": "By type",
                    "dataset_id": DS,
                    "measures": ["Deals"],
                    "dimension": "unit_type",
                    "orientation": "vertical",
                },
                {
                    "id": "f1",
                    "type": "filter",
                    "title": "Type",
                    "dataset_id": DS,
                    "field": "unit_type",
                    "control": "dropdown",
                },
                {"id": "t1", "type": "text", "markdown": "# Hello"},
            ],
        }
    ],
}
EXTRACT = {
    "version": 1,
    "k": 5,
    "pages": {
        "p1": {
            "filters": {"f1": [{"key": "all", "label": "All"}]},
            "formats": {"b1": {"Deals": {"format": "number", "decimals": 0, "currency": None}}},
            "results": {"all": {"b1": {"columns": ["unit_type", "Deals"], "rows": [["Villa", 6]]}}},
        }
    },
    "suppressed": 1,
    "chat": {
        "sources": [
            {
                "id": "b1",
                "page_id": "p1",
                "label": "By type",
                "measures": ["Deals"],
                "dimensions": ["unit_type"],
                "filter_keys": ["all"],
                "filter_labels": {"all": "All"},
            }
        ]
    },
}


async def make_publication(
    client: httpx.AsyncClient,
    session: AsyncSession,
    tmp_path: Path,
    visibility: str = "public",
    status: str = "live",
    emails: tuple[str, ...] = (),
) -> Publication:
    ws = (await client.post("/workspaces", json={"name": "Acme"}, headers=auth())).json()["id"]
    d = (
        await client.post(f"/workspaces/{ws}/dashboards", json={"name": "Sales"}, headers=auth())
    ).json()
    alice = (await session.scalars(select(User).where(User.oidc_sub == "alice"))).one()
    path = tmp_path / f"{visibility}-{status}.json"
    path.write_text(json.dumps(EXTRACT))
    pub = Publication(
        workspace_id=ws,
        dashboard_id=d["id"],
        slug=(visibility[0] * 22),
        visibility=visibility,
        status=status,
        k_threshold=5,
        spec=SPEC,
        published_by=alice.id,
        extract_path=str(path) if status == "live" else None,
        extract_sha256="ab" * 32,
    )
    session.add(pub)
    await session.flush()
    for email in emails:
        session.add(PublicationGrant(publication_id=pub.id, email=email))
    await session.flush()
    return pub


async def test_public_live_is_cacheable_and_supports_etags(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    pub = await make_publication(client, session, tmp_path)
    r = await client.get(f"/public/p/{pub.slug}")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=60"
    body = r.json()
    assert body["title"] == "Sales"
    assert body["suppressed"] is True and body["k"] == 5
    assert body["chat_enabled"] is True
    assert body["pages"][0]["results"]["all"]["b1"]["rows"] == [["Villa", 6]]
    assert body["pages"][0]["filters"]["f1"] == [{"key": "all", "label": "All"}]
    again = await client.get(f"/public/p/{pub.slug}", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304


async def test_chat_setting_invalidates_cached_viewer_payload(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    pub = await make_publication(client, session, tmp_path)
    url = f"/public/p/{pub.slug}"
    first = await client.get(url)
    assert first.json()["chat_enabled"] is True

    pub.chat_enabled = False
    await session.flush()

    changed = await client.get(url, headers={"If-None-Match": first.headers["etag"]})
    assert changed.status_code == 200
    assert changed.json()["chat_enabled"] is False
    assert changed.headers["etag"] != first.headers["etag"]


async def test_payload_has_no_dataset_ids_or_field_definitions(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    pub = await make_publication(client, session, tmp_path)
    body = (await client.get(f"/public/p/{pub.slug}")).json()
    text = json.dumps(body)
    assert DS not in text and "dataset_id" not in text
    widgets = {w["id"]: w for w in body["pages"][0]["widgets"]}
    # Names are already visible as result column and filter labels; data sources are not.
    assert widgets["b1"] == {
        "id": "b1",
        "type": "bar",
        "title": "By type",
        "orientation": "vertical",
        "measures": ["Deals"],
        "dimension": "unit_type",
    }
    assert widgets["f1"] == {
        "id": "f1",
        "type": "filter",
        "title": "Type",
        "control": "dropdown",
        "field": "unit_type",
    }
    assert body["pages"][0]["formats"] == {
        "b1": {"Deals": {"format": "number", "decimals": 0, "currency": None}}
    }
    assert widgets["t1"]["markdown"] == "# Hello"


@pytest.mark.parametrize("status", ["building", "failed", "unpublished"])
async def test_not_live_is_not_found_and_not_cached(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path, status: str
) -> None:
    pub = await make_publication(client, session, tmp_path, status=status)
    r = await client.get(f"/public/p/{pub.slug}")
    assert r.status_code == 404
    assert r.headers["cache-control"] == "no-store"
    assert (await client.get("/public/p/doesnotexist0000000000")).status_code == 404


async def test_invited_and_private_links_are_not_public(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    invited = await make_publication(
        client, session, tmp_path, visibility="invited", emails=("bob@example.com",)
    )
    assert (await client.get(f"/public/p/{invited.slug}")).status_code == 404


async def test_invited_needs_a_verified_granted_email(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    pub = await make_publication(
        client, session, tmp_path, visibility="invited", emails=("bob@example.com",)
    )
    url = f"/viewer/p/{pub.slug}"
    assert (await client.get(url, headers=auth("token-bob"))).status_code == 200
    assert (await client.get(url, headers=auth("token-carol"))).status_code == 404
    assert (await client.get(url, headers=auth("token-unverified"))).status_code == 404
    assert (await client.get(url, headers=auth("token-alice"))).status_code == 200  # member
    assert (await client.get(url)).status_code == 401
    r = await client.get(url, headers=auth("token-bob"))
    assert r.headers["cache-control"] == "private, no-store"


async def test_private_is_for_workspace_members_only(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    pub = await make_publication(client, session, tmp_path, visibility="private")
    url = f"/viewer/p/{pub.slug}"
    assert (await client.get(url, headers=auth("token-alice"))).status_code == 200
    assert (await client.get(url, headers=auth("token-bob"))).status_code == 404


async def test_public_requests_are_rate_limited_per_ip(
    client: httpx.AsyncClient, session: AsyncSession, tmp_path: Path
) -> None:
    pub = await make_publication(client, session, tmp_path)
    codes = [(await client.get(f"/public/p/{pub.slug}")).status_code for _ in range(61)]
    assert codes[:60] == [200] * 60
    assert codes[60] == 429
