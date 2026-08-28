# GuardRAG — API de consultas con RAG sobre un corpus de seguridad

[![CI](https://github.com/SilvorAI/guardrag/actions/workflows/ci.yml/badge.svg)](https://github.com/SilvorAI/guardrag/actions/workflows/ci.yml)

> Trabajo Final Integrador · Diplomatura en Seguridad en Desarrollo e IA aplicada

API HTTP que responde preguntas sobre un **corpus acotado y fijo** de material de
seguridad de aplicaciones (OWASP Top 10, riesgos en aplicaciones con LLM, STRIDE,
endurecimiento de contenedores, autenticación y limitación de tasa, RAG y
observabilidad), usando **recuperación aumentada (RAG)** más un LLM, con
autenticación, límite de tasa, guardrails de IA, observabilidad y contenedor
endurecido.

El dominio se eligió a propósito: el asistente responde sobre las mismas prácticas
que el proyecto implementa, lo que facilita la auditoría cruzada.

---

## 1. Qué hace

| Método | Ruta | Auth | Descripción |
|---|---|---|---|
| `GET` | `/` | — | Interfaz web mínima para consultar desde el navegador. |
| `GET` | `/healthz` | — | Liveness. No revela estado interno. |
| `GET` | `/readyz` | — | Readiness: índice cargado y proveedor configurado. |
| `GET` | `/metrics` | `ask:read` | Métricas Prometheus. |
| `POST` | `/v1/ask` | `ask:read` | **Endpoint principal**: RAG + LLM, responde con citas. |
| `POST` | `/v1/search` | `ask:read` | Sólo recuperación, sin invocar el LLM (útil para auditar). |
| `GET` | `/v1/admin/index` | `index:read` | Estadísticas del índice. |
| `POST` | `/v1/admin/reindex` | `index:write` | Reconstruye el índice desde `corpus/`. |

### Ejemplo

```bash
curl -X POST http://localhost:8000/v1/ask \
  -H "authorization: Bearer $API_KEY" \
  -H "content-type: application/json" \
  -d '{"question":"¿Cuál es la diferencia entre 401 y 403?"}'
```

```json
{
  "answer": "El código 401 indica que faltan credenciales o son inválidas [c40]; el 403 indica que la identidad es válida pero no tiene permiso [c40].",
  "citations": [
    {"chunk_id":"c40","source":"05-autenticacion-y-rate-limiting.md","title":"05 Autenticacion Y Rate Limiting",
     "heading":"Distinción entre 401 y 403","score":0.12,"snippet":"El código 401 indica que faltan…"}
  ],
  "grounded": true,
  "confidence": "high",
  "model": "claude-sonnet-5",
  "provider": "anthropic",
  "latency_ms": 812,
  "request_id": "9f2c…",
  "usage": {"input_tokens": 1240, "output_tokens": 96}
}
```

Cuando la consulta cae fuera del corpus, la API **no inventa**: devuelve
`grounded: false` y un mensaje explícito de que no hay información.

---

## 2. Cómo ejecutarlo

> Si arrancás de cero, seguí [`docs/puesta-en-marcha.md`](docs/puesta-en-marcha.md):
> tiene el recorrido completo hasta dejar el repositorio publicado con el CI en
> verde. Para entender el diseño, [`docs/como-funciona.md`](docs/como-funciona.md)
> explica cada módulo y por qué está escrito así.

### 2.1 Con Docker (recomendado)

```bash
cp .env.example .env

# Generar una credencial y pegar el JSON resultante en APP_API_KEYS del .env
python scripts/generate_api_key.py --id demo --scopes ask:read
python scripts/generate_api_key.py --id ops  --scopes ask:read index:read index:write

docker compose up --build
curl http://localhost:8000/healthz
```

El `docker-compose.yml` ya aplica el endurecimiento: usuario sin privilegios,
sistema de archivos de sólo lectura, todas las capacidades descartadas,
`no-new-privileges`, límites de CPU y memoria, y publicación sólo en loopback.

### 2.2 En local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env      # y completar APP_API_KEYS

make ingest               # construye data/index desde corpus/
make run                  # http://localhost:8000/docs
```

### 2.3 Prueba de humo completa

```bash
API_KEY=grg_xxx ./scripts/smoke_test.sh http://localhost:8000
```

Verifica: liveness, 401 sin credenciales, respuesta legítima, bloqueo de prompt
injection, consulta fuera de dominio, aparición del 429 y exposición de métricas.

---

## 2.4 La interfaz web

En `http://localhost:8000/` hay una interfaz mínima: un campo para la pregunta, el
veredicto de la consulta y la evidencia que la respalda. Las marcas de cita del
texto (`[c40]`) son botones que llevan a su fragmento.

Es opcional —la consigna deja el frontend fuera de alcance— y se apaga con
`APP_ENABLE_UI=false`. Tres decisiones que la hacen segura:

- **Se sirve desde el mismo origen que la API**, así que no hay CORS que
  habilitar. Un `Access-Control-Allow-Origin` de más es una vulnerabilidad menos
  evidente que un endpoint sin auth, pero igual de real.
- **La clave la pega el usuario y vive sólo en memoria.** No se usa
  `localStorage`: cualquier script que llegue a ejecutarse en el origen podría
  leerla, y quedaría en disco al cerrar el navegador.
- **La respuesta del modelo nunca se inserta con `innerHTML`.** Es contenido no
  confiable: si devolviera `<img onerror=...>`, `innerHTML` lo ejecutaría. Todo
  entra por `textContent` y los nodos se construyen uno por uno. Es el riesgo
  LLM02, manejo inseguro de la salida, y hay un test que lo verifica.

La CSP se ajusta por ruta: `default-src 'self'` para la interfaz, que necesita
cargar su CSS y su JS, y `default-src 'none'` para la API, que sólo devuelve JSON.
Sin `unsafe-inline` ni `unsafe-eval` en ninguna de las dos.

## 3. Configuración

Todo por variables de entorno con prefijo `APP_` (ver `.env.example`).

### Proveedor de LLM

| `APP_LLM_PROVIDER` | Uso |
|---|---|
| `fake` | **Por defecto.** Extractivo, determinístico, sin red ni credenciales. Sirve para CI, tests y demo offline. |
| `anthropic` | Messages API (`https://api.anthropic.com/v1/messages`). Definir `APP_LLM_API_KEY` y `APP_LLM_MODEL` (por ejemplo `claude-sonnet-5`). |
| `openai` | Cualquier endpoint compatible con OpenAI: OpenAI, Groq, vLLM, LM Studio y **Ollama** (`APP_LLM_BASE_URL=http://localhost:11434/v1`), que cubre la opción de "modelo local". |

> Los modelos más nuevos de Anthropic rechazan el parámetro `temperature`; por eso
> sólo se envía si `APP_LLM_TEMPERATURE` está definido explícitamente.

### Proveedor de embeddings

| `APP_EMBEDDING_PROVIDER` | Uso |
|---|---|
| `hashing` | **Por defecto.** Vectorización local determinística (hashing trick sobre n-gramas). Sin red, sin GPU, reproducible. |
| `openai` | Endpoint `/embeddings` compatible con OpenAI. Requiere `APP_EMBEDDING_*`. |

El identificador del espacio vectorial se graba en el manifiesto del índice: si
cambiás de proveedor sin reindexar, **la aplicación se niega a servir** en lugar
de devolver resultados sin sentido.

---

## 4. Arquitectura

```
                    ┌───────────────── frontera de confianza ─────────────────┐
                    │                                                          │
  cliente  ──HTTPS──┤  SecurityHeaders → RequestContext(log+métricas)          │
  (API key)         │        → BodyLimit(16 KB) → RateLimit(token bucket)      │
                    │        → Auth(Bearer + scopes) → validación Pydantic     │
                    │                          │                               │
                    │                    guardrail de ENTRADA                  │
                    │                          │                               │
                    │              recuperación híbrida                        │
                    │        (denso coseno + BM25, fusión RRF, gate)           │
                    │                          │                               │
                    │        ┌─────────────────┴────────────┐                  │
                    │        │ ¿hay contexto sobre umbral?   │                 │
                    │        │  no → respuesta "sin datos"   │  (sin llamar    │
                    │        │  sí → armado de prompt        │   al LLM)       │
                    │        └─────────────────┬────────────┘                  │
                    │                          │                               │
                    └──────────────────────────┼───────────────────────────────┘
                                               │  (frontera: proveedor externo)
                                        ┌──────▼───────┐
                                        │   LLM API    │
                                        └──────┬───────┘
                                               │
                                    guardrail de SALIDA
                             (secretos, canario, citas válidas)
                                               │
                                          respuesta + citas
```

Módulos:

```
app/
├── main.py             # fábrica de la app, middlewares, manejo de errores
├── config.py           # settings 12-factor, secretos como SecretStr
├── middleware.py       # request-id, logs, métricas, límite de cuerpo, rate limit, headers
├── metrics.py          # registro Prometheus
├── logging_config.py   # logs JSON con redacción de secretos
├── errors.py           # errores de dominio → HTTP sin filtrar detalles
├── api/                # schemas Pydantic y routers
├── rag/                # chunking, embeddings, store, retrieval híbrido, prompts, pipeline
├── llm/                # fake | anthropic | openai-compatible (patrón Strategy)
└── security/           # auth, rate limiting, guardrails
```

### Decisiones de arquitectura

Las decisiones y sus alternativas descartadas están documentadas como ADRs en
[`docs/architecture.md`](docs/architecture.md). Resumen:

| # | Decisión | Por qué | Costo aceptado |
|---|---|---|---|
| 1 | FastAPI + Pydantic v2 | Validación declarativa en el borde y OpenAPI gratis | — |
| 2 | Corpus versionado en el repo | Reproducible y auditable; el contenido es el activo | No soporta corpus grande |
| 3 | Índice NumPy en memoria | Exacto, sin servicios extra, latencia de microsegundos | No escala más allá de ~10⁵ chunks |
| 4 | API keys con hash SHA-256 | Alta entropía → no hay diccionario posible; revocación simple | Sin identidad federada |
| 5 | Guardrails por heurística | Sin costo ni latencia adicional; auditable línea por línea | Falsos positivos y evasión posible |
| 6 | Rate limit en memoria | Cero dependencias para una instancia única | No sirve con varias réplicas |
| 7 | Recuperación híbrida (denso + BM25 + RRF) | El vector solo no rechaza consultas fuera de dominio | Más código y 4 umbrales que calibrar |
| 8 | Proveedores intercambiables | CI sin credenciales; permite modelo local o API externa | Denominador común de funciones |
| 11 | Encabezado dentro del texto indexado | Sin él, una sección no se recuperaba a sí misma | Separar texto indexado de texto mostrado |
| 12 | Raíz por prefijo en vez de lematizador | Resuelve la flexión del español sin dependencias nuevas | Colisiones entre palabras con prefijo común |

---

## 5. Seguridad

Documentos: [modelo de amenazas STRIDE](docs/threat-model.md) ·
[controles implementados](docs/security.md).

**Controles principales**

- **Autenticación**: `Authorization: Bearer <api-key>`; sólo se almacena el
  SHA-256; comparación en tiempo constante; nunca se registra la clave.
- **Autorización**: scopes por operación (`ask:read`, `index:read`,
  `index:write`); denegación por defecto; distinción correcta 401/403.
- **Limitación de tasa**: cubo de fichas por credencial (por IP si es anónimo),
  cabeceras `Retry-After` y `X-RateLimit-*`.
- **Validación de entrada**: Pydantic con `extra="forbid"`, límite de 16 KB de
  cuerpo, longitud máxima de la pregunta, normalización Unicode y eliminación de
  caracteres invisibles.
- **Guardrails de IA**: heurísticas de inyección directa e indirecta,
  neutralización de instrucciones en el corpus durante la ingesta, frase canaria
  para detectar fuga del system prompt, filtrado de patrones de credenciales en
  la salida y validación de que las citas correspondan a fragmentos reales.
- **Anti-alucinación**: si la recuperación no supera el gate de fundamentación se
  responde "no hay información" **sin llamar al LLM** (menos riesgo y menos costo).
  Medido: 14/15 consultas del dominio recuperan contexto, 10/10 ajenas se rechazan.
- **Cabeceras**: `nosniff`, `frame-options: DENY`, CSP restrictiva,
  `no-referrer`, `no-store`, HSTS en producción; se elimina el header `Server`.
- **Contenedor**: build multietapa, usuario 10001 sin shell, FS raíz de sólo
  lectura, `cap_drop: ALL`, `no-new-privileges`, healthcheck y límites de recursos.
- **Errores**: el cliente recibe un código estable y un mensaje genérico; el
  detalle técnico queda en el log con `request_id`.

### Limitación conocida (falso positivo intencional)

El documento `corpus/02-riesgos-llm.md` *explica* la inyección de prompt, así que
la ingesta lo marca y neutraliza frases suyas. Es un falso positivo real y
esperado: muestra el trade-off entre agresividad del filtro y fidelidad del
corpus. Queda registrado en el log (`ingest.context_sanitized`) para revisión
humana, en lugar de descartarse en silencio.

---

## 6. Observabilidad

**Logs**: JSON en stdout, un evento por línea, con `request_id` (aceptado desde
`X-Request-Id` o generado), `principal`, ruta, estado, duración y banderas de
guardrails. Redacción automática de patrones de credenciales. No se registra la
pregunta completa.

**Métricas** (`/metrics`, autenticado):

| Métrica | Tipo | Para qué |
|---|---|---|
| `guardrag_http_requests_total{method,route,status}` | contador | tasa de error por ruta |
| `guardrag_http_request_duration_seconds` | histograma | latencia p95/p99 |
| `guardrag_llm_requests_total{provider,model,outcome}` | contador | salud del proveedor |
| `guardrag_llm_tokens_total{provider,kind}` | contador | control de gasto |
| `guardrag_guardrail_blocks_total{stage,rule}` | contador | **detección de ataques** |
| `guardrag_rate_limit_rejections_total{subject_kind}` | contador | abuso |
| `guardrag_auth_failures_total{reason}` | contador | fuerza bruta de credenciales |
| `guardrag_retrieval_total{grounded}` | contador | calidad del RAG |
| `guardrag_index_chunks` | gauge | tamaño del índice |

---

## 7. Calidad y CI/CD

`.github/workflows/ci.yml` corre en cada push y PR:

1. **quality** — `ruff check`, `ruff format --check`, `mypy`.
2. **test** — `pytest` con cobertura y umbral mínimo (75%; actual ≈91%), incluida
   la **evaluación del recuperador**: 15 preguntas del dominio que deben recuperar
   contexto y 10 ajenas que deben rechazarse. Es lo que vuelve verificable la
   promesa de "no inventa" y lo que impide que un cambio de umbral la rompa en
   silencio.
3. **security** — `bandit` (SAST), `pip-audit` (dependencias), `gitleaks` (secretos).
4. **docker** — build multietapa, **verificación de que el UID no es 0**, prueba
   de humo del contenedor, escaneo `trivy` y generación de SBOM.

```bash
make lint && make test && make cov && make security
```

---

## 8. Estructura del repositorio

```
.
├── app/                    # código de la aplicación
│   └── web/                # interfaz web (HTML, CSS y JS sin dependencias)
├── corpus/                 # documentos fuente del asistente (dominio fijo)
├── scripts/                # generación de claves, ingesta, smoke test
├── tests/                  # 84 tests: unitarios, integración y evaluación del RAG
├── docs/
│   ├── puesta-en-marcha.md # del zip al repositorio en GitHub, paso a paso
│   ├── como-funciona.md    # qué hace y cómo funciona cada parte
│   ├── architecture.md     # ADRs y trade-offs
│   ├── threat-model.md     # STRIDE completo con DFD y riesgo residual
│   ├── security.md         # controles implementados y cómo verificarlos
│   ├── audit-checklist.md  # guía para la auditoría cruzada
│   └── defensa.md          # guion de la defensa oral y preguntas probables
├── .gitattributes          # finales de línea LF (evita romper scripts en Windows)
├── Dockerfile              # multietapa, sin root, imagen mínima
├── docker-compose.yml      # despliegue endurecido
└── .github/workflows/ci.yml
```

## 9. Alcance

**Incluido**: API HTTP, RAG completo, LLM externo o local, contenedor, CI/CD,
autenticación y autorización, rate limiting, observabilidad, modelo de amenazas,
guardrails y hardening.

**Fuera de alcance** (por consigna): frontend, múltiples dominios, fine-tuning,
infraestructura cloud real, alta disponibilidad y multi-tenancy.

## Licencia

MIT — ver `LICENSE`.
