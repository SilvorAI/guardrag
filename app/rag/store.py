"""Índice vectorial en memoria persistido en disco.

Elección deliberada (ADR-003): para un corpus de decenas o cientos de chunks,
una matriz NumPy normalizada + producto punto es exacta, auditable, sin
servicios extra y con latencia de microsegundos.  A partir de ~10^5 chunks
conviene migrar a pgvector/Qdrant (índice HNSW).  La interfaz ``search`` está
pensada para que ese cambio no toque el resto del código.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.rag.chunking import Chunk

MANIFEST = "manifest.json"
VECTORS = "vectors.npy"
CHUNKS = "chunks.jsonl"


@dataclass
class SearchHit:
    """Resultado de la recuperación.

    ``score`` es el coseno; los otros campos los completa el recuperador
    híbrido (ver app/rag/retrieval.py) y quedan expuestos para poder auditar
    por qué un fragmento entró en el contexto.
    """

    chunk: Chunk
    score: float
    index: int = -1
    lexical_score: float = 0.0
    coverage: float = 0.0
    fusion_score: float = 0.0


class IndexMismatchError(RuntimeError):
    """El índice fue construido con otro espacio vectorial."""


class VectorStore:
    def __init__(self, embedder_id: str, dim: int) -> None:
        self.embedder_id = embedder_id
        self.dim = dim
        self.chunks: list[Chunk] = []
        self.vectors: np.ndarray = np.zeros((0, dim), dtype=np.float32)

    def __len__(self) -> int:
        return len(self.chunks)

    def add(self, chunks: list[Chunk], vectors: np.ndarray) -> None:
        if len(chunks) != vectors.shape[0]:
            raise ValueError("Cantidad de chunks y vectores no coincide.")
        if vectors.shape[0] and vectors.shape[1] != self.dim:
            raise IndexMismatchError(f"Dimensión esperada {self.dim}, recibida {vectors.shape[1]}.")
        self.chunks.extend(chunks)
        self.vectors = np.vstack([self.vectors, vectors.astype(np.float32)])

    def search(
        self, query_vector: np.ndarray, top_k: int = 4, min_score: float = 0.0
    ) -> list[SearchHit]:
        if len(self.chunks) == 0:
            return []
        query = query_vector.astype(np.float32).reshape(-1)
        norm = float(np.linalg.norm(query))
        if norm == 0:
            return []
        query = query / norm
        scores = self.vectors @ query  # coseno: ambos lados normalizados
        top_k = min(top_k, len(self.chunks))
        best = np.argpartition(-scores, top_k - 1)[:top_k]
        best = best[np.argsort(-scores[best])]
        return [
            SearchHit(chunk=self.chunks[int(i)], score=float(scores[int(i)]), index=int(i))
            for i in best
            if float(scores[int(i)]) >= min_score
        ]

    # --- Persistencia atómica ---------------------------------------------
    def save(self, directory: str | Path) -> None:
        """Escribe en un directorio temporal y renombra: nunca queda un índice a medias."""
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".idx-", dir=path))
        try:
            np.save(tmp / VECTORS, self.vectors, allow_pickle=False)
            with (tmp / CHUNKS).open("w", encoding="utf-8") as handle:
                for chunk in self.chunks:
                    handle.write(json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n")
            (tmp / MANIFEST).write_text(
                json.dumps(
                    {
                        "embedder_id": self.embedder_id,
                        "dim": self.dim,
                        "chunks": len(self.chunks),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            for name in (VECTORS, CHUNKS, MANIFEST):
                os.replace(tmp / name, path / name)
        finally:
            for leftover in tmp.iterdir():
                leftover.unlink()
            tmp.rmdir()

    @classmethod
    def load(cls, directory: str | Path, *, expected_embedder_id: str) -> VectorStore:
        path = Path(directory)
        manifest_path = path / MANIFEST
        if not manifest_path.exists():
            raise FileNotFoundError(f"No hay índice en {path}. Ejecutá la ingesta primero.")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["embedder_id"] != expected_embedder_id:
            raise IndexMismatchError(
                f"El índice fue creado con '{manifest['embedder_id']}' y la configuración "
                f"actual usa '{expected_embedder_id}'. Reindexá antes de servir."
            )
        store = cls(embedder_id=manifest["embedder_id"], dim=int(manifest["dim"]))
        store.vectors = np.load(path / VECTORS).astype(np.float32)
        with (path / CHUNKS).open("r", encoding="utf-8") as handle:
            store.chunks = [Chunk.from_dict(json.loads(line)) for line in handle if line.strip()]
        if len(store.chunks) != store.vectors.shape[0]:
            raise IndexMismatchError("Índice corrupto: vectores y metadatos desalineados.")
        return store
