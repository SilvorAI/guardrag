"""Health, readiness y métricas."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.api.schemas import HealthResponse, ReadyResponse
from app.config import get_settings
from app.errors import IndexNotReady
from app.metrics import REGISTRY
from app.rag.pipeline import RagPipeline
from app.security.auth import authenticate

router = APIRouter(tags=["operación"])


@router.get("/healthz", response_model=HealthResponse, summary="Liveness probe")
def healthz() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", version=settings.version, env=settings.env)


@router.get("/readyz", response_model=ReadyResponse, summary="Readiness probe")
def readyz(request: Request) -> ReadyResponse:
    settings = get_settings()
    pipeline: RagPipeline | None = getattr(request.app.state, "pipeline", None)
    if pipeline is None or pipeline.store is None or len(pipeline.store) == 0:
        raise IndexNotReady()
    return ReadyResponse(
        status="ready",
        index_chunks=len(pipeline.store),
        embedder_id=pipeline.store.embedder_id,
        llm_provider=settings.llm_provider,
    )


@router.get("/metrics", summary="Métricas Prometheus", include_in_schema=False)
def metrics(request: Request) -> Response:
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    settings = get_settings()
    if settings.metrics_require_auth:
        # Las métricas revelan volumen, errores y patrones de uso: no son públicas.
        authenticate(request, settings)
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
