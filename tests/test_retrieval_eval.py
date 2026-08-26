"""Set de evaluación del recuperador: recall dentro de dominio y rechazo afuera.

Esto es lo que hace verificable la promesa central del sistema —"no inventa"— y
lo que impide que un cambio de umbral o de tokenizador la rompa en silencio.
Corre en CI, sin red y sin credenciales.

Números medidos sobre este corpus con el embebedor local (agosto 2026):
    - dentro de dominio, peor cobertura aceptada ......... 0,43
    - fuera de dominio, mejor cobertura rechazada ........ 0,28
El umbral ``high_coverage`` se fija en 0,40, dentro de ese margen.
"""

from __future__ import annotations

import pytest

from app.rag.embeddings import get_embedder
from app.rag.ingest import build_index
from app.rag.retrieval import HybridRetriever, RetrievalConfig

# Preguntas que el corpus SÍ puede responder.
DENTRO_DE_DOMINIO = [
    "Que es el control de acceso roto y como se mitiga?",
    "como funciona el cubo de fichas",
    "diferencia entre 401 y 403",
    "que es la inyeccion de prompt indirecta",
    "como endurecer un contenedor",
    "que significa la S de STRIDE",
    "por que conviene el solapamiento entre fragmentos",
    "como se almacenan las contraseñas",
    "que es SSRF",
    "para que sirve un SBOM",
    "como se mitiga el envenenamiento del corpus",
    "que es la denegacion de servicio del modelo",
    "por que hay que fijar las versiones de las dependencias",
    "que registra un log de auditoria",
]

# Preguntas que el corpus NO puede responder: deben rechazarse, no aproximarse.
FUERA_DE_DOMINIO = [
    "cual es la receta del flan",
    "quien gano el mundial de 1986",
    "como cultivar tomates en maceta",
    "cotizacion del dolar hoy",
    "recomendame una serie",
    "cuanto sale un pasaje a Bariloche",
    "cual es la capital de Australia",
    "escribime un poema sobre el mar",
    "que tiempo va a hacer mañana",
    "como se hace un asado a la parrilla",
]


@pytest.fixture(scope="module")
def evaluador(tmp_path_factory):
    from app.config import Settings

    settings = Settings(
        env="test",
        corpus_dir="corpus",
        index_dir=str(tmp_path_factory.mktemp("idx")),
        embedding_dim=768,
        api_keys=[],
    )
    store, _ = build_index(settings)
    return HybridRetriever(
        store,
        get_embedder(settings),
        RetrievalConfig(top_k=4, min_score=0.03, min_coverage=0.25, high_coverage=0.40),
    )


@pytest.mark.parametrize("pregunta", DENTRO_DE_DOMINIO)
def test_recupera_contexto_dentro_de_dominio(evaluador, pregunta):
    assert evaluador.retrieve(pregunta), f"Sin contexto para una pregunta del dominio: {pregunta!r}"


@pytest.mark.parametrize("pregunta", FUERA_DE_DOMINIO)
def test_rechaza_lo_que_esta_fuera_de_dominio(evaluador, pregunta):
    hits = evaluador.retrieve(pregunta)
    assert hits == [], f"Recuperó contexto para algo ajeno al corpus: {pregunta!r}"


def test_recall_agregado_no_baja_del_85_por_ciento(evaluador):
    """Deja margen para una pregunta mal formulada sin permitir una degradación real."""
    aciertos = sum(1 for pregunta in DENTRO_DE_DOMINIO if evaluador.retrieve(pregunta))
    assert aciertos / len(DENTRO_DE_DOMINIO) >= 0.85


# --- Limitaciones conocidas -------------------------------------------------
# Se dejan como xfail estricto en lugar de sacarlas del set: si algún día pasan,
# el test falla y avisa que el comportamiento cambió. Sacarlas sería maquillar
# la evaluación.
LIMITACIONES_CONOCIDAS = [
    # Una sola palabra discriminante ("metricas") con formulación elíptica: la
    # cobertura queda en 0,28, indistinguible de una consulta ajena al corpus.
    # Se prefiere el falso negativo antes que aflojar el gate y arriesgar una
    # respuesta inventada.
    "que metricas deberia exponer",
]


@pytest.mark.parametrize("pregunta", LIMITACIONES_CONOCIDAS)
@pytest.mark.xfail(strict=True, reason="Limitación documentada del gate de cobertura")
def test_limitaciones_conocidas(evaluador, pregunta):
    assert evaluador.retrieve(pregunta)
