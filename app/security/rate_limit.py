"""Rate limiting con algoritmo token bucket.

Se limita por *principal* cuando la request está autenticada y por IP cuando no
lo está (así un atacante sin credenciales no consume la cuota de un cliente
legítimo).  El estado vive en memoria del proceso: alcanza para una instancia
única, que es el alcance del TP.  Para varias réplicas hay que mover el estado
a Redis (ver docs/architecture.md, ADR-006).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass
class Decision:
    allowed: bool
    remaining: int
    retry_after: int
    limit: int
    reset: int


class TokenBucketLimiter:
    def __init__(self, requests: int, window_seconds: int, burst: int) -> None:
        if requests <= 0 or window_seconds <= 0 or burst <= 0:
            raise ValueError("Los parámetros de rate limit deben ser positivos.")
        self.capacity = burst
        self.refill_rate = requests / window_seconds  # tokens por segundo
        self.window = window_seconds
        self.limit = requests
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def _now(self) -> float:
        return time.monotonic()

    def check(self, subject: str, cost: float = 1.0) -> Decision:
        now = self._now()
        with self._lock:
            tokens, last_seen = self._buckets.get(subject, (float(self.capacity), now))
            tokens = min(self.capacity, tokens + (now - last_seen) * self.refill_rate)
            if tokens >= cost:
                tokens -= cost
                self._buckets[subject] = (tokens, now)
                return Decision(
                    allowed=True,
                    remaining=int(tokens),
                    retry_after=0,
                    limit=self.limit,
                    reset=int(self.window),
                )
            self._buckets[subject] = (tokens, now)
            deficit = cost - tokens
            retry_after = max(1, int(deficit / self.refill_rate) + 1)
            return Decision(
                allowed=False,
                remaining=0,
                retry_after=retry_after,
                limit=self.limit,
                reset=retry_after,
            )

    def prune(self, max_idle_seconds: float = 3600.0) -> int:
        """Evita crecimiento ilimitado del diccionario (DoS por memoria)."""
        now = self._now()
        with self._lock:
            stale = [k for k, (_, last) in self._buckets.items() if now - last > max_idle_seconds]
            for key in stale:
                del self._buckets[key]
            return len(stale)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
