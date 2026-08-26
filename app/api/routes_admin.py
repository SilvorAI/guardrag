"""Operaciones administrativas: exigen el scope index:write."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from app.api.deps import get_request_id
from app.api.schemas import IndexStatsResponse, ReindexResponse
from app.config import get_settings
from app.errors import IndexNotReady
from app.logging_config import get_logger
from app.metrics import index_chunks
from app.rag.ingest import build_index
from app.rag.pipeline import RagPipeline
from app.security.auth import Principal, require_scope

router = APIRouter(prefix="/v1/admin", tags=["administración"])
logger = get_logger(__name__)


@router.get("/index", response_model=IndexStatsResponse, summary="Estado del índice vectorial")
def index_stats(
    request: Request,
    principal: Principal = Depends(require_scope("index:read")),
) -> IndexStatsResponse:
    pipeline: RagPipeline | None = getattr(request.app.state, "pipeline", None)
    if pipeline is None or pipeline.store is None:
        raise IndexNotReady()
    store = pipeline.store
    return IndexStatsResponse(
        chunks=len(store),
        embedder_id=store.embedder_id,
        dim=store.dim,
        sources=sorted({chunk.source for chunk in store.chunks}),
    )


@router.post(
    "/reindex",
    response_model=ReindexResponse,
    summary="Reconstruye el índice desde el corpus en disco",
)
def reindex(
    request: Request,
    principal: Principal = Depends(require_scope("index:write")),
) -> ReindexResponse:
    settings = get_settings()
    store, report = build_index(settings)
    store.save(settings.index_dir)

    pipeline: RagPipeline | None = getattr(request.app.state, "pipeline", None)
    if pipeline is not None:
        from app.main import build_retriever

        pipeline.retriever = build_retriever(settings, store)
    index_chunks.set(len(store))

    logger.warning(
        "admin.reindex",
        extra={"event": "admin.reindex", "key_id": principal.id, "chunks": report.chunks},
    )
    return ReindexResponse(
        documents=report.documents,
        chunks=report.chunks,
        flagged_chunks=report.flagged_chunks,
        embedder_id=report.embedder_id,
        request_id=get_request_id(request),
    )
