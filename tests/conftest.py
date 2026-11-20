"""Shared pytest fixtures: the synthetic bank and blueprint, settings, a store and an API client."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from telescore.api.app import create_app
from telescore.core.config import DiagramBackend, Settings, StoreBackend, load_settings
from telescore.core.models import Blueprint, Question, QuestionType
from telescore.storage.data_files import load_blueprint, load_question_bank
from telescore.storage.diagrams import LocalDiagramStore
from telescore.storage.memory import InMemoryStore
from tests.fakes import FakeGemini

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def bank() -> list[Question]:
    """The 150-question synthetic bank."""
    return load_question_bank(FIXTURES / "question_bank_clean.json")


@pytest.fixture(scope="session")
def blueprint() -> Blueprint:
    """The 20-chapter synthetic blueprint."""
    return load_blueprint(FIXTURES / "blueprint.json")


@pytest.fixture
def settings() -> Settings:
    """Settings pointing at the fixtures, in-memory store, fake API key."""
    return replace(
        load_settings(),
        gemini_api_key="test-key-not-real",
        question_bank_path=FIXTURES / "question_bank_clean.json",
        blueprint_path=FIXTURES / "blueprint.json",
        diagrams_dir=FIXTURES / "diagrams",
        store_backend=StoreBackend.MEMORY,
        diagram_backend=DiagramBackend.LOCAL,
        web_dir=FIXTURES / "no-web-build",  # API-only; tests/api/test_web.py builds its own
    )


@pytest.fixture
def store() -> InMemoryStore:
    """A fresh in-memory store."""
    return InMemoryStore()


@pytest.fixture
def gemini() -> FakeGemini:
    """A fake Gemini that returns a number-free report for every call."""
    return FakeGemini()


@pytest.fixture
def client(settings: Settings, store: InMemoryStore, gemini: FakeGemini) -> Iterator[TestClient]:
    """An API client over the fixtures, a fresh store and a fake Gemini."""
    app = create_app(
        settings=settings, store=store, diagrams=LocalDiagramStore(settings.diagrams_dir), gemini=gemini
    )
    with TestClient(app) as test_client:
        yield test_client


def make_question(
    qid: str,
    unit_id: str,
    pattern: str,
    question_type: QuestionType = QuestionType.MCQ,
    paper: str = "2024_27_Jan_Shift_1",
) -> Question:
    """Build a minimal valid question for tests that need a hand-made bank."""
    is_mcq = question_type is QuestionType.MCQ
    return Question(
        id=qid,
        paper=paper,
        number=1,
        type=question_type,
        text=f"[test] {qid}",
        options=["a", "b", "c", "d"] if is_mcq else [],
        answer="1" if is_mcq else "42",
        unit_id=unit_id,
        chapter="test chapter",
        subtopic="test subtopic",
        pattern=pattern,
        has_diagram=False,
        diagram=None,
    )
