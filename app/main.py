"""Punto de entrada de la aplicación FastAPI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import FileResponse, JSONResponse

from app.api import routes_admin, routes_ask, routes_health
from app.config import Settings, get_settings
from app.errors import AppError, GuardrailBlocked, RateLimitError, ValidationRejected
from app.llm.factory import get_llm_client
from app.logging_config import configure_logging, get_logger
from app.metrics import index_chunks
from app.middleware import (
    BodyLimitMiddleware,
    RateLimitMiddleware,
    RequestContextMiddleware,
    SecurityHeadersMiddleware,
)
from app.rag.embeddings import get_embedder
from app.rag.pipeline import RagPipeline
from app.rag.retrieval import HybridRetriever, RetrievalConfig
from app.rag.store import VectorStore
from app.security.rate_limit import TokenBucketLimiter

logger = get_logger(__name__)

DESCRIPTION = """
API de preguntas y respuestas sobre un corpus curado de seguridad de aplicaciones
(OWASP Top 10, riesgos en aplicaciones con LLM, endurecimiento de contenedores).

Autenticación: `Authorization: Bearer <api-key>`.
Scopes: `ask:read` para consultar, `index:read` / `index:write` para administrar.
"""


def retrieval_config(settings: Settings) -> RetrievalConfig:
    return RetrievalConfig(
        top_k=settings.top_k,
        candidates=settings.retrieval_candidates,
        min_score=settings.min_score,
        min_coverage=settings.min_coverage,
        high_coverage=settings.high_coverage,
        min_matched_terms=settings.min_matched_terms,
        strong_dense_score=settings.strong_dense_score,
    )


def build_retriever(settings: Settings, store: VectorStore | None) -> HybridRetriever | None:
    if store is None:
        return None
    return HybridRetriever(store, get_embedder(settings), retrieval_config(settings))


def _load_store(settings: Settings) -> VectorStore | None:
    try:
        store = VectorStore.load(settings.index_dir, expected_embedder_id=settings.embedder_id())
        logger.info(
            "index.loaded",
            extra={"event": "index.loaded", "chunks": len(store), "dir": settings.index_dir},
        )
        index_chunks.set(len(store))
        return store
    except FileNotFoundError:
        logger.warning(
            "index.missing",
            extra={
                "event": "index.missing",
                "dir": settings.index_dir,
                "hint": "ejecutar `make ingest`",
            },
        )
    except Exception as exc:
        logger.error("index.load_failed", extra={"event": "index.load_failed", "error": str(exc)})
    return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info(
        "app.starting",
        extra={
            "event": "app.starting",
            "env": settings.env,
            "llm_provider": settings.llm_provider,
            "embedding_provider": settings.embedding_provider,
            "api_keys_loaded": len(settings.api_keys),
        },
    )
    if settings.is_prod and not settings.api_keys:
        raise RuntimeError("No hay API keys configuradas: la API quedaría abierta.")

    app.state.settings = settings
    app.state.pipeline = RagPipeline(
        settings=settings,
        retriever=build_retriever(settings, _load_store(settings)),
        llm=get_llm_client(settings),
    )
    yield
    logger.info("app.stopping", extra={"event": "app.stopping"})


def _error_response(
    status: int,
    code: str,
    message: str,
    request: Request,
    reasons: list[str] | None = None,
    headers: dict | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        headers=headers or {},
        content={
            "error": {
                "code": code,
                "message": message,
                "request_id": getattr(request.state, "request_id", "-"),
                "reasons": reasons or [],
            }
        },
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="GuardRAG API",
        description=DESCRIPTION,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )

    limiter = TokenBucketLimiter(
        requests=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
        burst=settings.rate_limit_burst,
    )
    app.state.limiter = limiter

    # El último agregado es el más externo.
    app.add_middleware(RateLimitMiddleware, limiter=limiter)
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, settings=settings)
    if settings.cors_allow_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allow_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST"],
            allow_headers=["authorization", "content-type", "x-request-id"],
            max_age=600,
        )

    app.include_router(routes_health.router)
    app.include_router(routes_ask.router)
    app.include_router(routes_admin.router)

    # Interfaz web mínima, servida desde el mismo origen que la API. Es la forma
    # más simple de evitar CORS: no hay origen cruzado que habilitar. La UI no
    # tiene credenciales propias, el usuario pega la suya y vive en memoria.
    web_dir = Path(__file__).resolve().parent / "web"
    if settings.enable_ui and web_dir.is_dir():
        app.mount("/ui", StaticFiles(directory=web_dir), name="ui")

        @app.get("/", include_in_schema=False)
        async def _index() -> FileResponse:
            return FileResponse(web_dir / "index.html")

    # --- Manejo de errores: mensajes genéricos afuera, detalle en el log -----
    @app.exception_handler(GuardrailBlocked)
    async def _guardrail(request: Request, exc: GuardrailBlocked):
        return _error_response(exc.status_code, exc.code, exc.public_message, request, exc.reasons)

    @app.exception_handler(ValidationRejected)
    async def _validation_rejected(request: Request, exc: ValidationRejected):
        return _error_response(exc.status_code, exc.code, exc.public_message, request, exc.reasons)

    @app.exception_handler(RateLimitError)
    async def _rate_limited(request: Request, exc: RateLimitError):
        return _error_response(
            exc.status_code,
            exc.code,
            exc.public_message,
            request,
            headers={"retry-after": str(exc.retry_after)},
        )

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        if exc.status_code >= 500:
            logger.error(
                "app.error",
                extra={"event": "app.error", "code": exc.code, "detail": exc.detail},
            )
        return _error_response(exc.status_code, exc.code, exc.public_message, request)

    @app.exception_handler(RequestValidationError)
    async def _pydantic_error(request: Request, exc: RequestValidationError):
        # Se expone sólo el campo y el tipo de error, nunca el valor enviado.
        reasons = [f"{'.'.join(str(p) for p in e['loc'][1:])}: {e['type']}" for e in exc.errors()]
        return _error_response(
            422, "invalid_input", "El cuerpo de la solicitud es inválido.", request, reasons[:10]
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        return _error_response(exc.status_code, f"http_{exc.status_code}", str(exc.detail), request)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        logger.exception("app.unhandled", extra={"event": "app.unhandled"})
        return _error_response(500, "internal_error", "Ocurrió un error inesperado.", request)

    return app


app = create_app()
