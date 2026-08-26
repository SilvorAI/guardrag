"""La recuperación híbrida debe traer contexto dentro de dominio y rechazar afuera."""

from __future__ import annotations

import pytest

from app.rag.embeddings import get_embedder
from app.rag.ingest import build_index
from app.rag.retrieval import HybridRetriever, LexicalIndex, RetrievalConfig


@pytest.fixture()
def retriever(settings):
    store, _ = build_index(settings)
    return HybridRetriever(
        store,
        get_embedder(settings),
        RetrievalConfig(top_k=4, min_score=0.03, min_coverage=0.25),
    )


@pytest.mark.parametrize(
    "query",
    [
        "control de acceso roto",
        "cubo de fichas y codigo 429",
        "inyeccion de prompt indirecta en documentos",
    ],
)
def test_consultas_del_dominio_recuperan_contexto(retriever, query):
    assert retriever.retrieve(query)


@pytest.mark.parametrize(
    "query",
    ["receta de flan con dulce de leche", "quien gano el mundial de 1986", "cultivar tomates"],
)
def test_consultas_fuera_de_dominio_no_recuperan_nada(retriever, query):
    assert retriever.retrieve(query) == []


def test_bm25_prioriza_terminos_raros():
    index = LexicalIndex(
        [
            "el control de acceso se verifica siempre en el servidor",
            "el cubo de fichas repone permisos a ritmo constante",
            "el control de acceso del servidor usa scopes por operacion",
        ]
    )
    scores = index.scores(["fichas"])
    assert max(scores, key=scores.get) == 1


def test_cobertura_es_uno_cuando_todos_los_terminos_estan():
    index = LexicalIndex(["stride es una taxonomia de amenazas"])
    assert index.coverage(["stride", "taxonomia"], 0) == pytest.approx(1.0)
    assert index.coverage(["flan", "reposteria"], 0) == pytest.approx(0.0)


def test_respeta_el_top_k(retriever):
    assert len(retriever.retrieve("inyeccion de prompt indirecta", top_k=1)) == 1
