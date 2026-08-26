"""Recuperación híbrida: denso + léxico (BM25) fusionados con RRF.

Motivación (ADR-007): la búsqueda vectorial sola tiene buen *recall* pero es
mala rechazando consultas fuera de dominio: siempre existe un "vecino más
cercano", aunque no tenga nada que ver.  Eso es justamente lo que empuja al
modelo a alucinar.  Por eso combinamos dos señales complementarias:

* **Denso**: coseno sobre embeddings.  Captura sinónimos y paráfrasis.
* **Léxico (BM25)**: pondera términos raros y penaliza documentos largos.
  Captura coincidencias exactas de jerga técnica ("STRIDE", "401").

Las dos listas se fusionan con *Reciprocal Rank Fusion*, que no requiere que
los puntajes estén en la misma escala.  Aparte, se aplica un **gate de
cobertura**: qué proporción del peso IDF de la consulta aparece realmente en el
fragmento.  Si ningún fragmento supera el umbral, el pipeline responde "no hay
información en el corpus" en lugar de inventar.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from app.rag.embeddings import STEM_LENGTH, Embedder, index_terms, tokenize
from app.rag.store import SearchHit, VectorStore

BM25_K1 = 1.5
BM25_B = 0.75
RRF_K = 60


class LexicalIndex:
    """Índice invertido con puntaje BM25. Se reconstruye en memoria al cargar."""

    def __init__(self, texts: list[str]) -> None:
        self.doc_terms: list[list[str]] = [index_terms(text) for text in texts]
        self.doc_len = [len(terms) for terms in self.doc_terms]
        self.avgdl = (sum(self.doc_len) / len(self.doc_len)) if self.doc_len else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for index, terms in enumerate(self.doc_terms):
            counts: dict[str, int] = {}
            for term in terms:
                counts[term] = counts.get(term, 0) + 1
            for term, freq in counts.items():
                self.postings[term].append((index, freq))
        self.n_docs = len(texts)

    def idf(self, term: str) -> float:
        df = len(self.postings.get(term, ()))
        return math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1.0)

    def scores(self, query_terms: list[str]) -> dict[int, float]:
        results: dict[int, float] = defaultdict(float)
        for term in set(query_terms):
            postings = self.postings.get(term)
            if not postings:
                continue
            idf = self.idf(term)
            for doc_index, freq in postings:
                length_norm = 1 - BM25_B + BM25_B * (self.doc_len[doc_index] / (self.avgdl or 1))
                results[doc_index] += idf * (freq * (BM25_K1 + 1)) / (freq + BM25_K1 * length_norm)
        return results

    def coverage(self, query_terms: list[str], doc_index: int) -> float:
        """Proporción del peso IDF de la consulta presente en el fragmento."""
        unique = set(query_terms)
        if not unique:
            return 0.0
        present = set(self.doc_terms[doc_index])
        total = sum(self.idf(term) for term in unique) or 1.0
        matched = sum(self.idf(term) for term in unique if term in present)
        return matched / total

    def matched_terms(self, base_terms: list[str], doc_index: int) -> int:
        """Cuántos *conceptos* distintos de la consulta aparecen en el fragmento.

        Se cuenta sobre los tokens base, no sobre las features: una palabra y su
        raíz por prefijo son el mismo concepto y deben contar una sola vez. Y se
        da por coincidente si aparece cualquiera de las dos formas, porque es
        justamente ahí donde vive el matching de variantes morfológicas
        ("endurecer" en la consulta contra "endurecimiento" en el documento).
        """
        present = set(self.doc_terms[doc_index])
        count = 0
        for term in set(base_terms):
            stem = f"{term[:STEM_LENGTH]}~" if len(term) > STEM_LENGTH else None
            if term in present or (stem is not None and stem in present):
                count += 1
        return count


@dataclass
class Candidate:
    """Fragmento candidato con las tres señales que decide el gate."""

    index: int
    dense: float
    coverage: float
    matched: int
    fusion: float


@dataclass
class RetrievalConfig:
    top_k: int = 4
    candidates: int = 12
    min_score: float = 0.05
    min_coverage: float = 0.25
    # Calibrado sobre el set de evaluación de tests/test_retrieval_eval.py:
    # dentro de dominio con una sola coincidencia da 0,43; el mejor caso fuera
    # de dominio da 0,28. El corte en 0,40 deja margen y prefiere el falso
    # negativo ("no encontré información") sobre la respuesta inventada.
    high_coverage: float = 0.40
    min_matched_terms: int = 2
    strong_dense_score: float = 0.45
    relaxed_factor: float = 0.55


class HybridRetriever:
    def __init__(self, store: VectorStore, embedder: Embedder, config: RetrievalConfig) -> None:
        self.store = store
        self.embedder = embedder
        self.config = config
        self.lexical = LexicalIndex([chunk.search_text for chunk in store.chunks])

    def retrieve(self, query: str, top_k: int | None = None) -> list[SearchHit]:
        if len(self.store) == 0:
            return []
        config = self.config
        k = top_k or config.top_k
        query_terms = index_terms(query)
        base_terms = tokenize(query)

        query_vector = self.embedder.embed([query])[0]
        dense = self.store.search(query_vector, top_k=config.candidates, min_score=-1.0)
        dense_by_index = {hit.index: hit.score for hit in dense}

        lexical_scores = self.lexical.scores(query_terms)
        lexical_top = sorted(lexical_scores.items(), key=lambda kv: -kv[1])[: config.candidates]

        # --- Reciprocal Rank Fusion -----------------------------------------
        fused: dict[int, float] = defaultdict(float)
        for rank, (index, _) in enumerate(sorted(dense_by_index.items(), key=lambda kv: -kv[1])):
            fused[index] += 1.0 / (RRF_K + rank + 1)
        for rank, (index, _) in enumerate(lexical_top):
            fused[index] += 1.0 / (RRF_K + rank + 1)

        # --- Gate de fundamentación -----------------------------------------
        # Dos pasadas: la primera es estricta y decide si la consulta pertenece
        # al dominio; sólo si alguna la pasa se completan los huecos con un
        # umbral relajado (los fragmentos vecinos suelen aportar contexto útil).
        ordered = sorted(fused.items(), key=lambda kv: -kv[1])
        scored: list[Candidate] = []
        for index, fusion_score in ordered:
            dense_score = dense_by_index.get(index)
            if dense_score is None:
                dense_score = float(
                    self.store.vectors[index]
                    @ (query_vector / (np.linalg.norm(query_vector) or 1.0))
                )
            scored.append(
                Candidate(
                    index=index,
                    dense=dense_score,
                    coverage=self.lexical.coverage(query_terms, index),
                    matched=self.lexical.matched_terms(base_terms, index),
                    fusion=fusion_score,
                )
            )

        def passes(candidate: Candidate, threshold: float) -> bool:
            """Gate de fundamentación.

            Coincidir una fracción alta del peso IDF no alcanza: una consulta de
            dos palabras donde sólo pega una da una fracción engañosamente alta.
            Por eso se exige coincidencia de al menos dos conceptos distintos,
            salvo que la única coincidencia sea muy específica (cobertura alta,
            caso de una sigla como "SSRF") o que el puntaje denso sea fuerte, que
            es lo que ocurre con embeddings reales ante una paráfrasis.
            """
            if candidate.dense < config.min_score:
                return False
            if candidate.dense >= config.strong_dense_score:
                return True
            if candidate.coverage >= config.high_coverage:
                return True
            return candidate.coverage >= threshold and candidate.matched >= config.min_matched_terms

        if not any(passes(candidate, config.min_coverage) for candidate in scored):
            return []

        relaxed = config.min_coverage * config.relaxed_factor
        hits: list[SearchHit] = []
        for candidate in scored:
            if not passes(candidate, relaxed):
                continue
            index, dense_score = candidate.index, candidate.dense
            coverage, fusion_score = candidate.coverage, candidate.fusion
            hits.append(
                SearchHit(
                    chunk=self.store.chunks[index],
                    score=round(dense_score, 4),
                    index=index,
                    lexical_score=round(lexical_scores.get(index, 0.0), 4),
                    coverage=round(coverage, 4),
                    fusion_score=round(fusion_score, 6),
                )
            )
            if len(hits) >= k:
                break
        return hits
