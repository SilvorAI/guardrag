from app.rag.chunking import chunk_document


def test_chunks_respetan_encabezados():
    text = "# Uno\n" + "alfa " * 60 + "\n\n# Dos\n" + "beta " * 60
    chunks = chunk_document(text=text, source="s.md", title="S", size=400, overlap=50)
    headings = {c.heading for c in chunks}
    assert headings == {"Uno", "Dos"}


def test_ventana_con_solapamiento_no_pierde_texto():
    text = "# H\n" + " ".join(f"palabra{i}" for i in range(400))
    chunks = chunk_document(text=text, source="s.md", title="S", size=500, overlap=100)
    assert len(chunks) > 1
    assert all(len(c.text) <= 520 for c in chunks)
    assert "palabra399" in chunks[-1].text


def test_ids_son_unicos_y_secuenciales():
    text = "# H\n" + " ".join(f"w{i}" for i in range(300))
    chunks = chunk_document(text=text, source="s.md", title="S", size=200, overlap=20)
    ids = [c.id for c in chunks]
    assert len(ids) == len(set(ids))
    assert ids[0] == "c0"


def test_descarta_fragmentos_ruido():
    chunks = chunk_document(text="# H\ncorto", source="s.md", title="S")
    assert chunks == []
