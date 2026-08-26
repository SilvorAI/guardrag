"""Proveedor determinístico para tests, CI y demo offline.

No inventa: arma la respuesta a partir de las oraciones del contexto con mayor
solapamiento léxico con la pregunta.  Es un "extractive QA" pobre pero
suficiente para validar el circuito completo (retrieval -> prompt -> parseo ->
guardrails de salida) sin depender de un servicio externo.
"""

from __future__ import annotations

import json
import re

from app.llm.base import LLMResponse
from app.rag.embeddings import index_terms


class FakeLLMClient:
    provider = "fake"

    def __init__(self, model: str = "fake-extractive-v1") -> None:
        self.model = model

    def complete(self, *, system: str, user: str) -> LLMResponse:
        question = ""
        match = re.search(r"<pregunta>\s*(.*?)\s*</pregunta>", user, re.DOTALL)
        if match:
            question = match.group(1)

        blocks = re.findall(
            r'<documento id="(c\d+)"[^>]*seccion="([^"]*)"[^>]*>\s*(.*?)\s*</documento>',
            user,
            re.DOTALL,
        )
        if not blocks:
            payload = {
                "answer": "No encuentro información en el corpus para responder esa consulta.",
                "citations": [],
                "confidence": "low",
            }
            return LLMResponse(json.dumps(payload, ensure_ascii=False), self.model, 0, 0)

        query_terms = set(index_terms(question))
        scored: list[tuple[float, str, str]] = []
        for rank, (chunk_id, heading, body) in enumerate(blocks):
            # Los documentos llegan en orden de relevancia: respetarlo evita que
            # una coincidencia léxica casual en el último fragmento le gane al
            # que el recuperador puso primero.
            rank_weight = 0.75**rank
            # El encabezado de la sección es contexto de todas sus oraciones: un
            # modelo real lo lee en el atributo `seccion`, así que acá también
            # cuenta, con menos peso que la coincidencia en la oración misma.
            heading_terms = set(index_terms(heading))
            heading_overlap = len(query_terms & heading_terms) / (len(query_terms) or 1)
            for sentence in re.split(r"(?<=[.:;])\s+", body):
                sentence = sentence.strip()
                if len(sentence) < 40:
                    continue
                terms = set(index_terms(sentence))
                if not terms:
                    continue
                overlap = len(query_terms & terms) / (len(query_terms) or 1)
                scored.append(((overlap + 0.6 * heading_overlap) * rank_weight, chunk_id, sentence))

        scored.sort(key=lambda item: -item[0])
        selected = [s for s in scored[:3] if s[0] > 0] or scored[:1]
        if not selected:
            answer = "No encuentro información en el corpus para responder esa consulta."
            citations: list[str] = []
        else:
            answer = " ".join(f"{sentence} [{chunk_id}]" for _, chunk_id, sentence in selected)
            citations = sorted({chunk_id for _, chunk_id, _ in selected})

        payload = {
            "answer": answer,
            "citations": citations,
            "confidence": "high" if selected and selected[0][0] > 0.3 else "medium",
        }
        return LLMResponse(
            json.dumps(payload, ensure_ascii=False),
            self.model,
            input_tokens=len(user) // 4,
            output_tokens=len(answer) // 4,
        )
