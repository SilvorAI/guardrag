import numpy as np
import pytest

from app.rag.chunking import Chunk
from app.rag.embeddings import HashingEmbedder
from app.rag.store import IndexMismatchError, VectorStore


def _chunk(cid: str, text: str) -> Chunk:
    return Chunk(id=cid, text=text, source="s.md", title="S", heading="H", position=0, checksum="x")


def test_embedding_es_determinista_y_normalizado():
    embedder = HashingEmbedder(dim=256)
    a = embedder.embed(["control de acceso roto"])[0]
    b = embedder.embed(["control de acceso roto"])[0]
    assert np.allclose(a, b)
    assert pytest.approx(float(np.linalg.norm(a)), abs=1e-5) == 1.0


def test_similitud_ordena_por_relevancia():
    embedder = HashingEmbedder(dim=512)
    store = VectorStore(embedder_id="test", dim=512)
    textos = [
        "el cubo de fichas repone permisos a ritmo constante y tolera rafagas",
        "las imagenes minimas reducen la superficie de ataque del contenedor",
    ]
    store.add([_chunk("c0", textos[0]), _chunk("c1", textos[1])], embedder.embed(textos))
    hits = store.search(embedder.embed(["como funciona el cubo de fichas"])[0], top_k=2)
    assert hits[0].chunk.id == "c0"
    assert hits[0].score > hits[1].score


def test_umbral_descarta_resultados_irrelevantes():
    embedder = HashingEmbedder(dim=512)
    store = VectorStore(embedder_id="test", dim=512)
    store.add(
        [_chunk("c0", "hardening de contenedores y usuarios sin privilegios")],
        embedder.embed(["hardening de contenedores y usuarios sin privilegios"]),
    )
    assert (
        store.search(
            embedder.embed(["receta de flan con dulce de leche"])[0], top_k=3, min_score=0.5
        )
        == []
    )


def test_persistencia_roundtrip(tmp_path):
    embedder = HashingEmbedder(dim=128)
    store = VectorStore(embedder_id="hashing:v1:128", dim=128)
    store.add(
        [_chunk("c0", "texto de prueba para el indice vectorial")],
        embedder.embed(["texto de prueba para el indice vectorial"]),
    )
    store.save(tmp_path / "idx")
    loaded = VectorStore.load(tmp_path / "idx", expected_embedder_id="hashing:v1:128")
    assert len(loaded) == 1
    assert loaded.chunks[0].text == store.chunks[0].text


def test_indice_de_otro_espacio_vectorial_es_rechazado(tmp_path):
    store = VectorStore(embedder_id="hashing:v1:128", dim=128)
    store.add([_chunk("c0", "x" * 60)], np.zeros((1, 128), dtype="float32"))
    store.save(tmp_path / "idx")
    with pytest.raises(IndexMismatchError):
        VectorStore.load(tmp_path / "idx", expected_embedder_id="openai:text-embedding-3:1536")
