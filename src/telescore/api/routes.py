"""HTTP routes under /api. Each handler validates input, calls the engine, and returns its result."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import Response as HttpResponse
from pydantic import BaseModel, Field

from telescore.core.errors import ConflictError, NotFoundError
from telescore.core.models import Language, Paper, QuestionType, Report, ReportContent, ReportPath, UpgradeStatus
from telescore.engine.analyzer import ClassMetrics, StudentMetrics
from telescore.engine.blueprint_map import BlueprintMap
from telescore.engine.blueprint_view import BlueprintView
from telescore.engine.insights import ClassInsights, StudentInsights, class_insights, student_insights
from telescore.engine.paper_maker import DEFAULT_CLASS_ID, DEFAULT_QUESTION_COUNT, MAX_QUESTION_COUNT, make_paper
from telescore.engine.report_service import (
    class_metrics,
    create_student_report,
    mark_upgrade_failed,
    refresh_class_rules,
    submitted_attempt_paper,
    upgrade_class_report,
    upgrade_is_lost,
    upgrade_student_report,
)
from telescore.engine.report_writer import rule_based_class_report, rule_based_student_report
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

logger = logging.getLogger(__name__)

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
    exclude_diagrams: bool = Field(
        default=False,
        description="Leave out questions that have a diagram (the bank's diagrams carry a third-party watermark; the demo uses this)",
    )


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
    """A student's report. Ready the moment the attempt is submitted (rule-based); while
    `upgrade` is "pending", poll again: Gemini's rewrite replaces `report` when it passes the checks."""

    attempt_id: str
    language: Language = Field(description="Language of `report`; Marathi is always the rule-based text")
    path: ReportPath = Field(description="rules, gemini or gemini_retry (who wrote the text shown)")
    upgrade: UpgradeStatus = Field(description="Progress of the English Gemini rewrite")
    metrics: StudentMetrics
    report: ReportContent
    insights: StudentInsights | None = Field(
        default=None, description="Rank, class average, chapters and per-question results against the class so far; None while this is the only submission"
    )


class SubmissionSummary(BaseModel):
    """One submitted attempt as the teacher sees it."""

    label: str
    nickname: str
    attempt_id: str
    score: int


class ClassReportResponse(BaseModel):
    """The class report and the metrics its text was built from."""

    paper_id: str
    language: Language
    path: ReportPath
    upgrade: UpgradeStatus
    submissions: int = Field(description="Submissions the report is based on")
    report: ReportContent
    metrics: ClassMetrics


class PaperResults(BaseModel):
    """Live results for one paper: submissions so far, class metrics, and the class report."""

    paper_id: str
    submissions: int
    in_progress: int
    students: list[SubmissionSummary]
    metrics: ClassMetrics
    class_report: ClassReportResponse | None = Field(description="Covers every submission; None until one arrives")
    insights: ClassInsights = Field(description="Style sentence, per-question results, score distribution, not submitted")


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


@router.get("/blueprint/map")
def get_blueprint_map(state: State) -> BlueprintMap:
    """The /blueprint page: a treemap of chapters by expected share of the paper, with the text for each block."""
    return state.blueprint_map


