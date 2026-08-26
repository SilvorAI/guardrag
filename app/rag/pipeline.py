"""Orquestación del flujo RAG con controles de seguridad en cada paso."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from app.config import Settings
from app.errors import GuardrailBlocked, IndexNotReady, UpstreamLLMError
from app.llm.base import LLMClient, LLMError
from app.logging_config import get_logger
from app.metrics import (
    guardrail_blocks_total,
    llm_latency_seconds,
    llm_requests_total,
    llm_tokens_total,
    retrieval_total,
)
from app.rag.prompts import NO_CONTEXT_ANSWER, SYSTEM_PROMPT, build_user_prompt
from app.rag.retrieval import HybridRetriever
from app.rag.store import SearchHit
from app.security.guardrails import check_input, check_output

logger = get_logger(__name__)


@dataclass
class Citation:
    chunk_id: str
    source: str
    title: str
    heading: str
    score: float
    snippet: str


@dataclass
class AnswerResult:
    answer: str
    citations: list[Citation]
    grounded: bool
    confidence: str
    model: str
    provider: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    guardrail_flags: list[str] = field(default_factory=list)


class RagPipeline:
    def __init__(
        self,
        *,
        settings: Settings,
        retriever: HybridRetriever | None,
        llm: LLMClient,
    ) -> None:
        self.settings = settings
        self.retriever = retriever
        self.llm = llm

    @property
    def store(self):
        return self.retriever.store if self.retriever else None

    # --- Recuperación ------------------------------------------------------
    def retrieve(self, question: str, top_k: int | None = None) -> list[SearchHit]:
        if self.retriever is None or len(self.retriever.store) == 0:
            raise IndexNotReady()
        return self.retriever.retrieve(question, top_k=top_k)

    # --- Flujo completo ----------------------------------------------------
    def answer(self, question: str, top_k: int | None = None) -> AnswerResult:
        started = time.perf_counter()

        # 1) Guardrail de entrada -------------------------------------------
        verdict = check_input(
            question,
            max_chars=self.settings.max_question_chars,
            threshold=self.settings.injection_threshold,
        )
        if not verdict.allowed:
            for reason in verdict.reasons:
                guardrail_blocks_total.labels(stage="input", rule=reason).inc()
            logger.warning(
                "guardrail.input_blocked",
                extra={"event": "guardrail.input_blocked", "reasons": verdict.reasons},
            )
            raise GuardrailBlocked(verdict.reasons)
        if verdict.flagged:
            logger.info(
                "guardrail.input_flagged",
                extra={"event": "guardrail.input_flagged", "reasons": verdict.reasons},
            )

        clean_question = verdict.text

        # 2) Retrieval -------------------------------------------------------
        hits = self.retrieve(clean_question, top_k=top_k)
        if not hits:
            retrieval_total.labels(grounded="false").inc()
            return AnswerResult(
                answer=NO_CONTEXT_ANSWER,
                citations=[],
                grounded=False,
                confidence="low",
                model=self.llm.model,
                provider=self.llm.provider,
                latency_ms=int((time.perf_counter() - started) * 1000),
                guardrail_flags=verdict.reasons,
            )
        retrieval_total.labels(grounded="true").inc()

        # 3) Generación ------------------------------------------------------
        user_prompt = build_user_prompt(clean_question, hits)
        llm_started = time.perf_counter()
        try:
            response = self.llm.complete(system=SYSTEM_PROMPT, user=user_prompt)
        except LLMError as exc:
            llm_requests_total.labels(
                provider=self.llm.provider, model=self.llm.model, outcome="error"
            ).inc()
            logger.error("llm.error", extra={"event": "llm.error", "error": str(exc)})
            raise UpstreamLLMError(str(exc)) from exc

        llm_latency_seconds.labels(provider=self.llm.provider).observe(
            time.perf_counter() - llm_started
        )
        llm_requests_total.labels(
            provider=self.llm.provider, model=self.llm.model, outcome="ok"
        ).inc()
        llm_tokens_total.labels(provider=self.llm.provider, kind="input").inc(response.input_tokens)
        llm_tokens_total.labels(provider=self.llm.provider, kind="output").inc(
            response.output_tokens
        )

        parsed = _parse_model_output(response.text)

        # 4) Guardrail de salida ---------------------------------------------
        allowed_ids = {hit.chunk.id for hit in hits}
        out = check_output(parsed["answer"], allowed_citations=allowed_ids)
        for reason in out.reasons:
            guardrail_blocks_total.labels(stage="output", rule=reason).inc()
        if not out.allowed:
            logger.error(
                "guardrail.output_blocked",
                extra={"event": "guardrail.output_blocked", "reasons": out.reasons},
            )
            raise GuardrailBlocked(out.reasons, "La respuesta del modelo violó las políticas.")

        # 5) Verificación de fundamentación -----------------------------------
        cited_ids = [cid for cid in parsed["citations"] if cid in allowed_ids]
        cited_ids += [cid for cid in re.findall(r"\[(c\d+)\]", out.text) if cid in allowed_ids]
        cited_ids = sorted(set(cited_ids))
        grounded = bool(cited_ids)
        if not grounded:
            logger.info("rag.ungrounded_answer", extra={"event": "rag.ungrounded_answer"})

        by_id = {hit.chunk.id: hit for hit in hits}
        citations = [
            Citation(
                chunk_id=cid,
                source=by_id[cid].chunk.source,
                title=by_id[cid].chunk.title,
                heading=by_id[cid].chunk.heading,
                score=round(by_id[cid].score, 4),
                snippet=by_id[cid].chunk.text[:280],
            )
            for cid in cited_ids
        ]

        return AnswerResult(
            answer=out.text,
            citations=citations,
            grounded=grounded,
            confidence=parsed["confidence"],
            model=response.model,
            provider=self.llm.provider,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            guardrail_flags=sorted(set(verdict.reasons + out.reasons)),
        )


def _parse_model_output(raw: str) -> dict:
    """Parsea la salida del modelo de forma tolerante pero sin ejecutar nada.

    Si el modelo no respeta el contrato JSON, degradamos a texto plano en lugar
    de fallar: la disponibilidad no debe depender de la obediencia del LLM.
    """
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text).strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "answer" in data:
            citations = data.get("citations") or []
            if not isinstance(citations, list):
                citations = []
            confidence = str(data.get("confidence", "medium")).lower()
            if confidence not in {"high", "medium", "low"}:
                confidence = "medium"
            return {
                "answer": str(data["answer"]),
                "citations": [str(c) for c in citations][:10],
                "confidence": confidence,
            }
    except json.JSONDecodeError:
        pass
    return {"answer": text, "citations": [], "confidence": "low"}
