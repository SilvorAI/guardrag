"""Configuración central de la aplicación.

Toda la configuración entra por variables de entorno (12-factor).  Los secretos
se modelan con ``SecretStr`` para que nunca aparezcan en un ``repr``/log.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class APIKeyRecord(BaseModel):
    """Una credencial de acceso. Sólo se persiste el hash, jamás la clave."""

    id: str = Field(min_length=1, max_length=64)
    hash: str = Field(min_length=64, max_length=64, description="SHA-256 hex de la clave")
    scopes: list[str] = Field(default_factory=list)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- General -----------------------------------------------------------
    app_name: str = "guardrag"
    version: str = "1.0.0"
    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    enable_docs: bool = True
    enable_ui: bool = True
    cors_allow_origins: list[str] = Field(default_factory=list)

    # --- LLM ---------------------------------------------------------------
    llm_provider: Literal["fake", "openai", "anthropic"] = "fake"
    llm_model: str = "claude-sonnet-5"
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: float = 30.0
    llm_max_tokens: int = 800
    llm_temperature: float | None = None  # None => no se envía (Sonnet 5 la rechaza)
    llm_max_retries: int = 2

    # --- Embeddings --------------------------------------------------------
    embedding_provider: Literal["hashing", "openai"] = "hashing"
    embedding_model: str = "local-hashing-v1"
    embedding_base_url: str = ""
    embedding_api_key: SecretStr = SecretStr("")
    embedding_dim: int = 768

    # --- RAG ---------------------------------------------------------------
    corpus_dir: str = "corpus"
    index_dir: str = "data/index"
    chunk_size: int = 900
    chunk_overlap: int = 150
    top_k: int = Field(default=4, ge=1, le=20)
    min_score: float = Field(default=0.03, ge=0.0, le=1.0)
    retrieval_candidates: int = Field(default=12, ge=1, le=100)
    min_coverage: float = Field(default=0.25, ge=0.0, le=1.0)
    high_coverage: float = Field(default=0.40, ge=0.0, le=1.0)
    min_matched_terms: int = Field(default=2, ge=1, le=10)
    strong_dense_score: float = Field(default=0.45, ge=0.0, le=1.0)

    # --- Seguridad ---------------------------------------------------------
    api_keys: list[APIKeyRecord] = Field(default_factory=list)
    rate_limit_requests: int = 30
    rate_limit_window_seconds: int = 60
    rate_limit_burst: int = 10
    max_question_chars: int = 1000
    max_body_bytes: int = 16 * 1024
    injection_threshold: int = 2
    metrics_require_auth: bool = True

    @field_validator("api_keys", mode="before")
    @classmethod
    def _parse_api_keys(cls, value: object) -> object:
        """Permite pasar APP_API_KEYS como JSON string desde el entorno."""
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return []
            return json.loads(value)
        return value

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return []
            if value.startswith("["):
                return json.loads(value)
            return [o.strip() for o in value.split(",") if o.strip()]
        return value

    @property
    def is_prod(self) -> bool:
        return self.env == "prod"

    def embedder_id(self) -> str:
        """Identificador del espacio vectorial; se guarda en el manifiesto del índice."""
        return f"{self.embedding_provider}:{self.embedding_model}:{self.embedding_dim}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
