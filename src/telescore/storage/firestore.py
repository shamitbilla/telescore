"""FirestoreStore: a Store backed by Firestore (Native mode), used on Cloud Run.

Layout:
    questions/{question_id}                         (reference data, from the seed script)
    blueprints/{blueprint_id}                       (reference data)
    config/active_blueprint  {"blueprint_id": ...}  (which blueprint the app uses)
    papers/{paper_id}
    attempts/{attempt_id}
    attempts/{attempt_id}/responses/{question_id}   (doc id makes saves idempotent)
    reports/{report_id}                             (report_id = {kind}-{subject_id}-{lang})
"""

from collections.abc import Sequence
from typing import TypeVar

from google.cloud import firestore
from pydantic import BaseModel

from telescore.core.models import Attempt, Blueprint, Paper, Question, Report, Response
from telescore.storage.base import Store

M = TypeVar("M", bound=BaseModel)

QUESTIONS = "questions"
BLUEPRINTS = "blueprints"
CONFIG = "config"
ACTIVE_BLUEPRINT = "active_blueprint"
BATCH_LIMIT = 400  # Firestore allows 500 writes per batch; stay under it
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
        """Use the given client, or build one for the project."""
        self._db = client or firestore.Client(project=project)

    def save_questions(self, questions: Sequence[Question]) -> None:
        """Insert or overwrite questions by id, in batched writes."""
        for start in range(0, len(questions), BATCH_LIMIT):
            batch = self._db.batch()
            for question in questions[start : start + BATCH_LIMIT]:
                batch.set(self._db.collection(QUESTIONS).document(question.id), _to_doc(question))
            batch.commit()

    def list_questions(self) -> list[Question]:
        """Return every question, sorted by id."""
        return sorted((_from_doc(Question, s) for s in self._db.collection(QUESTIONS).stream()), key=lambda q: q.id)

    def delete_questions(self, question_ids: Sequence[str]) -> None:
        """Delete questions by id, in batched writes."""
        for start in range(0, len(question_ids), BATCH_LIMIT):
            batch = self._db.batch()
            for question_id in question_ids[start : start + BATCH_LIMIT]:
                batch.delete(self._db.collection(QUESTIONS).document(question_id))
            batch.commit()

    def save_blueprint(self, blueprint: Blueprint) -> None:
        """Insert or overwrite a blueprint by blueprint_id."""
        self._db.collection(BLUEPRINTS).document(blueprint.blueprint_id).set(_to_doc(blueprint))

    def get_blueprint(self, blueprint_id: str) -> Blueprint | None:
        """Return the blueprint, or None."""
        snapshot = self._db.collection(BLUEPRINTS).document(blueprint_id).get()
        return _from_doc(Blueprint, snapshot) if snapshot.exists else None

    def set_active_blueprint(self, blueprint_id: str) -> None:
        """Write config/active_blueprint."""
        self._db.collection(CONFIG).document(ACTIVE_BLUEPRINT).set({"blueprint_id": blueprint_id})

    def get_active_blueprint_id(self) -> str | None:
        """Read config/active_blueprint, or None if it is not set."""
        snapshot = self._db.collection(CONFIG).document(ACTIVE_BLUEPRINT).get()
        return (snapshot.to_dict() or {}).get("blueprint_id") if snapshot.exists else None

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

    def get_report(self, report_id: str) -> Report | None:
        """Return the report, or None."""
        snapshot = self._db.collection(REPORTS).document(report_id).get()
        return _from_doc(Report, snapshot) if snapshot.exists else None

    def list_reports(self, subject_id: str) -> list[Report]:
        """Return every report about an attempt or paper, oldest first."""
        query = self._db.collection(REPORTS).where(filter=firestore.FieldFilter("subject_id", "==", subject_id))
        return sorted((_from_doc(Report, s) for s in query.stream()), key=lambda r: r.created_at)

    def _responses(self, attempt_id: str) -> firestore.CollectionReference:
        """The responses subcollection of one attempt."""
        return self._db.collection(ATTEMPTS).document(attempt_id).collection(RESPONSES)
