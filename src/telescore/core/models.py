"""Domain models (Pydantic). These match the data files and the stored records exactly.

- Question, Blueprint: read from data/question_bank_clean.json and data/blueprint.json.
- Paper, Attempt, Response, Report: created at runtime and kept in the Store.

Validation is strict (unknown fields are rejected) so a bad data file fails at load
time, not halfway through a demo.
"""

import math
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from telescore.core.syllabus import is_unit_id

MCQ_OPTION_COUNT = 4
FRACTION_SUM_TOLERANCE = 0.02  # style fractions and chapter weights must sum to 1 within this
DIAGRAM_SOURCE_PREFIX = "diagrams/"  # how diagram paths look in data/question_bank_clean.json


def diagram_api_path(question_id: str) -> str:
    """The URL path the API serves a question's diagram at; stored in Question.diagram."""
    return f"/api/diagrams/{question_id}"


def utc_now() -> datetime:
    """Return the current time in UTC (timezone-aware)."""
    return datetime.now(timezone.utc)


class StrictModel(BaseModel):
    """Base for all domain models: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid")


def _check_unit_id(unit_id: str) -> str:
    """Validator helper: reject anything that is not U1-U20."""
    if not is_unit_id(unit_id):
        raise ValueError(f"unknown unit_id {unit_id!r}; expected U1-U20")
    return unit_id


# --------------------------------------------------------------------------- questions


class QuestionType(str, Enum):
    """JEE Main Physics question types."""

    MCQ = "MCQ"  # single correct, 4 options; answer is the option number "1"-"4"
    NUM = "NUM"  # numerical value; answer is the value as a string


class Question(StrictModel):
    """One past-paper question in the bank, with its tags. Format A."""

    id: str = Field(min_length=1, description='e.g. "JM2024-27J1-Q04"')
    paper: str = Field(min_length=1, description='e.g. "2024_27_Jan_Shift_1"')
    number: int = Field(ge=1, description="Question number in the source paper")
    type: QuestionType
    text: str = Field(min_length=1, description="Markdown with $LaTeX$")
    options: list[str] = Field(description="4 strings for MCQ, empty for NUM")
    answer: str = Field(min_length=1, description="Option number for MCQ, value for NUM")
    unit_id: str
    chapter: str = Field(min_length=1)
    subtopic: str = Field(min_length=1)
    pattern: str = Field(min_length=1, description="Problem pattern; a paper never repeats one")
    has_diagram: bool
    diagram: str | None = Field(
        default=None,
        description='Source file: "diagrams/<id>.png". Stored: "/api/diagrams/<id>" (see diagram_api_path). Or null.',
    )

    @field_validator("unit_id")
    @classmethod
    def _check_unit(cls, value: str) -> str:
        """unit_id must be U1-U20."""
        return _check_unit_id(value)

    @model_validator(mode="after")
    def _check_consistency(self) -> "Question":
        """Options and answer must fit the type; diagram must match has_diagram."""
        if self.type is QuestionType.MCQ:
            if len(self.options) != MCQ_OPTION_COUNT or any(not o.strip() for o in self.options):
                raise ValueError("MCQ needs exactly 4 non-empty options")
            if self.answer not in {str(i) for i in range(1, MCQ_OPTION_COUNT + 1)}:
                raise ValueError(f"MCQ answer must be 1-4, got {self.answer!r}")
        else:
            if self.options:
                raise ValueError("NUM must have no options")
            if not is_numeric(self.answer):
                raise ValueError(f"NUM answer must be a number, got {self.answer!r}")
        if self.has_diagram != (self.diagram is not None):
            raise ValueError("has_diagram must be true exactly when diagram is set")
        if self.diagram is not None and not (
            self.diagram.startswith(DIAGRAM_SOURCE_PREFIX) or self.diagram == diagram_api_path(self.id)
        ):
            raise ValueError(
                f'diagram must be "{DIAGRAM_SOURCE_PREFIX}<file>" or "{diagram_api_path(self.id)}", got {self.diagram!r}'
            )
        return self

    @property
    def pattern_key(self) -> tuple[str, str]:
        """Identity of the problem pattern: the same name in two units is two patterns."""
        return (self.unit_id, self.pattern.strip().lower())


def is_numeric(value: str) -> bool:
    """Return True if value parses as a finite number (used for NUM answers)."""
    try:
        return math.isfinite(float(value))
    except ValueError:
        return False


# --------------------------------------------------------------------------- blueprint


class Marks(StrictModel):
    """Marks for one section."""

    correct: int
    wrong: int


class Section(StrictModel):
    """One section of the exam format, e.g. A = 20 MCQ."""

    name: str
    type: QuestionType
    count: int = Field(ge=0)
    marks: Marks


class PaperFormat(StrictModel):
    """The exam's shape: 25 questions in sections A (MCQ) and B (NUM)."""

    total_questions: int = Field(ge=1)
    sections: list[Section] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_total(self) -> "PaperFormat":
        """Section counts must add up to total_questions."""
        if sum(s.count for s in self.sections) != self.total_questions:
            raise ValueError("section counts must sum to total_questions")
        return self

    def share_of(self, question_type: QuestionType) -> float:
        """Fraction of the paper that is of the given type (e.g. NUM is 5/25 = 0.2)."""
        return sum(s.count for s in self.sections if s.type is question_type) / self.total_questions


