"""Loaders for the two offline data files. They validate every record and fail loudly.

- data/question_bank_clean.json: list of Question (format A)
- data/blueprint.json: one Blueprint (format B)

A bad record raises DataFileError naming the record and the problem, so the app refuses
to start rather than serving a broken paper.
"""

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from telescore.core.errors import DataFileError
from telescore.core.models import Blueprint, Question

MAX_ERRORS_SHOWN = 20


def _read_json(path: Path) -> Any:
    """Read and parse a JSON file, turning I/O and syntax errors into DataFileError."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataFileError(f"{path}: file not found") from exc
    except json.JSONDecodeError as exc:
        raise DataFileError(f"{path}: invalid JSON at line {exc.lineno}: {exc.msg}") from exc


def _describe(error: ValidationError) -> str:
    """One line per Pydantic error: field path and message."""
    return "; ".join(f"{'.'.join(str(p) for p in e['loc']) or '(record)'}: {e['msg']}" for e in error.errors())


def load_question_bank(path: Path) -> list[Question]:
    """Load and validate the question bank.

    Checks every record against Question and that ids are unique.

    Raises:
        DataFileError: listing every bad record (first 20 shown).
    """
    raw = _read_json(path)
    if not isinstance(raw, list):
        raise DataFileError(f"{path}: expected a JSON list of questions, got {type(raw).__name__}")

    questions: list[Question] = []
    problems: list[str] = []
    seen_ids: set[str] = set()
    for index, record in enumerate(raw):
        label = f"record {index} ({record.get('id', '?') if isinstance(record, dict) else '?'})"
        try:
            question = Question.model_validate(record)
        except ValidationError as exc:
            problems.append(f"{label}: {_describe(exc)}")
            continue
        if question.id in seen_ids:
            problems.append(f"{label}: duplicate id")
            continue
        seen_ids.add(question.id)
        questions.append(question)

    if problems:
        shown = "\n  ".join(problems[:MAX_ERRORS_SHOWN])
        more = f"\n  ...and {len(problems) - MAX_ERRORS_SHOWN} more" if len(problems) > MAX_ERRORS_SHOWN else ""
        raise DataFileError(f"{path}: {len(problems)} bad record(s) of {len(raw)}:\n  {shown}{more}")
    if not questions:
        raise DataFileError(f"{path}: question bank is empty")
    return questions


def load_blueprint(path: Path) -> Blueprint:
    """Load and validate the blueprint.

    Raises:
        DataFileError: naming every invalid field.
    """
    raw = _read_json(path)
    try:
        return Blueprint.model_validate(raw)
    except ValidationError as exc:
        raise DataFileError(f"{path}: invalid blueprint: {_describe(exc)}") from exc
