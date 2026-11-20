"""Tests that the data file loaders fail loudly on bad input."""

import json
from pathlib import Path
from typing import Any

import pytest

from telescore.core.errors import DataFileError
from telescore.storage.data_files import load_blueprint, load_question_bank
from tests.conftest import FIXTURES


def _write(tmp_path: Path, data: Any, name: str = "data.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _bank() -> list[dict[str, Any]]:
    return json.loads((FIXTURES / "question_bank_clean.json").read_text(encoding="utf-8"))


def test_fixture_files_load() -> None:
    assert len(load_question_bank(FIXTURES / "question_bank_clean.json")) == 150
    assert len(load_blueprint(FIXTURES / "blueprint.json").chapters) == 20


def test_bad_records_are_all_reported(tmp_path: Path) -> None:
    bank = _bank()
    bank[3]["unit_id"] = "U42"
    bank[7]["answer"] = "9"
    with pytest.raises(DataFileError) as err:
        load_question_bank(_write(tmp_path, bank))
    message = str(err.value)
    assert "2 bad record(s) of 150" in message
    assert f"record 3 ({bank[3]['id']})" in message and "unit_id" in message
    assert f"record 7 ({bank[7]['id']})" in message


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    bank = _bank()
    bank[1]["id"] = bank[0]["id"]
    with pytest.raises(DataFileError, match="duplicate id"):
        load_question_bank(_write(tmp_path, bank))


def test_missing_file_and_bad_json(tmp_path: Path) -> None:
    with pytest.raises(DataFileError, match="not found"):
        load_question_bank(tmp_path / "nope.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(DataFileError, match="invalid JSON"):
        load_blueprint(bad)


def test_wrong_shapes_rejected(tmp_path: Path) -> None:
    with pytest.raises(DataFileError, match="expected a JSON list"):
        load_question_bank(_write(tmp_path, {"questions": []}))
    with pytest.raises(DataFileError, match="empty"):
        load_question_bank(_write(tmp_path, []))


def test_invalid_blueprint_names_field(tmp_path: Path) -> None:
    data = json.loads((FIXTURES / "blueprint.json").read_text(encoding="utf-8"))
    data["chapters"][0]["p_appears"] = 1.5
    with pytest.raises(DataFileError, match="chapters.0.p_appears"):
        load_blueprint(_write(tmp_path, data))
