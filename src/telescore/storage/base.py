"""The Store interface: every record goes through it.

Two kinds of data:
- Reference data, written by scripts/seed_reference_data.py and read once at startup:
  questions, blueprints, and which blueprint is active.
- Runtime records, written by the app: papers, attempts, responses, reports.

Engine code depends only on this interface, so the backend (in-memory now, Firestore on
Cloud Run, AlloyDB in production) can change without touching business logic.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import datetime

from telescore.core.models import Attempt, Blueprint, Paper, Question, Report, Response


class Store(ABC):
    """Persistence for reference data and runtime records."""

    # questions (reference data)
    @abstractmethod
    def save_questions(self, questions: Sequence[Question]) -> None:
        """Insert or overwrite questions by id. Re-saving the same questions creates no duplicates."""

    @abstractmethod
    def list_questions(self) -> list[Question]:
        """Return every question in the bank, sorted by id."""

    @abstractmethod
    def delete_questions(self, question_ids: Sequence[str]) -> None:
        """Delete questions by id. Unknown ids are ignored."""

    # blueprints (reference data)
    @abstractmethod
    def save_blueprint(self, blueprint: Blueprint) -> None:
        """Insert or overwrite a blueprint by blueprint_id."""

    @abstractmethod
    def get_blueprint(self, blueprint_id: str) -> Blueprint | None:
        """Return the blueprint, or None if it does not exist."""

    @abstractmethod
    def set_active_blueprint(self, blueprint_id: str) -> None:
        """Point the app at a blueprint (config/active_blueprint)."""

    @abstractmethod
    def get_active_blueprint_id(self) -> str | None:
        """Return the id of the blueprint in use, or None if none is set."""

    def get_active_blueprint(self) -> Blueprint | None:
        """Return the blueprint in use, or None if none is set or it is missing."""
        blueprint_id = self.get_active_blueprint_id()
        return self.get_blueprint(blueprint_id) if blueprint_id else None

    # papers
    @abstractmethod
    def save_paper(self, paper: Paper) -> None:
        """Insert or overwrite a paper by paper_id."""

    @abstractmethod
    def get_paper(self, paper_id: str) -> Paper | None:
        """Return the paper, or None if it does not exist."""

    @abstractmethod
    def list_papers(self, class_id: str) -> list[Paper]:
        """Return every paper made for a class, oldest first."""

    # attempts
    @abstractmethod
    def save_attempt(self, attempt: Attempt) -> None:
        """Insert or overwrite an attempt by attempt_id."""

    @abstractmethod
    def get_attempt(self, attempt_id: str) -> Attempt | None:
        """Return the attempt, or None if it does not exist."""

    @abstractmethod
    def list_attempts(self, paper_id: str) -> list[Attempt]:
        """Return every attempt at a paper, oldest first."""

    # responses
    @abstractmethod
    def save_response(self, response: Response) -> None:
        """Insert or overwrite the response for (attempt_id, question_id). Idempotent."""

    @abstractmethod
    def list_responses(self, attempt_id: str) -> list[Response]:
        """Return every response in an attempt (any order)."""

    # reports
    @abstractmethod
    def save_report(self, report: Report) -> None:
        """Insert or overwrite a report by report_id."""

    @abstractmethod
    def get_report(self, report_id: str) -> Report | None:
        """Return the report, or None if it has not been written."""

    @abstractmethod
    def list_reports(self, subject_id: str) -> list[Report]:
        """Return every report about an attempt or paper (any kind and language), oldest first."""

    # derived
    def question_last_seen(self, class_id: str) -> dict[str, datetime]:
        """Return, for each question this class has had, when its most recent paper was made."""
        last_seen: dict[str, datetime] = {}
        for paper in self.list_papers(class_id):  # oldest first, so later papers overwrite
            for question_id in paper.question_ids:
                last_seen[question_id] = paper.created_at
        return last_seen
