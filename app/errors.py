"""Errores de dominio y su traducción a respuestas HTTP seguras.

Regla: el cliente recibe un código estable y un mensaje genérico; el detalle
técnico va al log estructurado junto con el ``request_id``.
"""

from __future__ import annotations


class AppError(Exception):
    code = "internal_error"
    status_code = 500
    public_message = "Ocurrió un error inesperado."

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.public_message)
        self.detail = detail or self.public_message


class AuthenticationError(AppError):
    code = "unauthenticated"
    status_code = 401
    public_message = "Credenciales ausentes o inválidas."


class AuthorizationError(AppError):
    code = "forbidden"
    status_code = 403
    public_message = "La credencial no tiene permisos para esta operación."


class RateLimitError(AppError):
    code = "rate_limited"
    status_code = 429
    public_message = "Demasiadas solicitudes. Reintentá más tarde."

    def __init__(self, retry_after: int, detail: str | None = None) -> None:
        super().__init__(detail)
        self.retry_after = retry_after


class ValidationRejected(AppError):
    code = "invalid_input"
    status_code = 400
    public_message = "La consulta no pasó las validaciones de entrada."

    def __init__(self, reasons: list[str], detail: str | None = None) -> None:
        super().__init__(detail)
        self.reasons = reasons


class GuardrailBlocked(AppError):
    code = "blocked_by_guardrail"
    status_code = 422
    public_message = "La consulta fue bloqueada por las políticas de seguridad del asistente."

    def __init__(self, reasons: list[str], detail: str | None = None) -> None:
        super().__init__(detail)
        self.reasons = reasons


class PayloadTooLarge(AppError):
    code = "payload_too_large"
    status_code = 413
    public_message = "El cuerpo de la solicitud excede el tamaño máximo permitido."


class IndexNotReady(AppError):
    code = "index_not_ready"
    status_code = 503
    public_message = "El índice de conocimiento no está disponible."


class UpstreamLLMError(AppError):
    code = "llm_unavailable"
    status_code = 502
    public_message = "El modelo de lenguaje no está disponible en este momento."
