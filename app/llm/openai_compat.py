"""Cliente para cualquier endpoint compatible con OpenAI /chat/completions.

Sirve para OpenAI, Groq, Together, vLLM, LM Studio y Ollama (``/v1``), lo que
permite cumplir la consigna con un modelo local sin cambiar código.
"""

from __future__ import annotations

import random
import time

import httpx

from app.llm.base import LLMError, LLMResponse, LLMTimeout


class OpenAICompatibleClient:
    provider = "openai"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        max_tokens: int = 800,
        temperature: float | None = 0.2,
        timeout: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.timeout = timeout
        self.max_retries = max_retries

    def complete(self, *, system: str, user: str) -> LLMResponse:
        payload: dict = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature

        headers = {"content-type": "application/json"}
        if self.api_key:
            headers["authorization"] = f"Bearer {self.api_key}"

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    response = client.post(
                        f"{self.base_url}/chat/completions", headers=headers, json=payload
                    )
                if response.status_code in (429, 500, 502, 503, 504):
                    raise LLMError(f"Respuesta transitoria del proveedor: {response.status_code}")
                if response.status_code >= 400:
                    raise LLMError(f"El proveedor devolvió {response.status_code}.")
                data = response.json()
                text = data["choices"][0]["message"]["content"] or ""
                usage = data.get("usage", {})
                return LLMResponse(
                    text=text,
                    model=data.get("model", self.model),
                    input_tokens=int(usage.get("prompt_tokens", 0)),
                    output_tokens=int(usage.get("completion_tokens", 0)),
                )
            except httpx.TimeoutException:
                last_error = LLMTimeout("Timeout al invocar el modelo.")
                _backoff(attempt)
            except (httpx.HTTPError, LLMError, KeyError, IndexError) as exc:
                last_error = exc
                _backoff(attempt)
        raise LLMError(str(last_error) if last_error else "Fallo desconocido del proveedor.")


def _backoff(attempt: int) -> None:
    time.sleep(min(4.0, (2**attempt) * 0.5) + random.uniform(0, 0.25))  # noqa: S311
