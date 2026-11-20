"""Tests for domain model validation."""

from typing import Any

import pytest
from pydantic import ValidationError

from telescore.core.models import Blueprint, Question


def _mcq(**overrides: Any) -> dict[str, Any]:
    record = {
        "id": "JM2024-27J1-Q04",
        "paper": "2024_27_Jan_Shift_1",
        "number": 4,
        "type": "MCQ",
        "text": "A block of mass $m$ ...",
        "options": ["$1$", "$2$", "$3$", "$4$"],
        "answer": "4",
        "unit_id": "U4",
        "chapter": "Work, Energy and Power",
        "subtopic": "Work-energy theorem",
        "pattern": "Variable force work",
        "has_diagram": False,
        "diagram": None,
    }
    return record | overrides


def test_valid_mcq_and_num() -> None:
    assert Question.model_validate(_mcq()).answer == "4"
    num = Question.model_validate(_mcq(type="NUM", options=[], answer="12.5"))
    assert num.options == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"unit_id": "U21"},
        {"options": ["a", "b", "c"]},
        {"options": ["a", "b", "c", " "]},
        {"answer": "5"},
        {"answer": "B"},
        {"type": "NUM", "options": [], "answer": "abc"},
        {"type": "NUM", "options": ["a", "b", "c", "d"], "answer": "3"},
        {"has_diagram": True, "diagram": None},
        {"has_diagram": False, "diagram": "diagrams/x.png"},
        {"has_diagram": True, "diagram": "images/x.png"},
        {"has_diagram": True, "diagram": "/api/diagrams/SOME-OTHER-ID"},
        {"type": "MSQ"},
        {"text": ""},
        {"extra_field": 1},
    ],
)
def test_invalid_question_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Question.model_validate(_mcq(**overrides))


def test_diagram_source_and_api_paths_accepted() -> None:
    assert Question.model_validate(_mcq(has_diagram=True, diagram="diagrams/JM2024-27J1-Q04.png")).has_diagram
    assert Question.model_validate(_mcq(has_diagram=True, diagram="/api/diagrams/JM2024-27J1-Q04")).has_diagram


def test_pattern_key_is_per_unit_and_case_insensitive() -> None:
    a = Question.model_validate(_mcq(pattern="Graph Reading"))
    b = Question.model_validate(_mcq(pattern=" graph reading", unit_id="U4"))
    c = Question.model_validate(_mcq(pattern="Graph Reading", unit_id="U5"))
    assert a.pattern_key == b.pattern_key
    assert a.pattern_key != c.pattern_key


def _blueprint_dict(blueprint: Blueprint) -> dict[str, Any]:
    return blueprint.model_dump(mode="json")


def test_blueprint_round_trips(blueprint: Blueprint) -> None:
    assert Blueprint.model_validate(_blueprint_dict(blueprint)) == blueprint


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["chapters"][0].update(unit_id="U99"),
        lambda d: d["chapters"][1].update(unit_id=d["chapters"][0]["unit_id"]),
        lambda d: d["chapters"][0].update(weight=0.9),
        lambda d: d["chapters"][0].update(range=[3, 1]),
        lambda d: d["chapters"][0]["style"].update(theory=0.9),
        lambda d: d["chapters"][0]["trend"].update(direction="up"),
        lambda d: d["paper_format"]["sections"][0].update(count=19),
        lambda d: d.pop("validation"),
    ],
)
def test_invalid_blueprint_rejected(blueprint: Blueprint, mutate: Any) -> None:
    data = _blueprint_dict(blueprint)
    mutate(data)
    with pytest.raises(ValidationError):
        Blueprint.model_validate(data)