class BlueprintSource(StrictModel):
    """What the Blueprint Predictor was trained on."""

    papers: int | list[str]
    years: list[int]
    questions: int = Field(ge=0)


class Style(StrictModel):
    """How a chapter's questions tend to be asked, as fractions summing to 1."""

    numerical: float = Field(ge=0, le=1)
    calculation: float = Field(ge=0, le=1)
    theory: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _check_sum(self) -> "Style":
        """Fractions must sum to 1."""
        total = self.numerical + self.calculation + self.theory
        if abs(total - 1) > FRACTION_SUM_TOLERANCE:
            raise ValueError(f"style fractions must sum to 1, got {total:.3f}")
        return self


class Trend(StrictModel):
    """Whether a chapter's share of the paper is moving between years."""

    direction: Literal["growing", "steady", "shrinking"]
    share_2024: float = Field(ge=0, le=1)
    share_2025: float = Field(ge=0, le=1)


class PatternStat(StrictModel):
    """How often a problem pattern has appeared, and whether it has repeated."""

    pattern_id: str
    name: str
    count: int = Field(ge=0)
    repeated: bool


class TopicStat(StrictModel):
    """A subtopic within a chapter and its patterns."""

    name: str
    count: int = Field(ge=0)
    patterns: list[PatternStat]


class ChapterForecast(StrictModel):
    """The blueprint's prediction for one chapter (one syllabus unit)."""

    unit_id: str
    name: str
    weight: float = Field(ge=0, le=1, description="Expected share of the paper")
    range: tuple[float, float] = Field(description="INTERNAL ONLY: credible interval of question count")
    expected_questions: float = Field(ge=0)
    p_appears: float = Field(ge=0, le=1, description="Chance of at least one question")
    style: Style
    trend: Trend
    topics: list[TopicStat]

    @field_validator("unit_id")
    @classmethod
    def _check_unit(cls, value: str) -> str:
        """unit_id must be U1-U20."""
        return _check_unit_id(value)

    @field_validator("range")
    @classmethod
    def _check_range(cls, value: tuple[float, float]) -> tuple[float, float]:
        """Range must be [lo, hi] with lo <= hi."""
        if value[0] > value[1]:
            raise ValueError("range lo must be <= hi")
        return value


class Validation(StrictModel):
    """INTERNAL ONLY: how well the predictor did on held-out papers."""

    method: str
    trained_on: str | list[str] | list[int]
    tested_on: str | list[str] | list[int]
    avg_error_questions_per_chapter: float
    baseline_error: float
    top5_chapters_hit: int | float | str


class Blueprint(StrictModel):
    """A versioned prediction of the next exam for one subject. Format B.

    `range` (per chapter) and `validation` are internal; engine.blueprint_view strips them
    before anything reaches a teacher or student.
    """

    blueprint_id: str
    exam: str
    subject: str
    target: str
    model_version: str
    created_at: str
    source: BlueprintSource
    paper_format: PaperFormat
    chapters: list[ChapterForecast] = Field(min_length=1)
    validation: Validation

    @model_validator(mode="after")
    def _check_chapters(self) -> "Blueprint":
        """Unit ids must be unique and weights must sum to 1."""
        unit_ids = [c.unit_id for c in self.chapters]
        if len(unit_ids) != len(set(unit_ids)):
            raise ValueError("duplicate unit_id in chapters")
        total = sum(c.weight for c in self.chapters)
        if abs(total - 1) > FRACTION_SUM_TOLERANCE:
            raise ValueError(f"chapter weights must sum to 1, got {total:.3f}")
        return self

    def chapter(self, unit_id: str) -> ChapterForecast | None:
        """Return the forecast for a unit, or None if the blueprint has no such chapter."""
        return next((c for c in self.chapters if c.unit_id == unit_id), None)


