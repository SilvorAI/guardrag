# syntax=docker/dockerfile:1.7
# =============================================================================
# Etapa 1: construcción. Acá viven pip, compiladores y todo lo que NO queremos
# en la imagen final (menos software = menos CVEs que parchear).
# =============================================================================
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install --no-cache-dir .

# El índice se construye en tiempo de build con el embebedor local: la imagen
# queda autocontenida y el contenedor puede correr con el FS raíz de sólo lectura.
COPY corpus ./corpus
COPY scripts ./scripts
RUN APP_CORPUS_DIR=corpus APP_INDEX_DIR=/opt/index python -m scripts.ingest_cli

# =============================================================================
# Etapa 2: runtime mínimo y sin privilegios.
# =============================================================================
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="guardrag" \
      org.opencontainers.image.description="API RAG endurecida sobre corpus de seguridad" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_ENV=prod \
    APP_CORPUS_DIR=/app/corpus \
    APP_INDEX_DIR=/app/data/index \
    APP_ENABLE_DOCS=false

# Usuario sin privilegios, sin shell y sin home escribible.
RUN groupadd --gid 10001 appuser \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin appuser \
 && apt-get update && apt-get upgrade -y \
 && rm -rf /var/lib/apt/lists/* /usr/local/lib/python3.12/ensurepip

WORKDIR /app

COPY --from=builder --chown=root:root /opt/venv /opt/venv
COPY --from=builder --chown=root:root /opt/index /app/data/index
COPY --chown=root:root app ./app
COPY --chown=root:root corpus ./corpus

# Todo pertenece a root y el proceso sólo lee: no puede modificar su propio código.
RUN chmod -R a-w /app /opt/venv

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status==200 else 1)"]

ENTRYPOINT ["python", "-m", "uvicorn"]
CMD ["app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--no-server-header", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1"]
