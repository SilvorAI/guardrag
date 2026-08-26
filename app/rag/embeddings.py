"""Proveedores de embeddings.

* ``HashingEmbedder``: vectorización determinística por *hashing trick* sobre
  n-gramas (1 y 2), con pesado sub-lineal de frecuencia y normalización L2.
  No necesita red, ni GPU, ni credenciales: el proyecto arranca y los tests
  corren de forma offline y reproducible (importante para CI y para la defensa).
* ``OpenAICompatibleEmbedder``: cualquier endpoint ``/embeddings`` compatible
  con OpenAI (OpenAI, Ollama, vLLM, LM Studio, etc.).

El *embedder id* queda grabado en el manifiesto del índice para impedir que se
consulte un índice construido con otro espacio vectorial (fallo silencioso
clásico en RAG).
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter
from itertools import pairwise
from typing import Protocol

import httpx
import numpy as np

from app.config import Settings

_TOKEN = re.compile(r"[a-z0-9ñ]+")
STEM_LENGTH = 5
_STOPWORDS = {
    "de",
    "la",
    "el",
    "los",
    "las",
    "un",
    "una",
    "y",
    "o",
    "que",
    "en",
    "a",
    "por",
    "para",
    "con",
    "del",
    "al",
    "se",
    "es",
    "son",
    "como",
    "the",
    "of",
    "and",
    "to",
    "in",
    "is",
    "for",
}


def tokenize(text: str) -> list[str]:
    """Tokens de contenido, plegados a minúsculas y sin diacríticos."""
    folded = unicodedata.normalize("NFD", text.lower())
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    tokens = _TOKEN.findall(folded)
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 1]


def index_terms(text: str) -> list[str]:
    """Tokens más su raíz por prefijo, para que las variantes morfológicas matcheen.

    El español flexiona mucho ("mitiga" / "mitigación" / "mitigar") y la
    coincidencia exacta de token las trata como términos sin relación. En lugar
    de sumar un lematizador (otra dependencia pesada, y otro idioma que
    mantener), se indexa además un prefijo marcado: "mitigacion" aporta
    "mitigacion" y "mitig~". La variante matchea parcialmente y la coincidencia
    exacta sigue puntuando más alto, porque activa los dos términos.
    """
    tokens = tokenize(text)
    stems = [f"{token[:STEM_LENGTH]}~" for token in tokens if len(token) > STEM_LENGTH]
    return tokens + stems


class Embedder(Protocol):
    dim: int
    name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbedder:
    """Bag-of-ngrams con hashing trick. Determinístico y sin dependencias externas."""

    def __init__(self, dim: int = 768, name: str = "local-hashing-v1") -> None:
        self.dim = dim
        self.name = name

    def _bucket(self, term: str) -> tuple[int, float]:
        digest = hashlib.blake2b(term.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % self.dim
        sign = 1.0 if (value >> 63) & 1 else -1.0
        return index, sign

    def _embed_one(self, text: str) -> np.ndarray:
        tokens = tokenize(text)
        if not tokens:
            return np.zeros(self.dim, dtype=np.float32)
        terms = index_terms(text)
        terms += [f"{a}_{b}" for a, b in pairwise(tokens)]
        vector = np.zeros(self.dim, dtype=np.float32)
        for term, freq in Counter(terms).items():
            index, sign = self._bucket(term)
            vector[index] += sign * (1.0 + math.log(freq))
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm else vector

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._embed_one(t) for t in texts]).astype(np.float32)


class OpenAICompatibleEmbedder:
    def __init__(self, *, base_url: str, api_key: str, model: str, dim: int, timeout: float = 30.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.dim = dim
        self.name = f"openai:{model}"
        self.timeout = timeout

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        vectors: list[list[float]] = []
        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"
        with httpx.Client(timeout=self.timeout) as client:
            for start in range(0, len(texts), 64):  # lotes para no exceder límites
                batch = texts[start : start + 64]
                response = client.post(
                    f"{self.base_url}/embeddings",
                    headers=headers,
                    json={"model": self.model, "input": batch},
                )
                response.raise_for_status()
                payload = response.json()
                vectors.extend(item["embedding"] for item in payload["data"])
        matrix = np.asarray(vectors, dtype=np.float32)
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return matrix / norms


def get_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "openai":
        return OpenAICompatibleEmbedder(
            base_url=settings.embedding_base_url or "https://api.openai.com/v1",
            api_key=settings.embedding_api_key.get_secret_value(),
            model=settings.embedding_model,
            dim=settings.embedding_dim,
        )
    return HashingEmbedder(dim=settings.embedding_dim, name=settings.embedding_model)
