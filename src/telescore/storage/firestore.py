"""FirestoreStore: a Store backed by Firestore (Native mode), used on Cloud Run.

Layout:
    papers/{paper_id}
    attempts/{attempt_id}
    attempts/{attempt_id}/responses/{question_id}   (doc id makes saves idempotent)
    reports/{report_id}
"""

from typing import TypeVar

from google.cloud import firestore
from pydantic import BaseModel

from telescore.core.models import Attempt, Paper, Report, Response
from telescore.storage.base import Store

M = TypeVar("M", bound=BaseModel)

PAPERS = "papers"
ATTEMPTS = "attempts"
RESPONSES = "responses"
REPORTS = "reports"


def _to_doc(model: BaseModel) -> dict[str, object]:
    """Serialise a model to a Firestore-safe dict (datetimes as ISO strings, enums as values)."""
    return model.model_dump(mode="json")


def _from_doc(model_type: type[M], snapshot: firestore.DocumentSnapshot) -> M:
    """Parse a Firestore document back into a model."""
    return model_type.model_validate(snapshot.to_dict())


class FirestoreStore(Store):
    """Persists records in Firestore. Uses application default credentials.

    Args:
        client: a Firestore client; built for `project` when not given.
        project: Google Cloud project id (used only when client is None).
    """

    def __init__(self, client: firestore.Client | None = None, project: str | None = None) -> None:
        self._db = client or firestore.Client(project=project)

    def save_paper(self, paper: Paper) -> None:
        """Insert or overwrite a paper by paper_id."""
        self._db.collection(PAPERS).document(paper.paper_id).set(_to_doc(paper))

    def get_paper(self, paper_id: str) -> Paper | None:
        """Return the paper, or None if it does not exist."""
        snapshot = self._db.collection(PAPERS).document(paper_id).get()
        return _from_doc(Paper, snapshot) if snapshot.exists else None

    def list_papers(self, class_id: str) -> list[Paper]:
        """Return every paper made for a class, oldest first."""
        query = self._db.collection(PAPERS).where(filter=firestore.FieldFilter("class_id", "==", class_id))
        return sorted((_from_doc(Paper, s) for s in query.stream()), key=lambda p: p.created_at)

    def save_attempt(self, attempt: Attempt) -> None:
        """Insert or overwrite an attempt by attempt_id."""
        self._db.collection(ATTEMPTS).document(attempt.attempt_id).set(_to_doc(attempt))

    def get_attempt(self, attempt_id: str) -> Attempt | None:
        """Return the attempt, or None if it does not exist."""
        snapshot = self._db.collection(ATTEMPTS).document(attempt_id).get()
        return _from_doc(Attempt, snapshot) if snapshot.exists else None

    def list_attempts(self, paper_id: str) -> list[Attempt]:
        """Return every attempt at a paper, oldest first."""
        query = self._db.collection(ATTEMPTS).where(filter=firestore.FieldFilter("paper_id", "==", paper_id))
        return sorted((_from_doc(Attempt, s) for s in query.stream()), key=lambda a: a.started_at)

    def save_response(self, response: Response) -> None:
        """Insert or overwrite the response for (attempt_id, question_id)."""
        ref = self._responses(response.attempt_id).document(response.question_id)
        ref.set(_to_doc(response))

    def list_responses(self, attempt_id: str) -> list[Response]:
        """Return every response in an attempt."""
        return [_from_doc(Response, s) for s in self._responses(attempt_id).stream()]

    def save_report(self, report: Report) -> None:
        """Insert or overwrite a report by report_id."""
        self._db.collection(REPORTS).document(report.report_id).set(_to_doc(report))

    def list_reports(self, attempt_id: str) -> list[Report]:
        """Return every report written for an attempt, oldest first."""
        query = self._db.collection(REPORTS).where(filter=firestore.FieldFilter("attempt_id", "==", attempt_id))
        return sorted((_from_doc(Report, s) for s in query.stream()), key=lambda r: r.created_at)

    def _responses(self, attempt_id: str) -> firestore.CollectionReference:
        """The responses subcollection of one attempt."""
        return self._db.collection(ATTEMPTS).document(attempt_id).collection(RESPONSES)
