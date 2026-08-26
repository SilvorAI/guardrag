.PHONY: help install lint fmt type test cov security ingest run docker-build docker-run compose clean

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

install:  ## Instala dependencias de desarrollo
	pip install -e ".[dev]"

lint:  ## Linter (ruff)
	ruff check app tests scripts
	ruff format --check app tests scripts

fmt:  ## Autoformatea
	ruff format app tests scripts
	ruff check --fix app tests scripts

type:  ## Chequeo de tipos
	mypy app

test:  ## Tests
	pytest

cov:  ## Tests con cobertura
	pytest --cov=app --cov-report=term-missing --cov-fail-under=75

security:  ## SAST + dependencias vulnerables
	bandit -q -r app -c pyproject.toml || true
	pip-audit || true

ingest:  ## Reconstruye el índice vectorial desde corpus/
	python -m scripts.ingest_cli --corpus corpus --index data/index

run:  ## Levanta la API en local
	uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

docker-build:  ## Construye la imagen
	docker build -t guardrag:local .

docker-run:  ## Corre el contenedor endurecido
	docker run --rm -p 8000:8000 --env-file .env \
		--read-only --tmpfs /tmp:rw,noexec,nosuid,size=32m \
		--cap-drop ALL --security-opt no-new-privileges:true \
		guardrag:local

compose:  ## Levanta con docker compose
	docker compose up --build

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage data/index
