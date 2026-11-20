"""Report service: loads submissions, runs the Analyzer and the Report Writer, caches reports.

No HTTP and no threads here (api/jobs.py runs these in the background). Every report is
stored with the metrics its numbers were checked against, so what the screen shows and what
the text says always agree.

- Student report: built once, right after submit (English). Marathi is translated from it the
  first time it is asked for, then cached.
- Class report: built when the teacher asks; rebuilt only if new submissions arrived since.
"""

import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass

from telescore.core.errors import ConflictError, NotFoundError
from telescore.core.models import (
    AttemptStatus,
    Blueprint,
    Paper,
    Question,
    Report,
    ReportKind,
    ReportLanguage,
    ReportPath,
    report_id,
)
from telescore.engine.analyzer import ClassMetrics, Submission, analyze_attempt, analyze_class
from telescore.engine.report_writer import JsonModel, translate_report, write_class_report, write_student_report
from telescore.storage.base import Store

logger = logging.getLogger(__name__)


class SubmissionLoader:
    """Reads a paper's submitted attempts with their responses.

    A submitted attempt can no longer change, so its responses are cached in memory; the
    teacher's results panel polls every few seconds and should not re-read them each time.
    """

    def __init__(self, store: Store) -> None:
        """Wrap a store."""
        self._store = store
        self._cache: dict[str, Submission] = {}
        self._lock = threading.Lock()

    def submitted(self, paper_id: str) -> tuple[list[Submission], int]:
        """Return (submissions in submission order, attempts still in progress)."""
        attempts = self._store.list_attempts(paper_id)
        submissions: list[Submission] = []
        in_progress = 0
        for attempt in attempts:
            if attempt.status is not AttemptStatus.SUBMITTED:
                in_progress += 1
                continue
            with self._lock:
                cached = self._cache.get(attempt.attempt_id)
            if cached is None:
                cached = Submission.of(attempt, self._store.list_responses(attempt.attempt_id))
                with self._lock:
                    self._cache[attempt.attempt_id] = cached
            submissions.append(cached)
        submissions.sort(key=lambda s: (s.attempt.submitted_at or s.attempt.started_at, s.attempt.attempt_id))
        return submissions, in_progress


@dataclass
class ReportContext:
    """What building a report needs: data, the Gemini client (None = templates only) and the loader."""

    store: Store
    bank: Mapping[str, Question]
    blueprint: Blueprint
    gemini: JsonModel | None
    loader: SubmissionLoader


def _paper(store: Store, paper_id: str) -> Paper:
    """Return the paper or raise NotFoundError."""
    paper = store.get_paper(paper_id)
    if paper is None:
        raise NotFoundError(f"paper {paper_id} not found")
    return paper


def submitted_attempt_paper(store: Store, attempt_id: str) -> Paper:
    """The paper of a submitted attempt. Raises NotFoundError, or ConflictError if not yet submitted."""
    attempt = store.get_attempt(attempt_id)
    if attempt is None:
        raise NotFoundError(f"attempt {attempt_id} not found")
    if attempt.status is not AttemptStatus.SUBMITTED:
        raise ConflictError(f"attempt {attempt_id} is not submitted yet")
    return _paper(store, attempt.paper_id)


def cached_student_report(store: Store, attempt_id: str, lang: ReportLanguage) -> Report | None:
    """The stored student report in a language, or None."""
    return store.get_report(report_id(ReportKind.STUDENT, attempt_id, lang))


def build_student_report(ctx: ReportContext, attempt_id: str) -> Report:
    """Analyse one submitted attempt, write the English report, store it and return it.

    If it already exists it is returned unchanged (submit and the first poll may both ask).
    """
    existing = cached_student_report(ctx.store, attempt_id, ReportLanguage.EN)
    if existing is not None:
        return existing
    paper = submitted_attempt_paper(ctx.store, attempt_id)
    submissions, _ = ctx.loader.submitted(paper.paper_id)
    submission = next((s for s in submissions if s.attempt.attempt_id == attempt_id), None)
    if submission is None:  # submitted moments ago; not in a stale list
        attempt = ctx.store.get_attempt(attempt_id)
        assert attempt is not None
        submission = Submission.of(attempt, ctx.store.list_responses(attempt_id))
    metrics = analyze_attempt(paper, submission, submissions, ctx.bank, ctx.blueprint)
    written = write_student_report(ctx.gemini, metrics)
    report = Report(
        report_id=report_id(ReportKind.STUDENT, attempt_id, ReportLanguage.EN),
        kind=ReportKind.STUDENT,
        subject_id=attempt_id,
        lang=ReportLanguage.EN,
        content=written.content,
        metrics=metrics.model_dump(mode="json"),
        path=written.path,
        based_on=sorted({s.attempt.attempt_id for s in submissions} | {attempt_id}),
    )
    ctx.store.save_report(report)
    logger.info("student report %s stored (path=%s)", attempt_id, written.path.value)
    return report


def build_marathi_report(ctx: ReportContext, attempt_id: str) -> Report | None:
    """Translate the English student report into Marathi and store it. None if translation failed."""
    existing = cached_student_report(ctx.store, attempt_id, ReportLanguage.MR)
    if existing is not None:
        return existing
    english = build_student_report(ctx, attempt_id)
    marathi = translate_report(ctx.gemini, english.content)
    if marathi is None:
        logger.warning("student report %s: no Marathi translation; English will be shown", attempt_id)
        return None
    report = english.model_copy(
        update={
            "report_id": report_id(ReportKind.STUDENT, attempt_id, ReportLanguage.MR),
            "lang": ReportLanguage.MR,
            "content": marathi,
            "path": ReportPath.TRANSLATED,
        }
    )
    ctx.store.save_report(report)
    return report


def class_metrics(ctx: ReportContext, paper_id: str) -> tuple[ClassMetrics, int, list[str]]:
    """Live class metrics: (metrics, attempts in progress, submitted attempt ids)."""
    paper = _paper(ctx.store, paper_id)
    submissions, in_progress = ctx.loader.submitted(paper_id)
    metrics = analyze_class(paper, submissions, ctx.bank, ctx.blueprint)
    return metrics, in_progress, sorted(s.attempt.attempt_id for s in submissions)


def cached_class_report(store: Store, paper_id: str) -> Report | None:
    """The stored class report, or None."""
    return store.get_report(report_id(ReportKind.CLASS, paper_id, ReportLanguage.EN))


def build_class_report(ctx: ReportContext, paper_id: str) -> Report:
    """Return the class report, regenerating it only if submissions changed since it was written.

    Raises:
        NotFoundError: unknown paper.
        ConflictError: nobody has submitted yet.
    """
    metrics, _, based_on = class_metrics(ctx, paper_id)
    existing = cached_class_report(ctx.store, paper_id)
    if existing is not None and existing.based_on == based_on:
        return existing
    if not based_on:
        raise ConflictError("no submissions yet; the class report needs at least one")
    written = write_class_report(ctx.gemini, metrics)
    report = Report(
        report_id=report_id(ReportKind.CLASS, paper_id, ReportLanguage.EN),
        kind=ReportKind.CLASS,
        subject_id=paper_id,
        lang=ReportLanguage.EN,
        content=written.content,
        metrics=metrics.model_dump(mode="json"),
        path=written.path,
        based_on=based_on,
    )
    ctx.store.save_report(report)
    logger.info("class report %s stored (path=%s, submissions=%d)", paper_id, written.path.value, len(based_on))
    return report
