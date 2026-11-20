"""Test Runner logic: what the student's phone sees and records. No HTTP here.

- student_paper(): the paper without answers or tags, safe to send to a phone.
- start_attempt(): a student joins with a nickname (never a real name).
- record_responses(): save answer, time and answer changes per question; idempotent.
- submit_attempt(): lock the attempt; idempotent.
"""

import secrets
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from telescore.core.errors import ConflictError, InvalidRequestError, NotFoundError
from telescore.core.models import (
    MCQ_OPTION_COUNT,
    Attempt,
    AttemptStatus,
    Blueprint,
    Paper,
    Question,
    QuestionType,
    Response,
    diagram_api_path,
    is_numeric,
    utc_now,
)
from telescore.storage.base import Store

NICKNAME_MAX_LENGTH = 30


class StudentQuestion(BaseModel):
    """One question as the student sees it: no answer, no chapter or pattern tags."""

    position: int = Field(description="1-based position in the paper")
    question_id: str
    type: QuestionType
    text: str
    options: list[str]
    diagram_url: str | None


class MarkingScheme(BaseModel):
    """Marks for one question type, shown to the student before starting."""

    type: QuestionType
    correct: int
    wrong: int


class StudentPaper(BaseModel):
    """A paper as the student's phone receives it."""

    paper_id: str
    total_questions: int
    marking: list[MarkingScheme]
    questions: list[StudentQuestion]


class ResponseInput(BaseModel):
    """What the phone sends for one question."""

    question_id: str
    answer: str | None = None
    time_ms: int = Field(ge=0)
    answer_changes: int = Field(default=0, ge=0)


class SubmitResult(BaseModel):
    """Outcome of submitting an attempt."""

    attempt: Attempt
    answered: int
    total_questions: int


def new_attempt_id() -> str:
    """Return a random attempt id, e.g. "a-1b2c3d4e5f60"."""
    return f"a-{secrets.token_hex(6)}"


def diagram_url(question: Question) -> str | None:
    """The URL the API serves a question's diagram at, or None if it has none."""
    return diagram_api_path(question.id) if question.has_diagram else None


def student_paper(paper: Paper, bank: Mapping[str, Question], blueprint: Blueprint) -> StudentPaper:
    """Return the student-safe view of a paper. Raises NotFoundError if a question is missing from the bank."""
    questions: list[StudentQuestion] = []
    for position, qid in enumerate(paper.question_ids, start=1):
        q = bank.get(qid)
        if q is None:
            raise NotFoundError(f"question {qid} in paper {paper.paper_id} is not in the bank")
        questions.append(
            StudentQuestion(
                position=position,
                question_id=q.id,
                type=q.type,
                text=q.text,
                options=list(q.options),
                diagram_url=diagram_url(q),
            )
        )
    marking = [
        MarkingScheme(type=s.type, correct=s.marks.correct, wrong=s.marks.wrong) for s in blueprint.paper_format.sections
    ]
    return StudentPaper(paper_id=paper.paper_id, total_questions=len(questions), marking=marking, questions=questions)


def start_attempt(store: Store, paper_id: str, nickname: str) -> Attempt:
    """Create an attempt for a nickname. Raises NotFoundError / InvalidRequestError."""
    if store.get_paper(paper_id) is None:
        raise NotFoundError(f"paper {paper_id} not found")
    clean = " ".join(nickname.split())
    if not 1 <= len(clean) <= NICKNAME_MAX_LENGTH:
        raise InvalidRequestError(f"nickname must be 1-{NICKNAME_MAX_LENGTH} characters")
    attempt = Attempt(attempt_id=new_attempt_id(), paper_id=paper_id, nickname=clean)
    store.save_attempt(attempt)
    return attempt


def _open_attempt(store: Store, attempt_id: str) -> tuple[Attempt, Paper]:
    """Return an attempt and its paper. Raises NotFoundError if either is missing."""
    attempt = store.get_attempt(attempt_id)
    if attempt is None:
        raise NotFoundError(f"attempt {attempt_id} not found")
    paper = store.get_paper(attempt.paper_id)
    if paper is None:
        raise NotFoundError(f"paper {attempt.paper_id} not found")
    return attempt, paper


def _check_answer(question: Question, answer: str | None) -> str | None:
    """Normalise and validate an answer for the question's type. None or blank means skipped."""
    if answer is None or not answer.strip():
        return None
    answer = answer.strip()
    if question.type is QuestionType.MCQ:
        if answer not in {str(i) for i in range(1, MCQ_OPTION_COUNT + 1)}:
            raise InvalidRequestError(f"{question.id}: MCQ answer must be 1-{MCQ_OPTION_COUNT}")
    elif not is_numeric(answer):
        raise InvalidRequestError(f"{question.id}: numerical answer must be a number")
    return answer


def record_responses(
    store: Store, bank: Mapping[str, Question], attempt_id: str, items: Sequence[ResponseInput]
) -> list[Response]:
    """Save the latest state of each question. Saving the same input twice gives the same result.

    All items are validated before any is saved.

    Raises:
        NotFoundError: unknown attempt.
        ConflictError: the attempt is already submitted.
        InvalidRequestError: a question is not in this paper, or an answer is invalid.
    """
    attempt, paper = _open_attempt(store, attempt_id)
    if attempt.status is AttemptStatus.SUBMITTED:
        raise ConflictError(f"attempt {attempt_id} is already submitted")
    in_paper = set(paper.question_ids)
    responses: list[Response] = []
    for item in items:
        if item.question_id not in in_paper:
            raise InvalidRequestError(f"question {item.question_id} is not in paper {paper.paper_id}")
        answer = _check_answer(bank[item.question_id], item.answer)
        responses.append(
            Response(
                attempt_id=attempt_id,
                question_id=item.question_id,
                answer=answer,
                time_ms=item.time_ms,
                answer_changes=item.answer_changes,
            )
        )
    for response in responses:
        store.save_response(response)
    return responses


def submit_attempt(store: Store, attempt_id: str) -> SubmitResult:
    """Lock an attempt. Submitting again returns the same result. Raises NotFoundError."""
    attempt, paper = _open_attempt(store, attempt_id)
    if attempt.status is not AttemptStatus.SUBMITTED:
        attempt = attempt.model_copy(update={"status": AttemptStatus.SUBMITTED, "submitted_at": utc_now()})
        store.save_attempt(attempt)
    answered = sum(1 for r in store.list_responses(attempt_id) if r.answer is not None)
    return SubmitResult(attempt=attempt, answered=answered, total_questions=len(paper.question_ids))
