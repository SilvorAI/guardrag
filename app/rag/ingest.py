"""Ingesta del corpus: leer -> sanitizar -> chunkear -> embeber -> persistir."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.logging_config import get_logger
from app.rag.chunking import chunk_document
from app.rag.embeddings import get_embedder
from app.rag.store import VectorStore
from app.security.guardrails import sanitize_context

logger = get_logger(__name__)

ALLOWED_SUFFIXES = {".md", ".txt", ".markdown"}
MAX_FILE_BYTES = 2 * 1024 * 1024


@dataclass
class IngestReport:
    documents: int
    chunks: int
    flagged_chunks: int
    skipped: list[str]
    embedder_id: str


def _read_documents(corpus_dir: Path) -> list[tuple[Path, str]]:
    documents: list[tuple[Path, str]] = []
    root = corpus_dir.resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        # Path traversal / symlink escape: el archivo real debe seguir bajo root.
        if not path.resolve().is_relative_to(root):
            logger.warning("ingest.skip_outside_root", extra={"path": str(path)})
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            logger.warning("ingest.skip_too_large", extra={"path": str(path)})
            continue
        documents.append((path, path.read_text(encoding="utf-8", errors="replace")))
    return documents


def build_index(settings: Settings) -> tuple[VectorStore, IngestReport]:
    corpus_dir = Path(settings.corpus_dir)
    if not corpus_dir.exists():
        raise FileNotFoundError(f"No existe el directorio de corpus: {corpus_dir}")

    embedder = get_embedder(settings)
    store = VectorStore(embedder_id=settings.embedder_id(), dim=settings.embedding_dim)

    root = corpus_dir.resolve()
    documents = _read_documents(corpus_dir)
    skipped: list[str] = []
    all_chunks = []
    flagged = 0
    counter = 0

    for path, raw in documents:
        clean, reasons = sanitize_context(raw)
        if reasons:
            logger.warning(
                "ingest.context_sanitized",
                extra={"path": str(path), "reasons": reasons},
            )
        title = path.stem.replace("-", " ").replace("_", " ").title()
        chunks = chunk_document(
            text=clean,
            source=str(path.relative_to(root)),
            title=title,
            size=settings.chunk_size,
            overlap=settings.chunk_overlap,
            start_index=counter,
        )
        if not chunks:
            skipped.append(str(path))
            continue
        for chunk in chunks:
            if reasons:
                chunk.flags = sorted(set(reasons))
                flagged += 1
        counter += len(chunks)
        all_chunks.extend(chunks)

    vectors = embedder.embed([chunk.search_text for chunk in all_chunks])
    store.add(all_chunks, vectors)

    report = IngestReport(
        documents=len(documents),
        chunks=len(all_chunks),
        flagged_chunks=flagged,
        skipped=skipped,
        embedder_id=store.embedder_id,
    )
    logger.info("ingest.completed", extra={"event": "ingest.completed", **report.__dict__})
    return store, report


def build_and_save(settings: Settings) -> IngestReport:
    store, report = build_index(settings)
    store.save(settings.index_dir)
    return report
