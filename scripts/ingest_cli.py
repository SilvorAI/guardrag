"""Construye el índice vectorial desde la línea de comandos.

Uso:
    python -m scripts.ingest_cli --corpus corpus --index data/index
"""

from __future__ import annotations

import argparse

from app.config import get_settings
from app.logging_config import configure_logging
from app.rag.ingest import build_and_save


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingesta del corpus de GuardRAG.")
    parser.add_argument("--corpus", default=None)
    parser.add_argument("--index", default=None)
    args = parser.parse_args()

    settings = get_settings()
    if args.corpus:
        settings.corpus_dir = args.corpus
    if args.index:
        settings.index_dir = args.index

    configure_logging(settings.log_level)
    report = build_and_save(settings)
    print(
        f"Documentos: {report.documents} | Fragmentos: {report.chunks} | "
        f"Marcados: {report.flagged_chunks} | Embedder: {report.embedder_id}"
    )
    if report.skipped:
        print(f"Omitidos: {', '.join(report.skipped)}")


if __name__ == "__main__":
    main()
