"""Tests for preparing, seeding and loading reference data."""

import json
import shutil
from pathlib import Path

import pytest

from telescore.core.errors import DataFileError
from telescore.core.models import diagram_api_path
from telescore.storage.diagrams import LocalDiagramStore
from telescore.storage.memory import InMemoryStore
from telescore.storage.reference_data import load_reference_data, prepare_reference_data, seed_reference_data
from tests.conftest import FIXTURES

BANK = FIXTURES / "question_bank_clean.json"
BLUEPRINT = FIXTURES / "blueprint.json"
DIAGRAMS = FIXTURES / "diagrams"


def test_prepare_rewrites_diagram_paths() -> None:
    data = prepare_reference_data(BANK, BLUEPRINT, DIAGRAMS)
    with_diagram = [q for q in data.questions if q.has_diagram]
    assert {q.id for q in with_diagram} == set(data.diagram_files) == {"JM2024-27J1-Q03", "JM2025-22J1-Q22"}
    assert all(q.diagram == diagram_api_path(q.id) for q in with_diagram)


def test_prepare_fails_on_missing_diagram(tmp_path: Path) -> None:
    with pytest.raises(DataFileError, match="2 diagram file\\(s\\) missing"):
        prepare_reference_data(BANK, BLUEPRINT, tmp_path)  # empty folder
    shutil.copy(DIAGRAMS / "JM2024-27J1-Q03.png", tmp_path)
    with pytest.raises(DataFileError, match="1 diagram file\\(s\\) missing:\n  JM2025-22J1-Q22"):
        prepare_reference_data(BANK, BLUEPRINT, tmp_path)


def test_prepare_fails_on_bad_record(tmp_path: Path) -> None:
    bank = json.loads(BANK.read_text(encoding="utf-8"))
    bank[0]["type"] = "MSQ"
    (tmp_path / "bank.json").write_text(json.dumps(bank), encoding="utf-8")
    with pytest.raises(DataFileError, match="record 0"):
        prepare_reference_data(tmp_path / "bank.json", BLUEPRINT, DIAGRAMS)


def test_seed_is_idempotent(tmp_path: Path) -> None:
    store, diagrams = InMemoryStore(), LocalDiagramStore(tmp_path)
    data = prepare_reference_data(BANK, BLUEPRINT, DIAGRAMS)
    for _ in range(2):
        report = seed_reference_data(store, diagrams, data)
    assert report.questions_written == len(store.list_questions()) == 150
    assert report.diagrams_uploaded == len(diagrams.list_ids()) == 2
    assert store.get_active_blueprint_id() == "bp-fixture-v1"
    assert report.stale_question_ids == []


def test_seed_reports_and_prunes_stale_questions(tmp_path: Path) -> None:
    store, diagrams = InMemoryStore(), LocalDiagramStore(tmp_path)
    data = prepare_reference_data(BANK, BLUEPRINT, DIAGRAMS)
    seed_reference_data(store, diagrams, data)
    smaller = data.__class__(questions=data.questions[1:], blueprint=data.blueprint, diagram_files=data.diagram_files)
    report = seed_reference_data(store, diagrams, smaller)
    assert report.stale_question_ids == [data.questions[0].id] and not report.pruned
    assert len(store.list_questions()) == 150
    report = seed_reference_data(store, diagrams, smaller, prune=True)
    assert report.pruned and len(store.list_questions()) == 149


def test_load_reference_data(tmp_path: Path) -> None:
    store = InMemoryStore()
    with pytest.raises(DataFileError, match="seed_reference_data"):
        load_reference_data(store)
    seed_reference_data(store, LocalDiagramStore(tmp_path), prepare_reference_data(BANK, BLUEPRINT, DIAGRAMS))
    questions, blueprint = load_reference_data(store)
    assert len(questions) == 150 and blueprint.blueprint_id == "bp-fixture-v1"
