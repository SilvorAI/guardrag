"""Contrato común para proveedores de LLM (patrón Strategy).

Permite cambiar de proveedor por configuración sin tocar el pipeline y, sobre
todo, correr tests y CI sin credenciales ni red (proveedor ``fake``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class LLMResponse:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class LLMError(RuntimeError):
    """Error irrecuperable del proveedor."""


class LLMTimeout(LLMError):
    pass


class LLMClient(Protocol):
    provider: str
    model: str

    def complete(self, *, system: str, user: str) -> LLMResponse: ...
