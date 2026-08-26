from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import APIKeyRecord, Settings
from app.security.auth import hash_key

READER_KEY = "grg_test_reader_key_0123456789abcdef"
ADMIN_KEY = "grg_test_admin_key_0123456789abcdef"


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    corpus_dir = tmp_path / "corpus"
    corpus_dir.mkdir()
    fixtures = Path(__file__).parent / "fixtures" / "corpus"
    for file in fixtures.glob("*.md"):
        shutil.copy(file, corpus_dir / file.name)

    return Settings(
        env="test",
        log_level="WARNING",
        llm_provider="fake",
        embedding_provider="hashing",
        embedding_dim=512,
        corpus_dir=str(corpus_dir),
        index_dir=str(tmp_path / "index"),
        chunk_size=600,
        chunk_overlap=100,
        top_k=3,
        min_score=0.05,
        rate_limit_requests=30,
        rate_limit_window_seconds=60,
        rate_limit_burst=8,
        api_keys=[
            APIKeyRecord(id="reader", hash=hash_key(READER_KEY), scopes=["ask:read"]),
            APIKeyRecord(
                id="admin",
                hash=hash_key(ADMIN_KEY),
                scopes=["ask:read", "index:read", "index:write"],
            ),
        ],
    )


@pytest.fixture()
def client(settings: Settings, monkeypatch: pytest.MonkeyPatch):
    from app import config as config_module
    from app.rag.ingest import build_and_save

    build_and_save(settings)
    monkeypatch.setattr(config_module, "get_settings", lambda: settings)

    # Los módulos importan get_settings por nombre: hay que parchear cada uno.
    for module_name in (
        "app.main",
        "app.api.routes_health",
        "app.api.routes_admin",
        "app.security.auth",
    ):
        import importlib

        module = importlib.import_module(module_name)
        if hasattr(module, "get_settings"):
            monkeypatch.setattr(module, "get_settings", lambda: settings)

    from app.main import create_app

    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {"authorization": f"Bearer {READER_KEY}"}


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    return {"authorization": f"Bearer {ADMIN_KEY}"}
