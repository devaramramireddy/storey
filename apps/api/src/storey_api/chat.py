"""Published dashboard chat with frozen-extract scope, limits and audit (CHT-1..7)."""

import hashlib
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from storey_agent import AgentAnswer, AgentFailure, AgentModel, PublishedTools, answer_question

from storey_api import audit
from storey_api.auth import TokenClaims
from storey_api.db import SessionDep
from storey_api.deps import Valkey, current_claims, get_valkey
from storey_api.llm import ModelUnavailable, get_chat_model
from storey_api.models import Publication, User
from storey_api.viewer import authorize_viewer, live_publication, load_extract

router = APIRouter(tags=["chat"])
PUBLIC_IP_LIMIT = 20
PUBLIC_SESSION_LIMIT = 10
TOKEN_RESERVATION = 5_000

OUTPUT_PII = re.compile(
    r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b"
    r"|\b784[- ]?\d{4}[- ]?\d{7}[- ]?\d\b"
    r"|(?<!\d)(?:\+?971|0)[ -]?(?:5\d|[2-9])[ -]?\d{3}[ -]?\d{4}(?!\d)",
    re.IGNORECASE,
)


class ChatBody(BaseModel):
    question: str = Field(min_length=1, max_length=2_000)
    session_id: uuid.UUID


async def _limited(valkey: Valkey, key: str, limit: int) -> None:
    count = await valkey.incr(key)
    if count == 1:
        await valkey.expire(key, 60)
    if count > limit:
        raise HTTPException(
            429,
            "Too many chat questions. Please wait a minute.",
            headers={"Retry-After": "60", "Cache-Control": "no-store"},
        )


def _usage_key(pub: Publication) -> str:
    month = datetime.now(UTC).strftime("%Y-%m")
    return f"chat:tokens:{pub.id}:{month}"


async def _check_limits(
    valkey: Valkey, request: Request, pub: Publication, session_id: uuid.UUID
) -> tuple[str, int]:
    ip = request.client.host if request.client else "unknown"
    await _limited(valkey, f"rl:chat:ip:{pub.id}:{ip}", PUBLIC_IP_LIMIT)
    await _limited(valkey, f"rl:chat:session:{pub.id}:{session_id}", PUBLIC_SESSION_LIMIT)
    key = _usage_key(pub)
    if pub.monthly_token_budget <= 0:
        raise HTTPException(
            429,
            "Chat has reached its monthly usage limit.",
            headers={"Cache-Control": "no-store"},
        )
    reservation = min(TOKEN_RESERVATION, pub.monthly_token_budget)
    reserved_total = await valkey.incrby(key, reservation)
    if reserved_total == reservation:
        await valkey.expire(key, 32 * 24 * 60 * 60)
    if reserved_total > pub.monthly_token_budget:
        await valkey.incrby(key, -reservation)
        raise HTTPException(
            429,
            "Chat has reached its monthly usage limit.",
            headers={"Cache-Control": "no-store"},
        )
    return key, reservation


def _safe_answer(answer: AgentAnswer) -> AgentAnswer:
    if answer.status == "exploratory" and OUTPUT_PII.search(answer.answer):
        return AgentAnswer(
            answer=(
                "I can't show that answer because it may contain personal data. "
                "Try asking for a privacy-safe aggregate."
            ),
            status="refused",
            refusal_code="individual",
            prompt_tokens=answer.prompt_tokens,
            completion_tokens=answer.completion_tokens,
        )
    return answer


async def _run_chat(
    body: ChatBody,
    request: Request,
    response: Response,
    pub: Publication,
    actor: User | None,
    session: SessionDep,
    valkey: Valkey,
    model: AgentModel,
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    if not pub.chat_enabled:
        raise HTTPException(404, "Chat is not available for this dashboard")
    usage_key, reservation = await _check_limits(valkey, request, pub, body.session_id)
    started = time.monotonic()
    try:
        tools = PublishedTools(await load_extract(pub))
        result = _safe_answer(await answer_question(body.question, model, tools))
    except AgentFailure as exc:
        await valkey.incrby(usage_key, -reservation)
        raise HTTPException(422, str(exc)) from None
    except ModelUnavailable:
        await valkey.incrby(usage_key, -reservation)
        raise HTTPException(503, "The data assistant is unavailable. Try again shortly.") from None
    except Exception:
        await valkey.incrby(usage_key, -reservation)
        raise
    tokens = result.prompt_tokens + result.completion_tokens
    used_after = await valkey.incrby(usage_key, tokens - reservation)
    await audit.record(
        session,
        "chat.answer",
        actor=actor,
        workspace_id=pub.workspace_id,
        target_type="publication",
        target_id=str(pub.id),
        metadata={
            "question_sha256": hashlib.sha256(body.question.encode()).hexdigest(),
            "answer_sha256": hashlib.sha256(result.answer.encode()).hexdigest(),
            "status": result.status,
            "refusal_code": result.refusal_code,
            "provenance": [item.model_dump(mode="json") for item in result.provenance],
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "monthly_tokens": used_after,
            "latency_ms": round((time.monotonic() - started) * 1000),
        },
    )
    return {
        "answer": result.answer,
        "status": result.status,
        "refusal_code": result.refusal_code,
        "provenance": [item.model_dump(mode="json") for item in result.provenance],
    }


@router.post("/public/p/{slug}/chat")
async def public_chat(
    slug: str,
    body: ChatBody,
    request: Request,
    response: Response,
    session: SessionDep,
    valkey: Annotated[Valkey, Depends(get_valkey)],
    model: Annotated[AgentModel, Depends(get_chat_model)],
) -> dict[str, object]:
    pub = await live_publication(session, slug)
    if pub.visibility != "public":
        raise HTTPException(404, "This dashboard isn't available")
    return await _run_chat(body, request, response, pub, None, session, valkey, model)


@router.post("/viewer/p/{slug}/chat")
async def viewer_chat(
    slug: str,
    body: ChatBody,
    request: Request,
    response: Response,
    session: SessionDep,
    claims: Annotated[TokenClaims, Depends(current_claims)],
    valkey: Annotated[Valkey, Depends(get_valkey)],
    model: Annotated[AgentModel, Depends(get_chat_model)],
) -> dict[str, object]:
    pub = await live_publication(session, slug)
    allowed, user = await authorize_viewer(session, pub, claims)
    if not allowed:
        raise HTTPException(404, "This dashboard isn't available")
    return await _run_chat(body, request, response, pub, user, session, valkey, model)
