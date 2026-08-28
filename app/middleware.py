"""Middlewares transversales: request-id, logging, métricas, límite de cuerpo,
rate limiting y cabeceras de seguridad.

Orden de ejecución (de afuera hacia adentro):
    SecurityHeaders -> RequestContext(+logs+métricas) -> BodyLimit -> RateLimit -> rutas
"""

from __future__ import annotations

import time
import uuid
from typing import ClassVar

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.config import Settings
from app.logging_config import get_logger, principal_var, request_id_var
from app.metrics import (
    http_request_duration_seconds,
    http_requests_total,
    rate_limit_rejections_total,
)
from app.security.auth import extract_bearer, hash_key
from app.security.rate_limit import TokenBucketLimiter

logger = get_logger("app.http")


def _route_template(request: Request) -> str:
    """Usa el patrón de ruta, no la URL concreta: evita explosión de cardinalidad."""
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Correlación, log de acceso y métricas."""

    async def dispatch(self, request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        valid = 8 <= len(incoming) <= 64 and incoming.isascii() and incoming.isalnum()
        request_id = incoming if valid else uuid.uuid4().hex
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        principal_token = principal_var.set("anonymous")
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["x-request-id"] = request_id
            return response
        finally:
            elapsed = time.perf_counter() - started
            route = _route_template(request)
            http_requests_total.labels(method=request.method, route=route, status=str(status)).inc()
            http_request_duration_seconds.labels(method=request.method, route=route).observe(
                elapsed
            )
            if route != "/metrics":
                logger.info(
                    "http.request",
                    extra={
                        "event": "http.request",
                        "method": request.method,
                        "route": route,
                        "status": status,
                        "duration_ms": round(elapsed * 1000, 2),
                        "client_ip": request.client.host if request.client else "-",
                        "user_agent": request.headers.get("user-agent", "-")[:120],
                    },
                )
            request_id_var.reset(token)
            principal_var.reset(principal_token)


class BodyLimitMiddleware(BaseHTTPMiddleware):
    """Rechaza cuerpos grandes antes de parsear JSON (DoS barato)."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > self.max_bytes:
            return JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": "payload_too_large",
                        "message": "El cuerpo de la solicitud excede el tamaño máximo permitido.",
                        "request_id": getattr(request.state, "request_id", "-"),
                        "reasons": [],
                    }
                },
            )
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Token bucket por credencial (o por IP si no hay credencial)."""

    EXEMPT_PATHS: ClassVar[frozenset[str]] = frozenset(
        {"/healthz", "/readyz", "/docs", "/openapi.json", "/redoc"}
    )

    def __init__(self, app: ASGIApp, limiter: TokenBucketLimiter) -> None:
        super().__init__(app)
        self.limiter = limiter
        self._requests_since_prune = 0

    def _subject(self, request: Request) -> tuple[str, str]:
        token = extract_bearer(request)
        if token:
            # Se usa el hash: la clave en claro no debe vivir en memoria más de lo necesario.
            return f"key:{hash_key(token)[:16]}", "api_key"
        client = request.client.host if request.client else "unknown"
        return f"ip:{client}", "ip"

    async def dispatch(self, request: Request, call_next):
        if request.url.path in self.EXEMPT_PATHS:
            return await call_next(request)

        subject, kind = self._subject(request)
        decision = self.limiter.check(subject)

        self._requests_since_prune += 1
        if self._requests_since_prune >= 1000:
            self._requests_since_prune = 0
            self.limiter.prune()

        if not decision.allowed:
            rate_limit_rejections_total.labels(subject_kind=kind).inc()
            logger.warning(
                "ratelimit.rejected",
                extra={"event": "ratelimit.rejected", "subject_kind": kind},
            )
            return JSONResponse(
                status_code=429,
                headers={
                    "retry-after": str(decision.retry_after),
                    "x-ratelimit-limit": str(decision.limit),
                    "x-ratelimit-remaining": "0",
                    "x-ratelimit-reset": str(decision.reset),
                },
                content={
                    "error": {
                        "code": "rate_limited",
                        "message": "Demasiadas solicitudes. Reintentá más tarde.",
                        "request_id": getattr(request.state, "request_id", "-"),
                        "reasons": [],
                    }
                },
            )

        response = await call_next(request)
        response.headers["x-ratelimit-limit"] = str(decision.limit)
        response.headers["x-ratelimit-remaining"] = str(decision.remaining)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("x-content-type-options", "nosniff")
        response.headers.setdefault("x-frame-options", "DENY")
        response.headers.setdefault("referrer-policy", "no-referrer")
        response.headers.setdefault("cache-control", "no-store")
        # La API sólo devuelve JSON: 'none' es lo más restrictivo posible y correcto.
        # La interfaz necesita cargar su propio CSS y JS, así que se le permite
        # 'self' y nada más: sin CDN, sin inline, sin eval. Al servirse desde el
        # mismo origen que la API, tampoco hace falta habilitar CORS.
        if request.url.path.startswith("/ui") or request.url.path == "/":
            policy = (
                "default-src 'self'; img-src 'self' data:; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            )
        else:
            policy = "default-src 'none'; frame-ancestors 'none'"
        response.headers.setdefault("content-security-policy", policy)
        response.headers.setdefault(
            "permissions-policy", "geolocation=(), microphone=(), camera=()"
        )
        if self.settings.is_prod:
            response.headers.setdefault(
                "strict-transport-security", "max-age=31536000; includeSubDomains"
            )
        if "server" in response.headers:
            del response.headers["server"]
        return response
