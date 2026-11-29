"""Viewer endpoints (PUB-2, PUB-4).

Viewers only ever read a live publication's precomputed extract (ADR 0016):
no dataset ids, formulas or field definitions leave the API, and nothing
here can run a query.
"""

import hashlib
import json
from collections import OrderedDict
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from storey_api.auth import TokenClaims
from storey_api.db import SessionDep
from storey_api.deps import Valkey, current_claims, get_valkey, upsert_user
from storey_api.models import Membership, Publication, PublicationGrant, User

router = APIRouter(tags=["viewer"])

RATE_LIMIT = 60  # requests per IP per minute on public links
# Presentation only: everything a widget needs to look right, nothing about the data.
DISPLAY_KEYS = {
    "id",
    "type",
    "title",
    "grain",
    "comparison",
    "sparkline",
    "rules",
    "style",
    "stacked",
    "orientation",
    "markdown",
    "control",
    # Names only (already shown as column and filter labels), never where data comes from.
    "measure",
    "measures",
    "dimension",
    "dimensions",
    "time_field",
    "field",
}
_CACHE: "OrderedDict[tuple[str, str, bool], tuple[bytes, str]]" = OrderedDict()
_CACHE_SIZE = 32


def _not_found() -> HTTPException:
    return HTTPException(
        404, "This dashboard isn't available", headers={"Cache-Control": "no-store"}
    )


def viewer_payload(pub: Publication, extract: dict[str, Any]) -> dict[str, Any]:
    pages = []
    for page in pub.spec["pages"]:
        data = extract["pages"].get(page["id"], {})
        pages.append(
            {
                "id": page["id"],
                "title": page["title"],
                "layout": page["layout"],
                "widgets": [
                    {k: v for k, v in w.items() if k in DISPLAY_KEYS} for w in page["widgets"]
                ],
                "filters": data.get("filters", {}),
                "formats": data.get("formats", {}),
                "results": data.get("results", {}),
            }
        )
    return {
        "title": pub.spec["title"],
        "theme": pub.spec["theme"],
        "pages": pages,
        "published_at": extract.get("published_at"),
        "k": extract.get("k"),
        "suppressed": bool(extract.get("suppressed")),  # whether, not how many
        "chat_enabled": pub.chat_enabled and bool(extract.get("chat", {}).get("sources")),
    }


async def _body(pub: Publication) -> tuple[bytes, str]:
    # Chat can be toggled without rebuilding the immutable extract, so it is
    # part of the representation identity as well as the extract checksum.
    key = (str(pub.id), pub.extract_sha256 or "", pub.chat_enabled)
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return _CACHE[key]
    extract = await load_extract(pub)
    body = json.dumps(viewer_payload(pub, extract), separators=(",", ":")).encode()
    etag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
    _CACHE[key] = (body, etag)
    while len(_CACHE) > _CACHE_SIZE:
        _CACHE.popitem(last=False)
    return body, etag


async def load_extract(pub: Publication) -> dict[str, Any]:
    if not pub.extract_path:
        raise _not_found()
    try:
        raw = await run_in_threadpool(Path(pub.extract_path).read_bytes)
        extract = json.loads(raw)
    except (FileNotFoundError, json.JSONDecodeError):
        raise _not_found() from None
    if not isinstance(extract, dict):
        raise _not_found()
    return extract


async def live_publication(session: SessionDep, slug: str) -> Publication:
    if len(slug) > 64:
        raise _not_found()
    pub = await session.scalar(select(Publication).where(Publication.slug == slug))
    if pub is None or pub.status != "live":
        raise _not_found()
    return pub


async def authorize_viewer(
    session: SessionDep, pub: Publication, claims: TokenClaims
) -> tuple[bool, User]:
    user = await upsert_user(session, claims)
    allowed = (
        pub.visibility == "public"
        or await session.get(Membership, (user.id, pub.workspace_id)) is not None
    )
    if not allowed and pub.visibility == "invited" and claims.email and claims.email_verified:
        allowed = (
            await session.scalar(
                select(PublicationGrant.email).where(
                    PublicationGrant.publication_id == pub.id,
                    PublicationGrant.email == claims.email.lower(),
                )
            )
            is not None
        )
    return allowed, user


async def _respond(pub: Publication, request: Request, cache: str) -> Response:
    body, etag = await _body(pub)
    headers = {"ETag": etag, "Cache-Control": cache}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


async def _rate_limit(valkey: Valkey, request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    key = f"rl:public:{ip}"
    count = await valkey.incr(key)
    if count == 1:
        await valkey.expire(key, 60)
    if count > RATE_LIMIT:
        raise HTTPException(
            429,
            "Too many requests. Please wait a minute.",
            headers={"Retry-After": "60", "Cache-Control": "no-store"},
        )


@router.get("/public/p/{slug}")
async def public_dashboard(
    slug: str, request: Request, session: SessionDep, valkey: Annotated[Valkey, Depends(get_valkey)]
) -> Response:
    await _rate_limit(valkey, request)
    pub = await live_publication(session, slug)
    if pub.visibility != "public":
        raise _not_found()
    return await _respond(pub, request, "public, max-age=60")


@router.get("/viewer/p/{slug}")
async def viewer_dashboard(
    slug: str,
    request: Request,
    session: SessionDep,
    claims: Annotated[TokenClaims, Depends(current_claims)],
) -> Response:
    pub = await live_publication(session, slug)
    allowed, _ = await authorize_viewer(session, pub, claims)
    if not allowed:
        raise _not_found()
    return await _respond(pub, request, "private, no-store")
