from __future__ import annotations

from app.config import Settings
from app.llm.anthropic_client import AnthropicClient
from app.llm.base import LLMClient
from app.llm.fake import FakeLLMClient
from app.llm.openai_compat import OpenAICompatibleClient


def get_llm_client(settings: Settings) -> LLMClient:
    if settings.llm_provider == "anthropic":
        return AnthropicClient(
            api_key=settings.llm_api_key.get_secret_value(),
            model=settings.llm_model,
            base_url=settings.llm_base_url or "https://api.anthropic.com",
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    if settings.llm_provider == "openai":
        return OpenAICompatibleClient(
            api_key=settings.llm_api_key.get_secret_value(),
            model=settings.llm_model,
            base_url=settings.llm_base_url or "https://api.openai.com/v1",
            max_tokens=settings.llm_max_tokens,
            temperature=settings.llm_temperature if settings.llm_temperature is not None else 0.2,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    # El proveedor fake no debe hacerse pasar por un modelo real en las respuestas.
    return FakeLLMClient()
