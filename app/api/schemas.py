"""Esquemas de entrada/salida. Pydantic hace de primera línea de validación."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AskRequest(BaseModel):
    model_config = {"extra": "forbid"}  # rechaza campos no declarados

    question: str = Field(min_length=3, max_length=1000, description="Pregunta del usuario")
    top_k: int | None = Field(default=None, ge=1, le=10)

    @field_validator("question")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("La pregunta no puede estar vacía.")
        return value


class SearchRequest(BaseModel):
    model_config = {"extra": "forbid"}

    query: str = Field(min_length=2, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=10)


class CitationOut(BaseModel):
    chunk_id: str
    source: str
    title: str
    heading: str
    score: float
    snippet: str


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class AskResponse(BaseModel):
    answer: str
    citations: list[CitationOut]
    grounded: bool = Field(description="True si la respuesta se apoya en fragmentos recuperados")
    confidence: Literal["high", "medium", "low"]
    model: str
    provider: str
    latency_ms: int
    request_id: str
    usage: Usage


class SearchResponse(BaseModel):
    results: list[CitationOut]
    request_id: str


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str
    reasons: list[str] = []


class ErrorResponse(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: str
    version: str
    env: str


class ReadyResponse(BaseModel):
    status: str
    index_chunks: int
    embedder_id: str
    llm_provider: str


class IndexStatsResponse(BaseModel):
    chunks: int
    embedder_id: str
    dim: int
    sources: list[str]


class ReindexResponse(BaseModel):
    documents: int
    chunks: int
    flagged_chunks: int
    embedder_id: str
    request_id: str
