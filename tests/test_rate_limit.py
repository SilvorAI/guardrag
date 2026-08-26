import pytest

from app.security.rate_limit import TokenBucketLimiter


def test_permite_hasta_la_capacidad_y_luego_rechaza():
    limiter = TokenBucketLimiter(requests=60, window_seconds=60, burst=3)
    assert [limiter.check("k").allowed for _ in range(3)] == [True, True, True]
    decision = limiter.check("k")
    assert decision.allowed is False
    assert decision.retry_after >= 1


def test_los_sujetos_son_independientes():
    limiter = TokenBucketLimiter(requests=60, window_seconds=60, burst=1)
    assert limiter.check("a").allowed is True
    assert limiter.check("b").allowed is True
    assert limiter.check("a").allowed is False


def test_repone_fichas_con_el_tiempo(monkeypatch):
    limiter = TokenBucketLimiter(requests=60, window_seconds=60, burst=1)
    reloj = {"t": 1000.0}
    monkeypatch.setattr(limiter, "_now", lambda: reloj["t"])
    assert limiter.check("k").allowed is True
    assert limiter.check("k").allowed is False
    reloj["t"] += 2.0  # 1 ficha por segundo
    assert limiter.check("k").allowed is True


def test_prune_libera_memoria(monkeypatch):
    limiter = TokenBucketLimiter(requests=10, window_seconds=10, burst=2)
    reloj = {"t": 0.0}
    monkeypatch.setattr(limiter, "_now", lambda: reloj["t"])
    limiter.check("viejo")
    reloj["t"] += 7200
    assert limiter.prune(max_idle_seconds=3600) == 1


def test_parametros_invalidos():
    with pytest.raises(ValueError):
        TokenBucketLimiter(requests=0, window_seconds=60, burst=1)
