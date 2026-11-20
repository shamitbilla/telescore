"""InMemoryStore: a Store backed by dicts. For tests and local development; data is lost on restart."""

from telescore.core.models import Attempt, Paper, Report, Response
from telescore.storage.base import Store


class InMemoryStore(Store):
    """Keeps every record in process memory. Returns copies so callers cannot mutate stored state."""

    def __init__(self) -> None:
        self._papers: dict[str, Paper] = {}
        self._attempts: dict[str, Attempt] = {}
        self._responses: dict[tuple[str, str], Response] = {}
        self._reports: dict[str, Report] = {}

    def save_paper(self, paper: Paper) -> None:
        """Insert or overwrite a paper by paper_id."""
        self._papers[paper.paper_id] = paper.model_copy(deep=True)

    def get_paper(self, paper_id: str) -> Paper | None:
        """Return the paper, or None if it does not exist."""
        paper = self._papers.get(paper_id)
        return paper.model_copy(deep=True) if paper else None

    def list_papers(self, class_id: str) -> list[Paper]:
        """Return every paper made for a class, oldest first."""
        papers = [p for p in self._papers.values() if p.class_id == class_id]
        return [p.model_copy(deep=True) for p in sorted(papers, key=lambda p: p.created_at)]

    def save_attempt(self, attempt: Attempt) -> None:
        """Insert or overwrite an attempt by attempt_id."""
        self._attempts[attempt.attempt_id] = attempt.model_copy(deep=True)

    def get_attempt(self, attempt_id: str) -> Attempt | None:
        """Return the attempt, or None if it does not exist."""
        attempt = self._attempts.get(attempt_id)
        return attempt.model_copy(deep=True) if attempt else None

    def list_attempts(self, paper_id: str) -> list[Attempt]:
        """Return every attempt at a paper, oldest first."""
        attempts = [a for a in self._attempts.values() if a.paper_id == paper_id]
        return [a.model_copy(deep=True) for a in sorted(attempts, key=lambda a: a.started_at)]

    def save_response(self, response: Response) -> None:
        """Insert or overwrite the response for (attempt_id, question_id)."""
        self._responses[(response.attempt_id, response.question_id)] = response.model_copy(deep=True)

    def list_responses(self, attempt_id: str) -> list[Response]:
        """Return every response in an attempt."""
        return [r.model_copy(deep=True) for (aid, _), r in self._responses.items() if aid == attempt_id]

    def save_report(self, report: Report) -> None:
        """Insert or overwrite a report by report_id."""
        self._reports[report.report_id] = report.model_copy(deep=True)

    def list_reports(self, attempt_id: str) -> list[Report]:
        """Return every report written for an attempt, oldest first."""
        reports = [r for r in self._reports.values() if r.attempt_id == attempt_id]
        return [r.model_copy(deep=True) for r in sorted(reports, key=lambda r: r.created_at)]
