"""Report service: loads submissions, runs the Analyzer and the Report Writer, stores reports.

No HTTP and no threads here (api/jobs.py runs the slow steps in the background).

Student report
1. create_student_report(): on submit, the rule-based report is written and stored at once
   (upgrade = pending). The phone shows it immediately.
2. upgrade_student_report(): in the background, Gemini rewrites it (180 s limit). If the
   rewrite passes every check the stored report is replaced (path = gemini, upgrade = done);
   otherwise the rule-based text stays (upgrade = failed).

Class report
- refresh_class_rules(): whenever submissions change, the rule-based class report is rewritten
  from the new metrics (fast).
- upgrade_class_report(): in the background after every submission, refreshes the rules and
  then the Gemini rewrite, and repeats if more submissions arrived meanwhile. An old rewrite
  never overwrites a report built from newer submissions.

Each report is stored with the facts and metrics its text was built from.
"""

import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta

from telescore.core.errors import ConflictError, NotFoundError
from telescore.core.models import (
    AttemptStatus,
    Blueprint,
    Paper,
    Question,
    Report,
    ReportKind,
    UpgradeStatus,
    report_id,
    utc_now,
)
from telescore.engine.analyzer import ClassMetrics, StudentMetrics, Submission, analyze_attempt, analyze_class
from telescore.engine.report_facts import values
from telescore.engine.report_writer import (
    REWRITE_TIME_LIMIT_S,
    JsonModel,
    WrittenReport,
    rewrite_class_report,
    rewrite_student_report,
    rule_based_class_report,
    rule_based_student_report,
)
from telescore.storage.base import Store

logger = logging.getLogger(__name__)

STALE_UPGRADE_AFTER = timedelta(seconds=REWRITE_TIME_LIMIT_S + 60)  # a pending upgrade older than this was lost
MAX_CLASS_ROUNDS = 5  # rounds of "new submissions arrived during the rewrite" before giving up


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
        submissions: list[Submission] = []
        in_progress = 0
        for attempt in self._store.list_attempts(paper_id):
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
    """What building a report needs: data, the Gemini client (None = rule-based only) and the loader."""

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


def _report(kind: ReportKind, subject_id: str, written: WrittenReport, metrics: dict, based_on: list[str], upgrade: UpgradeStatus) -> Report:
    """A Report record from a written report."""
    return Report(
        report_id=report_id(kind, subject_id),
        kind=kind,
        subject_id=subject_id,
        content=written.content,
        draft=written.draft,
        facts=values(written.facts),
        metrics=metrics,
        path=written.path,
        upgrade=upgrade,
        based_on=based_on,
    )


def _upgraded(report: Report, written: WrittenReport | None) -> Report:
    """The report after a rewrite attempt: Gemini's text if it passed, else the rules with upgrade failed."""
    if written is None:
        return report.model_copy(update={"upgrade": UpgradeStatus.FAILED, "updated_at": utc_now()})
    return report.model_copy(
        update={
            "content": written.content,
            "draft": written.draft,
            "path": written.path,
            "upgrade": UpgradeStatus.DONE,
            "updated_at": utc_now(),
        }
    )


def upgrade_is_lost(report: Report) -> bool:
    """True if an upgrade has been pending for longer than any rewrite can take (its worker died)."""
    return report.upgrade is UpgradeStatus.PENDING and utc_now() - report.updated_at > STALE_UPGRADE_AFTER


# --------------------------------------------------------------------------- student


def cached_student_report(store: Store, attempt_id: str) -> Report | None:
    """The stored student report, or None."""
    return store.get_report(report_id(ReportKind.STUDENT, attempt_id))


def create_student_report(ctx: ReportContext, attempt_id: str) -> Report:
    """Analyse a submitted attempt and store the rule-based report. Returns the stored report if it exists."""
    existing = cached_student_report(ctx.store, attempt_id)
    if existing is not None:
        return existing
    paper = submitted_attempt_paper(ctx.store, attempt_id)
    submissions, _ = ctx.loader.submitted(paper.paper_id)
    submission = next((s for s in submissions if s.attempt.attempt_id == attempt_id), None)
    if submission is None:  # submitted moments ago, after the list was read
        attempt = ctx.store.get_attempt(attempt_id)
        assert attempt is not None
        submission = Submission.of(attempt, ctx.store.list_responses(attempt_id))
    metrics = analyze_attempt(paper, submission, submissions, ctx.bank, ctx.blueprint)
    written = rule_based_student_report(metrics)
    report = _report(
        ReportKind.STUDENT,
        attempt_id,
        written,
        metrics.model_dump(mode="json"),
        sorted({s.attempt.attempt_id for s in submissions} | {attempt_id}),
        UpgradeStatus.PENDING if ctx.gemini is not None else UpgradeStatus.FAILED,
    )
    ctx.store.save_report(report)
    logger.info("student report %s stored (path=rules)", attempt_id)
    return report


