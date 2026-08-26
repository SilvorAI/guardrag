"""Endpoints de consulta: /v1/ask (RAG completo) y /v1/search (sólo retrieval)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_pipeline, get_request_id
from app.api.schemas import (
    AskRequest,
    AskResponse,
    CitationOut,
    SearchRequest,
    SearchResponse,
    Usage,
)
from app.logging_config import get_logger
from app.rag.pipeline import RagPipeline
from app.security.auth import Principal, require_scope

router = APIRouter(prefix="/v1", tags=["consulta"])
logger = get_logger(__name__)


@router.post(
    "/ask",
    response_model=AskResponse,
    summary="Responde una pregunta sobre el corpus usando RAG + LLM",
)
def ask(
    request: Request,
    payload: AskRequest,
    principal: Principal = Depends(require_scope("ask:read")),
    pipeline: RagPipeline = Depends(get_pipeline),
) -> AskResponse:
    result = pipeline.answer(payload.question, top_k=payload.top_k)
    logger.info(
        "ask.completed",
        extra={
            "event": "ask.completed",
            "key_id": principal.id,
            "grounded": result.grounded,
            "citations": len(result.citations),
            "latency_ms": result.latency_ms,
            "provider": result.provider,
            "guardrail_flags": result.guardrail_flags,
            "question_chars": len(payload.question),
        },
    )
    return AskResponse(
        answer=result.answer,
        citations=[CitationOut(**c.__dict__) for c in result.citations],
        grounded=result.grounded,
        confidence=result.confidence,  # type: ignore[arg-type]
        model=result.model,
        provider=result.provider,
        latency_ms=result.latency_ms,
        request_id=get_request_id(request),
        usage=Usage(input_tokens=result.input_tokens, output_tokens=result.output_tokens),
    )


@router.post(
    "/search",
    response_model=SearchResponse,
    summary="Devuelve los fragmentos recuperados sin invocar al LLM",
)
def search(
    request: Request,
    payload: SearchRequest,
    principal: Principal = Depends(require_scope("ask:read")),
    pipeline: RagPipeline = Depends(get_pipeline),
) -> SearchResponse:
    hits = pipeline.retrieve(payload.query, top_k=payload.top_k)
    logger.info(
        "search.completed",
        extra={"event": "search.completed", "key_id": principal.id, "hits": len(hits)},
    )
    return SearchResponse(
        results=[
            CitationOut(
                chunk_id=hit.chunk.id,
                source=hit.chunk.source,
                title=hit.chunk.title,
                heading=hit.chunk.heading,
                score=round(hit.score, 4),
                snippet=hit.chunk.text[:280],
            )
            for hit in hits
        ],
        request_id=get_request_id(request),
    )
