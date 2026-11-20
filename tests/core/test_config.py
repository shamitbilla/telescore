"""Tests for reading settings from env vars."""

from pathlib import Path

import pytest

from telescore.core.config import GeminiBackend, StoreBackend, load_settings

VARS = ["GEMINI_BACKEND", "GEMINI_MODEL", "TELESCORE_STORE", "TELESCORE_DATA_DIR", "TELESCORE_BLUEPRINT"]


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in VARS:
        monkeypatch.delenv(name, raising=False)
    s = load_settings()
    assert s.gemini_backend is GeminiBackend.API_KEY
    assert s.gemini_model == "gemini-3.5-flash-lite"
    assert s.store_backend is StoreBackend.MEMORY
    assert s.blueprint_path == Path("data/blueprint.json")


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_BACKEND", "vertex")
    monkeypatch.setenv("TELESCORE_STORE", "firestore")
    monkeypatch.setenv("TELESCORE_DATA_DIR", "/srv/data")
    s = load_settings()
    assert s.gemini_backend is GeminiBackend.VERTEX
    assert s.store_backend is StoreBackend.FIRESTORE
    assert s.question_bank_path == Path("/srv/data/question_bank_clean.json")


def test_bad_backend_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_BACKEND", "openai")
    with pytest.raises(ValueError):
        load_settings()