def upgrade_student_report(ctx: ReportContext, attempt_id: str) -> Report:
    """Run the Gemini rewrite of a pending student report and store the outcome."""
    report = create_student_report(ctx, attempt_id)
    if report.upgrade is not UpgradeStatus.PENDING:
        return report
    metrics = StudentMetrics.model_validate(report.metrics)
    rules = rule_based_student_report(metrics)
    upgraded = _upgraded(report, rewrite_student_report(ctx.gemini, rules, attempt_id))
    ctx.store.save_report(upgraded)
    logger.info("student report %s upgrade=%s path=%s", attempt_id, upgraded.upgrade.value, upgraded.path.value)
    return upgraded


def mark_upgrade_failed(store: Store, report: Report) -> Report:
    """Give up on a lost upgrade: keep the rule-based text."""
    failed = report.model_copy(update={"upgrade": UpgradeStatus.FAILED, "updated_at": utc_now()})
    store.save_report(failed)
    return failed


# --------------------------------------------------------------------------- class


def class_metrics(ctx: ReportContext, paper_id: str) -> tuple[ClassMetrics, int, list[str]]:
    """Live class metrics: (metrics, attempts in progress, submitted attempt ids)."""
    paper = _paper(ctx.store, paper_id)
    submissions, in_progress = ctx.loader.submitted(paper_id)
    metrics = analyze_class(paper, submissions, ctx.bank, ctx.blueprint)
    return metrics, in_progress, sorted(s.attempt.attempt_id for s in submissions)


def cached_class_report(store: Store, paper_id: str) -> Report | None:
    """The stored class report, or None."""
    return store.get_report(report_id(ReportKind.CLASS, paper_id))


def refresh_class_rules(
    ctx: ReportContext, paper_id: str, live: tuple[ClassMetrics, list[str]] | None = None
) -> Report | None:
    """Make sure the stored class report covers every submission; rewrite the rules if not.

    `live` is (metrics, submitted attempt ids) if the caller already computed them.
    Returns the stored report, or None while nobody has submitted.
    """
    if live is None:
        metrics, _, based_on = class_metrics(ctx, paper_id)
    else:
        metrics, based_on = live
    existing = cached_class_report(ctx.store, paper_id)
    if existing is not None and existing.based_on == based_on:
        return existing
    if not based_on:
        return None
    report = _report(
        ReportKind.CLASS,
        paper_id,
        rule_based_class_report(metrics),
        metrics.model_dump(mode="json"),
        based_on,
        UpgradeStatus.PENDING if ctx.gemini is not None else UpgradeStatus.FAILED,
    )
    ctx.store.save_report(report)
    logger.info("class report %s stored (path=rules, submissions=%d)", paper_id, len(based_on))
    return report


def upgrade_class_report(ctx: ReportContext, paper_id: str) -> Report | None:
    """Refresh the class report and run Gemini's rewrite, until it covers every submission."""
    report: Report | None = None
    for _ in range(MAX_CLASS_ROUNDS):
        report = refresh_class_rules(ctx, paper_id)
        if report is None or report.upgrade is not UpgradeStatus.PENDING:
            return report
        rules = rule_based_class_report(ClassMetrics.model_validate(report.metrics))
        upgraded = _upgraded(report, rewrite_class_report(ctx.gemini, rules, paper_id))
        current = cached_class_report(ctx.store, paper_id)
        if current is not None and current.based_on == report.based_on:
            ctx.store.save_report(upgraded)
            logger.info("class report %s upgrade=%s path=%s", paper_id, upgraded.upgrade.value, upgraded.path.value)
            return upgraded
        logger.info("class report %s: new submissions during the rewrite; starting again", paper_id)
    return report
