"""Cliente de la Messages API de Anthropic (https://api.anthropic.com/v1/messages)."""

from __future__ import annotations

import random
import time

import httpx

from app.llm.base import LLMError, LLMResponse, LLMTimeout

ANTHROPIC_VERSION = "2023-06-01"


class AnthropicClient:
    provider = "anthropic"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "https://api.anthropic.com",
        max_tokens: int = 800,
        temperature: float | None = None,
        timeout: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise LLMError("Falta APP_LLM_API_KEY para el proveedor anthropic.")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.max_tokens = max_tokens
        # Los modelos más nuevos (p. ej. Sonnet 5) rechazan `temperature` con 400,
        # por eso sólo se envía si se configuró explícitamente.
        self.temperature = temperature
        self.timeout = timeout
        self.max_retries = max_retries

    def complete(self, *, system: str, user: str) -> LLMResponse:
        payload: dict = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(
                        f"{self.base_url}/v1/messages", headers=headers, json=payload
                    )
                if response.status_code in (429, 500, 502, 503, 504):
                    raise LLMError(f"Respuesta transitoria del proveedor: {response.status_code}")
                if response.status_code >= 400:
                    # No propagamos el cuerpo: puede contener eco del prompt.
                    raise LLMError(f"El proveedor devolvió {response.status_code}.")
                data = response.json()
                text = "".join(
                    block.get("text", "")
                    for block in data.get("content", [])
                    if block.get("type") == "text"
                )
                usage = data.get("usage", {})
                return LLMResponse(
                    text=text,
                    model=data.get("model", self.model),
                    input_tokens=int(usage.get("input_tokens", 0)),
                    output_tokens=int(usage.get("output_tokens", 0)),
                )
            except httpx.TimeoutException as exc:
                last_error = LLMTimeout("Timeout al invocar el modelo.")
                _backoff(attempt)
                del exc
            except (httpx.HTTPError, LLMError) as exc:
                last_error = exc
                _backoff(attempt)
        raise LLMError(str(last_error) if last_error else "Fallo desconocido del proveedor.")


def _backoff(attempt: int) -> None:
    time.sleep(min(4.0, (2**attempt) * 0.5) + random.uniform(0, 0.25))  # noqa: S311
