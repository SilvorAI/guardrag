"""Métricas Prometheus expuestas en /metrics."""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

REGISTRY = CollectorRegistry(auto_describe=True)

http_requests_total = Counter(
    "guardrag_http_requests_total",
    "Solicitudes HTTP procesadas",
    ["method", "route", "status"],
    registry=REGISTRY,
)

http_request_duration_seconds = Histogram(
    "guardrag_http_request_duration_seconds",
    "Latencia de las solicitudes HTTP",
    ["method", "route"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
    registry=REGISTRY,
)

llm_requests_total = Counter(
    "guardrag_llm_requests_total",
    "Llamadas al proveedor de LLM",
    ["provider", "model", "outcome"],
    registry=REGISTRY,
)

llm_latency_seconds = Histogram(
    "guardrag_llm_latency_seconds",
    "Latencia del proveedor de LLM",
    ["provider"],
    buckets=(0.1, 0.5, 1, 2, 5, 10, 20, 30, 60),
    registry=REGISTRY,
)

llm_tokens_total = Counter(
    "guardrag_llm_tokens_total",
    "Tokens consumidos",
    ["provider", "kind"],
    registry=REGISTRY,
)

guardrail_blocks_total = Counter(
    "guardrag_guardrail_blocks_total",
    "Bloqueos de guardrails",
    ["stage", "rule"],
    registry=REGISTRY,
)

auth_failures_total = Counter(
    "guardrag_auth_failures_total",
    "Fallos de autenticación/autorización",
    ["reason"],
    registry=REGISTRY,
)

rate_limit_rejections_total = Counter(
    "guardrag_rate_limit_rejections_total",
    "Solicitudes rechazadas por rate limiting",
    ["subject_kind"],
    registry=REGISTRY,
)

retrieval_total = Counter(
    "guardrag_retrieval_total",
    "Recuperaciones de contexto",
    ["grounded"],
    registry=REGISTRY,
)

index_chunks = Gauge(
    "guardrag_index_chunks",
    "Cantidad de fragmentos en el índice vectorial",
    registry=REGISTRY,
)
