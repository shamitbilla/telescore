"""The Store interface: every runtime record goes through it.

Engine code depends only on this interface, so the backend (in-memory now, Firestore on
Cloud Run, AlloyDB in production) can change without touching business logic.
"""

from abc import ABC, abstractmethod

from telescore.core.models import Attempt, Paper, Report, Response


class Store(ABC):
    """Persistence for papers, attempts, responses and reports."""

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
    def list_reports(self, attempt_id: str) -> list[Report]:
        """Return every report written for an attempt, oldest first."""

    # derived
    def seen_question_ids(self, class_id: str) -> set[str]:
        """Return every question id already used in a paper for this class."""
        return {qid for paper in self.list_papers(class_id) for qid in paper.question_ids}
