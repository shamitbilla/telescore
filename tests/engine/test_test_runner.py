"""Tests for Test Runner logic: student-safe papers, attempts, responses, submit."""

import pytest

from telescore.core.errors import ConflictError, InvalidRequestError, NotFoundError
from telescore.core.models import AttemptStatus, Blueprint, Paper, Question, QuestionType
from telescore.engine.paper_maker import make_paper
from telescore.engine.test_runner import (
    ResponseInput,
    diagram_url,
    record_responses,
    start_attempt,
    student_paper,
    submit_attempt,
)
from telescore.storage.memory import InMemoryStore


@pytest.fixture
def paper(blueprint: Blueprint, bank: list[Question], store: InMemoryStore) -> Paper:
    made = make_paper(blueprint, bank, ["U2", "U11", "U13"], n=6, seed=7)
    store.save_paper(made)
    return made


@pytest.fixture
def by_id(bank: list[Question]) -> dict[str, Question]:
    return {q.id: q for q in bank}


def _first(paper: Paper, by_id: dict[str, Question], question_type: QuestionType) -> Question:
    return next(by_id[q] for q in paper.question_ids if by_id[q].type is question_type)


def test_student_paper_has_no_answers_or_tags(paper: Paper, by_id: dict[str, Question], blueprint: Blueprint) -> None:
    view = student_paper(paper, by_id, blueprint)
    dumped = view.model_dump_json()
    for forbidden in ('"answer"', '"pattern"', '"unit_id"', '"chapter"', '"subtopic"'):
        assert forbidden not in dumped
    assert [q.position for q in view.questions] == list(range(1, 7))
    assert {m.type for m in view.marking} == {QuestionType.MCQ, QuestionType.NUM}


def test_diagram_url(by_id: dict[str, Question]) -> None:
    assert diagram_url(by_id["JM2024-27J1-Q03"]) == "/api/diagrams/JM2024-27J1-Q03"
    assert diagram_url(by_id["JM2024-27J1-Q04"]) is None


def test_start_attempt_cleans_nickname(store: InMemoryStore, paper: Paper) -> None:
    attempt = start_attempt(store, paper.paper_id, "  Blue   Fox ")
    assert attempt.nickname == "Blue Fox"
    assert store.get_attempt(attempt.attempt_id).status is AttemptStatus.IN_PROGRESS


def test_start_attempt_errors(store: InMemoryStore, paper: Paper) -> None:
    with pytest.raises(NotFoundError):
        start_attempt(store, "p-missing", "Fox")
    with pytest.raises(InvalidRequestError):
        start_attempt(store, paper.paper_id, "   ")


def test_responses_are_idempotent(store: InMemoryStore, paper: Paper, by_id: dict[str, Question]) -> None:
    attempt = start_attempt(store, paper.paper_id, "Fox")
    mcq = _first(paper, by_id, QuestionType.MCQ)
    item = ResponseInput(question_id=mcq.id, answer="3", time_ms=4200, answer_changes=1)
    record_responses(store, by_id, attempt.attempt_id, [item])
    record_responses(store, by_id, attempt.attempt_id, [item])
    saved = store.list_responses(attempt.attempt_id)
    assert len(saved) == 1
    assert (saved[0].answer, saved[0].time_ms, saved[0].answer_changes) == ("3", 4200, 1)


def test_blank_answer_means_skipped(store: InMemoryStore, paper: Paper, by_id: dict[str, Question]) -> None:
    attempt = start_attempt(store, paper.paper_id, "Fox")
    num = _first(paper, by_id, QuestionType.NUM)
    saved = record_responses(store, by_id, attempt.attempt_id, [ResponseInput(question_id=num.id, answer=" ", time_ms=1)])
    assert saved[0].answer is None


@pytest.mark.parametrize(("question_type", "answer"), [(QuestionType.MCQ, "5"), (QuestionType.NUM, "ten")])
def test_invalid_answers_rejected(
    store: InMemoryStore, paper: Paper, by_id: dict[str, Question], question_type: QuestionType, answer: str
) -> None:
    attempt = start_attempt(store, paper.paper_id, "Fox")
    q = _first(paper, by_id, question_type)
    with pytest.raises(InvalidRequestError):
        record_responses(store, by_id, attempt.attempt_id, [ResponseInput(question_id=q.id, answer=answer, time_ms=1)])


def test_question_not_in_paper_rejected_and_nothing_saved(
    store: InMemoryStore, paper: Paper, by_id: dict[str, Question], bank: list[Question]
) -> None:
    attempt = start_attempt(store, paper.paper_id, "Fox")
    outside = next(q for q in bank if q.id not in paper.question_ids)
    good = ResponseInput(question_id=paper.question_ids[0], answer=None, time_ms=1)
    bad = ResponseInput(question_id=outside.id, answer=None, time_ms=1)
    with pytest.raises(InvalidRequestError):
        record_responses(store, by_id, attempt.attempt_id, [good, bad])
    assert store.list_responses(attempt.attempt_id) == []


def test_submit_locks_and_is_idempotent(store: InMemoryStore, paper: Paper, by_id: dict[str, Question]) -> None:
    attempt = start_attempt(store, paper.paper_id, "Fox")
    mcq = _first(paper, by_id, QuestionType.MCQ)
    record_responses(store, by_id, attempt.attempt_id, [ResponseInput(question_id=mcq.id, answer="1", time_ms=5)])
    first = submit_attempt(store, attempt.attempt_id)
    second = submit_attempt(store, attempt.attempt_id)
    assert first.attempt.status is AttemptStatus.SUBMITTED
    assert (first.answered, first.total_questions) == (1, 6)
    assert second.attempt.submitted_at == first.attempt.submitted_at
    with pytest.raises(ConflictError):
        record_responses(store, by_id, attempt.attempt_id, [ResponseInput(question_id=mcq.id, answer="2", time_ms=5)])


def test_unknown_attempt(store: InMemoryStore, by_id: dict[str, Question]) -> None:
    with pytest.raises(NotFoundError):
        submit_attempt(store, "a-missing")
