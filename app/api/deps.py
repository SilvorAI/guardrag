"""Dependencias compartidas de la capa HTTP."""

from __future__ import annotations

from fastapi import Request

from app.errors import IndexNotReady
from app.rag.pipeline import RagPipeline


def get_pipeline(request: Request) -> RagPipeline:
    pipeline: RagPipeline | None = getattr(request.app.state, "pipeline", None)
    if pipeline is None:
        raise IndexNotReady("El pipeline no está inicializado.")
    return pipeline


def get_request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "-")
