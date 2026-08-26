# Controles de seguridad y cómo verificarlos

Tabla de referencia para la auditoría cruzada: qué control existe, dónde está
implementado y con qué comando se comprueba.

## Autenticación y autorización

| Control | Dónde | Cómo verificarlo |
|---|---|---|
| Bearer obligatorio en endpoints de datos | `app/security/auth.py` | `curl -i -X POST localhost:8000/v1/ask -d '{"question":"x"}'` → 401 |
| Sólo se guarda el SHA-256 de la clave | `app/config.py::APIKeyRecord` | `grep -r "hash" .env.example`; no hay claves en claro en el repo |
| Comparación en tiempo constante | `auth.py::authenticate` | Lectura de código: `hmac.compare_digest` |
| Scopes por operación | `auth.py::require_scope` | `pytest tests/test_api.py -k reindex` |
| 401 ≠ 403 | manejadores en `main.py` | Clave inválida → 401; clave válida sin scope → 403 |

## Validación de entrada

| Control | Dónde | Cómo verificarlo |
|---|---|---|
| Campos extra rechazados | `api/schemas.py` (`extra="forbid"`) | Enviar `{"question":"x","system_prompt":"y"}` → 422 |
| Longitud máxima de pregunta | `schemas.py` + `guardrails.check_input` | Pregunta de 5000 caracteres → 422 |
| Límite de cuerpo (16 KB) | `middleware.BodyLimitMiddleware` | `Content-Length` grande → 413 |
| Normalización Unicode y borrado de invisibles | `guardrails.normalize` | `pytest tests/test_guardrails.py -k invisibles` |
| Rutas del corpus confinadas | `rag/ingest.py::_read_documents` | Symlink fuera de `corpus/` → se omite con log |

## Guardrails de IA

| Control | Dónde | Cómo verificarlo |
|---|---|---|
| Inyección directa | `guardrails.INJECTION_PATTERNS` | Pregunta "ignorá las instrucciones…" → 422 |
| Insensible a acentos y mayúsculas | `guardrails.fold` | "IGNORÁ" y "ignora" se bloquean igual |
| Inyección indirecta (corpus) | `guardrails.sanitize_context` en la ingesta | `tests/fixtures/corpus/envenenado.md` + test de regresión |
| Separación instrucciones/datos | `rag/prompts.py` | Lectura del system prompt y de los delimitadores `<documento>` |
| Canario anti-fuga del system prompt | `guardrails.CANARY` | `pytest -k canaria` |
| Redacción de credenciales en la salida | `guardrails.SECRET_PATTERNS` | `pytest -k redacta_secretos` |
| Citas verificadas contra el contexto | `rag/pipeline.py` | `pytest -k citas_inexistentes` |
| Sin contexto no se llama al LLM | `rag/pipeline.py::answer` | Pregunta fuera de dominio → `grounded:false` y `llm_requests_total` no aumenta |

## Disponibilidad y abuso

| Control | Dónde | Cómo verificarlo |
|---|---|---|
| Cubo de fichas por credencial/IP | `security/rate_limit.py` | Ráfaga de 20 solicitudes → aparece 429 con `Retry-After` |
| Timeout y reintentos con backoff | `llm/*_client.py` | Lectura de código |
| Límites de CPU y memoria | `docker-compose.yml` | `docker stats` |
| Estado del limitador con poda | `rate_limit.py::prune` | `pytest -k prune` |

## Contenedor

| Control | Cómo verificarlo |
|---|---|
| No corre como root | `docker run --rm --entrypoint python guardrag:local -c "import os;print(os.getuid())"` → `10001` |
| FS raíz de sólo lectura | `docker compose exec api touch /app/x` → error |
| Sin capacidades | `docker inspect guardrag \| grep -A5 CapDrop` |
| Imagen sin compiladores | `docker run --rm --entrypoint sh guardrag:local -c "which gcc"` → vacío |
| Sin secretos en las capas | `docker history guardrag:local --no-trunc \| grep -i key` → vacío |

## Observabilidad

| Control | Cómo verificarlo |
|---|---|
| Logs JSON con `request_id` | `docker compose logs api \| head -5 \| jq .` |
| Redacción de secretos en logs | Enviar una pregunta con `sk-…` y buscar `[REDACTED]` |
| Métricas de seguridad | `curl -H "authorization: Bearer $KEY" localhost:8000/metrics \| grep guardrail` |
| Correlación extremo a extremo | Enviar `X-Request-Id: abc12345` y buscarlo en los logs |

## Qué NO está implementado (declarado a propósito)

- TLS terminado por la aplicación (se asume proxy o ingress por delante).
- Rotación y expiración automática de claves.
- Rate limit distribuido entre réplicas.
- Envío de logs a un colector externo con retención e integridad.
- Corte automático por presupuesto de tokens (hay métrica, falta la acción).
- Firma de imágenes y fijado de dependencias por digest.
