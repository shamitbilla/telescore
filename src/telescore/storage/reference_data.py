"""Reference data (the question bank and blueprint): from files, into the Store, and back out.

Flow:
    data/*.json + data/diagrams/
        -> prepare_reference_data()   validate everything, nothing written yet
        -> seed_reference_data()      diagrams to the DiagramStore, then questions and blueprint to the Store
    Store
        -> load_reference_data()      what the app reads once at startup and caches

Seeding is idempotent: documents and objects are keyed by question id and blueprint id, so
re-running overwrites instead of duplicating.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from telescore.core.errors import DataFileError
from telescore.core.models import DIAGRAM_SOURCE_PREFIX, Blueprint, Question, diagram_api_path
from telescore.storage.base import Store
from telescore.storage.data_files import load_blueprint, load_question_bank
from telescore.storage.diagrams import Diagram, DiagramStore, content_type_for


@dataclass(frozen=True)
class ReferenceData:
    """Validated reference data, ready to write.

    `questions` already have `diagram` set to the API path; `diagram_files` maps each
    question id with a diagram to its source image file.
    """

    questions: list[Question]
    blueprint: Blueprint
    diagram_files: dict[str, Path]


@dataclass(frozen=True)
class SeedReport:
    """What a seed run wrote."""

    questions_written: int
    blueprint_id: str
    diagrams_uploaded: int
    stale_question_ids: list[str] = field(default_factory=list)  # in the Store but not in the file
    pruned: bool = False


def prepare_reference_data(bank_path: Path, blueprint_path: Path, diagrams_dir: Path) -> ReferenceData:
    """Load and validate both files and check every referenced diagram exists.

    Raises:
        DataFileError: on any invalid record, or diagram files that are missing.
    """
    bank = load_question_bank(bank_path)
    blueprint = load_blueprint(blueprint_path)

    questions: list[Question] = []
    diagram_files: dict[str, Path] = {}
    missing: list[str] = []
    for question in bank:
        if question.diagram is None:
            questions.append(question)
            continue
        source = diagrams_dir / question.diagram.removeprefix(DIAGRAM_SOURCE_PREFIX)
        if not source.is_file():
            missing.append(f"{question.id}: {source}")
            continue
        diagram_files[question.id] = source
        questions.append(question.model_copy(update={"diagram": diagram_api_path(question.id)}))
    if missing:
        raise DataFileError(f"{len(missing)} diagram file(s) missing:\n  " + "\n  ".join(missing))

    unknown_units = sorted({q.unit_id for q in questions} - {c.unit_id for c in blueprint.chapters})
    if unknown_units:
        raise DataFileError(f"questions use units missing from blueprint {blueprint.blueprint_id}: {unknown_units}")
    return ReferenceData(questions=questions, blueprint=blueprint, diagram_files=diagram_files)


def write_reference_data(store: Store, questions: Sequence[Question], blueprint: Blueprint) -> None:
    """Write questions and the blueprint, and make it the active blueprint."""
    store.save_questions(questions)
    store.save_blueprint(blueprint)
    store.set_active_blueprint(blueprint.blueprint_id)


def seed_reference_data(
    store: Store, diagram_store: DiagramStore, data: ReferenceData, prune: bool = False
) -> SeedReport:
    """Upload diagrams, then write questions and the blueprint. Safe to re-run.

    Diagrams go first so a stored question never points at a missing image.

    Args:
        prune: also delete questions in the Store that are no longer in the file.
    """
    for question_id, path in sorted(data.diagram_files.items()):
        diagram_store.put(question_id, Diagram(path.read_bytes(), content_type_for(path)))

    file_ids = {q.id for q in data.questions}
    stale = sorted(q.id for q in store.list_questions() if q.id not in file_ids)
    write_reference_data(store, data.questions, data.blueprint)
    if prune and stale:
        store.delete_questions(stale)
    return SeedReport(
        questions_written=len(data.questions),
        blueprint_id=data.blueprint.blueprint_id,
        diagrams_uploaded=len(data.diagram_files),
        stale_question_ids=stale,
        pruned=prune and bool(stale),
    )


def load_reference_data(store: Store) -> tuple[list[Question], Blueprint]:
    """Read the question bank and active blueprint from the Store.

    Raises:
        DataFileError: if the Store has no questions or no active blueprint (run the seed script).
    """
    questions = store.list_questions()
    blueprint = store.get_active_blueprint()
    if not questions or blueprint is None:
        raise DataFileError(
            f"reference data missing from the store (questions: {len(questions)}, "
            f"active blueprint: {store.get_active_blueprint_id()}). Run scripts/seed_reference_data.py."
        )
    return questions, blueprint
