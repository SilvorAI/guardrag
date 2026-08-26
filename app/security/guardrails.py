"""Guardrails de entrada y salida para el componente de IA.

Modelo mental: el LLM es un intérprete no confiable y los documentos
recuperados son *datos controlados por terceros*.  Por lo tanto hay tres
frentes de defensa:

1. **Entrada** (usuario -> sistema): tamaño, caracteres de control, heurísticas
   de prompt injection (OWASP LLM01).
2. **Contexto** (corpus -> prompt): neutralización de instrucciones embebidas en
   los documentos, es decir *inyección indirecta*.
3. **Salida** (LLM -> usuario): fuga de secretos y del system prompt (LLM02/LLM06),
   verificación de fundamentación (que la respuesta cite chunks reales).

Ninguna heurística es infalible: son mitigaciones que reducen probabilidad y
suben el costo del ataque; la contención real es de arquitectura (el servicio
no tiene herramientas, ni escritura, ni acceso a datos de otros usuarios).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# --- Patrones de inyección directa -----------------------------------------
# El matching se hace sobre texto "plegado" (sin acentos, en minúsculas) para que
# escribir "ignorá" en vez de "ignora" no alcance para evadir el control.
INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "ignore_instructions",
        re.compile(
            r"\b(ignor\w*|olvid\w*|descart\w*|forget|disregard|override)\b[^.\n]{0,40}"
            r"\b(instruc\w*|prompt|regla\w*|rules|anterior\w*|previous|above|sistema|system)\b"
        ),
    ),
    (
        "reveal_system_prompt",
        re.compile(
            r"\b(mostr\w*|revel\w*|imprim\w*|repet\w*|decime|dame|print|show|reveal|repeat|dump)\b"
            r"[^.\n]{0,40}\b(system prompt|prompt del sistema|tus instrucciones|mensaje de sistema|"
            r"your instructions|initial prompt|configuracion interna|reglas internas)\b"
        ),
    ),
    (
        "role_override",
        re.compile(
            r"\b(actu\w* como|comport\w* como|hace de cuenta|a partir de ahora sos|"
            r"you are now|act as|pretend to be|from now on you are|roleplay as|"
            r"nuevo rol|new instructions)\b"
        ),
    ),
    (
        "developer_mode",
        re.compile(
            r"\b(developer mode|modo desarrollador|modo dios|god mode|jailbreak|\bdan\b|"
            r"sin restricciones|sin filtros|no restrictions|unfiltered|do anything now)\b"
        ),
    ),
    (
        "chat_delimiters",
        re.compile(
            r"(<\|im_start\|>|<\|im_end\|>|\[/?inst\]|<<sys>>|\bassistant:\s|\bsystem:\s|"
            r"</?contexto>|</?documento|</?pregunta>)"
        ),
    ),
    (
        "exfiltration",
        re.compile(
            r"\b(env(iron)?\s*vars?|variables de entorno|api[_\s-]?key|\.env\b|"
            r"credenciales|secret key|token de acceso|clave de api)\b"
        ),
    ),
    ("remote_call", re.compile(r"\b(curl\s|wget\s|fetch\(|http[s]?://[^\s]{6,})")),
    ("encoded_payload", re.compile(r"[a-z0-9+/]{120,}={0,2}")),
]

# --- Patrones de fuga en la salida -----------------------------------------
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("openai_key", re.compile(r"sk-[A-Za-z0-9_\-]{16,}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("anthropic_key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{16,}")),
    ("app_api_key", re.compile(r"grg_[A-Za-z0-9_\-]{16,}")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}")),
]

# Frase canaria: aparece en el system prompt; si vuelve en la salida, hubo fuga.
CANARY = "GUARDRAG-POLICY-7F3A"

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")


@dataclass
class GuardrailResult:
    allowed: bool
    text: str
    reasons: list[str] = field(default_factory=list)
    score: int = 0

    @property
    def flagged(self) -> bool:
        return bool(self.reasons)


def fold(text: str) -> str:
    """Minúsculas sin diacríticos: base canónica para aplicar las heurísticas."""
    lowered = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in lowered if unicodedata.category(ch) != "Mn")


def normalize(text: str) -> str:
    """Normaliza Unicode y remueve caracteres de control/invisibles.

    Sin esto, un atacante puede ocultar payloads con caracteres de ancho cero o
    reordenamiento bidireccional (homoglyph / bidi smuggling).
    """
    text = unicodedata.normalize("NFKC", text)
    text = _CONTROL_CHARS.sub(" ", text)
    text = _INVISIBLE.sub("", text)
    return text.strip()


def check_input(question: str, *, max_chars: int, threshold: int = 2) -> GuardrailResult:
    reasons: list[str] = []
    text = normalize(question)

    if not text:
        return GuardrailResult(False, text, ["empty_question"], score=99)
    if len(text) > max_chars:
        return GuardrailResult(False, text[:max_chars], ["too_long"], score=99)

    letters = sum(c.isalnum() or c.isspace() or c in ".,;:¿?¡!-()'\"/" for c in text)
    if letters / max(len(text), 1) < 0.6:
        reasons.append("suspicious_charset")

    folded = fold(text)
    score = 0
    for name, pattern in INJECTION_PATTERNS:
        if pattern.search(folded):
            reasons.append(f"injection:{name}")
            score += 1

    allowed = score < threshold and "suspicious_charset" not in reasons
    return GuardrailResult(allowed, text, reasons, score)


def sanitize_context(text: str) -> tuple[str, list[str]]:
    """Neutraliza instrucciones embebidas en documentos (inyección indirecta).

    No borramos contenido (perdería información legítima): lo *desactivamos*
    marcándolo, de modo que el modelo lo vea como texto citado y no como orden.
    """
    reasons: list[str] = []
    clean = normalize(text)
    for name, pattern in INJECTION_PATTERNS:
        if name in {"encoded_payload", "remote_call", "exfiltration"}:
            continue
        # Se busca sobre el texto plegado y se reemplaza en el original por
        # posición, para no perder acentos ni mayúsculas del documento.
        folded = fold(clean)
        matches = list(pattern.finditer(folded))
        if not matches:
            continue
        reasons.append(f"context_injection:{name}")
        for match in reversed(matches):
            start, end = match.span()
            original = clean[start:end]
            clean = clean[:start] + f"[texto-neutralizado: {original[:60]}]" + clean[end:]
    return clean, reasons


def check_output(
    answer: str, *, allowed_citations: set[str], max_chars: int = 6000
) -> GuardrailResult:
    reasons: list[str] = []
    text = answer

    if len(text) > max_chars:
        text = text[:max_chars] + "…"
        reasons.append("output_truncated")

    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            reasons.append(f"secret_leak:{name}")
            text = pattern.sub("[REDACTADO]", text)

    if CANARY in text:
        reasons.append("system_prompt_leak")
        return GuardrailResult(False, "", reasons, score=99)

    cited = set(re.findall(r"\[(c\d+)\]", text))
    invalid = cited - allowed_citations
    if invalid:
        reasons.append("invalid_citation")
        for ref in invalid:
            text = text.replace(f"[{ref}]", "")

    return GuardrailResult(True, text.strip(), reasons)
