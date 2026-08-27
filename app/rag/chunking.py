"""Segmentación de documentos en fragmentos ("chunks").

Estrategia: partir primero por encabezados Markdown (respeta la semántica del
documento) y después aplicar una ventana deslizante con solapamiento sobre los
bloques que siguen siendo demasiado largos.  El solapamiento evita que una
respuesta quede cortada justo en el límite de dos chunks.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)
# Un salto de linea suelto (no doble) es un corte de formato del archivo fuente,
# no del contenido.
_HARD_WRAP = re.compile(r"(?<!\n)\n(?!\n)")
_SPACES = re.compile(r"[ \t]+")


def unwrap(text: str) -> str:
    """Deshace el ajuste de linea del archivo, conservando los parrafos.

    Los documentos del corpus vienen cortados a ~76 columnas. Sin esto, cada
    fragmento arrastra saltos de linea en medio de las oraciones: aparecen en el
    prompt, en los snippets y en la respuesta final, que sale partida al medio.
    Se colapsan los saltos simples a espacio y se preservan los dobles, que si
    separan parrafos.
    """
    text = _HARD_WRAP.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


@dataclass
class Chunk:
    id: str
    text: str
    source: str
    title: str
    heading: str
    position: int
    checksum: str
    flags: list[str] = field(default_factory=list)

    @property
    def search_text(self) -> str:
        """Texto que se indexa: encabezado + cuerpo.

        El encabezado concentra los términos más discriminantes de la sección
        ("A01 Control de acceso roto") y se perdía al separarlo del cuerpo: una
        consulta por esos mismos términos no recuperaba su propia sección. Se
        indexa junto al cuerpo, pero ``text`` queda limpio para el prompt y
        para el fragmento que se le muestra al usuario.
        """
        return f"{self.heading}. {self.text}" if self.heading else self.text

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "source": self.source,
            "title": self.title,
            "heading": self.heading,
            "position": self.position,
            "checksum": self.checksum,
            "flags": self.flags,
        }

    @staticmethod
    def from_dict(data: dict) -> Chunk:
        return Chunk(**data)


def _split_by_headings(text: str) -> list[tuple[str, str]]:
    matches = list(_HEADING.finditer(text))
    if not matches:
        return [("", text)]
    sections: list[tuple[str, str]] = []
    preamble = text[: matches[0].start()].strip()
    if preamble:
        sections.append(("", preamble))
    for i, match in enumerate(matches):
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            sections.append((match.group(2).strip(), body))
    return sections


def _window(text: str, size: int, overlap: int) -> list[str]:
    """Ventana deslizante que corta en el espacio en blanco más cercano."""
    if len(text) <= size:
        return [text]
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + int(size * 0.6), end)
            if cut > start:
                end = cut
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def chunk_document(
    *, text: str, source: str, title: str, size: int = 900, overlap: int = 150, start_index: int = 0
) -> list[Chunk]:
    chunks: list[Chunk] = []
    counter = start_index
    for heading, body in _split_by_headings(text):
        for raw_piece in _window(body, size, overlap):
            piece = unwrap(raw_piece)
            if len(piece) < 40:  # descartamos ruido
                continue
            checksum = hashlib.sha256(piece.encode("utf-8")).hexdigest()[:16]
            chunks.append(
                Chunk(
                    id=f"c{counter}",
                    text=piece,
                    source=source,
                    title=title,
                    heading=heading,
                    position=counter,
                    checksum=checksum,
                )
            )
            counter += 1
    return chunks