# --------------------------------------------------------------------------- runtime records


class Paper(StrictModel):
    """A test built by the Paper Maker for one class."""

    paper_id: str
    class_id: str
    blueprint_id: str
    unit_ids: list[str] = Field(description="Units the teacher ticked")
    question_ids: list[str] = Field(description="In the order students see them")
    seed: int = Field(description="Random seed, so the same inputs rebuild the same paper")
    allocation: dict[str, int] = Field(description="Questions per unit after any reassignment")
    notes: list[str] = Field(default_factory=list, description="Messages for the teacher")
    created_at: datetime = Field(default_factory=utc_now)


class AttemptStatus(str, Enum):
    """Lifecycle of one student's attempt."""

    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"


class Attempt(StrictModel):
    """One student taking one paper. The student is a nickname, never a real name."""

    attempt_id: str
    paper_id: str
    nickname: str = Field(min_length=1, max_length=30)
    status: AttemptStatus = AttemptStatus.IN_PROGRESS
    started_at: datetime = Field(default_factory=utc_now)
    submitted_at: datetime | None = None


class Response(StrictModel):
    """A student's latest state on one question. Saving again overwrites (idempotent)."""

    attempt_id: str
    question_id: str
    answer: str | None = Field(default=None, description="None means skipped")
    time_ms: int = Field(ge=0, description="Total time spent on the question")
    answer_changes: int = Field(ge=0, description="How many times the answer was changed")
    updated_at: datetime = Field(default_factory=utc_now)


class ReportContent(BaseModel):
    """A written report: a headline and exactly 3 actions. Also the schema Gemini must return.

    In a draft the text holds {placeholders} for every number; the stored report has them filled.
    """

    headline: str = Field(min_length=1, description="One or two short sentences")
    actions: list[str] = Field(min_length=3, max_length=3, description="Exactly 3 specific next steps")


class Language(str, Enum):
    """Report language. English reports may be rewritten by Gemini; Marathi is rule-based only."""

    EN = "en"
    MR = "mr"


class ReportKind(str, Enum):
    """Who a report is about."""

    STUDENT = "student"  # one attempt; subject_id is the attempt_id
    CLASS = "class"  # one paper's submissions; subject_id is the paper_id


class ReportPath(str, Enum):
    """Who wrote the text that is being shown (logged and stored for auditing)."""

    RULES = "rules"  # the rule-based report, written by code from the facts
    GEMINI = "gemini"  # Gemini's rewrite passed every check first time
    GEMINI_RETRY = "gemini_retry"  # Gemini's first rewrite was rejected; the second passed


class UpgradeStatus(str, Enum):
    """Progress of the background Gemini rewrite of a rule-based report."""

    PENDING = "pending"  # running (or waiting to run)
    DONE = "done"  # Gemini's version passed the checks and replaced the rule-based text
    FAILED = "failed"  # rejected twice, timed out or unavailable: the rule-based text stays


class Report(StrictModel):
    """A report, cached with the exact facts and metrics its text was built from."""

    report_id: str = Field(description="See report_id(); one per kind and subject")
    kind: ReportKind
    subject_id: str
    content: ReportContent = Field(description="What is shown: placeholders filled in")
    draft: ReportContent = Field(description="The same text with {placeholders}, as written")
    facts: dict[str, Any] = Field(description="Placeholder name -> value used to fill the draft")
    metrics: dict[str, Any] = Field(description="The Analyzer metrics (StudentMetrics or ClassMetrics) used")
    path: ReportPath
    upgrade: UpgradeStatus
    based_on: list[str] = Field(default_factory=list, description="Submitted attempt ids the metrics used")
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


def report_id(kind: ReportKind, subject_id: str) -> str:
    """Deterministic report id, e.g. "student-a-1b2c3d4e5f60", so saving again overwrites."""
    return f"{kind.value}-{subject_id}"
