"""Autenticación por API key y autorización por scopes.

Decisiones (ver docs/architecture.md, ADR-004):
* Las claves se generan con ``secrets.token_urlsafe(32)`` => ~256 bits de
  entropía.  Con esa entropía, SHA-256 sin salt es suficiente: no hay ataque
  de diccionario posible.  (Para secretos elegidos por humanos habría que usar
  argon2id.)
* La comparación es de tiempo constante (``hmac.compare_digest``) para no
  filtrar información por canal lateral temporal.
* Nunca se loguea la clave: sólo el ``id`` de la credencial.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings
from app.errors import AuthenticationError, AuthorizationError
from app.logging_config import get_logger, principal_var
from app.metrics import auth_failures_total

logger = get_logger(__name__)

KEY_PREFIX = "grg_"

# Se declara el esquema para que quede registrado en OpenAPI y la interfaz /docs
# muestre el boton "Authorize". auto_error=False es deliberado: sin eso FastAPI
# devolveria su propio 403 al faltar el header, salteando nuestro manejo (401 con
# codigo estable, metrica de fallo y log). La verificacion real sigue estando en
# authenticate(); esto es solo la declaracion del contrato.
bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="API key",
    description="Clave de API con prefijo grg_. Se envia como: Authorization: Bearer <clave>",
)


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def generate_key() -> str:
    return f"{KEY_PREFIX}{secrets.token_urlsafe(32)}"


@dataclass(frozen=True)
class Principal:
    """Identidad autenticada que atraviesa la request."""

    id: str
    scopes: frozenset[str] = field(default_factory=frozenset)

    def has_scope(self, scope: str) -> bool:
        return scope in self.scopes or "admin" in self.scopes


def extract_bearer(request: Request) -> str | None:
    header = request.headers.get("authorization")
    if not header:
        return None
    parts = header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def authenticate(request: Request, settings: Settings | None = None) -> Principal:
    settings = settings or get_settings()
    token = extract_bearer(request)
    if not token:
        auth_failures_total.labels(reason="missing_credentials").inc()
        raise AuthenticationError("Falta el header Authorization: Bearer <api-key>.")

    candidate = hash_key(token)
    for record in settings.api_keys:
        # compare_digest evita timing attacks al comparar los hashes.
        if hmac.compare_digest(candidate, record.hash):
            principal = Principal(id=record.id, scopes=frozenset(record.scopes))
            principal_var.set(principal.id)
            return principal

    auth_failures_total.labels(reason="unknown_key").inc()
    logger.warning("auth.rejected", extra={"event": "auth.rejected", "reason": "unknown_key"})
    raise AuthenticationError("La API key no es válida.")


def require_scope(scope: str):
    """Devuelve una dependencia FastAPI que exige un scope concreto."""

    def dependency(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    ) -> Principal:
        del credentials  # lo consume authenticate() desde el header crudo
        principal = getattr(request.state, "principal", None) or authenticate(request)
        request.state.principal = principal
        if not principal.has_scope(scope):
            auth_failures_total.labels(reason="missing_scope").inc()
            logger.warning(
                "auth.forbidden",
                extra={"event": "auth.forbidden", "required_scope": scope, "key_id": principal.id},
            )
            raise AuthorizationError(f"Se requiere el scope '{scope}'.")
        return principal

    return dependency
