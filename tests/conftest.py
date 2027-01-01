"""
Shared pytest fixtures for IncidentForge tests.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure project root and services/api are on the path for all tests
_PROJECT_ROOT = Path(__file__).resolve().parent
_API_ROOT = _PROJECT_ROOT / "services" / "api"
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_API_ROOT))


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """
    Provide a temporary SQLite database for each test.
    Patches the DB_PATH in persistence.database so tests
    don't share state.
    """
    db_file = str(tmp_path / "test.db")
    monkeypatch.setenv("DB_PATH", db_file)
    # Also patch the module-level constant if already imported
    try:
        import app.persistence.database as db_mod
        monkeypatch.setattr(db_mod, "DB_PATH", Path(db_file))
    except ImportError:
        pass
    yield db_file


@pytest.fixture
def provider_env(monkeypatch):
    """
    Configure both LLM providers with fake keys and no model overrides, and
    reset the per-process adapter caches so each test builds its own adapters.
    The keys are not real: tests using this must mock the SDK client.
    """
    from app.api import dependencies as deps

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic-key")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    deps._build_provider_adapter.cache_clear()
    deps.get_provider_registry.cache_clear()
    yield
    deps._build_provider_adapter.cache_clear()
    deps.get_provider_registry.cache_clear()
