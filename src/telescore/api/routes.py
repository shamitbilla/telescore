"""HTTP routes under /api. Each handler validates input, calls the engine, and returns its result."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import Response as HttpResponse
from pydantic import BaseModel, Field

from telescore.core.errors import NotFoundError
from telescore.core.models import Paper, QuestionType
from telescore.engine.blueprint_view import BlueprintView
from telescore.engine.paper_maker import DEFAULT_CLASS_ID, DEFAULT_QUESTION_COUNT, MAX_QUESTION_COUNT, make_paper
from telescore.engine.test_runner import (
    NICKNAME_MAX_LENGTH,
    ResponseInput,
    StudentPaper,
    SubmitResult,
    record_responses,
    start_attempt,
    student_paper,
    submit_attempt,
)
from telescore.api.state import AppState

DIAGRAM_CACHE_SECONDS = 86400

router = APIRouter(prefix="/api")


def get_state(request: Request) -> AppState:
    """FastAPI dependency: the AppState built at startup."""
    return request.app.state.telescore


State = Annotated[AppState, Depends(get_state)]


# --------------------------------------------------------------------------- schemas


class HealthResponse(BaseModel):
    """Liveness plus a summary of what was loaded."""

    status: str
    questions: int
    blueprint_id: str
    store: str


class PaperRequest(BaseModel):
    """Teacher's request for a new paper."""

    unit_ids: list[str] = Field(min_length=1, description="Units taught so far, e.g. ['U1', 'U2']")
    n: int = Field(default=DEFAULT_QUESTION_COUNT, ge=1, le=MAX_QUESTION_COUNT)
    class_id: str = Field(default=DEFAULT_CLASS_ID, min_length=1, max_length=64, description="Optional")
    seed: int | None = Field(default=None, description="Reuse a seed to rebuild the same paper")


class PaperQuestionSummary(BaseModel):
    """One question in a new paper, as the teacher sees it."""

    position: int
    question_id: str
    unit_id: str
    type: QuestionType
    pattern: str


class PaperCreated(BaseModel):
    """A new paper, its student link, and what it contains."""

    paper: Paper
    student_url: str
    questions: list[PaperQuestionSummary]


class AttemptRequest(BaseModel):
    """A student joining a paper. Nickname only, never a real name."""

    nickname: str = Field(min_length=1, max_length=NICKNAME_MAX_LENGTH)


class AttemptCreated(BaseModel):
    """The new attempt's id."""

    attempt_id: str
    paper_id: str
    nickname: str


class ResponsesRequest(BaseModel):
    """A batch of per-question states from the phone."""

    responses: list[ResponseInput] = Field(min_length=1)


class ResponsesSaved(BaseModel):
    """How many responses were saved."""

    attempt_id: str
    saved: int


# --------------------------------------------------------------------------- routes


@router.get("/health")
def health(state: State) -> HealthResponse:
    """Report that the service is up and what data it loaded."""
    return HealthResponse(
        status="ok",
        questions=len(state.bank),
        blueprint_id=state.blueprint.blueprint_id,
        store=state.settings.store_backend.value,
    )


@router.get("/blueprint")
def get_blueprint(state: State) -> BlueprintView:
    """The teacher view of the blueprint (no internal range or validation fields)."""
    return state.blueprint_view


@router.post("/papers", status_code=status.HTTP_201_CREATED)
def create_paper(body: PaperRequest, state: State) -> PaperCreated:
    """Build a paper from the ticked units, avoiding questions this class has seen."""
    paper = make_paper(
        blueprint=state.blueprint,
        bank=state.bank,
        unit_ids=body.unit_ids,
        n=body.n,
        class_id=body.class_id,
        last_seen=state.store.question_last_seen(body.class_id),
        seed=body.seed,
    )
    state.store.save_paper(paper)
    questions = [
        PaperQuestionSummary(
            position=i,
            question_id=qid,
            unit_id=state.bank_by_id[qid].unit_id,
            type=state.bank_by_id[qid].type,
            pattern=state.bank_by_id[qid].pattern,
        )
        for i, qid in enumerate(paper.question_ids, start=1)
    ]
    return PaperCreated(paper=paper, student_url=f"/p/{paper.paper_id}", questions=questions)


@router.get("/papers/{paper_id}")
def get_paper(paper_id: str, state: State) -> StudentPaper:
    """The student-safe paper: questions and options, no answers or tags."""
    paper = state.store.get_paper(paper_id)
    if paper is None:
        raise NotFoundError(f"paper {paper_id} not found")
    return student_paper(paper, state.bank_by_id, state.blueprint)


@router.post("/papers/{paper_id}/attempts", status_code=status.HTTP_201_CREATED)
def create_attempt(paper_id: str, body: AttemptRequest, state: State) -> AttemptCreated:
    """Start an attempt for a nickname."""
    attempt = start_attempt(state.store, paper_id, body.nickname)
    return AttemptCreated(attempt_id=attempt.attempt_id, paper_id=attempt.paper_id, nickname=attempt.nickname)


@router.put("/attempts/{attempt_id}/responses")
def put_responses(attempt_id: str, body: ResponsesRequest, state: State) -> ResponsesSaved:
    """Save answer, time and answer changes per question. Sending the same data again is safe."""
    saved = record_responses(state.store, state.bank_by_id, attempt_id, body.responses)
    return ResponsesSaved(attempt_id=attempt_id, saved=len(saved))


@router.post("/attempts/{attempt_id}/submit")
def submit(attempt_id: str, state: State) -> SubmitResult:
    """Lock the attempt. Submitting twice returns the same result."""
    return submit_attempt(state.store, attempt_id)


@router.get("/diagrams/{question_id}", response_class=HttpResponse)
def get_diagram(question_id: str, state: State) -> HttpResponse:
    """A question's diagram image, read from the diagram store (a private bucket on Cloud Run)."""
    question = state.bank_by_id.get(question_id)
    diagram = state.diagrams.get(question_id) if question is not None and question.has_diagram else None
    if diagram is None:
        raise NotFoundError(f"no diagram for question {question_id}")
    return HttpResponse(
        content=diagram.content,
        media_type=diagram.content_type,
        headers={"Cache-Control": f"public, max-age={DIAGRAM_CACHE_SECONDS}"},
    )