@router.post("/papers", status_code=status.HTTP_201_CREATED)
def create_paper(body: PaperRequest, state: State) -> PaperCreated:
    """Build a paper from the ticked units, avoiding questions this class has seen."""
    paper = make_paper(
        blueprint=state.blueprint,
        bank=[q for q in state.bank if not (body.exclude_diagrams and q.has_diagram)],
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
    """Lock the attempt and write its rule-based report at once; Gemini's rewrite and the class
    report then run in the background. Submitting twice returns the same result."""
    result = submit_attempt(state.store, attempt_id)
    create_student_report(state.reports, attempt_id)
    _start_student_upgrade(state, attempt_id)
    _start_class_upgrade(state, result.attempt.paper_id)
    return result


def _start_student_upgrade(state: AppState, attempt_id: str) -> None:
    """Start (or join) the background Gemini rewrite of a student report."""
    state.jobs.start(f"student:{attempt_id}", lambda: upgrade_student_report(state.reports, attempt_id))


def _start_class_upgrade(state: AppState, paper_id: str) -> None:
    """Start (or join) the background refresh and rewrite of a class report."""
    state.jobs.start(f"class:{paper_id}", lambda: upgrade_class_report(state.reports, paper_id))


@router.get("/attempts/{attempt_id}/report")
def get_student_report(attempt_id: str, state: State, lang: Language = Language.EN) -> StudentReportResponse:
    """The student's report: rule-based at once, replaced by Gemini's rewrite when it is ready.

    lang=mr returns the rule-based Marathi report straight away (written by code, no model call),
    with the same numbers as the English one."""
    paper = submitted_attempt_paper(state.store, attempt_id)  # 404 / 409 before any work
    report = create_student_report(state.reports, attempt_id)
    if upgrade_is_lost(report):
        report = mark_upgrade_failed(state.store, report)
    metrics = StudentMetrics.model_validate(report.metrics)
    if lang is not Language.EN:
        return StudentReportResponse(
            attempt_id=attempt_id,
            language=lang,
            path=ReportPath.RULES,
            upgrade=report.upgrade,
            metrics=metrics,
            report=rule_based_student_report(metrics, lang).content,
            insights=_student_insights(state, paper.paper_id, metrics, lang),
        )
    if report.upgrade is UpgradeStatus.PENDING:  # never blocks: the phone polls until the upgrade is done
        _start_student_upgrade(state, attempt_id)
    return StudentReportResponse(
        attempt_id=attempt_id,
        language=Language.EN,
        path=report.path,
        upgrade=report.upgrade,
        metrics=metrics,
        report=report.content,
        insights=_student_insights(state, paper.paper_id, metrics, Language.EN),
    )


def _student_insights(state: AppState, paper_id: str, metrics: StudentMetrics, lang: Language) -> StudentInsights | None:
    """Rank and class comparison, recomputed on every request (they change as others submit)."""
    class_view, _, _ = class_metrics(state.reports, paper_id)
    return student_insights(metrics, class_view, lang)


def _class_report_response(report: Report, lang: Language = Language.EN) -> ClassReportResponse:
    """Shape a stored class report for the API; other languages get the rule-based text."""
    metrics = ClassMetrics.model_validate(report.metrics)
    english = lang is Language.EN
    return ClassReportResponse(
        paper_id=report.subject_id,
        language=lang,
        path=report.path if english else ReportPath.RULES,
        upgrade=report.upgrade,
        submissions=len(report.based_on),
        report=report.content if english else rule_based_class_report(metrics, lang).content,
        metrics=metrics,
    )


def _current_class_report(
    state: AppState, paper_id: str, live: tuple[ClassMetrics, list[str]] | None = None
) -> Report | None:
    """The class report covering every submission (rule-based if Gemini has not finished)."""
    report = refresh_class_rules(state.reports, paper_id, live)
    if report is not None and upgrade_is_lost(report):
        report = mark_upgrade_failed(state.store, report)
    if report is not None and report.upgrade is UpgradeStatus.PENDING:
        _start_class_upgrade(state, paper_id)
    return report


@router.get("/papers/{paper_id}/results")
def get_paper_results(paper_id: str, state: State, lang: Language = Language.EN) -> PaperResults:
    """Submissions so far, live class metrics and the class report (the teacher's panel polls this)."""
    metrics, in_progress, based_on = class_metrics(state.reports, paper_id)
    report = _current_class_report(state, paper_id, (metrics, based_on))
    return PaperResults(
        paper_id=paper_id,
        submissions=metrics.submissions,
        in_progress=in_progress,
        students=[
            SubmissionSummary(label=s.label, nickname=s.nickname, attempt_id=s.attempt_id, score=s.score)
            for s in metrics.students
        ],
        metrics=metrics,
        class_report=_class_report_response(report, lang) if report else None,
        insights=class_insights(metrics, in_progress, lang),
    )


@router.post("/papers/{paper_id}/report")
def post_class_report(paper_id: str, state: State, lang: Language = Language.EN) -> ClassReportResponse:
    """The class report covering every submission, written now if needed. 409 if nobody has submitted."""
    report = _current_class_report(state, paper_id)
    if report is None:
        raise ConflictError("no submissions yet; the class report needs at least one")
    return _class_report_response(report, lang)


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
