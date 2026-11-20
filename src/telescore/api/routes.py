"""HTTP routes under /api. Each handler validates input, calls the engine, and returns its result."""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import Response as HttpResponse
from pydantic import BaseModel, Field

from telescore.core.errors import NotFoundError
from telescore.core.models import Paper, QuestionType, Report, ReportContent, ReportLanguage, ReportPath
from telescore.engine.analyzer import ClassMetrics, StudentMetrics
from telescore.engine.report_service import (
    build_class_report,
    build_marathi_report,
    build_student_report,
    cached_class_report,
    cached_student_report,
    class_metrics,
    submitted_attempt_paper,
)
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
from telescore.api.jobs import PENDING
from telescore.api.state import AppState

logger = logging.getLogger(__name__)

DIAGRAM_CACHE_SECONDS = 86400
REPORT_WAIT_SECONDS = 15.0  # how long one poll waits for a report job before answering "pending"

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


class StudentReportResponse(BaseModel):
    """A student's report. While it is being written, status is "pending" and the rest is empty."""

    status: Literal["pending", "ready"]
    attempt_id: str
    lang: ReportLanguage = Field(description="Language of `report` (English if Marathi is not available)")
    requested_lang: ReportLanguage
    notice: str | None = Field(default=None, description="e.g. why Marathi is not shown")
    path: ReportPath | None = None
    metrics: StudentMetrics | None = None
    report: ReportContent | None = None


class SubmissionSummary(BaseModel):
    """One submitted attempt as the teacher sees it."""

    label: str
    nickname: str
    attempt_id: str
    score: int


class ClassReportResponse(BaseModel):
    """The class report and the metrics its numbers were checked against."""

    paper_id: str
    path: ReportPath
    submissions: int = Field(description="Submissions the report is based on")
    report: ReportContent
    metrics: ClassMetrics


class PaperResults(BaseModel):
    """Live results for one paper: submissions so far, class metrics, and the class report if written."""

    paper_id: str
    submissions: int
    in_progress: int
    students: list[SubmissionSummary]
    metrics: ClassMetrics
    class_report: ClassReportResponse | None
    class_report_is_current: bool = Field(description="False if new submissions arrived after it was written")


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
    """Lock the attempt and start writing its report in the background. Submitting twice returns the same result."""
    result = submit_attempt(state.store, attempt_id)
    state.jobs.start(_student_job(attempt_id), lambda: build_student_report(state.reports, attempt_id))
    return result


def _student_job(attempt_id: str, lang: ReportLanguage = ReportLanguage.EN) -> str:
    """Job key for a student's report in one language."""
    return f"student:{attempt_id}:{lang.value}"


@router.get("/attempts/{attempt_id}/report")
def get_student_report(
    attempt_id: str,
    state: State,
    lang: Annotated[ReportLanguage, Query(description="en or mr")] = ReportLanguage.EN,
) -> StudentReportResponse:
    """The student's report. "pending" while it is being written; poll again until "ready".

    English is written right after submit. Marathi is translated the first time it is asked for.
    """
    submitted_attempt_paper(state.store, attempt_id)  # 404 / 409 before any work
    pending = StudentReportResponse(status="pending", attempt_id=attempt_id, lang=lang, requested_lang=lang)

    english = cached_student_report(state.store, attempt_id, ReportLanguage.EN)
    if english is None:
        result = state.jobs.wait(
            _student_job(attempt_id), lambda: build_student_report(state.reports, attempt_id), REPORT_WAIT_SECONDS
        )
        if result is PENDING:
            return pending
        english = result
    chosen, notice = english, None
    if lang is ReportLanguage.MR:
        marathi = cached_student_report(state.store, attempt_id, ReportLanguage.MR)
        if marathi is None:
            result = state.jobs.wait(
                _student_job(attempt_id, ReportLanguage.MR),
                lambda: build_marathi_report(state.reports, attempt_id),
                REPORT_WAIT_SECONDS,
            )
            if result is PENDING:
                return pending
            marathi = result
        if marathi is None:
            notice = "Marathi is not available right now, so the report is shown in English. Try again later."
        else:
            chosen = marathi
    return StudentReportResponse(
        status="ready",
        attempt_id=attempt_id,
        lang=chosen.lang,
        requested_lang=lang,
        notice=notice,
        path=chosen.path,
        metrics=StudentMetrics.model_validate(chosen.metrics),
        report=chosen.content,
    )


def _class_report_response(report: Report) -> ClassReportResponse:
    """Shape a stored class report for the API."""
    return ClassReportResponse(
        paper_id=report.subject_id,
        path=report.path,
        submissions=len(report.based_on),
        report=report.content,
        metrics=ClassMetrics.model_validate(report.metrics),
    )


@router.get("/papers/{paper_id}/results")
def get_paper_results(paper_id: str, state: State) -> PaperResults:
    """Submissions so far and live class metrics (the teacher's panel polls this)."""
    metrics, in_progress, based_on = class_metrics(state.reports, paper_id)
    cached = cached_class_report(state.store, paper_id)
    return PaperResults(
        paper_id=paper_id,
        submissions=metrics.submissions,
        in_progress=in_progress,
        students=[
            SubmissionSummary(label=s.label, nickname=s.nickname, attempt_id=s.attempt_id, score=s.score)
            for s in metrics.students
        ],
        metrics=metrics,
        class_report=_class_report_response(cached) if cached else None,
        class_report_is_current=cached is not None and cached.based_on == based_on,
    )


@router.post("/papers/{paper_id}/report")
def post_class_report(paper_id: str, state: State) -> ClassReportResponse:
    """Write the class report, or return the cached one if no new submissions arrived. 409 if none yet."""
    return _class_report_response(build_class_report(state.reports, paper_id))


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
